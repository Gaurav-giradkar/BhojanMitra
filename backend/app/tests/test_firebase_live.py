"""Live Firebase tests: real ID tokens from the project's Email/Password provider, verified by FastAPI.

Skipped (and reported as skipped) when the Firebase project/web API key are not configured.
"""

import os
import uuid

import httpx
import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import BACKEND_DIR, get_settings
from app.integrations.firebase import get_firebase_adapter
from app.main import create_app
from app.modules.users.models import User

IDENTITY = "https://identitytoolkit.googleapis.com/v1"
_front = dotenv_values(BACKEND_DIR.parent / "frontend" / ".env")
API_KEY = os.environ.get("VITE_FIREBASE_API_KEY") or _front.get("VITE_FIREBASE_API_KEY") or ""

pytestmark = pytest.mark.skipif(
    not (API_KEY and get_settings().firebase_project_id),
    reason="Firebase web API key / FIREBASE_PROJECT_ID not configured",
)


@pytest.fixture(scope="module")
def firebase_user():
    email = f"bm-test-{uuid.uuid4().hex[:12]}@example.com"
    res = httpx.post(
        f"{IDENTITY}/accounts:signUp?key={API_KEY}",
        json={"email": email, "password": uuid.uuid4().hex, "returnSecureToken": True},
        timeout=20,
    )
    if res.status_code != 200:
        pytest.fail(f"Firebase signUp failed: {res.json().get('error', {}).get('message')}")
    data = res.json()
    yield {"email": email, "uid": data["localId"], "id_token": data["idToken"]}
    httpx.post(f"{IDENTITY}/accounts:delete?key={API_KEY}", json={"idToken": data["idToken"]}, timeout=20)


@pytest.fixture
def live_client():
    get_firebase_adapter.cache_clear()
    with TestClient(create_app()) as c:
        yield c


def test_real_firebase_token_is_verified_and_mapped(firebase_user, live_client, db):
    res = live_client.get("/api/v1/me", headers={"Authorization": f"Bearer {firebase_user['id_token']}"})
    assert res.status_code == 200, res.text
    assert res.json()["data"]["user"]["email"] == firebase_user["email"]
    row = db.scalars(select(User).where(User.firebase_uid == firebase_user["uid"])).one()
    assert str(row.id) == res.json()["data"]["user"]["id"]


def test_tampered_real_token_is_rejected(firebase_user, live_client):
    header, payload, sig = firebase_user["id_token"].split(".")
    tampered = f"{header}.{payload}.{sig[:-4]}AAAA"
    res = live_client.get("/api/v1/me", headers={"Authorization": f"Bearer {tampered}"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "AUTH_INVALID"


def test_token_from_other_project_audience_is_rejected(live_client):
    # A structurally valid JWT not issued for this project must fail audience/signature checks.
    fake = "eyJhbGciOiJSUzI1NiIsImtpZCI6ImFiYyJ9.eyJhdWQiOiJvdGhlciIsInN1YiI6IngifQ.c2ln"
    res = live_client.get("/api/v1/me", headers={"Authorization": f"Bearer {fake}"})
    assert res.status_code == 401
