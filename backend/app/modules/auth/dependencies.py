"""Shared FastAPI auth dependencies. Every protected endpoint must use these (USER_ROLES.md §4)."""

import uuid
from typing import Any

from fastapi import Depends, Header
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db
from app.integrations.firebase import (
    FirebaseAuthAdapter,
    FirebaseNotConfiguredError,
    FirebaseUnavailableError,
    InvalidIdTokenError,
    get_firebase_adapter,
)
from app.modules.auth.service import Principal, load_principal, provision_user, resolve_active_membership
from app.modules.organizations.models import OrganizationMembership

_bearer = HTTPBearer(auto_error=False)


def get_verified_claims(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    adapter: FirebaseAuthAdapter = Depends(get_firebase_adapter),
) -> dict[str, Any]:
    if creds is None or creds.scheme.lower() != "bearer" or not creds.credentials:
        raise AppError("AUTH_REQUIRED", "Authentication is required.", 401)
    try:
        return adapter.verify_id_token(creds.credentials)
    except InvalidIdTokenError as exc:
        raise AppError("AUTH_INVALID", "The identity token is invalid or expired.", 401) from exc
    except (FirebaseNotConfiguredError, FirebaseUnavailableError) as exc:
        raise AppError("DEPENDENCY_UNAVAILABLE", "Authentication service is unavailable.", 503) from exc


def get_current_principal(
    claims: dict[str, Any] = Depends(get_verified_claims), db: Session = Depends(get_db)
) -> Principal:
    user = provision_user(db, claims)
    if user.status != "ACTIVE":
        raise AppError("FORBIDDEN", "This account is suspended or deactivated.", 403)
    return load_principal(db, user)


def require_admin(principal: Principal = Depends(get_current_principal)) -> Principal:
    if not principal.is_platform_admin:
        raise AppError("FORBIDDEN", "Platform administrator access is required.", 403)
    return principal


def active_organization(organization_type: str):  # type: ignore[no-untyped-def]
    """Dependency factory validating X-Active-Organization-Id against an operational membership."""

    def _dep(
        principal: Principal = Depends(get_current_principal),
        x_active_organization_id: uuid.UUID | None = Header(default=None),
    ) -> OrganizationMembership:
        if x_active_organization_id is None:
            raise AppError("VALIDATION_ERROR", "X-Active-Organization-Id header is required.", 400)
        membership = resolve_active_membership(principal, x_active_organization_id, organization_type)
        if membership is None:
            raise AppError("FORBIDDEN", "No active membership in a verified organization of this type.", 403)
        return membership

    return _dep
