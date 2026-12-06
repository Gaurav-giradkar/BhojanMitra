import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.integrations.firebase import get_firebase_adapter
from app.main import create_app
from app.modules.users.models import PlatformAdmin, User
from app.tests.test_auth import StubVerifier, _claims

ORG = {
    "organization_type": "DONOR",
    "legal_name": "Synthetic Kitchen Pvt Ltd",
    "display_name": "Synthetic Kitchen",
    "registration_reference": "REG-TEST-001",
    "email": "ops@example.com",
    "phone": "+910000000000",
    "address": {
        "line1": "Test Road",
        "city": "Test City",
        "region": "Test State",
        "postal_code": "000000",
        "country_code": "IN",
    },
    "location": {"latitude": 19.07, "longitude": 72.87},
}


@pytest.fixture
def world(db):
    owner, admin, outsider = _claims(), _claims(), _claims()
    verifier = StubVerifier({"owner": owner, "admin": admin, "outsider": outsider})
    app = create_app()
    app.dependency_overrides[get_firebase_adapter] = lambda: verifier
    with TestClient(app) as c:
        for t in ("owner", "admin", "outsider"):
            c.get("/api/v1/me", headers=_h(t))
        admin_user = db.scalars(select(User).where(User.firebase_uid == admin["uid"])).one()
        db.add(PlatformAdmin(user_id=admin_user.id, granted_at=datetime.now(UTC), status="ACTIVE"))
        db.commit()
        yield c


def _h(token: str, **extra: str) -> dict:
    return {"Authorization": f"Bearer {token}", **extra}


def _create(c, body=None, **headers) -> dict:
    res = c.post("/api/v1/organizations", json=body or ORG, headers=_h("owner", **headers))
    assert res.status_code == 201, res.text
    return res.json()["data"]


def _decide(c, org_id, decision, reason=None, token="admin"):
    return c.post(
        f"/api/v1/admin/organizations/{org_id}/verification-decisions",
        json={"decision": decision, "reason": reason},
        headers=_h(token),
    )


def test_registration_starts_pending_with_owner_membership(world):
    org = _create(world)
    assert (org["verification_status"], org["operational_status"], org["review_state"]) == (
        "PENDING_VERIFICATION",
        "INACTIVE",
        "PENDING_VERIFICATION",
    )
    assert org["location"] == {"latitude": pytest.approx(19.07), "longitude": pytest.approx(72.87)}
    me = world.get("/api/v1/me", headers=_h("owner")).json()["data"]
    m = next(m for m in me["memberships"] if m["organization_id"] == org["id"])
    assert (m["membership_role"], m["status"]) == ("OWNER", "ACTIVE")
    assert me["capabilities"]["donor"] is False


def test_client_cannot_set_status_fields(world):
    res = world.post("/api/v1/organizations", json={**ORG, "verification_status": "VERIFIED"}, headers=_h("owner"))
    assert res.status_code == 422


def test_idempotent_create_replays_and_detects_reuse(world):
    key = str(uuid.uuid4())
    a = _create(world, **{"Idempotency-Key": key})
    b = _create(world, **{"Idempotency-Key": key})
    assert a["id"] == b["id"]
    res = world.post(
        "/api/v1/organizations",
        json={**ORG, "display_name": "Other"},
        headers=_h("owner", **{"Idempotency-Key": key}),
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSE"


def test_outsider_cannot_read_and_non_admin_cannot_decide(world):
    org = _create(world)
    assert world.get(f"/api/v1/organizations/{org['id']}", headers=_h("outsider")).status_code == 404
    assert world.get("/api/v1/admin/organizations", headers=_h("owner")).status_code == 403
    assert _decide(world, org["id"], "APPROVE", token="owner").status_code == 403
    assert (
        world.patch(
            f"/api/v1/organizations/{org['id']}", json={"display_name": "X"}, headers=_h("outsider")
        ).status_code
        == 404
    )


def test_information_request_cycle_and_notifications(world):
    org = _create(world)
    res = _decide(world, org["id"], "REQUEST_INFORMATION", "Please add the registration certificate number.")
    assert res.json()["data"]["review_state"] == "INFORMATION_REQUESTED"
    notes = world.get("/api/v1/notifications", headers=_h("owner")).json()
    assert notes["meta"]["unread"] >= 1
    assert any(n["notification_type"] == "ORG_REQUEST_INFORMATION" for n in notes["data"])
    upd = world.patch(
        f"/api/v1/organizations/{org['id']}", json={"registration_reference": "REG-2"}, headers=_h("owner")
    )
    assert upd.json()["data"]["review_state"] == "INFORMATION_PROVIDED"
    detail = world.get(f"/api/v1/organizations/{org['id']}", headers=_h("owner")).json()["data"]
    assert [e["decision"] for e in detail["verification_history"]] == ["REQUEST_INFORMATION"]
    admin_notes = world.get("/api/v1/notifications", headers=_h("admin")).json()["data"]
    assert any(n["notification_type"] == "ORG_INFORMATION_PROVIDED" for n in admin_notes)


def test_approve_grants_capability_and_rejects_invalid_transitions(world):
    org = _create(world)
    approved = _decide(world, org["id"], "APPROVE").json()["data"]
    assert approved["review_state"] == "VERIFIED_ACTIVE"
    assert world.get("/api/v1/me", headers=_h("owner")).json()["data"]["capabilities"]["donor"] is True
    again = _decide(world, org["id"], "APPROVE")
    assert again.status_code == 409 and again.json()["error"]["code"] == "STATE_CONFLICT"
    assert _decide(world, org["id"], "SUSPEND").status_code == 422
    assert _decide(world, org["id"], "SUSPEND", "Repeated no-shows").json()["data"]["review_state"] == "SUSPENDED"
    assert world.get("/api/v1/me", headers=_h("owner")).json()["data"]["capabilities"]["donor"] is False
    assert _decide(world, org["id"], "REINSTATE", "Resolved").json()["data"]["review_state"] == "VERIFIED_ACTIVE"


def test_reject_requires_reason_and_is_final_for_approval(world):
    org = _create(world, {**ORG, "organization_type": "RECIPIENT"})
    assert _decide(world, org["id"], "REJECT").status_code == 422
    assert (
        _decide(world, org["id"], "REJECT", "Not a registered entity").json()["data"]["review_state"] == "REJECTED"
    )
    assert _decide(world, org["id"], "APPROVE").status_code == 409


def test_admin_queue_filters_and_paginates(world):
    org = _create(world, {**ORG, "display_name": f"Queue {uuid.uuid4().hex[:6]}"})
    res = world.get(
        "/api/v1/admin/organizations",
        params={"review_state": "PENDING_VERIFICATION", "q": org["display_name"], "page_size": 5},
        headers=_h("admin"),
    ).json()
    assert [o["id"] for o in res["data"]] == [org["id"]]
    assert res["meta"]["total"] == 1 and res["meta"]["page_size"] == 5
    bad = world.get("/api/v1/admin/organizations", params={"review_state": "BOGUS"}, headers=_h("admin"))
    assert bad.status_code == 422


def test_notifications_are_private_and_markable(world):
    org = _create(world)
    _decide(world, org["id"], "APPROVE")
    note = world.get("/api/v1/notifications", headers=_h("owner")).json()["data"][0]
    assert world.post(f"/api/v1/notifications/{note['id']}/read", headers=_h("outsider")).status_code == 404
    read = world.post(f"/api/v1/notifications/{note['id']}/read", headers=_h("owner")).json()["data"]
    assert read["read_at"] is not None


def test_verification_events_are_append_only(world, db):
    org = _create(world)
    _decide(world, org["id"], "APPROVE")
    with pytest.raises(DBAPIError):
        db.execute(
            text("UPDATE organization_verification_events SET reason='x' WHERE organization_id=:o"),
            {"o": org["id"]},
        )
    db.rollback()


def test_noop_patch_does_not_notify_or_mark_provided(world):
    org = _create(world)
    _decide(world, org["id"], "REQUEST_INFORMATION", "Add phone")
    before = world.get("/api/v1/notifications", headers=_h("admin")).json()["meta"]["total"]
    res = world.patch(
        f"/api/v1/organizations/{org['id']}", json={"display_name": ORG["display_name"]}, headers=_h("owner")
    )
    assert res.json()["data"]["review_state"] == "INFORMATION_REQUESTED"
    assert world.get("/api/v1/notifications", headers=_h("admin")).json()["meta"]["total"] == before


def test_admin_edit_does_not_count_as_information_provided(world):
    org = _create(world)
    _decide(world, org["id"], "REQUEST_INFORMATION", "Add phone")
    res = world.patch(f"/api/v1/organizations/{org['id']}", json={"phone": "+91 99999 00000"}, headers=_h("admin"))
    assert res.json()["data"]["review_state"] == "INFORMATION_REQUESTED"
    me = world.get("/api/v1/me", headers=_h("owner")).json()["data"]
    assert (
        next(m for m in me["memberships"] if m["organization_id"] == org["id"])["review_state"]
        == "INFORMATION_REQUESTED"
    )
