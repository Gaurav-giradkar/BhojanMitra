from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.errors import AppError
from app.main import create_app


class _Payload(BaseModel):
    quantity: int


def _app_with_probe_routes():
    app = create_app()

    @app.post("/api/v1/_probe/validate")
    def validate(payload: _Payload) -> dict:
        return {"ok": payload.quantity}

    @app.get("/api/v1/_probe/conflict")
    def conflict() -> dict:
        raise AppError("STATE_CONFLICT", "State changed; refresh required.", 409)

    @app.get("/api/v1/_probe/crash")
    def crash() -> dict:
        raise RuntimeError("internal secret detail")

    return app


def test_validation_errors_are_field_level():
    with TestClient(_app_with_probe_routes()) as c:
        res = c.post("/api/v1/_probe/validate", json={"quantity": "abc"})
    assert res.status_code == 422
    err = res.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    assert err["details"][0]["field"] == "quantity"


def test_app_error_renders_code_and_status():
    with TestClient(_app_with_probe_routes()) as c:
        res = c.get("/api/v1/_probe/conflict")
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "STATE_CONFLICT"


def test_unhandled_errors_hide_internal_details():
    with TestClient(_app_with_probe_routes(), raise_server_exceptions=False) as c:
        res = c.get("/api/v1/_probe/crash")
    assert res.status_code == 500
    assert "secret" not in res.text
    body = res.json()
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert body["meta"]["request_id"] == res.headers["X-Request-Id"]
