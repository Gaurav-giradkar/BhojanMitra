# Public-URL regression tests for BhojanMitra Milestone 1 (system endpoints, envelopes, CORS)
import os
import uuid

import pytest
import requests


def _base():
    url = os.environ.get("REACT_APP_BACKEND_URL")
    if not url:
        with open("/app/frontend/.env") as f:
            for line in f:
                if line.startswith("REACT_APP_BACKEND_URL="):
                    url = line.split("=", 1)[1].strip()
    return url.rstrip("/")


BASE = _base()
API = f"{BASE}/api/v1"


@pytest.fixture
def s():
    return requests.Session()


# Health / liveness
def test_health(s):
    r = s.get(f"{API}/health", timeout=20)
    assert r.status_code == 200
    j = r.json()
    assert j["data"] == {"status": "ok", "service": "bhojanmitra-api", "version": "0.1.0"}
    rid = r.headers.get("X-Request-Id")
    assert rid and str(uuid.UUID(rid)) == rid
    assert j["meta"]["request_id"] == rid


# Request id echo/replace
def test_request_id_echo(s):
    rid = str(uuid.uuid4())
    r = s.get(f"{API}/health", headers={"X-Request-Id": rid}, timeout=20)
    assert r.headers["X-Request-Id"] == rid
    assert r.json()["meta"]["request_id"] == rid


def test_request_id_invalid_replaced(s):
    r = s.get(f"{API}/health", headers={"X-Request-Id": "not-a-uuid<script>"}, timeout=20)
    rid = r.headers["X-Request-Id"]
    assert rid != "not-a-uuid<script>"
    uuid.UUID(rid)
    assert r.json()["meta"]["request_id"] == rid


# Readiness
def test_ready_all_dependencies(s):
    # Firebase is configured since the auth milestone, so readiness is now 200.
    r = s.get(f"{API}/ready", timeout=20)
    assert r.status_code == 200
    j = r.json()
    d = j["data"]
    assert d["status"] == "ready"
    c = d["checks"]
    assert c["database"]["status"] == "ok"
    assert c["postgis"] == {"status": "ok", "version": "3.3.2"}
    assert c["migrations"]["status"] == "ok"
    assert c["firebase_auth"] == {"status": "ok", "project_id": "bhojanmitra-4b958"}
    assert j["meta"]["request_id"] == r.headers["X-Request-Id"]
    text = r.text.lower()
    for leak in ("postgresql", "password", "127.0.0.1", "5432", "bhojanmitra:"):
        assert leak not in text


# Error envelopes
def test_unknown_route_404(s):
    r = s.get(f"{API}/nope", timeout=20)
    assert r.status_code == 404
    j = r.json()
    assert j["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert isinstance(j["error"]["message"], str)
    assert j["error"]["details"] == []
    assert j["meta"]["request_id"] == r.headers["X-Request-Id"]


def test_method_not_allowed(s):
    r = s.post(f"{API}/health", timeout=20)
    assert r.status_code == 405
    assert "error" in r.json()


# OpenAPI / docs
def test_openapi(s):
    r = s.get(f"{API}/openapi.json", timeout=20)
    assert r.status_code == 200
    paths = r.json()["paths"]
    assert "/api/v1/health" in paths and "/api/v1/ready" in paths


def test_docs(s):
    r = s.get(f"{API}/docs", timeout=20)
    assert r.status_code == 200
    assert "swagger" in r.text.lower()


# CORS
def test_cors_preflight(s):
    r = s.options(
        f"{API}/health",
        headers={
            "Origin": BASE,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,idempotency-key,x-active-organization-id,content-type",
        },
        timeout=20,
    )
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == BASE
    allowed = r.headers.get("access-control-allow-headers", "").lower()
    for h in ("authorization", "idempotency-key", "x-active-organization-id"):
        assert h in allowed


def test_cors_disallowed_origin(s):
    r = s.options(
        f"{API}/health",
        headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"},
        timeout=20,
    )
    assert r.headers.get("access-control-allow-origin") != "https://evil.example.com"


def test_cors_expose_request_id(s):
    r = s.get(f"{API}/health", headers={"Origin": BASE}, timeout=20)
    assert "x-request-id" in r.headers.get("access-control-expose-headers", "").lower()
