# Shared helpers for iteration-2 live E2E tests (real Firebase tokens, public URL)
import pathlib
import requests


def _env(key):
    for line in pathlib.Path("/app/frontend/.env").read_text().splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")


BASE = _env("REACT_APP_BACKEND_URL").rstrip("/")
API = BASE + "/api/v1"
KEY = _env("VITE_FIREBASE_API_KEY")
IDT = "https://identitytoolkit.googleapis.com/v1/accounts"
USER = ("qa.user1@bhojanmitra-test.com", "QaUser1-Bm2026!")
ADMIN = ("qa.admin1@bhojanmitra-test.com", "QaAdmin1-Bm2026!")


def sign_in(email, pw):
    r = requests.post(f"{IDT}:signInWithPassword?key={KEY}",
                      json={"email": email, "password": pw, "returnSecureToken": True}, timeout=20)
    r.raise_for_status()
    return r.json()["idToken"]


def sign_up(email, pw):
    r = requests.post(f"{IDT}:signUp?key={KEY}",
                      json={"email": email, "password": pw, "returnSecureToken": True}, timeout=20)
    r.raise_for_status()
    return r.json()["idToken"]


def delete_user(token):
    return requests.post(f"{IDT}:delete?key={KEY}", json={"idToken": token}, timeout=20).status_code


def h(t, org=None):
    d = {"Authorization": f"Bearer {t}"}
    if org:
        d["X-Active-Organization-Id"] = org
    return d
