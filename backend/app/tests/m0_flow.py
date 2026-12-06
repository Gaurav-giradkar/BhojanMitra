"""Shared synthetic flows for the M0 data-integrity tests (isolated test database only)."""

import threading
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.donations.models import DonationItem
from app.tests.test_allocations import API, _iso
from app.tests.test_donations import draft, submit

ADMIN = {"Authorization": "Bearer admin"}
VOL = {"Authorization": "Bearer other"}


def item(cat="PREPARED_MEAL", qty="10", unit="PORTION", use_by_h=5.0) -> dict:
    return {"food_category_code": cat, "food_description": f"Synthetic {cat} {uuid.uuid4().hex[:6]}",
            "quantity_value": qty, "unit_code": unit, "declared_use_by_at": _iso(use_by_h)}  # fmt: skip


def available(c, *items) -> dict:
    d = submit(c, draft(c, items=list(items))["id"], ["DECL_SYNTH"]).json()["data"]
    assert d["status"] == "AVAILABLE", d
    return d


def item_ids(db: Session, d: dict) -> list[str]:
    db.expire_all()
    rows = db.scalars(select(DonationItem.id).where(DonationItem.donation_id == uuid.UUID(d["id"]))
                      .order_by(DonationItem.position))  # fmt: skip
    return [str(x) for x in rows]


def request(c, h, qty="30", unit="PORTION", cat="PREPARED_MEAL") -> dict:
    body = {"food_category_code": cat, "quantity_value": qty, "unit_code": unit, "required_by": _iso(6)}
    r = c.post(f"{API}/ngo/requests", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["data"]


def window(c, h, cap="30", unit="PORTION") -> dict:
    body = {"starts_at": _iso(0), "ends_at": _iso(5), "max_quantity": cap, "unit_code": unit}
    r = c.post(f"{API}/ngo/capacity-windows", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["data"]


def offer(c, d, req, win, qty, items=None, **extra):
    body = {"donation_id": d["id"], "request_id": req["id"], "capacity_window_id": win["id"],
            "quantity_value": qty, "reason": "M0 synthetic allocation", **extra}  # fmt: skip
    if items is not None:
        body["items"] = [{"donation_item_id": i, "quantity_value": q} for i, q in items]
    return c.post(f"{API}/admin/allocations", json=body, headers=ADMIN)


def accept(c, h, aid):
    return c.post(f"{API}/ngo/offers/{aid}/accept", json={"reason": "We can receive"}, headers=h)


def volunteer(c) -> str:
    body = {"service_area": "Test City", "vehicle_type": "BICYCLE", "availability_status": "AVAILABLE"}
    r = c.put(f"{API}/volunteer/profile", json=body, headers=VOL)
    assert r.status_code == 200, r.text
    vid = r.json()["data"]["id"]
    if r.json()["data"]["verification_status"] != "ACTIVE":
        v = c.post(f"{API}/admin/volunteers/{vid}/verification", json={"decision": "ACTIVE", "reason": "synthetic"},
                   headers=ADMIN)  # fmt: skip
        assert v.status_code == 200, v.text
    return vid


def task_for(c, aid) -> dict:
    return next(t for t in c.get(f"{API}/admin/tasks", headers=ADMIN).json()["data"] if t["allocation_id"] == aid)


def deliver(c, ngo_h, aid) -> tuple[str, str]:
    """Assigns, picks up and delivers the task for an accepted allocation; returns (task_id, otp_code)."""
    vid, tid = volunteer(c), task_for(c, aid)["id"]
    assert c.post(f"{API}/admin/tasks/{tid}/assign", json={"volunteer_profile_id": vid, "reason": "synthetic"},
                  headers=ADMIN).status_code == 200  # fmt: skip
    assert c.post(f"{API}/volunteer/tasks/{tid}/respond", json={"accept": True}, headers=VOL).status_code == 200
    for s in ("PICKED_UP", "IN_TRANSIT", "DELIVERED"):
        r = c.post(f"{API}/volunteer/tasks/{tid}/progress", json={"status": s}, headers=VOL)
        assert r.status_code == 200, r.text
    otp = c.post(f"{API}/ngo/tasks/{tid}/otp", headers=ngo_h)
    assert otp.status_code == 200, otp.text
    return tid, otp.json()["data"]["code"]


def verify(c, tid, code, rows):
    body = {"code": code, "items": [{"donation_item_id": i, "presented_quantity": q} for i, q in rows]}
    return c.post(f"{API}/volunteer/tasks/{tid}/verify-otp", json=body, headers=VOL)


def receipt(c, ngo_h, tid, rows):
    return c.post(f"{API}/ngo/tasks/{tid}/receipt", json={"items": rows}, headers=ngo_h)


def received_lot(c, db, ngo_h, qty="10", unit="PORTION") -> dict:
    """Full synthetic chain donation → allocation → task → OTP → receipt; returns the resulting inventory lot."""
    d = available(c, item(qty=qty, unit=unit))
    req, win = request(c, ngo_h, qty, unit), window(c, ngo_h, qty, unit)
    a = offer(c, d, req, win, qty)
    assert a.status_code == 201, a.text
    aid = a.json()["data"]["id"]
    assert accept(c, ngo_h, aid).status_code == 200
    tid, code = deliver(c, ngo_h, aid)
    iid = item_ids(db, d)[0]
    assert verify(c, tid, code, [(iid, qty)]).status_code == 200
    r = receipt(c, ngo_h, tid, [{"donation_item_id": iid, "accepted_quantity": qty}])
    assert r.status_code == 200, r.text
    return c.get(f"{API}/ngo/inventory", headers=ngo_h).json()["data"][0]  # newest lot first


def lot_of(c, ngo_h, lot_id) -> dict:
    return next(x for x in c.get(f"{API}/ngo/inventory", headers=ngo_h).json()["data"] if x["id"] == lot_id)


def distribute(c, ngo_h, lot_id, qty):
    body = {
        "title": "Synthetic distribution",
        "beneficiary_count": 5,
        "items": [{"lot_id": lot_id, "quantity": qty}],
    }
    return c.post(f"{API}/ngo/distributions", json=body, headers=ngo_h)


def incident(c, ngo_h, lot_id, severity="CRITICAL", kind="SPOILAGE") -> str:
    body = {"incident_type": kind, "severity": severity, "description": "Synthetic incident", "lot_id": lot_id}
    r = c.post(f"{API}/incidents", json=body, headers=ngo_h)
    assert r.status_code == 201, r.text
    return r.json()["data"]["id"]


def resolve(c, iid, release, status="RESOLVED"):
    return c.post(f"{API}/admin/incidents/{iid}", json={"status": status, "note": "Checked", "release_lot": release},
                  headers=ADMIN)  # fmt: skip


def parallel(n, fn) -> list:
    barrier, out = threading.Barrier(n), [None] * n

    def run(i):
        barrier.wait()
        out[i] = fn(i)

    ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return out
