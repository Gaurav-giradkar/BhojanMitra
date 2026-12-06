import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.tests.test_donations import H, donation_body, draft, publish, submit, w  # noqa: F401
from app.tests.test_organizations import ORG

API = "/api/v1"


def _iso(h: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=h)).isoformat()


def _ngo(c, who: str) -> dict:
    body = {**ORG, "organization_type": "RECIPIENT", "display_name": f"NGO {who}", "phone": "+91 90000 00000"}
    org = c.post(f"{API}/organizations", json=body, headers={"Authorization": f"Bearer {who}"}).json()["data"]
    c.post(f"{API}/admin/organizations/{org['id']}/verification-decisions", json={"decision": "APPROVE"},
           headers={"Authorization": "Bearer admin"})  # fmt: skip
    return {"Authorization": f"Bearer {who}", "X-Active-Organization-Id": org["id"]}


@pytest.fixture
def f(w):  # noqa: F811
    publish(w)
    item = {**donation_body()["items"][0], "declared_use_by_at": _iso(5)}
    d = submit(w, draft(w, items=[item])["id"], ["DECL_SYNTH"]).json()["data"]
    assert d["status"] == "AVAILABLE"
    w.ngo, w.ngo2 = _ngo(w, "plain"), _ngo(w, "other")  # type: ignore[attr-defined]
    w.donation = d  # type: ignore[attr-defined]
    return w


def _request(c, h, qty="30") -> dict:
    body = {"food_category_code": "PREPARED_MEAL", "quantity_value": qty, "unit_code": "PORTION", "required_by": _iso(6)}
    r = c.post(f"{API}/ngo/requests", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["data"]


def _window(c, h, cap="25") -> dict:
    body = {"starts_at": _iso(0), "ends_at": _iso(5), "max_quantity": cap, "unit_code": "PORTION"}
    r = c.post(f"{API}/ngo/capacity-windows", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["data"]


def _offer(c, d, req, win, qty, **h):
    body = {"donation_id": d["id"], "request_id": req["id"], "capacity_window_id": win["id"],
            "quantity_value": qty, "reason": "Closest verified NGO with capacity"}  # fmt: skip
    return c.post(f"{API}/admin/allocations", json=body, headers={"Authorization": "Bearer admin", **h})


def test_ngo_endpoints_require_verified_recipient(f):
    assert f.get(f"{API}/ngo/requests", headers=H(f)).status_code == 403  # donor org context
    assert f.get(f"{API}/ngo/requests", headers={"Authorization": "Bearer plain"}).status_code == 400
    assert f.get(f"{API}/ngo/requests", headers=f.ngo).json()["data"] == []
    bad = {"food_category_code": "PREPARED_MEAL", "quantity_value": "1.5", "unit_code": "PORTION", "required_by": _iso(6)}
    assert f.post(f"{API}/ngo/requests", json=bad, headers=f.ngo).status_code == 422
    assert f.post(f"{API}/ngo/requests", json={**bad, "quantity_value": "2", "required_by": _iso(-1)},
                  headers=f.ngo).status_code == 422  # fmt: skip


def test_full_flow_offer_accept_and_contact_visibility(f):
    d, req, win = f.donation, _request(f, f.ngo), _window(f, f.ngo)
    cands = f.get(f"{API}/admin/matching/donations/{d['id']}/candidates", headers={"Authorization": "Bearer admin"})
    row = next(x for x in cands.json()["data"]["candidates"] if x["id"] == req["id"])
    assert row["max_offer_quantity"] == "25.000" and row["capacity_windows"][0]["id"] == win["id"]
    assert _offer(f, d, req, win, "20", **{}).status_code == 201
    assert _offer(f, d, req, win, "1").json()["error"]["code"] == "DUPLICATE_ALLOCATION"
    assert f.get(f"{API}/donations/{d['id']}", headers=H(f)).json()["data"]["status"] == "PARTIALLY_ALLOCATED"
    offer = f.get(f"{API}/ngo/offers", headers=f.ngo).json()["data"][0]
    assert offer["status"] == "OFFERED" and offer["connection_id"] is None and "donor" not in offer
    assert f.get(f"{API}/connections", headers=H(f)).json()["data"] == []
    # only the addressed NGO can decide
    assert f.post(f"{API}/ngo/offers/{offer['id']}/accept", headers=f.ngo2).status_code == 404
    assert f.post(f"{API}/ngo/offers/{offer['id']}/accept", headers=H(f)).status_code == 403
    assert f.post(f"{API}/ngo/offers/{offer['id']}/reject", json={}, headers=f.ngo).status_code == 422
    acc = f.post(f"{API}/ngo/offers/{offer['id']}/accept", json={"reason": "We can receive"}, headers=f.ngo)
    assert acc.status_code == 200 and acc.json()["data"]["status"] == "ACCEPTED"
    cid = acc.json()["data"]["connection_id"]
    assert f.post(f"{API}/ngo/offers/{offer['id']}/accept", headers=f.ngo).status_code == 409
    conn = f.get(f"{API}/connections/{cid}", headers=H(f)).json()["data"]
    assert conn["recipient"]["phone"] == "+91 90000 00000" and conn["donor"]["display_name"]
    assert conn["coordination_status"] == "CONTACTS_SHARED"
    assert f.get(f"{API}/connections/{cid}", headers=f.ngo).status_code == 200
    assert f.get(f"{API}/connections/{cid}", headers=H(f, "other")).status_code == 404
    assert f.get(f"{API}/connections/{cid}", headers=f.ngo2).status_code == 404
    assert f.get(f"{API}/connections/{cid}", headers={"Authorization": "Bearer admin"}).status_code == 200
    up = f.post(f"{API}/connections/{cid}/coordination", json={"coordination_status": "PICKUP_ARRANGED", "note": "6pm"},
                headers=H(f))  # fmt: skip
    assert up.json()["data"]["coordination_status"] == "PICKUP_ARRANGED"
    back = {"coordination_status": "PICKUP_ARRANGED"}
    assert f.post(f"{API}/connections/{cid}/coordination", json=back, headers=f.ngo).status_code == 409
    events = [e["event_type"] for e in conn["allocation"]["events"]]
    assert events[:2] == ["OFFERED", "ACCEPTED"]


def test_constraints_cannot_be_bypassed(f):
    d, req, win = f.donation, _request(f, f.ngo, "100"), _window(f, f.ngo, "25")
    assert _offer(f, d, req, win, "30").json()["error"]["code"] == "CAPACITY_EXCEEDED"
    small = _request(f, f.ngo2, "5")
    win2 = _window(f, f.ngo2, "50")
    assert _offer(f, d, small, win2, "6").json()["error"]["code"] == "DEMAND_EXCEEDED"
    inc = f.post(f"{API}/ngo/requests/{small['id']}/increase", json={"additional_quantity": "95", "reason": "More families"},
                 headers=f.ngo2)  # fmt: skip
    assert inc.status_code == 200 and inc.json()["data"]["quantity_value"] == "100.000"
    big = small
    assert _offer(f, d, big, win2, "41").json()["error"]["code"] == "SUPPLY_EXCEEDED"
    assert _offer(f, d, big, win, "5").json()["error"]["code"] == "CAPACITY_WINDOW_INVALID"
    rev = submit(f, draft(f)["id"], ["DECL_SYNTH"]).json()["data"]  # UNDER_REVIEW, not eligible yet
    assert _offer(f, rev, req, win, "1").json()["error"]["code"] == "DONATION_NOT_ALLOCATABLE"
    body = {"donation_id": d["id"], "request_id": req["id"], "capacity_window_id": win["id"],
            "quantity_value": "1", "reason": "x"}  # fmt: skip
    assert f.post(f"{API}/admin/allocations", json=body, headers=H(f)).status_code == 403


def test_reject_releases_supply_and_idempotent_authorize(f):
    d, req, win = f.donation, _request(f, f.ngo, "40"), _window(f, f.ngo, "40")
    key = {"Idempotency-Key": f"a-{uuid.uuid4()}"}
    a1, a2 = _offer(f, d, req, win, "40", **key), _offer(f, d, req, win, "40", **key)
    assert a1.json()["data"]["id"] == a2.json()["data"]["id"]
    assert f.get(f"{API}/donations/{d['id']}", headers=H(f)).json()["data"]["status"] == "ALLOCATED"
    oid = a1.json()["data"]["id"]
    r = f.post(f"{API}/ngo/offers/{oid}/reject", json={"reason": "No transport today"}, headers=f.ngo)
    assert r.json()["data"]["status"] == "REJECTED" and r.json()["data"]["decision_reason"] == "No transport today"
    assert f.get(f"{API}/donations/{d['id']}", headers=H(f)).json()["data"]["status"] == "AVAILABLE"
    assert _offer(f, d, req, win, "40").status_code == 201  # supply and capacity were released


def test_admin_overview_and_lists(f):
    _request(f, f.ngo)
    ov = f.get(f"{API}/admin/operations/overview", headers={"Authorization": "Bearer admin"}).json()["data"]
    assert ov["open_ngo_requests"] >= 1 and ov["matchable_donations"] >= 1
    assert f.get(f"{API}/admin/operations/overview", headers=H(f)).status_code == 403
    reqs = f.get(f"{API}/admin/ngo-requests?status=OPEN", headers={"Authorization": "Bearer admin"}).json()["data"]
    assert any(x["recipient_organization_name"] == "NGO plain" for x in reqs)


def test_admin_cannot_decide_for_own_organization(f, db):
    from sqlalchemy import select

    from app.modules.users.models import PlatformAdmin, User

    owner = db.scalars(select(User).where(User.firebase_uid == f.tokens_uid["owner"])).one()  # type: ignore[attr-defined]
    db.add(PlatformAdmin(user_id=owner.id, granted_at=datetime.now(UTC), status="ACTIVE"))
    db.commit()
    rev = submit(f, draft(f)["id"], ["DECL_SYNTH"]).json()["data"]
    r = f.post(f"{API}/admin/donations/{rev['id']}/eligibility-reviews", json={"decision": "APPROVE", "reason": "mine"},
               headers={"Authorization": "Bearer owner"})  # fmt: skip
    assert r.status_code == 403 and r.json()["error"]["code"] == "CONFLICT_OF_INTEREST"
    req, win = _request(f, f.ngo), _window(f, f.ngo)
    body = {"donation_id": f.donation["id"], "request_id": req["id"], "capacity_window_id": win["id"],
            "quantity_value": "1", "reason": "self"}  # fmt: skip
    a = f.post(f"{API}/admin/allocations", json=body, headers={"Authorization": "Bearer owner"})
    assert a.status_code == 403 and a.json()["error"]["code"] == "CONFLICT_OF_INTEREST"
