# Public-URL regression tests for Firebase auth + /api/v1/me (iteration 2)
import os
import pathlib
import uuid

import pytest
import requests


def _env(key):
    for line in pathlib.Path("/app/frontend/.env").read_text().splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return os.environ.get(key)


BASE_URL = _env("REACT_APP_BACKEND_URL").rstrip("/")
API_KEY = _env("VITE_FIREBASE_API_KEY")
IDT = "https://identitytoolkit.googleapis.com/v1/accounts"
USER = ("qa.user1@bhojanmitra-test.com", "QaUser1-Bm2026!")
ADMIN = ("qa.admin1@bhojanmitra-test.com", "QaAdmin1-Bm2026!")


def sign_in(email, pw):
    r = requests.post(f"{IDT}:signInWithPassword?key={API_KEY}",
                      json={"email": email, "password": pw, "returnSecureToken": True}, timeout=20)
    assert r.status_code == 200, r.json().get("error", {}).get("message")
    return r.json()


@pytest.fixture(scope="module")
def user_token():
    return sign_in(*USER)["idToken"]


@pytest.fixture(scope="module")
def admin_token():
    return sign_in(*ADMIN)["idToken"]


def h(t):
    return {"Authorization": f"Bearer {t}"}


# Readiness
def test_ready():
    r = requests.get(f"{BASE_URL}/api/v1/ready", timeout=20)
    assert r.status_code == 200
    body = r.text
    assert "ready" in body and "revision" in body
    print(r.json())


# Auth errors
def test_me_no_auth():
    r = requests.get(f"{BASE_URL}/api/v1/me", timeout=20)
    assert r.status_code == 401
    assert "AUTH_REQUIRED" in r.text


def test_me_garbage_token():
    r = requests.get(f"{BASE_URL}/api/v1/me", headers=h("garbage"), timeout=20)
    assert r.status_code == 401
    assert "AUTH_INVALID" in r.text


def test_me_basic_scheme():
    r = requests.get(f"{BASE_URL}/api/v1/me", headers={"Authorization": "Basic abc"}, timeout=20)
    assert r.status_code == 401


# /me happy paths
def test_me_user(user_token):
    r = requests.get(f"{BASE_URL}/api/v1/me", headers=h(user_token), timeout=20)
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["user"]["email"] == USER[0]
    uuid.UUID(d["user"]["id"])
    assert isinstance(d["memberships"], list)  # qa.user1 may own pending orgs since the onboarding milestone
    assert d["capabilities"]["admin"] is False
    assert d["is_platform_admin"] is False
    assert d["user"]["last_login_at"]


def test_me_admin(admin_token):
    r = requests.get(f"{BASE_URL}/api/v1/me", headers=h(admin_token), timeout=20)
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["capabilities"]["admin"] is True and d["capabilities"]["donor"] is False
    assert d["is_platform_admin"] is True


def test_me_stable_id(user_token):
    a = requests.get(f"{BASE_URL}/api/v1/me", headers=h(user_token), timeout=20).json()["data"]["user"]["id"]
    b = requests.get(f"{BASE_URL}/api/v1/me", headers=h(user_token), timeout=20).json()["data"]["user"]["id"]
    assert a == b


# PATCH /me
def test_patch_display_name_persist(user_token):
    orig = requests.get(f"{BASE_URL}/api/v1/me", headers=h(user_token), timeout=20).json()["data"]["user"]["display_name"]
    r = requests.patch(f"{BASE_URL}/api/v1/me", headers=h(user_token), json={"display_name": "TEST_QA User"}, timeout=20)
    assert r.status_code == 200
    assert r.json()["data"]["user"]["display_name"] == "TEST_QA User"
    g = requests.get(f"{BASE_URL}/api/v1/me", headers=h(user_token), timeout=20).json()["data"]["user"]
    assert g["display_name"] == "TEST_QA User"
    # restore
    requests.patch(f"{BASE_URL}/api/v1/me", headers=h(user_token), json={"display_name": orig}, timeout=20)


@pytest.mark.parametrize("payload", [{"status": "SUSPENDED"}, {"is_platform_admin": True},
                                     {"email": "x@y.com"}, {"display_name": ""}, {"phone": "abc"}])
def test_patch_forbidden_fields(user_token, payload):
    r = requests.patch(f"{BASE_URL}/api/v1/me", headers=h(user_token), json=payload, timeout=20)
    assert r.status_code == 422, r.text


def test_patch_whitespace_display_name(user_token):
    # Observational: whitespace-only name passes min_length then gets stripped to ''
    orig = requests.get(f"{BASE_URL}/api/v1/me", headers=h(user_token), timeout=20).json()["data"]["user"]["display_name"]
    r = requests.patch(f"{BASE_URL}/api/v1/me", headers=h(user_token), json={"display_name": "   "}, timeout=20)
    stored = r.json().get("data", {}).get("user", {}).get("display_name") if r.status_code == 200 else None
    requests.patch(f"{BASE_URL}/api/v1/me", headers=h(user_token), json={"display_name": orig}, timeout=20)
    assert r.status_code == 422 or stored, f"whitespace display_name accepted and stored as {stored!r}"


def test_patch_no_auth():
    r = requests.patch(f"{BASE_URL}/api/v1/me", json={"display_name": "x"}, timeout=20)
    assert r.status_code == 401


# New account provisioning (cleanup via accounts:delete)
def test_signup_provisions_new_user():
    email = f"test_{uuid.uuid4().hex[:10]}@bhojanmitra-test.com"
    r = requests.post(f"{IDT}:signUp?key={API_KEY}",
                      json={"email": email, "password": "TestPw-123456", "returnSecureToken": True}, timeout=20)
    assert r.status_code == 200
    tok = r.json()["idToken"]
    try:
        m = requests.get(f"{BASE_URL}/api/v1/me", headers=h(tok), timeout=20)
        assert m.status_code == 200
        d = m.json()["data"]
        assert d["user"]["email"] == email
        assert d["user"]["display_name"] == email.split("@")[0]
        assert not any(d["capabilities"].values())
    finally:
        requests.post(f"{IDT}:delete?key={API_KEY}", json={"idToken": tok}, timeout=20)
