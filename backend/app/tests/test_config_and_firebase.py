import json

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.integrations.firebase import FirebaseAuthAdapter, FirebaseNotConfiguredError, InvalidIdTokenError


def test_missing_required_settings_fail_fast(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_cors_origins_are_parsed():
    s = Settings(_env_file=None, app_env="test", database_url="x", cors_origins="https://a.test, http://b.test")
    assert s.cors_origin_list == ["https://a.test", "http://b.test"]


def test_unconfigured_firebase_refuses_to_verify():
    adapter = FirebaseAuthAdapter(project_id="")
    assert adapter.status()["status"] == "not_configured"
    with pytest.raises(FirebaseNotConfiguredError):
        adapter.verify_id_token("anything")


def test_configured_firebase_rejects_malformed_token():
    adapter = FirebaseAuthAdapter(project_id="bhojanmitra-test-project")
    assert adapter.status()["status"] == "not_configured"  # project set, Admin credentials missing
    assert adapter.configured
    with pytest.raises(InvalidIdTokenError):
        adapter.verify_id_token("not-a-jwt")


def test_missing_service_account_file_is_reported_without_path(tmp_path):
    missing = tmp_path / "nope.json"
    adapter = FirebaseAuthAdapter(project_id="p", service_account_file=str(missing))
    assert FirebaseAuthAdapter(project_id="p", service_account_json="{bad").status()["status"] == "error"
    wrong = FirebaseAuthAdapter(project_id="p", service_account_json='{"project_id": "other"}')
    assert "different Firebase project" in wrong.status()["detail"]
    status = adapter.status()
    assert status["status"] == "error"
    assert str(missing) not in json.dumps(status)
