# Iteration-2 live E2E stage 1: throwaway Firebase users, orgs, policy, donation, request, window (API)
import json, sys, uuid, requests
from datetime import datetime, timedelta, UTC
sys.path.insert(0, "/app/tests")
from e2e_helpers import *

def iso(hh): return (datetime.now(UTC) + timedelta(hours=hh)).isoformat()
def ok(r, code=(200, 201)):
    print(r.request.method, r.request.path_url.split("?")[0], r.status_code)
    if r.status_code not in code: print("  BODY:", r.text[:800]); raise SystemExit(1)
    return r.json()["data"]

tag = uuid.uuid4().hex[:6]
st = {"tag": tag, "users": {}}
for role in ("donor", "ngo", "vol"):
    em, pw = f"test_{role}_{tag}@bhojanmitra-test.com", f"TestPw-{tag}-9!"
    sign_up(em, pw)
    st["users"][role] = [em, pw]
json.dump(st, open("/tmp/e2e_state.json", "w"))
T = {k: sign_in(*v) for k, v in st["users"].items()}
A = sign_in(*ADMIN)
for k in T: ok(requests.get(API + "/me", headers=h(T[k])))

ORG = {"legal_name": f"TEST_Legal {tag}", "registration_reference": "REG-TEST", "email": "test_org@bhojanmitra-test.com",
       "phone": "+91 98765 43210", "address": {"line1": "1 Test St", "city": "Pune", "region": "MH", "country_code": "IN"},
       "location": {"latitude": 18.52, "longitude": 73.85}}
donor = ok(requests.post(API + "/organizations", json={**ORG, "organization_type": "DONOR", "display_name": f"TEST_Donor {tag}"}, headers=h(T["donor"])))
ngo = ok(requests.post(API + "/organizations", json={**ORG, "organization_type": "RECIPIENT", "display_name": f"TEST_NGO {tag}"}, headers=h(T["ngo"])))
for o in (donor, ngo):
    ok(requests.post(f"{API}/admin/organizations/{o['id']}/verification-decisions", json={"decision": "APPROVE", "reason": "TEST QA"}, headers=h(A)))
st.update(donor_org=donor["id"], ngo_org=ngo["id"])

pol = requests.get(API + "/eligibility-policy/active", headers=h(A)).json()["data"]
if not pol:
    rules = [{"code": "DECL_TEST", "type": "DECLARATION", "outcome": "FAIL", "text": "TEST declaration: food handled hygienically.",
              "safe_message": "Declaration not confirmed."}]
    p = ok(requests.post(API + "/admin/eligibility-policies", json={"version": f"TEST-{tag}", "rules": rules}, headers=h(A)))
    ok(requests.post(f"{API}/admin/eligibility-policies/{p['id']}/publish", json={"approved_by_name": "TEST QA", "approval_reference": "TEST"}, headers=h(A)))
    st["policy_created"] = p["id"]
pol = requests.get(API + "/eligibility-policy/active", headers=h(T["donor"])).json()["data"]
codes = [r["code"] for r in pol["rules"] if r["type"] == "DECLARATION"] if pol and "rules" in pol else ["DECL_TEST"]
print("policy", pol and pol.get("version"), codes)

dh = h(T["donor"], donor["id"])
body = {"pickup_address": {"line1": "1 Test St", "city": "Pune", "region": "MH", "country_code": "IN"},
        "pickup_location": {"latitude": 18.52, "longitude": 73.85}, "available_from": iso(0), "available_until": iso(4),
        "items": [{"food_category_code": "PREPARED_MEAL", "food_description": f"TEST veg meals {tag}", "quantity_value": "20",
                   "unit_code": "PORTION", "prepared_at": iso(-1), "declared_use_by_at": iso(5)}], "donor_notes": "TEST QA"}
d = ok(requests.post(API + "/donations", json=body, headers=dh))
d = ok(requests.post(f"{API}/donations/{d['id']}/submit", json={"declaration_codes": codes}, headers=dh))
print("donation status", d["status"], d.get("eligibility_result"))
st["donation"] = d["id"]

nh = h(T["ngo"], ngo["id"])
req = ok(requests.post(API + "/ngo/requests", json={"food_category_code": "PREPARED_MEAL", "quantity_value": "20", "unit_code": "PORTION", "required_by": iso(6)}, headers=nh))
win = ok(requests.post(API + "/ngo/capacity-windows", json={"starts_at": iso(0), "ends_at": iso(5), "max_quantity": "20", "unit_code": "PORTION"}, headers=nh))
st.update(request=req["id"], window=win["id"])
json.dump(st, open("/tmp/e2e_state.json", "w"))
print(json.dumps({k: v for k, v in st.items() if k != "users"}))
