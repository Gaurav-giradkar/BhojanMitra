# ruff: noqa: F811
"""F-02: expired, quarantined or short inventory can never be distributed."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.modules.logistics.models import InventoryMovement
from app.tests.m0_flow import distribute, incident, lot_of, parallel, received_lot
from app.tests.test_allocations import API
from app.tests.test_donations import w  # noqa: F401
from app.tests.test_integrity import g  # noqa: F401


def _expire(db, lot_id):
    db.execute(text("UPDATE inventory_lots SET expires_at = now() - interval '1 minute' WHERE id = :i"), {"i": lot_id})
    db.commit()


def _distributed(db, lot_id):
    db.expire_all()
    return db.scalar(
        select(func.count())
        .select_from(InventoryMovement)
        .where(InventoryMovement.lot_id == uuid.UUID(lot_id), InventoryMovement.movement_type == "DISTRIBUTED")
    )


def test_valid_distribution_is_confirmed(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    d = distribute(g, g.ngo, lot["id"], "4")
    assert d.status_code == 201, d.text
    c = g.post(f"{API}/ngo/distributions/{d.json()['data']['id']}/confirm", headers=g.ngo)
    assert c.status_code == 200 and c.json()["data"]["status"] == "CONFIRMED"
    after = lot_of(g, g.ngo, lot["id"])
    assert after["balance"] == "6.000" and after["distributed_quantity"] == "4.000"


def test_expired_lot_cannot_be_reserved(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    _expire(db, lot["id"])
    r = distribute(g, g.ngo, lot["id"], "1")
    assert r.status_code == 409 and r.json()["error"]["code"] == "LOT_EXPIRED"
    assert lot_of(g, g.ngo, lot["id"])["distributable"] is False


def test_expiry_is_rechecked_at_confirmation(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    did = distribute(g, g.ngo, lot["id"], "5").json()["data"]["id"]
    listed = next(x for x in g.get(f"{API}/ngo/distributions", headers=g.ngo).json()["data"] if x["id"] == did)
    assert listed["items"][0]["blocked_reason"] is None
    _expire(db, lot["id"])
    r = g.post(f"{API}/ngo/distributions/{did}/confirm", headers=g.ngo)
    assert r.status_code == 409 and r.json()["error"]["code"] == "LOT_EXPIRED"
    assert "expired" in r.json()["error"]["details"][0]["reason"]
    listed = next(x for x in g.get(f"{API}/ngo/distributions", headers=g.ngo).json()["data"] if x["id"] == did)
    assert listed["status"] == "RESERVED" and listed["items"][0]["blocked_reason"].startswith("expired")
    assert _distributed(db, lot["id"]) == 0
    assert lot_of(g, g.ngo, lot["id"])["balance"] == "10.000"


def test_quarantined_lot_rejected_at_reservation_and_confirmation(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    did = distribute(g, g.ngo, lot["id"], "5").json()["data"]["id"]
    incident(g, g.ngo, lot["id"])
    r = g.post(f"{API}/ngo/distributions/{did}/confirm", headers=g.ngo)
    assert r.status_code == 409 and r.json()["error"]["code"] == "LOT_NOT_DISTRIBUTABLE"
    assert "quarantined" in r.json()["error"]["details"][0]["reason"]
    assert distribute(g, g.ngo, lot["id"], "1").json()["error"]["code"] == "LOT_NOT_DISTRIBUTABLE"
    assert _distributed(db, lot["id"]) == 0


def test_concurrent_distribution_cannot_oversell(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    res = parallel(3, lambda i: distribute(TestClient(g.app), g.ngo, lot["id"], "4").status_code)
    assert sorted(res) == [201, 201, 409]
    did = next(x["id"] for x in g.get(f"{API}/ngo/distributions", headers=g.ngo).json()["data"] if x["status"] == "RESERVED")
    res = parallel(2, lambda i: TestClient(g.app).post(f"{API}/ngo/distributions/{did}/confirm", headers=g.ngo).status_code)
    assert sorted(res) == [200, 409]
    assert _distributed(db, lot["id"]) == 1
    after = lot_of(g, g.ngo, lot["id"])
    assert after["balance"] == "6.000" and after["reserved"] == "4.000"
