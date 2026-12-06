import uuid

from app.db.readiness import alembic_head
from app.integrations import firebase as firebase_module
from app.integrations.firebase import FirebaseAuthAdapter


def test_health_returns_standard_envelope(client):
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["data"]["status"] == "ok"
    assert body["meta"]["request_id"] == res.headers["X-Request-Id"]


def test_request_id_is_echoed_when_valid_and_replaced_when_invalid(client):
    rid = str(uuid.uuid4())
    assert client.get("/api/v1/health", headers={"X-Request-Id": rid}).headers["X-Request-Id"] == rid
    replaced = client.get("/api/v1/health", headers={"X-Request-Id": "not-a-uuid"}).headers["X-Request-Id"]
    assert replaced != "not-a-uuid"
    uuid.UUID(replaced)


def test_ready_reports_real_database_postgis_and_migrations(client):
    res = client.get("/api/v1/ready")
    checks = res.json()["data"]["checks"]
    assert checks["database"]["status"] == "ok"
    assert checks["postgis"]["status"] == "ok"
    assert checks["migrations"] == {"status": "ok", "revision": alembic_head()}


def test_ready_is_not_ready_while_firebase_is_unconfigured(client, monkeypatch):
    monkeypatch.setattr("app.api.v1.system.get_firebase_adapter", lambda: FirebaseAuthAdapter(project_id=""))
    res = client.get("/api/v1/ready")
    assert res.status_code == 503
    data = res.json()["data"]
    assert data["status"] == "not_ready"
    assert data["checks"]["firebase_auth"]["status"] == "not_configured"


def test_ready_is_ready_when_all_dependencies_are_ok(client, monkeypatch):
    adapter = FirebaseAuthAdapter(project_id="bhojanmitra-test-project")
    adapter.has_admin_credentials = True  # status() only; no token verification in this test
    monkeypatch.setattr("app.api.v1.system.get_firebase_adapter", lambda: adapter)
    res = client.get("/api/v1/ready")
    assert res.status_code == 200
    assert res.json()["data"]["status"] == "ready"
    assert firebase_module  # module import sanity


def test_ready_never_leaks_connection_secrets(client):
    text = client.get("/api/v1/ready").text.lower()
    assert "postgresql" not in text
    assert "password" not in text


def test_unknown_route_uses_error_envelope(client):
    res = client.get("/api/v1/does-not-exist")
    assert res.status_code == 404
    body = res.json()
    assert body["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert body["meta"]["request_id"]


def test_openapi_is_served_under_versioned_prefix(client):
    assert client.get("/api/v1/openapi.json").status_code == 200
