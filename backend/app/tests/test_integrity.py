import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text

from app.modules.allocations.models import Allocation, FoodCategoryCompatibility, ReceivingCapacityWindow
from app.modules.allocations.service import expire_offers
from app.modules.donations.eligibility import evaluate
from app.tests.test_allocations import API, _iso, _ngo, _offer, _request, _window
from app.tests.test_donations import H, donation_body, draft, publish, submit, w  # noqa: F401

ADMIN = {"Authorization": "Bearer admin"}


def _item(cat="PREPARED_MEAL", qty="40", unit="PORTION") -> dict:
    return {"food_category_code": cat, "food_description": f"Synthetic {cat}", "quantity_value": qty,
            "unit_code": unit, "declared_use_by_at": _iso(5)}  # fmt: skip


def _available(c, *items) -> dict:
    d = submit(c, draft(c, items=list(items))["id"], ["DECL_SYNTH"]).json()["data"]
    assert d["status"] == "AVAILABLE", d
    return d


def _req(c, h, cat="PREPARED_MEAL", qty="30", unit="PORTION"):
    body = {"food_category_code": cat, "quantity_value": qty, "unit_code": unit, "required_by": _iso(6)}
    return c.post(f"{API}/ngo/requests", json=body, headers=h)


def _parallel(n, fn) -> list:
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


@pytest.fixture
def g(w):  # noqa: F811
    publish(w)
    w.ngo, w.ngo2 = _ngo(w, "plain"), _ngo(w, "other")  # type: ignore[attr-defined]
    return w


# ---------- category compatibility ----------


def test_incompatible_category_is_never_a_candidate_or_allocatable(g, db):
    d = _available(g, _item("BAKERY", "10", "KG"))
    req, win = _req(g, g.ngo, "PREPARED_MEAL", "10", "KG").json()["data"], _window_kg(g, g.ngo)
    cands = g.get(f"{API}/admin/matching/donations/{d['id']}/candidates", headers=ADMIN).json()["data"]["candidates"]
    assert all(c["id"] != req["id"] for c in cands)
    for extra in ({}, {"donation_category_code": "BAKERY"}):
        body = {"donation_id": d["id"], "request_id": req["id"], "capacity_window_id": win["id"],
                "quantity_value": "1", "reason": "direct API attempt", **extra}  # fmt: skip
        r = g.post(f"{API}/admin/allocations", json=body, headers=ADMIN)
        assert r.status_code == 409 and r.json()["error"]["code"] == "CATEGORY_INCOMPATIBLE"
    assert db.scalar(select(Allocation).where(Allocation.request_id == uuid.UUID(req["id"]))) is None


def test_explicitly_configured_pair_is_allowed(g, db):
    pair = FoodCategoryCompatibility(donation_category_code="BAKERY", request_category_code="PREPARED_MEAL",
                                     policy_reference="TEST-ONLY synthetic pair")  # fmt: skip
    db.add(pair)
    db.commit()
    try:
        d = _available(g, _item("BAKERY", "10", "KG"))
        req, win = _req(g, g.ngo, "PREPARED_MEAL", "10", "KG").json()["data"], _window_kg(g, g.ngo)
        cands = g.get(f"{API}/admin/matching/donations/{d['id']}/candidates", headers=ADMIN).json()["data"]["candidates"]
        row = next(c for c in cands if c["id"] == req["id"])
        assert row["donation_category_code"] == "BAKERY" and row["same_category"] is False
        a = _offer(g, d, req, win, "4")
        assert a.status_code == 201 and a.json()["data"]["food_category_code"] == "BAKERY"
        # reverse direction is not configured
        d2 = _available(g, _item("PREPARED_MEAL", "10", "KG"))
        req2 = _req(g, g.ngo2, "BAKERY", "10", "KG").json()["data"]
        win2 = _window_kg(g, g.ngo2)
        assert _offer(g, d2, req2, win2, "1").json()["error"]["code"] == "CATEGORY_INCOMPATIBLE"
    finally:
        db.execute(delete(FoodCategoryCompatibility).where(FoodCategoryCompatibility.id == pair.id))
        db.commit()


def test_mixed_category_supply_is_not_pooled(g):
    d = _available(g, _item("PREPARED_MEAL", "10"), _item("BAKERY", "10"))
    req, win = _request(g, g.ngo, "100"), _window(g, g.ngo, "100")
    assert _offer(g, d, req, win, "15").json()["error"]["code"] == "SUPPLY_EXCEEDED"
    assert _offer(g, d, req, win, "10").json()["data"]["food_category_code"] == "PREPARED_MEAL"


def _window_kg(c, h, cap="50", start=0.0, end=5.0):
    body = {"starts_at": _iso(start), "ends_at": _iso(end), "max_quantity": cap, "unit_code": "KG"}
    r = c.post(f"{API}/ngo/capacity-windows", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["data"]


# ---------- capacity windows ----------


def _win(c, h, start, end, unit="PORTION", cap="10"):
    body = {"starts_at": _iso(start), "ends_at": _iso(end), "max_quantity": cap, "unit_code": unit}
    return c.post(f"{API}/ngo/capacity-windows", json=body, headers=h)


def test_window_overlap_rules(g):
    assert _win(g, g.ngo, 1, 3).status_code == 201
    bad = _win(g, g.ngo, 2, 4)
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "CAPACITY_WINDOW_OVERLAP"
    base = datetime.now(UTC) + timedelta(hours=10)
    first = {"starts_at": base.isoformat(), "ends_at": (base + timedelta(hours=1)).isoformat(),
             "max_quantity": "5", "unit_code": "PORTION"}  # fmt: skip
    adjacent = {**first, "starts_at": first["ends_at"], "ends_at": (base + timedelta(hours=2)).isoformat()}
    assert g.post(f"{API}/ngo/capacity-windows", json=first, headers=g.ngo).status_code == 201
    assert g.post(f"{API}/ngo/capacity-windows", json=adjacent, headers=g.ngo).status_code == 201
    assert _win(g, g.ngo, 2, 4, unit="KG").status_code == 201  # different unit scope
    assert _win(g, g.ngo2, 2, 4).status_code == 201  # different NGO
    wid = g.get(f"{API}/ngo/capacity-windows", headers=g.ngo).json()["data"][-1]["id"]
    g.post(f"{API}/ngo/capacity-windows/{wid}/cancel", json={"reason": "closed"}, headers=g.ngo)
    assert _win(g, g.ngo, 1.5, 2.5).status_code == 201  # cancelled windows don't block


def test_concurrent_overlapping_window_creation_allows_one(g):
    res = _parallel(5, lambda i: _win(TestClient(g.app), g.ngo, 20, 22).status_code)
    assert sorted(res) == [201, 409, 409, 409, 409]


def test_concurrent_allocations_cannot_exceed_capacity(g):
    donations = [_available(g, _item(qty="20")) for _ in range(3)]
    req, win = _request(g, g.ngo, "100"), _window(g, g.ngo, "25")
    res = _parallel(3, lambda i: _offer(TestClient(g.app), donations[i], req, win, "15").status_code)
    assert sorted(res) == [201, 409, 409]
    w2 = g.get(f"{API}/ngo/capacity-windows", headers=g.ngo).json()["data"][0]
    assert w2["reserved_quantity"] == "15.000" and w2["remaining_quantity"] == "10.000"


def test_legacy_overlapping_windows_block_allocation(g, db):
    d = _available(g, _item())
    req, win = _request(g, g.ngo, "30"), _window(g, g.ngo, "25")
    w0 = db.get(ReceivingCapacityWindow, uuid.UUID(win["id"]))
    db.add(ReceivingCapacityWindow(organization_id=w0.organization_id, created_by=w0.created_by, starts_at=w0.starts_at,
                                   ends_at=w0.ends_at, max_quantity=5, unit_code="PORTION"))  # fmt: skip
    db.commit()
    assert _offer(g, d, req, win, "5").json()["error"]["code"] == "CAPACITY_CONFIGURATION_CONFLICT"
    cands = g.get(f"{API}/admin/matching/donations/{d['id']}/candidates", headers=ADMIN).json()["data"]["candidates"]
    assert next(c for c in cands if c["id"] == req["id"])["capacity_windows"] == []


# ---------- demand buckets ----------


def test_duplicate_active_request_rejected_and_closed_allows_new(g):
    first = _req(g, g.ngo).json()["data"]
    dup = _req(g, g.ngo, qty="5")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "DUPLICATE_ACTIVE_REQUIREMENT"
    assert {"field": "existing_request_id", "reason": first["id"]} in dup.json()["error"]["details"]
    assert _req(g, g.ngo, unit="KG").status_code == 201
    assert _req(g, g.ngo, cat="BAKERY").status_code == 201
    g.post(f"{API}/ngo/requests/{first['id']}/cancel", json={"reason": "event cancelled"}, headers=g.ngo)
    assert _req(g, g.ngo).status_code == 201


def test_increase_requirement_keeps_offers_and_audits(g, db):
    d = _available(g, _item())
    req, win = _request(g, g.ngo, "30"), _window(g, g.ngo, "40")
    assert _offer(g, d, req, win, "20").status_code == 201
    assert g.post(f"{API}/ngo/requests/{req['id']}/increase", json={"additional_quantity": "10"},
                  headers=g.ngo).status_code == 422  # fmt: skip
    assert g.post(f"{API}/ngo/requests/{req['id']}/increase", json={"additional_quantity": "-5", "reason": "x"},
                  headers=g.ngo).status_code == 422  # fmt: skip
    assert g.post(f"{API}/ngo/requests/{req['id']}/increase", json={"additional_quantity": "5", "reason": "x"},
                  headers=g.ngo2).status_code == 404  # fmt: skip
    r = g.post(f"{API}/ngo/requests/{req['id']}/increase", json={"additional_quantity": "10", "reason": "More guests"},
               headers=g.ngo).json()["data"]  # fmt: skip
    assert r["quantity_value"] == "40.000" and r["offered_or_accepted_quantity"] == "20.000"
    assert r["remaining_quantity"] == "20.000"
    row = db.execute(text("SELECT before_data, after_data, reason, actor_user_id FROM audit_logs WHERE "
                          "action='NGO_REQUEST_INCREASED' AND entity_id=:i"), {"i": req["id"]}).one()  # fmt: skip
    assert row[0]["quantity_value"] == "30.000" and row[1]["added_quantity"] == "10.000"
    assert row[2] == "More guests" and row[3] is not None
    offers = g.get(f"{API}/ngo/offers", headers=g.ngo).json()["data"]
    assert [o["quantity_value"] for o in offers if o["request_id"] == req["id"]] == ["20.000"]


def test_concurrent_request_creation_and_increases(g):
    res = _parallel(5, lambda i: _req(TestClient(g.app), g.ngo, cat="BAKERY", qty="7").status_code)
    assert sorted(res) == [201, 409, 409, 409, 409]
    rid = next(r["id"] for r in g.get(f"{API}/ngo/requests", headers=g.ngo).json()["data"]
               if r["food_category_code"] == "BAKERY")  # fmt: skip
    body = {"additional_quantity": "1", "reason": "parallel"}
    res = _parallel(5, lambda i: TestClient(g.app).post(f"{API}/ngo/requests/{rid}/increase", json=body,
                                                         headers=g.ngo).status_code)  # fmt: skip
    assert res == [200] * 5
    final = next(r for r in g.get(f"{API}/ngo/requests", headers=g.ngo).json()["data"] if r["id"] == rid)
    assert final["quantity_value"] == "12.000"


# ---------- offer lifecycle ----------


def test_withdraw_releases_reservations(g):
    d = _available(g, _item())
    req, win = _request(g, g.ngo, "40"), _window(g, g.ngo, "40")
    oid = _offer(g, d, req, win, "40").json()["data"]["id"]
    assert g.post(f"{API}/admin/allocations/{oid}/withdraw", json={}, headers=ADMIN).status_code == 422
    assert g.post(f"{API}/admin/allocations/{oid}/withdraw", json={"reason": "x"}, headers=H(g)).status_code == 403
    r = g.post(f"{API}/admin/allocations/{oid}/withdraw", json={"reason": "Donor called: food moved"}, headers=ADMIN)
    assert r.json()["data"]["status"] == "WITHDRAWN"
    assert g.post(f"{API}/ngo/offers/{oid}/accept", headers=g.ngo).status_code == 409
    assert g.post(f"{API}/admin/allocations/{oid}/withdraw", json={"reason": "again"}, headers=ADMIN).status_code == 409
    assert g.get(f"{API}/donations/{d['id']}", headers=H(g)).json()["data"]["status"] == "AVAILABLE"
    assert _offer(g, d, req, win, "40").status_code == 201


def test_offer_expiry_is_idempotent_and_spares_accepted(g, db):
    d = _available(g, _item())
    req, win = _request(g, g.ngo, "40"), _window(g, g.ngo, "40")
    body = {"donation_id": d["id"], "request_id": req["id"], "capacity_window_id": win["id"],
            "quantity_value": "10", "reason": "short expiry", "expires_in_minutes": 5}  # fmt: skip
    a1 = g.post(f"{API}/admin/allocations", json=body, headers=ADMIN).json()["data"]
    req2 = _request(g, g.ngo2, "10")
    win2 = _window(g, g.ngo2, "10")
    a2 = _offer(g, d, req2, win2, "10").json()["data"]
    assert g.post(f"{API}/ngo/offers/{a2['id']}/accept", headers=g.ngo2).status_code == 200
    db.execute(text("UPDATE allocations SET expires_at = now() - interval '1 minute' WHERE id = :i"), {"i": a2["id"]})
    db.commit()
    later = datetime.now(UTC) + timedelta(minutes=10)
    db.execute(text("UPDATE allocations SET expires_at = now() - interval '1 minute' WHERE id = :i"), {"i": a1["id"]})
    db.commit()
    assert g.post(f"{API}/ngo/offers/{a1['id']}/accept", headers=g.ngo).json()["error"]["code"] == "OFFER_EXPIRED"
    assert expire_offers(db, later) >= 1
    db.commit()
    assert expire_offers(db, later) == 0
    offers = {o["id"]: o["status"] for o in g.get(f"{API}/admin/allocations", headers=ADMIN).json()["data"]}
    assert offers[a1["id"]] == "EXPIRED" and offers[a2["id"]] == "ACCEPTED"
    assert g.get(f"{API}/donations/{d['id']}", headers=H(g)).json()["data"]["status"] == "PARTIALLY_ALLOCATED"


def test_cron_endpoint_requires_secret(g):
    assert g.post(f"{API}/internal/cron/expiries").status_code == 401
    assert g.post(f"{API}/internal/cron/expiries", headers={"Authorization": "Bearer wrong"}).status_code == 401
    from app.core.config import get_settings

    ok = g.post(f"{API}/internal/cron/expiries", headers={"Authorization": f"Bearer {get_settings().webhook_cron_secret}"},
                json={"run_id": "t1"})  # fmt: skip
    assert ok.status_code == 202


# ---------- eligibility ----------


def test_missing_facts_never_pass():
    facts = {"available_until": _iso(3), "declarations": [], "items": [
        {"index": 0, "food_category_code": "PREPARED_MEAL", "prepared_at": None, "declared_use_by_at": None}]}  # fmt: skip
    use_by = {"code": "UB", "type": "USE_BY_COVERS_AVAILABILITY", "outcome": "FAIL", "safe_message": "m"}
    prep = {"code": "PH", "type": "MAX_HOURS_PREPARED_TO_AVAILABLE_UNTIL", "outcome": "FAIL", "max_hours": 4,
            "safe_message": "m"}  # fmt: skip
    assert evaluate([use_by], facts)[0] == "FAIL"
    assert evaluate([prep], facts)[0] == "FAIL"
    assert evaluate([{**prep, "missing_outcome": "REVIEW_REQUIRED"}], facts)[0] == "REVIEW_REQUIRED"
    assert evaluate([use_by], facts)[1][0]["reason_code"] == "USE_BY_MISSING"
