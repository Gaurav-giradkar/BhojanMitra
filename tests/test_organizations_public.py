# Public-URL regression tests for organization onboarding, admin verification, notifications (iteration 3)
import uuid

import pytest
import requests

from test_auth_me_public import ADMIN, API_KEY, BASE_URL, IDT, USER, h, sign_in

API = f"{BASE_URL}/api/v1"
CREATED_ORG_IDS: list[str] = []


def org_payload(kind="DONOR", **over):
    p = {
        "organization_type": kind,
        "legal_name": f"TEST_Legal {uuid.uuid4().hex[:6]}",
        "display_name": f"TEST_Org {uuid.uuid4().hex[:6]}",
        "email": "test_org@bhojanmitra-test.com",
        "phone": "+91 98765 43210",
        "address": {"line1": "1 Test St", "city": "Pune", "region": "MH", "country_code": "IN"},
        "location": {"latitude": 18.52, "longitude": 73.85},
    }
    p.update(over)
    return p


@pytest.fixture(scope="module")
def temp_user():
    email = f"test_org_{uuid.uuid4().hex[:8]}@bhojanmitra-test.com"
    r = requests.post(f"{IDT}:signUp?key={API_KEY}",
                      json={"email": email, "password": "TestPass-123!", "returnSecureToken": True}, timeout=20)
    assert r.status_code == 200
    tok = r.json()["idToken"]
    requests.get(f"{API}/me", headers=h(tok), timeout=20)
    yield tok
    requests.post(f"{IDT}:delete?key={API_KEY}", json={"idToken": tok}, timeout=20)


@pytest.fixture(scope="module")
def admin_tok():
    return sign_in(*ADMIN)["idToken"]


@pytest.fixture(scope="module")
def user1_tok():
    return sign_in(*USER)["idToken"]


def create(tok, payload, key=None):
    hd = h(tok)
    if key:
        hd["Idempotency-Key"] = key
    r = requests.post(f"{API}/organizations", json=payload, headers=hd, timeout=20)
    if r.status_code == 201 and r.json()["data"]["id"] not in CREATED_ORG_IDS:
        CREATED_ORG_IDS.append(r.json()["data"]["id"])
    return r


def decide(tok, oid, decision, reason=None):
    return requests.post(f"{API}/admin/organizations/{oid}/verification-decisions",
                         json={"decision": decision, "reason": reason}, headers=h(tok), timeout=20)


# Create + read
def test_create_and_get(temp_user):
    p = org_payload("DONOR")
    r = create(temp_user, p)
    assert r.status_code == 201, r.text
    d = r.json()["data"]
    assert d["review_state"] == "PENDING_VERIFICATION" and d["verification_status"] == "PENDING_VERIFICATION"
    assert d["location"]["latitude"] == pytest.approx(18.52)
    g = requests.get(f"{API}/organizations/{d['id']}", headers=h(temp_user), timeout=20).json()["data"]
    assert g["display_name"] == p["display_name"] and g["my_membership_role"] == "OWNER"
    assert g["address"]["city"] == "Pune"
    me = requests.get(f"{API}/me", headers=h(temp_user), timeout=20).json()["data"]
    assert d["id"] in str(me)  # membership surfaced on /me


@pytest.mark.parametrize("extra", [{"verification_status": "VERIFIED"}, {"operational_status": "ACTIVE"}])
def test_create_rejects_status(temp_user, extra):
    assert create(temp_user, org_payload(**extra)).status_code == 422


@pytest.mark.parametrize("over", [
    {"location": {"latitude": 91, "longitude": 10}},
    {"address": {"line1": "x", "city": "y", "region": "z", "country_code": "IND"}},
    {"legal_name": ""},
    {"organization_type": "OTHER"},
])
def test_create_validation(temp_user, over):
    assert create(temp_user, org_payload(**over)).status_code == 422


# Idempotency
def test_idempotency(temp_user):
    key = f"test-{uuid.uuid4()}"
    p = org_payload("RECIPIENT")
    a, b = create(temp_user, p, key), create(temp_user, p, key)
    assert a.status_code == b.status_code == 201
    assert a.json()["data"]["id"] == b.json()["data"]["id"]
    c = create(temp_user, org_payload("RECIPIENT"), key)
    assert c.status_code == 409 and "IDEMPOTENCY_KEY_REUSE" in c.text


# Access control
def test_admin_list_forbidden_for_user(user1_tok):
    assert requests.get(f"{API}/admin/organizations", headers=h(user1_tok), timeout=20).status_code == 403


def test_other_users_org_404(user1_tok):
    assert CREATED_ORG_IDS, "needs created org"
    r = requests.get(f"{API}/organizations/{CREATED_ORG_IDS[0]}", headers=h(user1_tok), timeout=20)
    assert r.status_code == 404
    r = requests.patch(f"{API}/organizations/{CREATED_ORG_IDS[0]}", json={"display_name": "x"},
                       headers=h(user1_tok), timeout=20)
    assert r.status_code == 404


def test_decision_forbidden_for_user(user1_tok):
    assert decide(user1_tok, CREATED_ORG_IDS[0], "APPROVE").status_code == 403


# Admin queue
def test_admin_queue(admin_tok):
    r = requests.get(f"{API}/admin/organizations", params={"review_state": "PENDING_VERIFICATION", "q": "TEST_Org",
                                                           "page_size": 100}, headers=h(admin_tok), timeout=20)
    assert r.status_code == 200
    body = r.json()
    assert body["meta"]["total"] >= 1 if "meta" in body else True
    ids = [o["id"] for o in body["data"]]
    assert CREATED_ORG_IDS[0] in ids
    assert all(o["review_state"] == "PENDING_VERIFICATION" for o in body["data"])
    r = requests.get(f"{API}/admin/organizations", params={"organization_type": "RECIPIENT", "q": "TEST_Org"},
                     headers=h(admin_tok), timeout=20)
    assert all(o["organization_type"] == "RECIPIENT" for o in r.json()["data"])
    assert requests.get(f"{API}/admin/organizations", params={"review_state": "BOGUS"},
                        headers=h(admin_tok), timeout=20).status_code == 422


# Full decision lifecycle
def test_lifecycle(temp_user, admin_tok):
    oid = create(temp_user, org_payload("DONOR")).json()["data"]["id"]
    r = decide(admin_tok, oid, "REQUEST_INFORMATION", "TEST_ need FSSAI")
    assert r.status_code == 200 and r.json()["data"]["review_state"] == "INFORMATION_REQUESTED"
    g = requests.get(f"{API}/organizations/{oid}", headers=h(temp_user), timeout=20).json()["data"]
    assert g["review_state"] == "INFORMATION_REQUESTED" and g["latest_decision"]["reason"] == "TEST_ need FSSAI"
    n = requests.get(f"{API}/notifications", headers=h(temp_user), timeout=20).json()
    assert any("needs more information" in x["title"] and x["resource_id"] == oid for x in n["data"])
    r = requests.patch(f"{API}/organizations/{oid}", json={"registration_reference": "FSSAI-TEST-1"},
                       headers=h(temp_user), timeout=20)
    assert r.status_code == 200 and r.json()["data"]["review_state"] == "INFORMATION_PROVIDED"
    assert decide(admin_tok, oid, "SUSPEND", "x").status_code == 409
    r = decide(admin_tok, oid, "APPROVE")
    assert r.status_code == 200 and r.json()["data"]["review_state"] == "VERIFIED_ACTIVE"
    assert decide(admin_tok, oid, "APPROVE").status_code == 409
    assert decide(admin_tok, oid, "SUSPEND").status_code == 422  # reason required
    assert decide(admin_tok, oid, "SUSPEND", "   ").status_code == 422
    assert decide(admin_tok, oid, "SUSPEND", "TEST_ abuse").json()["data"]["review_state"] == "SUSPENDED"
    assert decide(admin_tok, oid, "REINSTATE").status_code == 422
    r = decide(admin_tok, oid, "REINSTATE", "TEST_ ok")
    assert r.status_code == 200 and r.json()["data"]["review_state"] == "VERIFIED_ACTIVE"
    assert [e["decision"] for e in r.json()["data"]["verification_history"]] == \
        ["REINSTATE", "SUSPEND", "APPROVE", "REQUEST_INFORMATION"]
    m = requests.get(f"{API}/organizations/{oid}/members", headers=h(admin_tok), timeout=20)
    assert m.status_code == 200 and m.json()["data"][0]["membership_role"] == "OWNER"


def test_reject_terminal(temp_user, admin_tok):
    oid = create(temp_user, org_payload("RECIPIENT")).json()["data"]["id"]
    assert decide(admin_tok, oid, "REJECT").status_code == 422
    r = decide(admin_tok, oid, "REJECT", "TEST_ invalid docs")
    assert r.json()["data"]["review_state"] == "REJECTED"
    for d in ("APPROVE", "REQUEST_INFORMATION", "SUSPEND", "REINSTATE", "REJECT"):
        assert decide(admin_tok, oid, d, "r").status_code == 409, d


def test_decision_unknown_org(admin_tok):
    assert decide(admin_tok, str(uuid.uuid4()), "APPROVE").status_code == 404


# Notifications
def test_notifications_mark_read(temp_user, user1_tok):
    n = requests.get(f"{API}/notifications", headers=h(temp_user), timeout=20).json()
    assert n["meta"]["unread"] >= 1
    nid = next(x["id"] for x in n["data"] if x["read_at"] is None)
    # other user can't mark it
    assert requests.post(f"{API}/notifications/{nid}/read", headers=h(user1_tok), timeout=20).status_code == 404
    r = requests.post(f"{API}/notifications/{nid}/read", headers=h(temp_user), timeout=20)
    assert r.status_code == 200 and r.json()["data"]["read_at"]
    n2 = requests.get(f"{API}/notifications", headers=h(temp_user), timeout=20).json()
    assert n2["meta"]["unread"] == n["meta"]["unread"] - 1


def test_print_created_ids():
    print("CREATED_ORG_IDS=" + ",".join(CREATED_ORG_IDS))
