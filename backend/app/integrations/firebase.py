"""Firebase Authentication adapter. Verifies ID tokens server-side; holds no application roles."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import firebase_admin
from firebase_admin import auth, credentials

from app.core.config import get_settings

APP_NAME = "bhojanmitra"
CLOCK_SKEW_SECONDS = 10


class FirebaseNotConfiguredError(RuntimeError):
    pass


class FirebaseUnavailableError(RuntimeError):
    pass


class InvalidIdTokenError(ValueError):
    pass


class FirebaseAuthAdapter:
    def __init__(self, project_id: str, service_account_json: str = "", service_account_file: str = "") -> None:
        self.project_id = project_id.strip()
        self._sa_json = service_account_json.strip()
        self._sa_file = service_account_file.strip()
        self._app: firebase_admin.App | None = None
        self._init_error: str | None = None
        self.has_admin_credentials = False
        if self.project_id:
            self._initialise()

    def _load_credential(self) -> credentials.Certificate | None:
        if self._sa_json:
            info = json.loads(self._sa_json)
        elif self._sa_file:
            if not Path(self._sa_file).is_file():
                raise FileNotFoundError("Service account file not found")
            info = json.loads(Path(self._sa_file).read_text())
        else:
            return None
        if info.get("project_id") != self.project_id:
            raise ValueError("Service account belongs to a different Firebase project")
        return credentials.Certificate(info)

    def _initialise(self) -> None:
        try:
            cred = self._load_credential()
            self._app = firebase_admin.initialize_app(
                credential=cred, options={"projectId": self.project_id}, name=f"{APP_NAME}-{id(self)}"
            )
            self.has_admin_credentials = cred is not None
        except json.JSONDecodeError:
            self._init_error = "invalid service account JSON"
        except (ValueError, FileNotFoundError) as exc:
            self._init_error = str(exc)
        except Exception as exc:  # noqa: BLE001
            self._init_error = type(exc).__name__

    @property
    def configured(self) -> bool:
        return self._app is not None

    def status(self) -> dict[str, str]:
        if not self.project_id:
            return {"status": "not_configured", "detail": "FIREBASE_PROJECT_ID is not set"}
        if self._init_error:
            return {"status": "error", "detail": f"Firebase initialisation failed ({self._init_error})"}
        if not self.has_admin_credentials:
            return {
                "status": "not_configured",
                "detail": "Admin SDK service account is not set (revocation/disabled-user checks unavailable)",
                "project_id": self.project_id,
            }
        return {"status": "ok", "project_id": self.project_id}

    def verify_id_token(self, id_token: str) -> dict[str, Any]:
        """Verifies signature, issuer, audience and expiry; with Admin credentials also revocation/disabled."""
        if self._app is None:
            raise FirebaseNotConfiguredError("Firebase Authentication is not configured")
        try:
            return auth.verify_id_token(
                id_token,
                app=self._app,
                check_revoked=self.has_admin_credentials,
                clock_skew_seconds=CLOCK_SKEW_SECONDS,
            )
        except auth.CertificateFetchError as exc:
            raise FirebaseUnavailableError("Could not fetch Firebase signing keys") from exc
        except (
            ValueError,
            auth.InvalidIdTokenError,
            auth.UserDisabledError,
            auth.RevokedIdTokenError,
        ) as exc:
            raise InvalidIdTokenError("Invalid or expired identity token") from exc

    def delete_user(self, uid: str) -> None:
        """Admin operation used by test cleanup; requires service-account credentials."""
        auth.delete_user(uid, app=self._app)


@lru_cache
def get_firebase_adapter() -> FirebaseAuthAdapter:
    s = get_settings()
    return FirebaseAuthAdapter(
        s.firebase_project_id, s.firebase_service_account_json, s.firebase_service_account_file
    )
