# ruff: noqa: F811
"""M1–M4 integration: receipt reconciliation, volunteer assignment, compatibility admin, notifications,
inventory ledger integrity, legacy pagination and cross-organization isolation."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.modules.audit.models import AuditLog
from app.modules.logistics.models import InventoryMovement
from app.tests.m0_flow import (
    ADMIN,
    VOL,
    accept,
    available,
    deliver,
    item,
    item_ids,
    offer,
    parallel,
    receipt,
    received_lot,
    request,
    task_for,
    verify,
    volunteer,
    window,
)
from app.tests.test_allocations import API
from app.tests.test_donations import H, w  # noqa: F401
from app.tests.test_integrity import g  # noqa: F401


def _req(c, h, rid) -> dict:
    return next(r for r in c.get(f"{API}/ngo/requests", headers=h).json()["data"] if r["id"] == rid)


def _delivered(g, db, qty="10"):
    d = available(g, item(qty=qty))
    req, win = request(g, g.ngo, qty), window(g, g.ngo, "30")
    aid = offer(g, d, req, win, qty).json()["data"]["id"]
    assert accept(g, g.ngo, aid).status_code == 200
    tid, code = deliver(g, g.ngo, aid)
    iid = item_ids(db, d)[0]
    assert verify(g, tid, code, [(iid, qty)]).status_code == 200
    return d, req, win, tid, iid


# ---------- receipt reconciliation (demand is never silently fulfilled) ----------


def test_full_receipt_keeps_request_fulfilled(g, db):
    _, req, _, tid, iid = _delivered(g, db)
    assert _req(g, g.ngo, req["id"])["status"] == "FULFILLED"
    assert receipt(g, g.ngo, tid, [{"donation_item_id": iid, "accepted_quantity": "10"}]).status_code == 200
    r = _req(g, g.ngo, req["id"])
    assert r["status"] == "FULFILLED" and r["received_shortfall_quantity"] == "0.000"


def test_receipt_shortfall_reopens_request_and_allows_reallocation(g, db):
    _, req, win, tid, iid = _delivered(g, db)
    rows = [{"donation_item_id": iid, "accepted_quantity": "7", "rejected_quantity": "3", "discrepancy_reason": "Spoilt"}]
    assert receipt(g, g.ngo, tid, rows).status_code == 200
    r = _req(g, g.ngo, req["id"])
    assert r["status"] == "OPEN" and r["remaining_quantity"] == "3.000" and r["received_shortfall_quantity"] == "3.000"
    assert "shortfall" in r["status_reason"]
    log = db.scalars(select(AuditLog).where(AuditLog.entity_id == uuid.UUID(req["id"]),
                                            AuditLog.action == "NGO_REQUEST_REOPENED")).one()  # fmt: skip
    assert log.after_data["shortfall_quantity"] == "3.000"
    notes = g.get(f"{API}/notifications", headers=g.ngo).json()["data"]
    assert any(n["notification_type"] == "REQUEST_SHORTFALL" for n in notes)
    d2 = available(g, item(qty="10"))
    assert offer(g, d2, req, win, "4").json()["error"]["code"] == "DEMAND_EXCEEDED"
    o = offer(g, d2, req, win, "3")
    assert o.status_code == 201, o.text
    assert accept(g, g.ngo, o.json()["data"]["id"]).status_code == 200
    assert _req(g, g.ngo, req["id"])["status"] == "FULFILLED"


def test_shortfall_with_another_open_request_is_recorded_not_reopened(g, db):
    _, req, _, tid, iid = _delivered(g, db)
    newer = request(g, g.ngo, "5")
    rows = [{"donation_item_id": iid, "accepted_quantity": "8", "unaccounted_quantity": "2", "discrepancy_reason": "Lost"}]
    assert receipt(g, g.ngo, tid, rows).status_code == 200
    r = _req(g, g.ngo, req["id"])
    assert r["status"] == "FULFILLED" and "Another open request" in r["status_reason"]
    assert r["received_shortfall_quantity"] == "2.000"
    assert _req(g, g.ngo, newer["id"])["status"] == "OPEN"


def test_receipt_cross_org_and_invalid_transition(g, db):
    _, _, _, tid, iid = _delivered(g, db)
    rows = [{"donation_item_id": iid, "accepted_quantity": "10"}]
    assert receipt(g, g.ngo2, tid, rows).status_code == 404  # another NGO cannot confirm
    assert receipt(g, g.ngo, tid, rows).status_code == 200
    again = receipt(g, g.ngo, tid, rows)
    assert again.status_code == 409 and again.json()["error"]["code"] == "INVALID_STATE_TRANSITION"


# ---------- volunteer assignment ----------


def test_volunteer_assignment_rules(g, db):
    d = available(g, item(qty="5"))
    req, win = request(g, g.ngo, "5"), window(g, g.ngo, "30")
    aid = offer(g, d, req, win, "5").json()["data"]["id"]
    assert accept(g, g.ngo, aid).status_code == 200
    vid, tid = volunteer(g), task_for(g, aid)["id"]
    body = {"volunteer_profile_id": vid, "reason": "nearest"}
    assert g.post(f"{API}/admin/tasks/{tid}/assign", json=body, headers=g.ngo).status_code == 403
    off = {"service_area": "Test City", "vehicle_type": "BICYCLE", "availability_status": "UNAVAILABLE"}
    assert g.put(f"{API}/volunteer/profile", json=off, headers=VOL).status_code == 200
    r = g.post(f"{API}/admin/tasks/{tid}/assign", json=body, headers=ADMIN)
    assert r.status_code == 409 and r.json()["error"]["code"] == "VOLUNTEER_UNAVAILABLE"
    volunteer(g)  # back to AVAILABLE
    assert g.post(f"{API}/admin/tasks/{tid}/assign", json=body, headers=ADMIN).status_code == 200
    dup = g.post(f"{API}/admin/tasks/{tid}/assign", json=body, headers=ADMIN)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "ALREADY_ASSIGNED"
    bad = g.post(f"{API}/volunteer/tasks/{tid}/progress", json={"status": "DELIVERED"}, headers=VOL)
    assert bad.status_code == 409  # cannot skip the lifecycle


def test_concurrent_assignment_is_serialised(g, db):
    d = available(g, item(qty="5"))
    req, win = request(g, g.ngo, "5"), window(g, g.ngo, "30")
    aid = offer(g, d, req, win, "5").json()["data"]["id"]
    assert accept(g, g.ngo, aid).status_code == 200
    vid, tid = volunteer(g), task_for(g, aid)["id"]
    body = {"volunteer_profile_id": vid, "reason": "nearest"}
    res = parallel(2, lambda i: TestClient(g.app).post(f"{API}/admin/tasks/{tid}/assign", json=body,
                                                       headers=ADMIN).status_code)  # fmt: skip
    assert sorted(res) == [200, 409]


# ---------- category compatibility administration ----------


def test_compatibility_admin_lifecycle(g, db):
    url = f"{API}/admin/category-compatibility"
    body = {"donation_category_code": "BAKERY", "request_category_code": "PREPARED_MEAL",
            "policy_reference": "TEST-ONLY synthetic pair"}  # fmt: skip
    _drop_pair(db)
    assert g.post(url, json=body, headers=g.ngo).status_code == 403
    assert g.get(url, headers=H(g)).status_code == 403
    assert g.post(url, json={**body, "request_category_code": "BAKERY"}, headers=ADMIN).status_code == 422
    assert g.post(url, json={**body, "request_category_code": "NOPE"}, headers=ADMIN).status_code == 422
    created = g.post(url, json=body, headers=ADMIN)
    assert created.status_code == 201, created.text
    pid = created.json()["data"]["id"]
    try:
        assert g.post(url, json=body, headers=ADMIN).json()["error"]["code"] == "COMPATIBILITY_EXISTS"
        assert pid in {x["id"] for x in g.get(url, headers=ADMIN).json()["data"]}
        d = available(g, item("BAKERY", "5"))
        req, win = request(g, g.ngo, "5"), window(g, g.ngo, "30")
        off = g.post(f"{url}/{pid}/state", json={"is_active": False, "reason": "policy withdrawn"}, headers=ADMIN)
        assert off.status_code == 200 and off.json()["data"]["is_active"] is False
        assert offer(g, d, req, win, "5").json()["error"]["code"] == "CATEGORY_INCOMPATIBLE"
        assert g.post(f"{url}/{pid}/state", json={"is_active": False, "reason": "x"}, headers=ADMIN).status_code == 409
        assert g.post(f"{url}/{pid}/state", json={"is_active": True, "reason": "restored"}, headers=ADMIN).status_code == 200
        assert offer(g, d, req, win, "5").status_code == 201
        actions = set(db.scalars(select(AuditLog.action).where(AuditLog.entity_id == uuid.UUID(pid))))
        assert {"CATEGORY_COMPATIBILITY_CREATED", "CATEGORY_COMPATIBILITY_DEACTIVATED",
                "CATEGORY_COMPATIBILITY_ACTIVATED"} <= actions  # fmt: skip
    finally:  # keep the isolated test database free of cross-test policy (repeatable runs)
        db.rollback()
        _drop_pair(db)


def _drop_pair(db) -> None:
    """Removes the TEST-ONLY pair (referenced by audit history only) so every run starts clean."""
    db.execute(text("DELETE FROM food_category_compatibilities WHERE donation_category_code = 'BAKERY' "
                    "AND request_category_code = 'PREPARED_MEAL'"))  # fmt: skip
    db.commit()


# ---------- notifications ----------


def test_mark_all_notifications_read_is_per_user(g, db):
    _delivered(g, db)
    ngo_before = g.get(f"{API}/notifications", headers=g.ngo).json()["meta"]["unread"]
    vol_before = g.get(f"{API}/notifications", headers=VOL).json()["meta"]["unread"]
    assert ngo_before > 0 and vol_before > 0
    r = g.post(f"{API}/notifications/read-all", headers=g.ngo)
    assert r.status_code == 200 and r.json()["data"]["marked_read"] == ngo_before
    assert g.get(f"{API}/notifications", headers=g.ngo).json()["meta"]["unread"] == 0
    assert g.get(f"{API}/notifications", headers=VOL).json()["meta"]["unread"] == vol_before
    assert g.post(f"{API}/notifications/read-all").status_code == 401


# ---------- inventory ledger integrity (database level) ----------


def test_ledger_rejects_negative_balance_and_wrong_sign(g, db):
    lot = received_lot(g, db, g.ngo, "5")
    lid = uuid.UUID(lot["id"])
    db.add(InventoryMovement(lot_id=lid, movement_type="DISPOSED", quantity_delta=-6, source_key="test:overdraw"))
    with pytest.raises(DBAPIError, match="negative"):
        db.commit()
    db.rollback()
    db.add(InventoryMovement(lot_id=lid, movement_type="DISPOSED", quantity_delta=2, source_key="test:sign"))
    with pytest.raises(DBAPIError):
        db.flush()
    db.rollback()
    over = g.post(f"{API}/ngo/inventory/{lot['id']}/dispose", json={"quantity": "6", "reason": "test"}, headers=g.ngo)
    assert over.status_code in (409, 422)
    assert g.post(f"{API}/ngo/inventory/{lot['id']}/dispose", json={"quantity": "1", "reason": "x"},
                  headers=g.ngo2).status_code == 404  # fmt: skip


# ---------- legacy unresolved pagination ----------


def test_legacy_unresolved_is_paginated(g, db):
    r = g.get(f"{API}/admin/allocations/legacy-unresolved?page=1&page_size=1", headers=ADMIN)
    assert r.status_code == 200 and r.json()["meta"]["page_size"] == 1 and len(r.json()["data"]) <= 1
    assert isinstance(r.json()["meta"]["total"], int)
    assert g.get(f"{API}/admin/allocations/legacy-unresolved?page_size=500", headers=ADMIN).status_code == 422


def test_concurrent_compatibility_create_returns_conflict_not_500(g, db):
    _drop_pair(db)
    body = {"donation_category_code": "BAKERY", "request_category_code": "PREPARED_MEAL",
            "policy_reference": "TEST-ONLY concurrent pair"}  # fmt: skip
    try:
        res = parallel(2, lambda i: TestClient(g.app).post(f"{API}/admin/category-compatibility", json=body,
                                                           headers=ADMIN).status_code)  # fmt: skip
        assert sorted(res) == [201, 409]
    finally:
        _drop_pair(db)
