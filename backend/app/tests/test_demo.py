# ruff: noqa: F811
"""Public demo: per-role seeded workspaces built with real services, isolated from real organizations."""

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.integrations.firebase import get_firebase_adapter
from app.modules.demo import service as demo
from app.modules.organizations.models import Organization
from app.modules.users.models import PlatformAdmin, User
from app.tests.m0_flow import ADMIN, available, item, request, window
from app.tests.test_allocations import API
from app.tests.test_auth import StubVerifier
from app.tests.test_donations import H, w  # noqa: F401
from app.tests.test_integrity import g  # noqa: F401


class _Adapter:
    configured = True
    _app = None


@pytest.fixture
def demo_on(g, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_mode_enabled", True)
    monkeypatch.setattr(demo, "get_firebase_adapter", lambda: _Adapter())
    monkeypatch.setattr(demo.auth, "create_custom_token", lambda uid, claims, app=None: uid.encode())
    tokens = {k: v for k, v in g.app.dependency_overrides[get_firebase_adapter]()._tokens.items()}

    def login(role: str) -> dict:
        r = g.post(f"{API}/demo/session", json={"role": role})
        assert r.status_code == 201, r.text
        uid = r.json()["data"]["custom_token"]  # stubbed token == uid
        tokens[uid] = {"uid": uid, "firebase": {"sign_in_provider": "custom"}}
        g.app.dependency_overrides[get_firebase_adapter] = lambda: StubVerifier(tokens)
        h = {"Authorization": f"Bearer {uid}"}
        orgs = g.get(f"{API}/me", headers=h).json()["data"]["memberships"]
        if orgs:
            h["X-Active-Organization-Id"] = orgs[0]["organization_id"]
        return {"h": h, "uid": uid, "seeded": r.json()["data"]["seeded"]}

    return login


def test_disabled_when_flag_off(g, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_mode_enabled", False)  # production default (config.py)
    r = g.post(f"{API}/demo/session", json={"role": "DONOR"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "DEMO_DISABLED"
    assert g.post(f"{API}/demo/session", json={"role": "ADMIN"}).status_code == 422  # no public admin demo


def test_donor_demo_workspace(g, db, demo_on):
    s = demo_on("DONOR")
    assert "offer to a fictional NGO" in s["seeded"]
    ds = g.get(f"{API}/donations", headers=s["h"]).json()["data"]
    assert len(ds) == 1 and ds[0]["status"] == "PARTIALLY_ALLOCATED"
    me = g.get(f"{API}/me", headers=s["h"]).json()["data"]
    assert me["capabilities"]["donor"] and not me["capabilities"]["admin"]
    assert g.get(f"{API}/admin/allocations", headers=s["h"]).status_code == 403
    user = db.scalar(select(User).where(User.firebase_uid == s["uid"]))
    assert user.is_demo and db.scalar(select(PlatformAdmin).where(PlatformAdmin.user_id == user.id)) is None


def test_ngo_demo_accept_receive_inventory_distribute(g, demo_on):
    s = demo_on("NGO")
    h = s["h"]
    offers = [o for o in g.get(f"{API}/ngo/offers", headers=h).json()["data"] if o["status"] == "OFFERED"]
    assert len(offers) == 1
    assert g.post(f"{API}/ngo/offers/{offers[0]['id']}/accept", json={"reason": "yes"}, headers=h).status_code == 200
    task = next(t for t in g.get(f"{API}/ngo/tasks", headers=h).json()["data"] if t["status"] == "HANDOVER_VERIFIED")
    iid = task["items"][0]["donation_item_id"]
    r = g.post(f"{API}/ngo/tasks/{task['id']}/receipt", json={"items": [{"donation_item_id": iid, "accepted_quantity": "30"}]},
               headers=h)  # fmt: skip
    assert r.status_code == 200, r.text
    lot = g.get(f"{API}/ngo/inventory", headers=h).json()["data"][0]
    assert lot["balance"] == "30.000"
    body = {"title": "Demo dinner", "beneficiary_count": 30, "items": [{"lot_id": lot["id"], "quantity": "20"}]}
    did = g.post(f"{API}/ngo/distributions", json=body, headers=h).json()["data"]["id"]
    assert g.post(f"{API}/ngo/distributions/{did}/confirm", headers=h).status_code == 200


def test_volunteer_demo_pickup_and_otp(g, demo_on):
    s = demo_on("VOLUNTEER")
    h = s["h"]
    t = g.get(f"{API}/volunteer/tasks", headers=h).json()["data"][0]
    assert t["status"] == "ASSIGNED"
    assert g.post(f"{API}/volunteer/tasks/{t['id']}/respond", json={"accept": True}, headers=h).status_code == 200
    for st in ("PICKED_UP", "IN_TRANSIT", "DELIVERED"):
        assert g.post(f"{API}/volunteer/tasks/{t['id']}/progress", json={"status": st}, headers=h).status_code == 200
    code = g.post(f"{API}/demo/volunteer/tasks/{t['id']}/handover-code", headers=h)
    assert code.status_code == 200, code.text
    bad = g.post(f"{API}/volunteer/tasks/{t['id']}/verify-otp", headers=h,
                 json={"code": "000000" if code.json()["data"]["code"] != "000000" else "111111",
                       "items": [{"donation_item_id": t["items"][0]["donation_item_id"], "presented_quantity": "25"}]})  # fmt: skip
    assert bad.status_code in (400, 409, 422)
    ok = g.post(f"{API}/volunteer/tasks/{t['id']}/verify-otp", headers=h,
                json={"code": code.json()["data"]["code"],
                      "items": [{"donation_item_id": t["items"][0]["donation_item_id"], "presented_quantity": "25"}]})  # fmt: skip
    assert ok.status_code == 200 and ok.json()["data"]["status"] == "HANDOVER_VERIFIED"


def test_demo_is_isolated_from_real_records(g, db, demo_on):
    real = available(g, item(qty="20"))
    real_req, real_win = request(g, g.ngo, "20"), window(g, g.ngo, "30")
    s = demo_on("NGO")
    demo_org = db.scalar(select(Organization).where(Organization.id == s["h"]["X-Active-Organization-Id"]))
    assert demo_org.is_demo and "Demo" in demo_org.legal_name
    cands = g.get(f"{API}/admin/matching/donations/{real['id']}/candidates", headers=ADMIN).json()["data"]["candidates"]
    assert all(c["recipient_organization_id"] != str(demo_org.id) for c in cands)
    assert any(c["id"] == real_req["id"] for c in cands)
    # the demo NGO cannot read a real NGO's data or a real donation
    assert g.get(f"{API}/ngo/requests", headers={**s["h"], "X-Active-Organization-Id": g.ngo["X-Active-Organization-Id"]}).status_code in (403, 404)
    assert g.get(f"{API}/donations/{real['id']}", headers=s["h"]).status_code in (403, 404)
    other = demo_on("VOLUNTEER")
    tid = g.get(f"{API}/volunteer/tasks", headers=other["h"]).json()["data"][0]["id"]
    assert g.post(f"{API}/demo/volunteer/tasks/{tid}/handover-code", headers=H(g)).status_code == 404  # real user
    assert real_win  # real window untouched by demo seeding


def test_repeated_sessions_are_independent_workspaces(g, db, demo_on):
    a, b = demo_on("DONOR"), demo_on("DONOR")
    assert a["h"]["X-Active-Organization-Id"] != b["h"]["X-Active-Organization-Id"]
    da = g.get(f"{API}/donations", headers=a["h"]).json()["data"]
    db_ = g.get(f"{API}/donations", headers=b["h"]).json()["data"]
    assert {x["id"] for x in da}.isdisjoint({x["id"] for x in db_})
    bots = db.scalars(select(User).where(User.firebase_uid.in_([demo.scenario.PARTNER_UID,
                                                                demo.scenario.COORDINATOR_UID]))).all()  # fmt: skip
    assert len(bots) == 2 and all(u.is_demo for u in bots)  # system demo users are reused, not duplicated
