import uuid

from app.tests.test_donations import H, donation_body, draft, publish, submit, w  # noqa: F401
from app.tests.test_organizations import ORG

ITEMS = [
    {
        "food_category_code": "PREPARED_MEAL",
        "food_description": "Synthetic dal rice",
        "quantity_value": "25",
        "unit_code": "PORTION",
    },
    {
        "food_category_code": "BAKERY",
        "food_description": "Synthetic bread loaves",
        "quantity_value": "3.5",
        "unit_code": "KG",
        "handling_notes": "Keep dry",
    },
]


def test_create_multi_item_draft_and_detail(w):  # noqa: F811
    d = draft(w, items=ITEMS)
    assert d["status"] == "DRAFT" and d["item_count"] == 2 and d["eligibility_checks"] == []
    assert {q["unit_code"] for q in d["quantities"]} == {"PORTION", "KG"}
    got = w.get(f"/api/v1/donations/{d['id']}", headers=H(w)).json()["data"]
    assert [i["food_description"] for i in got["items"]] == [i["food_description"] for i in ITEMS]
    assert got["items"][1]["handling_notes"] == "Keep dry" and got["timeline"][0]["event_type"] == "DRAFT_CREATED"


def test_summary_status_counts_match_real_records(w):  # noqa: F811
    before = w.get("/api/v1/donations/summary", headers=H(w)).json()["data"]
    draft(w)
    submit(w, draft(w)["id"])  # no published policy -> PENDING_ELIGIBILITY, never AVAILABLE
    s = w.get("/api/v1/donations/summary", headers=H(w)).json()["data"]
    c0, c1 = before["status_counts"], s["status_counts"]
    assert c1.get("DRAFT", 0) - c0.get("DRAFT", 0) == 1
    assert c1.get("PENDING_ELIGIBILITY", 0) - c0.get("PENDING_ELIGIBILITY", 0) == 1
    assert c1.get("AVAILABLE", 0) == c0.get("AVAILABLE", 0)
    assert s["total_donations"] == before["total_donations"] + 2 == sum(c1.values())
    assert s["policy_published"] is False


def test_submission_result_comes_from_policy(w):  # noqa: F811
    publish(w)
    d = draft(w, items=[{**ITEMS[0], "prepared_at": donation_body()["items"][0]["prepared_at"]}])
    r = submit(w, d["id"], ["DECL_SYNTH"]).json()["data"]
    assert r["status"] == "UNDER_REVIEW" and r["eligibility_result"] == "REVIEW_REQUIRED"
    assert r["next_action"] == "AWAITING_ADMIN_REVIEW"
    assert any(x["result"] == "REVIEW_REQUIRED" for x in r["eligibility_checks"][0]["rule_results"])


def test_listing_is_scoped_to_active_org(w):  # noqa: F811
    mine = draft(w)
    theirs = w.post("/api/v1/donations", json=donation_body(), headers=H(w, "other")).json()["data"]
    ids = {x["id"] for x in w.get("/api/v1/donations?page_size=100", headers=H(w)).json()["data"]}
    assert mine["id"] in ids and theirs["id"] not in ids
    other_summary = w.get("/api/v1/donations/summary", headers=H(w, "other")).json()["data"]
    assert other_summary["total_donations"] >= 1
    for path in (f"/api/v1/donations/{theirs['id']}", f"/api/v1/donations/{theirs['id']}/eligibility-checks"):
        assert w.get(path, headers=H(w)).status_code == 404
    assert w.post(f"/api/v1/donations/{theirs['id']}/cancel", json={}, headers=H(w)).status_code == 404
    assert w.patch(f"/api/v1/donations/{theirs['id']}", json=donation_body(), headers=H(w)).status_code == 404


def test_org_header_required_and_recipient_org_forbidden(w):  # noqa: F811
    assert w.get("/api/v1/donations/summary", headers={"Authorization": "Bearer owner"}).status_code == 400
    ngo = w.post("/api/v1/organizations", json={**ORG, "organization_type": "RECIPIENT"},
                 headers={"Authorization": "Bearer plain"}).json()["data"]  # fmt: skip
    w.post(f"/api/v1/admin/organizations/{ngo['id']}/verification-decisions",
           json={"decision": "APPROVE"}, headers={"Authorization": "Bearer admin"})  # fmt: skip
    h = {"Authorization": "Bearer plain", "X-Active-Organization-Id": ngo["id"]}
    assert w.get("/api/v1/donations/summary", headers=h).status_code == 403
    assert w.post("/api/v1/donations", json=donation_body(), headers=h).status_code == 403


def test_duplicate_create_with_same_key_registers_once(w):  # noqa: F811
    key = {"Idempotency-Key": f"dup-{uuid.uuid4()}"}
    before = w.get("/api/v1/donations", headers=H(w)).json()["meta"]["total"]
    body = donation_body(items=ITEMS)
    ids = {w.post("/api/v1/donations", json=body, headers=H(w, **key)).json()["data"]["id"] for _ in range(3)}
    assert len(ids) == 1
    assert w.get("/api/v1/donations", headers=H(w)).json()["meta"]["total"] == before + 1
    changed = w.post("/api/v1/donations", json=donation_body(), headers=H(w, **key))
    assert changed.status_code == 409 and changed.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSE"


def test_media_rules_without_storage_calls(w):  # noqa: F811
    d = draft(w)
    url = f"/api/v1/donations/{d['id']}/media"
    bad = w.post(url, files={"file": ("x.txt", b"hi", "text/plain")}, headers=H(w))
    assert bad.status_code == 422
    submit(w, d["id"])
    late = w.post(url, files={"file": ("a.png", b"\x89PNG", "image/png")}, headers=H(w))
    assert late.status_code == 409
