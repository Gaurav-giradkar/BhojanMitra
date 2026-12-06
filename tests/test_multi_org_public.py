# Public-URL tests for multi-org membership (DONOR + RECIPIENT on one identity), validation, and access isolation (iteration 5)
import pytest
import requests

from test_auth_me_public import ADMIN, BASE_URL, USER, h, sign_in

API = f"{BASE_URL}/api/v1"
MULTI = ("qa.multi1@bhojanmitra-test.com", "QaMulti1-Bm2026!")
DONOR_ID = "23fc2246-3076-43aa-bb84-1df4682716f4"
NGO_ID = "8e9e3482-0884-484c-a201-fa76993da455"


@pytest.fixture(scope="module")
def multi_tok():
    return sign_in(*MULTI)["idToken"]


@pytest.fixture(scope="module")
def user_tok():
    return sign_in(*USER)["idToken"]


@pytest.fixture(scope="module")
def admin_tok():
    return sign_in(*ADMIN)["idToken"]


def _base(kind):
    return {
        "organization_type": kind,
        "legal_name": "TEST_x",
        "display_name": "TEST_x",
        "address": {"line1": "1", "city": "Pune", "region": "MH", "country_code": "IN"},
    }


# /me: one Firebase identity holds both org types; verified => both capabilities
def test_me_multi_memberships(multi_tok):
    d = requests.get(f"{API}/me", headers=h(multi_tok), timeout=20).json()["data"]
    by_id = {m["organization_id"]: m for m in d["memberships"]}
    assert by_id[DONOR_ID]["organization_type"] == "DONOR"
    assert by_id[NGO_ID]["organization_type"] == "RECIPIENT"
    for oid in (DONOR_ID, NGO_ID):
        assert by_id[oid]["verification_status"] == "VERIFIED"
        assert by_id[oid]["operational_status"] == "ACTIVE"
    assert d["capabilities"]["donor"] is True and d["capabilities"]["ngo"] is True
    assert d["capabilities"]["admin"] is False


# Owner can read both orgs including verification history
@pytest.mark.parametrize("oid", [DONOR_ID, NGO_ID])
def test_owner_reads_org_with_history(multi_tok, oid):
    r = requests.get(f"{API}/organizations/{oid}", headers=h(multi_tok), timeout=20)
    assert r.status_code == 200
    o = r.json()["data"]
    assert o["review_state"] == "VERIFIED_ACTIVE"
    assert any(e["decision"] == "APPROVE" for e in o.get("verification_history") or [])


# Non-member cannot read another user's org
@pytest.mark.parametrize("oid", [DONOR_ID, NGO_ID])
def test_non_member_blocked(user_tok, oid):
    r = requests.get(f"{API}/organizations/{oid}", headers=h(user_tok), timeout=20)
    assert r.status_code in (403, 404)


# user1 (pending only) has no donor/ngo capability
def test_user1_no_capability(user_tok):
    d = requests.get(f"{API}/me", headers=h(user_tok), timeout=20).json()["data"]
    assert d["capabilities"]["donor"] is False and d["capabilities"]["ngo"] is False


# Server-side validation for both types (no record created on 422)
@pytest.mark.parametrize("kind", ["DONOR", "RECIPIENT"])
@pytest.mark.parametrize("field,mutate", [
    ("legal_name", lambda p: p.update(legal_name="")),
    ("display_name", lambda p: p.update(display_name="  ")),
    ("line1", lambda p: p["address"].update(line1="")),
    ("city", lambda p: p["address"].pop("city")),
    ("region", lambda p: p["address"].update(region="")),
    ("country_code", lambda p: p["address"].update(country_code="IND")),
    ("latitude", lambda p: p.update(location={"latitude": 95, "longitude": 10})),
])
def test_create_validation(user_tok, kind, field, mutate):
    p = _base(kind)
    mutate(p)
    r = requests.post(f"{API}/organizations", json=p, headers=h(user_tok), timeout=20)
    assert r.status_code == 422, (field, r.status_code, r.text[:300])


def test_invalid_org_type(user_tok):
    p = _base("VOLUNTEER")
    r = requests.post(f"{API}/organizations", json=p, headers=h(user_tok), timeout=20)
    assert r.status_code == 422


# Re-approving an already verified org is rejected (409) and non-admin cannot decide (403)
def test_reapprove_conflict(admin_tok):
    r = requests.post(f"{API}/admin/organizations/{NGO_ID}/verification-decisions",
                      json={"decision": "APPROVE"}, headers=h(admin_tok), timeout=20)
    assert r.status_code in (409, 422), r.text[:300]


def test_non_admin_decision_forbidden(multi_tok):
    r = requests.post(f"{API}/admin/organizations/{NGO_ID}/verification-decisions",
                      json={"decision": "SUSPEND", "reason": "x"}, headers=h(multi_tok), timeout=20)
    assert r.status_code == 403


# Admin queue type filter works for both types
@pytest.mark.parametrize("kind", ["DONOR", "RECIPIENT"])
def test_admin_queue_type_filter(admin_tok, kind):
    r = requests.get(f"{API}/admin/organizations", params={"organization_type": kind, "review_state": "VERIFIED_ACTIVE"},
                     headers=h(admin_tok), timeout=20)
    assert r.status_code == 200
    items = r.json()["data"]
    assert items and all(o["organization_type"] == kind for o in items)
