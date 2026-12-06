"""Identity provisioning and the authenticated principal (users, memberships, volunteer, admin grant)."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.modules.audit.models import record_audit
from app.modules.organizations.models import OrganizationMembership
from app.modules.users.models import PlatformAdmin, User
from app.modules.volunteers.models import VolunteerProfile


@dataclass(frozen=True)
class Principal:
    user: User
    memberships: list[OrganizationMembership] = field(default_factory=list)
    volunteer_profile: VolunteerProfile | None = None
    is_platform_admin: bool = False

    def active_memberships(self, organization_type: str | None = None) -> list[OrganizationMembership]:
        """Memberships that grant operational rights: active membership in a VERIFIED + ACTIVE organization."""
        return [
            m
            for m in self.memberships
            if m.status == "ACTIVE"
            and m.organization.verification_status == "VERIFIED"
            and m.organization.operational_status == "ACTIVE"
            and (organization_type is None or m.organization.organization_type == organization_type)
        ]

    def capabilities(self) -> dict[str, bool]:
        """API_SPECIFICATION.md §3.3 role model; the frontend route guards use these exact values."""
        return {
            "donor": bool(self.active_memberships("DONOR")),
            "ngo": bool(self.active_memberships("RECIPIENT")),
            "volunteer": self.volunteer_profile is not None
            and self.volunteer_profile.verification_status == "ACTIVE",
            "admin": self.is_platform_admin,
        }


def _display_name(claims: dict[str, Any]) -> str:
    name = (claims.get("name") or "").strip()
    if name:
        return name[:160]
    email = claims.get("email") or ""
    return (email.split("@")[0] or "BhojanMitra user")[:160]


def provision_user(db: Session, claims: dict[str, Any]) -> User:
    """Maps a verified Firebase identity to exactly one local user row (race-safe, idempotent)."""
    uid = claims["uid"]
    inserted_id = db.execute(
        insert(User)
        .values(firebase_uid=uid, email=claims.get("email"), display_name=_display_name(claims), status="ACTIVE")
        .on_conflict_do_nothing(index_elements=["firebase_uid"])
        .returning(User.id)
    ).scalar()
    if inserted_id is not None:
        record_audit(
            db,
            action="USER_PROVISIONED",
            entity_type="user",
            entity_id=inserted_id,
            actor_user_id=inserted_id,
            actor_type="USER",
            after={"sign_in_provider": (claims.get("firebase") or {}).get("sign_in_provider")},
        )
    db.commit()
    return db.scalars(select(User).where(User.firebase_uid == uid)).one()


def load_principal(db: Session, user: User) -> Principal:
    memberships = list(
        db.scalars(select(OrganizationMembership).where(OrganizationMembership.user_id == user.id)).unique()
    )
    volunteer = db.scalars(select(VolunteerProfile).where(VolunteerProfile.user_id == user.id)).first()
    admin = db.scalars(
        select(PlatformAdmin).where(PlatformAdmin.user_id == user.id, PlatformAdmin.status == "ACTIVE")
    ).first()
    return Principal(user, memberships, volunteer, admin is not None)


def touch_last_login(db: Session, user: User) -> None:
    user.last_login_at = datetime.now(UTC)
    db.commit()


def resolve_active_membership(
    principal: Principal, organization_id: uuid.UUID, organization_type: str
) -> OrganizationMembership | None:
    """X-Active-Organization-Id is context only; it is honoured only for an operational membership."""
    return next(
        (m for m in principal.active_memberships(organization_type) if m.organization_id == organization_id),
        None,
    )
