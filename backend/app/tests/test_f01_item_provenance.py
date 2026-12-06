# ruff: noqa: F811
"""F-01: item-level allocation provenance and exact reservations."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.modules.allocations.models import Allocation, AllocationItemReservation
from app.modules.allocations.service import expire_offers, item_reserved, legacy_held
from app.modules.donations.models import Donation
from app.modules.logistics.models import InventoryLot, PickupTask, ReceiptItem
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
    volunteer,
    window,
)
from app.tests.test_allocations import API
from app.tests.test_donations import H, w  # noqa: F401
from app.tests.test_integrity import g  # noqa: F401


def _free(db, iid) -> str:
    db.expire_all()
    return str(item_reserved(db, [uuid.UUID(iid)]).get(uuid.UUID(iid), 0))


def _code(r) -> str:
    return r.json()["error"]["code"]


def test_multiple_items_in_one_bucket_need_explicit_selection(g, db):
    d = available(g, item(qty="10"), item(qty="15"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    r = offer(g, d, req, win, "15")
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "items"
    ok = offer(g, d, req, win, "15", items=[(a_id, "10"), (b_id, "5")])
    assert ok.status_code == 201, ok.text
    got = {x["donation_item_id"]: x["quantity_value"] for x in ok.json()["data"]["reserved_items"]}
    assert got == {a_id: "10.000", b_id: "5.000"} and ok.json()["data"]["provenance_status"] == "VERIFIED"
    assert _free(db, a_id) == "10.000" and _free(db, b_id) == "5.000"


def test_partial_item_reservation_and_item_availability(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    assert offer(g, d, req, win, "4", items=[(a_id, "4")]).status_code == 201
    brief = {x["donation_item_id"]: x for x in g.get(f"{API}/admin/matching/donations/{d['id']}/candidates",
                                                       headers=ADMIN).json()["data"]["donation"]["items"]}  # fmt: skip
    assert brief[a_id]["available_quantity"] == "6.000" and brief[a_id]["reserved_quantity"] == "4.000"
    assert brief[b_id]["available_quantity"] == "10.000"


def test_reservation_total_must_equal_allocation_quantity(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    r = offer(g, d, req, win, "10", items=[(a_id, "5"), (b_id, "4")])
    assert r.status_code == 422 and "must match exactly" in r.json()["error"]["details"][0]["reason"]
    assert db.scalar(select(Allocation).where(Allocation.request_id == uuid.UUID(req["id"]))) is None


def test_item_over_reservation_rejected(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    req2, win2 = request(g, g.ngo2, "30"), window(g, g.ngo2, "30")
    assert offer(g, d, req, win, "8", items=[(a_id, "8")]).status_code == 201
    r = offer(g, d, req2, win2, "5", items=[(a_id, "5")])
    assert r.status_code == 409 and _code(r) == "ITEM_SUPPLY_EXCEEDED"
    assert offer(g, d, req2, win2, "5", items=[(a_id, "2"), (b_id, "3")]).status_code == 201
    assert _free(db, a_id) == "10.000"


def test_invalid_donation_item_association(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    other = available(g, item(qty="10"))
    foreign = item_ids(db, other)[0]
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    for bad in (foreign, str(uuid.uuid4())):
        r = offer(g, d, req, win, "5", items=[(bad, "5")])
        assert r.status_code == 422 and "does not belong" in r.json()["error"]["details"][0]["reason"]


def test_category_and_unit_mismatch(g, db):
    d = available(g, item(qty="10"), item("BAKERY", "10"), item(qty="5", unit="KG"))
    meal, bakery, kg = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    r = offer(g, d, req, win, "5", items=[(bakery, "5")])
    assert r.status_code == 409 and _code(r) == "CATEGORY_INCOMPATIBLE"
    r = offer(g, d, req, win, "5", items=[(bakery, "5")], donation_category_code="PREPARED_MEAL")
    assert r.status_code == 422 and "does not match" in r.json()["error"]["details"][0]["reason"]
    r = offer(g, d, req, win, "5", items=[(meal, "3"), (bakery, "2")])
    assert r.status_code == 422
    r = offer(g, d, req, win, "5", items=[(kg, "5")])
    assert r.status_code == 422 and "unit" in r.json()["error"]["details"][0]["reason"]


def test_duplicate_item_ids_rejected_cleanly(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, _ = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    r = offer(g, d, req, win, "6", items=[(a_id, "3"), (a_id, "3")])
    assert r.status_code == 422 and "only once" in r.json()["error"]["details"][0]["reason"]


def test_concurrent_allocation_of_same_item(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, _ = item_ids(db, d)
    pairs = [(request(g, h, "30"), window(g, h, "30")) for h in (g.ngo, g.ngo2)]
    res = parallel(2, lambda i: offer(TestClient(g.app), d, pairs[i][0], pairs[i][1], "10",
                                      items=[(a_id, "10")]).status_code)  # fmt: skip
    assert sorted(res) == [201, 409]
    assert _free(db, a_id) == "10.000"


def test_release_on_reject_withdraw_expire_and_retention_on_accept(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    o = offer(g, d, req, win, "6", items=[(a_id, "6")]).json()["data"]
    assert (
        g.post(f"{API}/ngo/offers/{o['id']}/reject", json={"reason": "No van"}, headers=g.ngo).status_code == 200
    )
    assert _free(db, a_id) == "0"
    o = offer(g, d, req, win, "6", items=[(a_id, "6")]).json()["data"]
    assert (
        g.post(f"{API}/admin/allocations/{o['id']}/withdraw", json={"reason": "moved"}, headers=ADMIN).status_code
        == 200
    )
    assert _free(db, a_id) == "0"
    o = offer(g, d, req, win, "6", items=[(a_id, "6")]).json()["data"]
    db.execute(
        text("UPDATE allocations SET expires_at = now() - interval '1 minute' WHERE id = :i"), {"i": o["id"]}
    )
    db.commit()
    assert expire_offers(db, datetime.now(UTC) + timedelta(minutes=1)) >= 1
    db.commit()
    assert _free(db, a_id) == "0"
    o = offer(g, d, req, win, "6", items=[(a_id, "6")]).json()["data"]
    assert accept(g, g.ngo, o["id"]).status_code == 200
    assert _free(db, a_id) == "6.000" and _free(db, b_id) == "0"
    rows = db.scalars(
        select(AllocationItemReservation).where(AllocationItemReservation.donation_item_id == uuid.UUID(a_id))
    ).all()
    assert len(rows) == 4  # released reservations are kept as history, never deleted


def test_pickup_task_carries_only_reserved_items(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, _ = item_ids(db, d)
    req, win = request(g, g.ngo, "6"), window(g, g.ngo, "30")
    o = offer(g, d, req, win, "6", items=[(a_id, "6")]).json()["data"]
    assert accept(g, g.ngo, o["id"]).status_code == 200
    t = next(x for x in g.get(f"{API}/ngo/tasks", headers=g.ngo).json()["data"] if x["allocation_id"] == o["id"])
    assert [(i["donation_item_id"], i["reserved_quantity"]) for i in t["items"]] == [(a_id, "6.000")]


@pytest.fixture
def handover(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "6"), window(g, g.ngo, "30")
    o = offer(g, d, req, win, "6", items=[(a_id, "6")]).json()["data"]
    assert accept(g, g.ngo, o["id"]).status_code == 200
    tid, code = deliver(g, g.ngo, o["id"])
    return {"aid": o["id"], "tid": tid, "code": code, "a": a_id, "b": b_id}


def test_otp_rejects_unreserved_excess_and_duplicate_items(g, handover):
    h = handover
    r = verify(g, h["tid"], h["code"], [(h["b"], "1")])
    assert r.status_code == 422 and "not reserved" in r.json()["error"]["details"][0]["reason"]
    r = verify(g, h["tid"], h["code"], [(h["a"], "7")])
    assert r.status_code == 422 and "exceeds the reserved" in r.json()["error"]["details"][0]["reason"]
    r = verify(g, h["tid"], h["code"], [(h["a"], "3"), (h["a"], "3")])
    assert r.status_code == 422 and "only once" in r.json()["error"]["details"][0]["reason"]
    assert verify(g, h["tid"], h["code"], [(h["a"], "0")]).status_code == 422
    ok = verify(g, h["tid"], h["code"], [(h["a"], "6")])
    assert ok.status_code == 200 and ok.json()["data"]["status"] == "HANDOVER_VERIFIED"


def test_receipt_keeps_exact_provenance_chain(g, db, handover):
    h = handover
    assert verify(g, h["tid"], h["code"], [(h["a"], "6")]).status_code == 200
    dup = receipt(g, g.ngo, h["tid"], [{"donation_item_id": h["a"], "accepted_quantity": "6"}] * 2)
    assert dup.status_code == 422
    r = receipt(g, g.ngo, h["tid"], [{"donation_item_id": h["a"], "accepted_quantity": "5", "rejected_quantity": "1",
                                      "discrepancy_reason": "One box damaged"}])  # fmt: skip
    assert r.status_code == 200, r.text
    db.expire_all()
    ri = db.scalars(select(ReceiptItem).where(ReceiptItem.task_id == uuid.UUID(h["tid"]))).one()
    rv = db.get(AllocationItemReservation, ri.reservation_id)
    task = db.get(PickupTask, ri.task_id)
    lot = db.scalars(select(InventoryLot).where(InventoryLot.receipt_item_id == ri.id)).one()
    assert str(rv.donation_item_id) == h["a"] == str(ri.donation_item_id)
    assert str(rv.allocation_id) == h["aid"] == str(task.allocation_id)
    assert lot.receipt_item_id == ri.id


def test_database_enforces_reservation_total_and_same_donation(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    other = available(g, item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    aid = uuid.UUID(offer(g, d, req, win, "4", items=[(a_id, "4")]).json()["data"]["id"])
    db.add(AllocationItemReservation(allocation_id=aid, donation_id=uuid.UUID(d["id"]),
                                     donation_item_id=uuid.UUID(b_id), quantity_value=1))  # fmt: skip
    with pytest.raises(DBAPIError):
        db.commit()  # deferred trigger: total 5 != allocation quantity 4
    db.rollback()
    db.add(AllocationItemReservation(allocation_id=aid, donation_id=uuid.UUID(d["id"]),
                                     donation_item_id=uuid.UUID(item_ids(db, other)[0]), quantity_value=1))  # fmt: skip
    with pytest.raises(DBAPIError):
        db.flush()  # composite FK: item must belong to the allocation's donation
    db.rollback()


def test_historical_unresolved_allocation_is_preserved_and_blocked(g, db):
    d = available(g, item(qty="10"), item(qty="10"))
    a_id, b_id = item_ids(db, d)
    req, win = request(g, g.ngo, "30"), window(g, g.ngo, "30")
    req2, win2 = request(g, g.ngo2, "8"), window(g, g.ngo2, "30")
    legacy = offer(g, d, req, win, "12", items=[(a_id, "10"), (b_id, "2")]).json()["data"]
    accepted = offer(g, d, req2, win2, "8", items=[(b_id, "8")]).json()["data"]
    assert accept(g, g.ngo2, accepted["id"]).status_code == 200
    for aid in (
        legacy["id"],
        accepted["id"],
    ):  # simulate pre-provenance rows (as the migration leaves ambiguous ones)
        db.execute(
            text("UPDATE allocations SET provenance_status = 'LEGACY_UNRESOLVED' WHERE id = :i"), {"i": aid}
        )
        db.execute(text("DELETE FROM allocation_item_reservations WHERE allocation_id = :i"), {"i": aid})
    db.commit()
    rows = {a["id"]: a for a in g.get(f"{API}/admin/allocations", headers=ADMIN).json()["data"]}
    assert (
        rows[legacy["id"]]["status"] == "OFFERED"
        and rows[legacy["id"]]["provenance_status"] == "LEGACY_UNRESOLVED"
    )
    assert rows[legacy["id"]]["reserved_items"] == []
    r = accept(g, g.ngo, legacy["id"])
    assert r.status_code == 409 and _code(r) == "PROVENANCE_UNRESOLVED"
    # its reservation effect is not silently released: the bucket is still fully held
    assert g.get(f"{API}/donations/{d['id']}", headers=H(g)).json()["data"]["status"] == "ALLOCATED"
    db.expire_all()
    assert legacy_held(db, db.get(Donation, uuid.UUID(d["id"]))) == {("PREPARED_MEAL", "PORTION"): 20}
    t = next(
        x for x in g.get(f"{API}/ngo/tasks", headers=g.ngo2).json()["data"] if x["allocation_id"] == accepted["id"]
    )
    assert t["provenance_status"] == "LEGACY_UNRESOLVED" and t["items"] == []
    body = {"volunteer_profile_id": volunteer(g), "reason": "synthetic"}
    blocked = g.post(f"{API}/admin/tasks/{t['id']}/assign", json=body, headers=ADMIN)
    assert blocked.status_code == 409 and _code(blocked) == "PROVENANCE_UNRESOLVED"
    assert db.scalar(select(Allocation.quantity_value).where(Allocation.id == uuid.UUID(legacy["id"]))) == 12
