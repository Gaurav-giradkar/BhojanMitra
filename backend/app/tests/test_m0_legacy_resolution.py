# ruff: noqa: F811
"""M0 correction: legacy bucket holds, admin provenance resolution and reservation-move trigger."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.modules.allocations.models import Allocation, AllocationEvent, AllocationItemReservation
from app.modules.allocations.service import item_reserved
from app.modules.audit.models import AuditLog
from app.modules.logistics.models import ReceiptItem
from app.tests.m0_flow import (
    ADMIN,
    accept,
    available,
    deliver,
    item,
    item_ids,
    offer,
    parallel,
    receipt,
    request,
    verify,
    window,
)
from app.tests.test_allocations import API
from app.tests.test_donations import H, w  # noqa: F401
from app.tests.test_integrity import g  # noqa: F401


def _code(r) -> str:
    return r.json()["error"]["code"]


def make_legacy(db, aid: str) -> None:
    """Simulates a pre-provenance allocation exactly as migration 0011 leaves ambiguous rows."""
    p = {"i": aid}
    db.execute(text("UPDATE allocations SET provenance_status = 'LEGACY_UNRESOLVED' WHERE id = :i"), p)
    db.execute(text("UPDATE receipt_items SET reservation_id = NULL WHERE reservation_id IN "
                    "(SELECT id FROM allocation_item_reservations WHERE allocation_id = :i)"), p)  # fmt: skip
    db.execute(text("DELETE FROM allocation_item_reservations WHERE allocation_id = :i"), p)
    db.commit()


def resolve(c, aid, rows, headers=ADMIN, reason="Matched against paper delivery note"):
    body = {"items": [{"donation_item_id": i, "quantity_value": q} for i, q in rows], "reason": reason}
    return c.post(f"{API}/admin/allocations/{aid}/resolve-provenance", json=body, headers=headers)


def _free_items(db, lg) -> dict:
    db.expire_all()
    ids = [uuid.UUID(lg["a"]), uuid.UUID(lg["b"])]
    reserved = item_reserved(db, ids)
    return {str(i): 10 - reserved.get(i, 0) for i in ids}


def request_for_ngo_again(g, db, lg) -> dict:
    """Lets the legacy NGO compete: closes its legacy request (test data only) and opens a new one."""
    db.execute(text("UPDATE ngo_food_requests SET status = 'FULFILLED' WHERE id = :i"), {"i": lg["req"]["id"]})
    db.commit()
    return request(g, g.ngo, "20")


def _brief(c, d) -> dict:
    data = c.get(f"{API}/admin/matching/donations/{d['id']}/candidates", headers=ADMIN).json()["data"]
    return {x["donation_item_id"]: x for x in data["donation"]["items"]}


def _state(db, aid: str) -> tuple:
    db.expire_all()
    a = uuid.UUID(aid)
    return (db.scalar(select(Allocation.provenance_status).where(Allocation.id == a)),
            db.scalar(select(Allocation.quantity_value).where(Allocation.id == a)),
            db.scalar(select(func.count()).select_from(AllocationItemReservation)
                      .where(AllocationItemReservation.allocation_id == a)),
            db.scalar(select(func.count()).select_from(AllocationEvent)
                      .where(AllocationEvent.allocation_id == a, AllocationEvent.event_type == "PROVENANCE_RESOLVED")))  # fmt: skip


@pytest.fixture
def legacy(g, db):
    """Donation with items A10 + B10 and one OFFERED legacy allocation of 12 (provenance unknown)."""
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "12"), window(g, g.ngo, "30")
    aid = offer(g, d, req, win, "12", items=[(a_id, "10"), (b_id, "2")]).json()["data"]["id"]
    make_legacy(db, aid)
    return {"d": d, "a": a_id, "b": b_id, "aid": aid, "req": req, "win": win}


# ---------- 1. legacy holds reduce item-level availability ----------


def test_legacy_hold_reduces_allocatable_item_quantity(g, legacy):
    brief = _brief(g, legacy["d"])
    assert brief[legacy["a"]]["available_quantity"] == "10.000"  # no verified reservation on the item
    assert brief[legacy["a"]]["allocatable_quantity"] == "8.000"  # but the bucket hold of 12 caps it
    assert brief[legacy["b"]]["allocatable_quantity"] == "8.000"


def test_new_allocation_blocked_when_hold_consumes_bucket(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "20"), window(g, g.ngo, "30")
    aid = offer(g, d, req, win, "20", items=[(a_id, "10"), (b_id, "10")]).json()["data"]["id"]
    make_legacy(db, aid)
    req2, win2 = request(g, g.ngo2, "5"), window(g, g.ngo2, "30")
    r = offer(g, d, req2, win2, "1", items=[(a_id, "1")])
    assert r.status_code == 409 and _code(r) in ("DONATION_NOT_ALLOCATABLE", "SUPPLY_EXCEEDED", "LEGACY_HOLD_CONFLICT")


def test_partial_allocation_only_from_unheld_aggregate(g, db, legacy):
    req2, win2 = request(g, g.ngo2, "20"), window(g, g.ngo2, "30")
    r = offer(g, legacy["d"], req2, win2, "9", items=[(legacy["a"], "9")])
    assert r.status_code == 409 and "Unresolved historical allocations hold" in r.json()["error"]["message"]
    assert offer(g, legacy["d"], req2, win2, "8", items=[(legacy["a"], "8")]).status_code == 201
    assert _free_items(db, legacy) == {legacy["a"]: 2, legacy["b"]: 10}  # item-level free, yet bucket is exhausted
    r = offer(g, legacy["d"], request_for_ngo_again(g, db, legacy), legacy["win"], "1", items=[(legacy["b"], "1")])
    assert r.status_code == 409


def test_concurrent_allocations_compete_with_legacy_hold(g, db, legacy):
    pairs = [(request(g, g.ngo2, "20"), window(g, g.ngo2, "30")), (request_for_ngo_again(g, db, legacy), legacy["win"])]
    res = parallel(2, lambda i: offer(TestClient(g.app), legacy["d"], pairs[i][0], pairs[i][1], "5",
                                      items=[((legacy["a"], legacy["b"])[i], "5")]).json())  # fmt: skip
    codes = sorted("ok" if "data" in r else r["error"]["code"] for r in res)
    assert codes[0] in ("LEGACY_HOLD_CONFLICT", "SUPPLY_EXCEEDED") and codes[1] == "ok"  # only 8 of 20 unheld
    assert sum(_free_items(db, legacy).values()) == 15


# ---------- 2. admin resolution workflow ----------


def test_resolution_is_admin_only(g, legacy):
    for h in (H(g), g.ngo):
        assert resolve(g, legacy["aid"], [(legacy["a"], "10"), (legacy["b"], "2")], headers=h).status_code == 403
        assert g.get(f"{API}/admin/allocations/legacy-unresolved", headers=h).status_code == 403


def test_successful_resolution_and_audit_history(g, db, legacy):
    listed = g.get(f"{API}/admin/allocations/legacy-unresolved", headers=ADMIN).json()["data"]
    row = next(x for x in listed if x["id"] == legacy["aid"])
    assert row["status"] == "OFFERED" and row["quantity_value"] == "12.000" and len(row["bucket_items"]) == 2
    r = resolve(g, legacy["aid"], [(legacy["a"], "7"), (legacy["b"], "5")])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["provenance_status"] == "VERIFIED"
    assert {x["donation_item_id"]: x["quantity_value"] for x in r.json()["data"]["reserved_items"]} == {
        legacy["a"]: "7.000", legacy["b"]: "5.000"}  # fmt: skip
    listed = g.get(f"{API}/admin/allocations/legacy-unresolved", headers=ADMIN).json()["data"]
    assert legacy["aid"] not in {x["id"] for x in listed}
    ev = db.scalars(select(AllocationEvent).where(AllocationEvent.allocation_id == uuid.UUID(legacy["aid"]),
                                                  AllocationEvent.event_type == "PROVENANCE_RESOLVED")).one()  # fmt: skip
    assert ev.actor_type == "ADMIN" and ev.actor_user_id is not None and ev.created_at is not None
    assert ev.data["before"]["provenance_status"] == "LEGACY_UNRESOLVED"
    assert {i["donation_item_id"]: i["quantity"] for i in ev.data["after"]["items"]} == {
        legacy["a"]: "7.000", legacy["b"]: "5.000"}  # fmt: skip
    log = db.scalars(select(AuditLog).where(AuditLog.entity_id == uuid.UUID(legacy["aid"]),
                                            AuditLog.action == "ALLOCATION_PROVENANCE_RESOLVED")).one()  # fmt: skip
    assert log.before_data["provenance_status"] == "LEGACY_UNRESOLVED" and log.after_data["provenance_status"] == "VERIFIED"
    assert accept(g, g.ngo, legacy["aid"]).status_code == 200  # now eligible for item-level processing
    again = resolve(g, legacy["aid"], [(legacy["a"], "7"), (legacy["b"], "5")])
    assert again.status_code == 409 and _code(again) == "PROVENANCE_ALREADY_VERIFIED"


def test_invalid_item_ownership_category_unit_rejected(g, db, legacy):
    other = item_ids(db, available(g, item(qty="20")))[0]
    before = _state(db, legacy["aid"])
    assert resolve(g, legacy["aid"], [(other, "12")]).status_code == 422
    assert resolve(g, legacy["aid"], [(str(uuid.uuid4()), "12")]).status_code == 422
    assert resolve(g, legacy["aid"], [(legacy["a"], "6"), (legacy["a"], "6")]).status_code == 422
    assert resolve(g, legacy["aid"], [(legacy["a"], "11.5"), (legacy["b"], "0.5")]).status_code == 422  # PORTION
    assert _state(db, legacy["aid"]) == before


def test_category_and_unit_mismatch_rejected(g, db):
    d = available(g, item(qty="10"), item(qty="10"), item("BAKERY", "10"), item(qty="5", unit="KG"))
    a_id, b_id, bakery, kg = item_ids(db, d)
    req, win = request(g, g.ngo, "12"), window(g, g.ngo, "30")
    aid = offer(g, d, req, win, "12", items=[(a_id, "10"), (b_id, "2")]).json()["data"]["id"]
    make_legacy(db, aid)
    r = resolve(g, aid, [(a_id, "10"), (bakery, "2")])
    assert r.status_code == 422 and "category" in r.json()["error"]["details"][0]["reason"]
    r = resolve(g, aid, [(a_id, "10"), (kg, "2")])
    assert r.status_code == 422 and "unit" in r.json()["error"]["details"][0]["reason"]
    assert _state(db, aid)[0] == "LEGACY_UNRESOLVED"


def test_incorrect_total_rejected_and_records_unchanged(g, db, legacy):
    before = _state(db, legacy["aid"])
    r = resolve(g, legacy["aid"], [(legacy["a"], "10"), (legacy["b"], "1")])
    assert r.status_code == 422 and "must match exactly" in r.json()["error"]["details"][0]["reason"]
    assert _state(db, legacy["aid"]) == before == ("LEGACY_UNRESOLVED", 12, 0, 0)


def test_conflicting_verified_reservations_rejected(g, db, legacy):
    req2, win2 = request(g, g.ngo2, "8"), window(g, g.ngo2, "30")
    assert offer(g, legacy["d"], req2, win2, "8", items=[(legacy["b"], "8")]).status_code == 201
    r = resolve(g, legacy["aid"], [(legacy["a"], "2"), (legacy["b"], "10")])
    assert r.status_code == 409 and _code(r) == "ITEM_SUPPLY_EXCEEDED"
    assert _state(db, legacy["aid"])[0] == "LEGACY_UNRESOLVED"
    assert resolve(g, legacy["aid"], [(legacy["a"], "10"), (legacy["b"], "2")]).status_code == 200


def test_conflicting_other_unresolved_hold_rejected(g, db, legacy):
    req2, win2 = request(g, g.ngo2, "8"), window(g, g.ngo2, "30")
    other = offer(g, legacy["d"], req2, win2, "8", items=[(legacy["b"], "8")]).json()["data"]["id"]
    make_legacy(db, other)
    db.execute(text("UPDATE allocations SET quantity_value = 9 WHERE id = :i"), {"i": other})  # corrupt history
    db.commit()
    r = resolve(g, legacy["aid"], [(legacy["a"], "10"), (legacy["b"], "2")])
    assert r.status_code == 409 and _code(r) == "LEGACY_HOLD_CONFLICT"
    assert _state(db, legacy["aid"])[0] == "LEGACY_UNRESOLVED"


def test_receipt_lines_must_fit_breakdown(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "8"), window(g, g.ngo, "30")
    aid = offer(g, d, req, win, "8", items=[(a_id, "6"), (b_id, "2")]).json()["data"]["id"]
    assert accept(g, g.ngo, aid).status_code == 200
    tid, code = deliver(g, g.ngo, aid)
    assert verify(g, tid, code, [(a_id, "6"), (b_id, "2")]).status_code == 200
    make_legacy(db, aid)
    blocked = receipt(g, g.ngo, tid, [{"donation_item_id": a_id, "accepted_quantity": "6"},
                                      {"donation_item_id": b_id, "accepted_quantity": "2"}])  # fmt: skip
    assert blocked.status_code == 409 and _code(blocked) == "PROVENANCE_UNRESOLVED"
    listed = next(x for x in g.get(f"{API}/admin/allocations/legacy-unresolved", headers=ADMIN).json()["data"]
                  if x["id"] == aid)  # fmt: skip
    assert listed["task_status"] == "HANDOVER_VERIFIED" and len(listed["receipt_lines"]) == 2
    before = _state(db, aid)
    for rows in ([(b_id, "8")], [(a_id, "5"), (b_id, "3")]):
        r = resolve(g, aid, rows)
        assert r.status_code == 409 and _code(r) == "RECEIPT_PROVENANCE_CONFLICT", r.text
        assert "manual investigation" in r.json()["error"]["message"]
    assert _state(db, aid) == before
    db.expire_all()
    assert all(ri.reservation_id is None for ri in db.scalars(select(ReceiptItem).where(ReceiptItem.task_id == uuid.UUID(tid))))
    assert resolve(g, aid, [(a_id, "6"), (b_id, "2")]).status_code == 200
    db.expire_all()
    lines = db.scalars(select(ReceiptItem).where(ReceiptItem.task_id == uuid.UUID(tid))).all()
    assert all(db.get(AllocationItemReservation, ri.reservation_id).allocation_id == uuid.UUID(aid) for ri in lines)
    assert {str(ri.donation_item_id): ri.presented_quantity for ri in lines} == {a_id: 6, b_id: 2}  # never rewritten
    ok = receipt(g, g.ngo, tid, [{"donation_item_id": a_id, "accepted_quantity": "6"},
                                 {"donation_item_id": b_id, "accepted_quantity": "2"}])  # fmt: skip
    assert ok.status_code == 200, ok.text


# ---------- 3. trigger validates both allocations when a reservation moves ----------


@pytest.fixture
def two_verified(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    req2, win2 = request(g, g.ngo2, "30"), window(g, g.ngo2, "30")
    one = offer(g, d, req, win, "4", items=[(a_id, "4")]).json()["data"]["id"]
    two = offer(g, d, req2, win2, "4", items=[(b_id, "4")]).json()["data"]["id"]
    return one, two


def test_moving_reservation_validates_new_allocation(db, two_verified):
    one, two = two_verified
    db.execute(text("UPDATE allocation_item_reservations SET allocation_id = :to WHERE allocation_id = :fr"),
               {"to": two, "fr": one})  # fmt: skip
    with pytest.raises(DBAPIError):
        db.commit()
    db.rollback()


def test_moving_reservation_validates_old_allocation(db, two_verified):
    one, two = two_verified
    # New allocation is made consistent (4 + 4 = 8); only the OLD allocation (now 0 of 4) is invalid.
    db.execute(text("UPDATE allocation_item_reservations SET allocation_id = :to WHERE allocation_id = :fr"),
               {"to": two, "fr": one})  # fmt: skip
    db.execute(text("UPDATE allocations SET quantity_value = 8 WHERE id = :i"), {"i": two})
    with pytest.raises(DBAPIError, match="item reservations total"):
        db.commit()
    db.rollback()
    assert _state(db, one)[1:3] == (4, 1) and _state(db, two)[1:3] == (4, 1)
