import uuid

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.integrations.firebase import (
    FirebaseAuthAdapter,
    FirebaseNotConfiguredError,
    InvalidIdTokenError,
    get_firebase_adapter,
)
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.auth.dependencies import active_organization, require_admin
from app.modules.organizations.models import Organization, OrganizationMembership
from app.modules.users.models import PlatformAdmin, User


class StubVerifier(FirebaseAuthAdapter):
    """Test double for the token-verification boundary only (real Firebase is covered in test_firebase_live)."""

    def __init__(self, tokens: dict[str, dict] | None = None, configured: bool = True) -> None:
        super().__init__(project_id="")
        self._tokens = tokens or {}
        self._is_configured = configured

    def verify_id_token(self, id_token: str) -> dict:
        if not self._is_configured:
            raise FirebaseNotConfiguredError("not configured")
        if id_token not in self._tokens:
            raise InvalidIdTokenError("bad")
        return self._tokens[id_token]


def _claims(email: str | None = None) -> dict:
    uid = f"test-{uuid.uuid4().hex[:20]}"
    return {
        "uid": uid,
        "email": email or f"{uid}@example.invalid",
        "firebase": {"sign_in_provider": "password"},
    }


def _app(verifier: FirebaseAuthAdapter):
    app = create_app()
    app.dependency_overrides[get_firebase_adapter] = lambda: verifier

    @app.get("/api/v1/_probe/admin")
    def admin_probe(_=Depends(require_admin)) -> dict:
        return {"ok": True}

    @app.get("/api/v1/_probe/donor-context")
    def donor_probe(m=Depends(active_organization("DONOR"))) -> dict:
        return {"organization_id": str(m.organization_id)}

    return app


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_missing_token_is_rejected():
    with TestClient(_app(StubVerifier())) as c:
        res = c.get("/api/v1/me")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_REQUIRED"


def test_invalid_token_is_rejected():
    with TestClient(_app(StubVerifier())) as c:
        res = c.get("/api/v1/me", headers=_bearer("forged"))
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_INVALID"


def test_unconfigured_firebase_returns_503():
    with TestClient(_app(StubVerifier(configured=False))) as c:
        res = c.get("/api/v1/me", headers=_bearer("x"))
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"


def test_verified_identity_maps_to_exactly_one_local_user(db):
    claims = _claims()
    with TestClient(_app(StubVerifier({"t": claims}))) as c:
        first = c.get("/api/v1/me", headers=_bearer("t")).json()["data"]
        second = c.get("/api/v1/me", headers=_bearer("t")).json()["data"]
    assert first["user"]["id"] == second["user"]["id"]
    rows = list(db.scalars(select(User).where(User.firebase_uid == claims["uid"])))
    assert len(rows) == 1
    assert rows[0].email == claims["email"]
    assert rows[0].last_login_at is not None
    assert first["capabilities"] == {"donor": False, "ngo": False, "volunteer": False, "admin": False}
    audits = list(db.scalars(select(AuditLog).where(AuditLog.entity_id == rows[0].id)))
    assert [a.action for a in audits] == ["USER_PROVISIONED"]


def test_suspended_user_is_forbidden(db):
    claims = _claims()
    with TestClient(_app(StubVerifier({"t": claims}))) as c:
        c.get("/api/v1/me", headers=_bearer("t"))
        db.execute(text("UPDATE users SET status='SUSPENDED' WHERE firebase_uid=:u"), {"u": claims["uid"]})
        db.commit()
        res = c.get("/api/v1/me", headers=_bearer("t"))
    assert res.status_code == 403


def test_patch_me_updates_profile_but_not_status_or_roles():
    with TestClient(_app(StubVerifier({"t": _claims()}))) as c:
        ok = c.patch("/api/v1/me", headers=_bearer("t"), json={"display_name": "Asha", "phone": "+91 98765 43210"})
        bad = c.patch("/api/v1/me", headers=_bearer("t"), json={"status": "ACTIVE", "is_platform_admin": True})
    assert ok.status_code == 200
    assert ok.json()["data"]["user"]["display_name"] == "Asha"
    assert bad.status_code == 422


def test_admin_guard_uses_postgres_grant(db):
    claims = _claims()
    with TestClient(_app(StubVerifier({"t": claims}))) as c:
        assert c.get("/api/v1/_probe/admin", headers=_bearer("t")).status_code == 403
        user = db.scalars(select(User).where(User.firebase_uid == claims["uid"])).one()
        db.add(PlatformAdmin(user_id=user.id, granted_at=user.created_at, status="ACTIVE"))
        db.commit()
        assert c.get("/api/v1/_probe/admin", headers=_bearer("t")).status_code == 200
        assert c.get("/api/v1/me", headers=_bearer("t")).json()["data"]["capabilities"]["admin"] is True


def _org(db, verification: str, operational: str) -> Organization:
    org = Organization(
        organization_type="DONOR",
        legal_name="Synthetic Donor Org",
        display_name="Synthetic Donor",
        address_line1="Test Road",
        city="Test City",
        region="Test Region",
        country_code="IN",
        verification_status=verification,
        operational_status=operational,
    )
    db.add(org)
    db.flush()
    return org


def test_active_organization_context_requires_operational_membership(db):
    claims = _claims()
    with TestClient(_app(StubVerifier({"t": claims}))) as c:
        c.get("/api/v1/me", headers=_bearer("t"))
        user = db.scalars(select(User).where(User.firebase_uid == claims["uid"])).one()
        verified, pending = _org(db, "VERIFIED", "ACTIVE"), _org(db, "PENDING_VERIFICATION", "INACTIVE")
        for org in (verified, pending):
            db.add(
                OrganizationMembership(
                    organization_id=org.id, user_id=user.id, membership_role="OWNER", status="ACTIVE"
                )
            )
        db.commit()
        hdr = _bearer("t")
        assert c.get("/api/v1/_probe/donor-context", headers=hdr).status_code == 400
        ok = c.get("/api/v1/_probe/donor-context", headers={**hdr, "X-Active-Organization-Id": str(verified.id)})
        assert ok.status_code == 200
        denied = c.get(
            "/api/v1/_probe/donor-context", headers={**hdr, "X-Active-Organization-Id": str(pending.id)}
        )
        assert denied.status_code == 403
        other = c.get(
            "/api/v1/_probe/donor-context", headers={**hdr, "X-Active-Organization-Id": str(uuid.uuid4())}
        )
        assert other.status_code == 403
        me = c.get("/api/v1/me", headers=hdr).json()["data"]
    assert me["capabilities"]["donor"] is True
    assert len(me["memberships"]) == 2


def test_audit_log_is_append_only(db):
    entry = db.scalars(select(AuditLog).limit(1)).first()
    assert entry is not None
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE audit_logs SET action='X' WHERE id=:i"), {"i": entry.id})
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM audit_logs WHERE id=:i"), {"i": entry.id})
    db.rollback()
