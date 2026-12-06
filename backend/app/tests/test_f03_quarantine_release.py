# ruff: noqa: F811
"""F-03: a lot is released from quarantine only when no unresolved quarantine-requiring incident remains."""

from fastapi.testclient import TestClient

from app.tests.m0_flow import ADMIN, distribute, incident, lot_of, parallel, received_lot, resolve
from app.tests.test_allocations import API
from app.tests.test_donations import w  # noqa: F401
from app.tests.test_integrity import g  # noqa: F401


def _status(c, iid) -> str:
    return next(i["status"] for i in c.get(f"{API}/incidents", headers=ADMIN).json()["data"] if i["id"] == iid)


def test_single_incident_resolution_releases_lot(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    i1 = incident(g, g.ngo, lot["id"])
    assert lot_of(g, g.ngo, lot["id"])["status"] == "QUARANTINED"
    r = resolve(g, i1, True)
    assert r.status_code == 200 and r.json()["data"]["status"] == "RESOLVED"
    assert lot_of(g, g.ngo, lot["id"])["status"] == "USABLE"


def test_one_unresolved_blocker_keeps_quarantine(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    i1, i2 = incident(g, g.ngo, lot["id"]), incident(g, g.ngo, lot["id"], kind="FOOD_QUALITY")
    r = resolve(g, i1, True)
    assert r.status_code == 409 and r.json()["error"]["code"] == "QUARANTINE_RELEASE_BLOCKED"
    assert i2 in r.json()["error"]["details"][0]["reason"]
    assert lot_of(g, g.ngo, lot["id"])["status"] == "QUARANTINED"
    assert _status(g, i1) == "OPEN" and _status(g, i2) == "OPEN"  # nothing auto-closed, rejected atomically
    assert distribute(g, g.ngo, lot["id"], "1").json()["error"]["code"] == "LOT_NOT_DISTRIBUTABLE"


def test_multiple_unresolved_blockers_all_reported(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    ids = [incident(g, g.ngo, lot["id"]) for _ in range(3)]
    r = resolve(g, ids[0], True)
    assert r.status_code == 409 and len(r.json()["error"]["details"]) == 2
    assert lot_of(g, g.ngo, lot["id"])["status"] == "QUARANTINED"


def test_release_after_all_blockers_resolved(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    i1, i2 = incident(g, g.ngo, lot["id"]), incident(g, g.ngo, lot["id"])
    incident(g, g.ngo, lot["id"], severity="LOW", kind="DELIVERY_ISSUE")  # does not require quarantine
    assert resolve(g, i2, False).status_code == 200
    assert lot_of(g, g.ngo, lot["id"])["status"] == "QUARANTINED"
    assert resolve(g, i1, True).status_code == 200
    assert lot_of(g, g.ngo, lot["id"])["status"] == "USABLE"
    assert distribute(g, g.ngo, lot["id"], "1").status_code == 201


def test_concurrent_resolution_never_releases_with_open_blocker(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    i1, i2 = incident(g, g.ngo, lot["id"]), incident(g, g.ngo, lot["id"])
    res = parallel(2, lambda i: resolve(TestClient(g.app), (i1, i2)[i], True).status_code)
    assert sorted(res) == [409, 409]
    assert lot_of(g, g.ngo, lot["id"])["status"] == "QUARANTINED"
    i3, i4 = incident(g, g.ngo, lot["id"]), incident(g, g.ngo, lot["id"])
    for x in (i1, i2):
        assert resolve(g, x, False).status_code == 200
    res = parallel(2, lambda i: resolve(TestClient(g.app), (i3, i4)[i], i == 0).status_code)
    final = lot_of(g, g.ngo, lot["id"])["status"]
    open_blockers = [x for x in (i3, i4) if _status(g, x) != "RESOLVED"]
    assert 500 not in res
    assert final == "QUARANTINED" or open_blockers == []  # USABLE implies no unresolved blocker


def test_new_quarantine_during_release_is_respected(g, db):
    lot = received_lot(g, db, g.ngo, "10")
    i1 = incident(g, g.ngo, lot["id"])

    def run(i):
        c = TestClient(g.app)
        if i == 0:
            return resolve(c, i1, True).status_code
        body = {"incident_type": "SPOILAGE", "severity": "CRITICAL", "description": "Concurrent", "lot_id": lot["id"]}
        return c.post(f"{API}/incidents", json=body, headers=g.ngo).status_code

    res = parallel(2, run)
    assert res[1] == 201
    assert lot_of(g, g.ngo, lot["id"])["status"] == "QUARANTINED"
