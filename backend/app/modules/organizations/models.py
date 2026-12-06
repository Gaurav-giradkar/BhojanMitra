import uuid
from datetime import datetime

from geoalchemy2 import Geography
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.db.base import Base
from app.db.mixins import Timestamps, UUIDPrimaryKey
from app.modules.users.models import _in

ORG_TYPES = ("DONOR", "RECIPIENT")
VERIFICATION_STATUSES = ("PENDING_VERIFICATION", "VERIFIED", "REJECTED", "SUSPENDED")
OPERATIONAL_STATUSES = ("ACTIVE", "INACTIVE", "SUSPENDED")
MEMBERSHIP_ROLES = ("OWNER", "MANAGER", "STAFF")
MEMBERSHIP_STATUSES = ("INVITED", "ACTIVE", "REVOKED")


class Organization(UUIDPrimaryKey, Timestamps, Base):
    """DATABASE_SCHEMA.md §5.2. Onboarding endpoints arrive in the organization milestone."""

    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint(_in("organization_type", ORG_TYPES), name="organization_type"),
        CheckConstraint(_in("verification_status", VERIFICATION_STATUSES), name="verification_status"),
        CheckConstraint(_in("operational_status", OPERATIONAL_STATUSES), name="operational_status"),
        Index("ix_organizations_status", "verification_status", "operational_status"),
    )

    organization_type: Mapped[str] = mapped_column(String(20), nullable=False)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    registration_reference: Mapped[str | None] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(32))
    address_line1: Mapped[str] = mapped_column(String(200), nullable=False)
    address_line2: Mapped[str | None] = mapped_column(String(200))
    locality: Mapped[str | None] = mapped_column(String(120))
    city: Mapped[str] = mapped_column(String(120), nullable=False)
    region: Mapped[str] = mapped_column(String(120), nullable=False)
    postal_code: Mapped[str | None] = mapped_column(String(20))
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    location = mapped_column(Geography(geometry_type="POINT", srid=4326, spatial_index=True), nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default="PENDING_VERIFICATION"
    )
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    operational_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="INACTIVE")
    # Set only when an organization member edits the profile; used to derive "information provided".
    member_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrganizationMembership(UUIDPrimaryKey, Timestamps, Base):
    """DATABASE_SCHEMA.md §5.3 — organization-scoped role; never grants platform Admin."""

    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_organization_memberships_org_user"),
        CheckConstraint(_in("membership_role", MEMBERSHIP_ROLES), name="membership_role"),
        CheckConstraint(_in("status", MEMBERSHIP_STATUSES), name="status"),
        Index(
            "uq_organization_memberships_one_active_owner",
            "organization_id",
            unique=True,
            postgresql_where=text("membership_role = 'OWNER' AND status = 'ACTIVE'"),
        ),
        Index("ix_organization_memberships_user", "user_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    membership_role: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))

    organization: Mapped[Organization] = relationship(lazy="joined")


DECISIONS = ("APPROVE", "REJECT", "REQUEST_INFORMATION", "SUSPEND", "REINSTATE")


class OrganizationVerificationEvent(Base):
    """DATABASE_SCHEMA.md §5.5 — append-only decision history (UPDATE/DELETE blocked by trigger)."""

    __tablename__ = "organization_verification_events"
    __table_args__ = (
        CheckConstraint(_in("decision", DECISIONS), name="decision"),
        Index("ix_org_verification_events_org", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    reference_ids: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    actor_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
