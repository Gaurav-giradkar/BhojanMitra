import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.integrations.firebase import get_firebase_adapter
from app.main import create_app
from app.modules.donations.models import EligibilityPolicy
from app.modules.donations.service import expire_due
from app.modules.users.models import PlatformAdmin, User
from app.tests.test_auth import StubVerifier, _claims
from app.tests.test_organizations import ORG


def _iso(delta_h: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=delta_h)).isoformat()


def donation_body(**over) -> dict:
    body = {
        "pickup_address": {"line1": "Test Road", "city": "Test City", "region": "Test State", "country_code": "IN"},
        "pickup_location": {"latitude": 19.07, "longitude": 72.87},
        "available_from": _iso(0),
        "available_until": _iso(3),
        "items": [
            {"food_category_code": "PREPARED_MEAL", "food_description": "Synthetic veg meals",
             "quantity_value": "40", "unit_code": "PORTION", "prepared_at": _iso(-1)}  # fmt: skip
        ],
        "donor_notes": "Synthetic test data",
    }
    body.update(over)
    return body


SYNTH_RULES = [
    {"code": "DECL_SYNTH", "type": "DECLARATION", "outcome": "FAIL", "text": "Synthetic declaration.",
     "safe_message": "Declaration not confirmed."},  # fmt: skip
    {"code": "NEED_USE_BY", "type": "REQUIRED_FIELD", "field": "declared_use_by_at", "outcome": "REVIEW_REQUIRED",
     "safe_message": "Use-by time missing.", "category_codes": ["PREPARED_MEAL"]},  # fmt: skip
]


@pytest.fixture
def w(db):
    for t in ("eligibility_policies",):
        db.execute(text(f"UPDATE {t} SET status='RETIRED' WHERE status='PUBLISHED'"))
    db.commit()
    tokens = {k: _claims() for k in ("owner", "admin", "other", "plain")}
    app = create_app()
    app.dependency_overrides[get_firebase_adapter] = lambda: StubVerifier(tokens)
    with TestClient(app) as c:
        for t in tokens:
            c.get("/api/v1/me", headers={"Authorization": f"Bearer {t}"})
        admin = db.scalars(select(User).where(User.firebase_uid == tokens["admin"]["uid"])).one()
        db.add(PlatformAdmin(user_id=admin.id, granted_at=datetime.now(UTC), status="ACTIVE"))
        db.commit()
        orgs = {}
        for t in ("owner", "other"):
            org = c.post("/api/v1/organizations", json=ORG, headers={"Authorization": f"Bearer {t}"}).json()["data"]
            c.post(f"/api/v1/admin/organizations/{org['id']}/verification-decisions",
                   json={"decision": "APPROVE"}, headers={"Authorization": "Bearer admin"})  # fmt: skip
            orgs[t] = org["id"]
        c.orgs = orgs  # type: ignore[attr-defined]
        c.tokens_uid = {k: v["uid"] for k, v in tokens.items()}  # type: ignore[attr-defined]
        yield c


def H(c, who="owner", **extra) -> dict:
    h = {"Authorization": f"Bearer {who}", **extra}
    if who in c.orgs:
        h["X-Active-Organization-Id"] = c.orgs[who]
    return h


def publish(c, rules=SYNTH_RULES) -> str:
    v = f"test-{uuid.uuid4().hex[:8]}"
    p = c.post("/api/v1/admin/eligibility-policies", json={"version": v, "rules": rules}, headers=H(c, "admin"))
    assert p.status_code == 201, p.text
    r = c.post(f"/api/v1/admin/eligibility-policies/{p.json()['data']['id']}/publish",
               json={"approved_by_name": "Synthetic Reviewer", "approval_reference": "TEST"}, headers=H(c, "admin"))  # fmt: skip
    assert r.status_code == 200, r.text
    return v


def draft(c, **over) -> dict:
    r = c.post("/api/v1/donations", json=donation_body(**over), headers=H(c))
    assert r.status_code == 201, r.text
    return r.json()["data"]


def submit(c, did, codes=None, **h):
    return c.post(f"/api/v1/donations/{did}/submit", json={"declaration_codes": codes}, headers=H(c, **h))


def test_draft_create_edit_and_reference(w):
    d = draft(w)
    assert d["status"] == "DRAFT" and d["reference"].startswith("DN-") and d["next_action"] == "COMPLETE_AND_SUBMIT"
    body = donation_body(items=[{**donation_body()["items"][0], "quantity_value": "55"}])
    r = w.patch(f"/api/v1/donations/{d['id']}", json=body, headers=H(w))
    assert r.status_code == 200 and r.json()["data"]["quantities"] == [{"unit_code": "PORTION", "quantity": "55.000"}]


def test_quantity_unit_and_window_validation(w):
    bad = [
        {"items": [{**donation_body()["items"][0], "quantity_value": "0"}]},
        {"items": [{**donation_body()["items"][0], "quantity_value": "1.5"}]},
        {"items": [{**donation_body()["items"][0], "unit_code": "BUCKET"}]},
        {"items": [{**donation_body()["items"][0], "food_category_code": "NOPE"}]},
        {"available_until": _iso(-1)},
        {"items": []},
    ]
    for over in bad:
        r = w.post("/api/v1/donations", json=donation_body(**over), headers=H(w))
        assert r.status_code == 422, (over, r.text)
    r = w.post("/api/v1/donations", json={**donation_body(), "status": "AVAILABLE"}, headers=H(w))
    assert r.status_code == 422
    ok = {"items": [{**donation_body()["items"][0], "quantity_value": "2.125", "unit_code": "KG"}]}
    assert w.post("/api/v1/donations", json=donation_body(**ok), headers=H(w)).status_code == 201


def test_access_requires_verified_donor_and_isolates_orgs(w):
    d = draft(w)
    assert w.get("/api/v1/donations", headers=H(w, "plain")).status_code == 403
    assert w.get(f"/api/v1/donations/{d['id']}", headers=H(w, "other")).status_code == 404
    spoof = H(w, "plain", **{"X-Active-Organization-Id": w.orgs["owner"]})
    assert w.get(f"/api/v1/donations/{d['id']}", headers=spoof).status_code == 403
    other_list = w.get("/api/v1/donations", headers=H(w, "other")).json()["data"]
    assert all(x["id"] != d["id"] for x in other_list)
    assert w.get(f"/api/v1/donations/{d['id']}", headers=H(w, "admin")).status_code == 200


def test_no_policy_keeps_pending_and_never_available(w):
    d = draft(w)
    r = submit(w, d["id"])
    data = r.json()["data"]
    assert r.status_code == 200 and data["status"] == "PENDING_ELIGIBILITY"
    assert data["eligibility_result"] == "PENDING" and data["next_action"] == "AWAITING_POLICY"
    assert submit(w, d["id"]).json()["error"]["code"] == "POLICY_NOT_CONFIGURED"
    publish(w)
    r = submit(w, d["id"], ["DECL_SYNTH"])
    assert r.json()["data"]["status"] == "UNDER_REVIEW"  # use-by missing → review


def test_pass_review_and_fail_paths(w):
    publish(w)
    item = {**donation_body()["items"][0], "declared_use_by_at": _iso(5)}
    ok = submit(w, draft(w, items=[item])["id"], ["DECL_SYNTH"]).json()["data"]
    assert ok["status"] == "AVAILABLE" and ok["eligibility_result"] == "PASS"
    rev = submit(w, draft(w)["id"], ["DECL_SYNTH"]).json()["data"]
    assert rev["status"] == "UNDER_REVIEW" and rev["eligibility_result"] == "REVIEW_REQUIRED"
    fail = submit(w, draft(w, items=[item])["id"], []).json()["data"]
    assert fail["status"] == "REJECTED" and fail["eligibility_result"] == "FAIL"
    reasons = {r["reason_code"] for r in fail["eligibility_checks"][0]["rule_results"]}
    assert "DECLARATION_NOT_CONFIRMED" in reasons and fail["eligibility_checks"][0]["policy_version"]
    # FAIL cannot be resubmitted or approved
    assert submit(w, fail["id"]).status_code == 409
    r = w.post(f"/api/v1/admin/donations/{fail['id']}/eligibility-reviews",
               json={"decision": "APPROVE", "reason": "override"}, headers=H(w, "admin"))  # fmt: skip
    assert r.status_code == 409
    queue = w.get("/api/v1/admin/eligibility-reviews", headers=H(w, "admin")).json()["data"]
    assert any(x["id"] == rev["id"] for x in queue) and all(x["id"] != fail["id"] for x in queue)


def test_mixed_fail_and_review_cannot_be_approved(w):
    publish(w)
    d = submit(w, draft(w)["id"], []).json()["data"]  # declaration FAIL + use-by REVIEW
    assert d["eligibility_result"] == "FAIL" and d["status"] == "REJECTED"


def test_admin_review_cycle_with_information_request(w):
    publish(w)
    d = submit(w, draft(w)["id"], ["DECL_SYNTH"]).json()["data"]
    url = f"/api/v1/admin/donations/{d['id']}/eligibility-reviews"
    assert w.post(url, json={"decision": "APPROVE", "reason": "x"}, headers=H(w)).status_code == 403
    r = w.post(url, json={"decision": "REQUEST_INFORMATION", "reason": "Need use-by",
                          "requested_information": {"item_fields": ["declared_use_by_at"]}}, headers=H(w, "admin"))  # fmt: skip
    assert r.json()["data"]["next_action"] == "PROVIDE_INFORMATION"
    item_id = r.json()["data"]["items"][0]["id"]
    info = f"/api/v1/donations/{d['id']}/eligibility-information"
    bad = w.post(info, json={"items": [{"item_id": item_id, "handling_notes": "x"}]}, headers=H(w))
    assert bad.status_code == 422
    good = w.post(info, json={"items": [{"item_id": item_id, "declared_use_by_at": _iso(6)}]}, headers=H(w))
    assert good.status_code == 200, good.text
    assert good.json()["data"]["status"] == "AVAILABLE" and len(good.json()["data"]["eligibility_checks"]) == 2


def test_admin_approve_and_reject(w):
    publish(w)
    a = submit(w, draft(w)["id"], ["DECL_SYNTH"]).json()["data"]
    r = w.post(f"/api/v1/admin/donations/{a['id']}/eligibility-reviews",
               json={"decision": "APPROVE", "reason": "Checked by reviewer"}, headers=H(w, "admin"))  # fmt: skip
    assert r.json()["data"]["status"] == "AVAILABLE"
    b = submit(w, draft(w)["id"], ["DECL_SYNTH"]).json()["data"]
    r = w.post(f"/api/v1/admin/donations/{b['id']}/eligibility-reviews",
               json={"decision": "REJECT", "reason": "Insufficient info"}, headers=H(w, "admin"))  # fmt: skip
    assert r.json()["data"]["status"] == "REJECTED"
    assert any(e["event_type"] == "REVIEW_REJECT" for e in r.json()["data"]["timeline"])


def test_approval_blocked_after_policy_change(w):
    publish(w)
    d = submit(w, draft(w)["id"], ["DECL_SYNTH"]).json()["data"]
    publish(w)
    r = w.post(f"/api/v1/admin/donations/{d['id']}/eligibility-reviews",
               json={"decision": "APPROVE", "reason": "ok"}, headers=H(w, "admin"))  # fmt: skip
    assert r.json()["error"]["code"] == "POLICY_VERSION_CHANGED"


def test_duplicate_submission_prevention(w):
    publish(w)
    d = draft(w)
    key = {"Idempotency-Key": f"k-{uuid.uuid4()}"}
    r1 = submit(w, d["id"], ["DECL_SYNTH"], **key)
    r2 = submit(w, d["id"], ["DECL_SYNTH"], **key)
    assert r1.json() == r2.json()
    assert len(r2.json()["data"]["eligibility_checks"]) == 1
    assert submit(w, d["id"], ["DECL_SYNTH"]).status_code == 409
    ck = {"Idempotency-Key": f"c-{uuid.uuid4()}"}
    body = donation_body()
    a = w.post("/api/v1/donations", json=body, headers=H(w, **ck))
    b = w.post("/api/v1/donations", json=body, headers=H(w, **ck))
    assert a.json()["data"]["id"] == b.json()["data"]["id"]


def test_submitted_donation_cannot_be_edited_and_cancel_rules(w):
    d = draft(w)
    submit(w, d["id"])
    assert w.patch(f"/api/v1/donations/{d['id']}", json=donation_body(), headers=H(w)).status_code == 409
    assert w.post(f"/api/v1/donations/{d['id']}/cancel", json={}, headers=H(w)).status_code == 422
    r = w.post(f"/api/v1/donations/{d['id']}/cancel", json={"reason": "Food used"}, headers=H(w))
    assert r.json()["data"]["status"] == "CANCELLED"
    assert w.post(f"/api/v1/donations/{d['id']}/cancel", json={"reason": "x"}, headers=H(w)).status_code == 409


def test_summary_listing_filters(w):
    publish(w)
    item = {**donation_body()["items"][0], "declared_use_by_at": _iso(5), "food_description": "Unique paneer"}
    submit(w, draft(w, items=[item])["id"], ["DECL_SYNTH"])
    submit(w, draft(w)["id"], ["DECL_SYNTH"])
    draft(w)
    s = w.get("/api/v1/donations/summary", headers=H(w)).json()["data"]
    assert s["active_donations"] == 2 and s["under_eligibility_review"] == 1 and s["drafts"] == 1
    assert s["available_quantity"] == [{"unit_code": "PORTION", "quantity": "40.000"}]
    assert s["allocated_quantity"] == [] and s["completed_with_verified_receipt"] == 0
    lst = w.get("/api/v1/donations?status=AVAILABLE", headers=H(w)).json()
    assert lst["meta"]["total"] == 1 and lst["data"][0]["next_action"] == "AWAITING_MATCHING"
    assert w.get("/api/v1/donations?q=paneer", headers=H(w)).json()["meta"]["total"] == 1
    assert w.get("/api/v1/donations?eligibility_result=REVIEW_REQUIRED", headers=H(w)).json()["meta"]["total"] == 1
    assert w.get("/api/v1/donations?page_size=1&page=2", headers=H(w)).json()["meta"]["total"] == 3


def test_expiry_job_and_append_only(w, db):
    publish(w)
    item = {**donation_body()["items"][0], "declared_use_by_at": _iso(5)}
    d = submit(w, draft(w, items=[item])["id"], ["DECL_SYNTH"]).json()["data"]
    assert expire_due(db, datetime.now(UTC) + timedelta(hours=4)) >= 1
    db.commit()
    assert w.get(f"/api/v1/donations/{d['id']}", headers=H(w)).json()["data"]["status"] == "EXPIRED"
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM donation_events WHERE donation_id = :i"), {"i": d["id"]})
    db.rollback()


def test_policy_lifecycle_and_reference_admin(w, db):
    assert w.post("/api/v1/admin/eligibility-policies", json={"version": "x", "rules": []}, headers=H(w)).status_code == 403
    bad = {"version": "bad-1", "rules": [{"code": "R1", "type": "REQUIRED_FIELD", "outcome": "FAIL", "safe_message": "m"}]}
    assert w.post("/api/v1/admin/eligibility-policies", json=bad, headers=H(w, "admin")).status_code == 422
    v = publish(w)
    pol = db.scalars(select(EligibilityPolicy).where(EligibilityPolicy.version == v)).one()
    r = w.patch(f"/api/v1/admin/eligibility-policies/{pol.id}", json={"notes": "x"}, headers=H(w, "admin"))
    assert r.status_code == 409
    active = w.get("/api/v1/eligibility-policy/active", headers=H(w)).json()["data"]
    assert active["version"] == v and active["declarations"][0]["code"] == "DECL_SYNTH" and "rules" not in active
    code = f"T_{uuid.uuid4().hex[:6].upper()}"
    assert w.post("/api/v1/admin/reference/food-categories", json={"code": code, "display_name": "T"},
                  headers=H(w, "admin")).status_code == 201  # fmt: skip
    w.patch(f"/api/v1/admin/reference/food-categories/{code}", json={"is_active": False}, headers=H(w, "admin"))
    cats = w.get("/api/v1/reference/food-categories", headers=H(w)).json()["data"]
    assert all(c["code"] != code for c in cats)
