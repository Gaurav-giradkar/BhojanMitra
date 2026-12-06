# Same-origin Firebase auth proxy (/__/auth/*) + /api/v1/me token validation (iteration 6)
import pathlib
import re

import pytest
import requests


def _env(key):
    for line in pathlib.Path("/app/frontend/.env").read_text().splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


BASE_URL = _env("REACT_APP_BACKEND_URL").rstrip("/")
API_KEY = _env("VITE_FIREBASE_API_KEY")
FB = f"https://{_env('VITE_FIREBASE_PROJECT_ID')}.firebaseapp.com"
MULTI = ("qa.multi1@bhojanmitra-test.com", "QaMulti1-Bm2026!")
CF = re.compile(r"<script>\(function\(\)\{function c\(\).*?</script>", re.S)  # Cloudflare edge injection


# Proxy transparency
@pytest.mark.parametrize("path,ctype", [
    ("handler", "text/html"), ("handler.js", "javascript"),
    ("iframe", "text/html"), ("iframe.js", "javascript"),
])
def test_auth_proxy_matches_firebase(path, ctype):
    a = requests.get(f"{BASE_URL}/__/auth/{path}", timeout=30)
    b = requests.get(f"{FB}/__/auth/{path}", timeout=30)
    assert a.status_code == 200 and b.status_code == 200
    assert ctype in a.headers["content-type"]
    assert CF.sub("", a.text) == CF.sub("", b.text)


# Token validation
@pytest.fixture(scope="module")
def multi_token():
    r = requests.post(f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={API_KEY}",
                      json={"email": MULTI[0], "password": MULTI[1], "returnSecureToken": True}, timeout=20)
    assert r.status_code == 200
    return r.json()["idToken"]


def test_me_with_firebase_token(multi_token):
    r = requests.get(f"{BASE_URL}/api/v1/me", headers={"Authorization": f"Bearer {multi_token}"}, timeout=20)
    assert r.status_code == 200
    assert r.json()["data"]["user"]["email"] == MULTI[0]


def test_me_unauthenticated():
    assert requests.get(f"{BASE_URL}/api/v1/me", timeout=20).status_code == 401


def test_me_invalid_token():
    r = requests.get(f"{BASE_URL}/api/v1/me", headers={"Authorization": "Bearer not.a.token"}, timeout=20)
    assert r.status_code == 401
