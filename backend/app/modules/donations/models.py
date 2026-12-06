import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from geoalchemy2 import Geography
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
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

DONATION_STATUSES = (
    "DRAFT",
    "PENDING_ELIGIBILITY",
    "UNDER_REVIEW",
    "AVAILABLE",
    "PARTIALLY_ALLOCATED",
    "ALLOCATED",
    "PICKUP_IN_PROGRESS",
    "PARTIALLY_COLLECTED",
    "COLLECTED",
    "DELIVERY_IN_PROGRESS",
    "PARTIALLY_DELIVERED",
    "DELIVERED",
    "CLOSED",
    "REJECTED",
    "EXPIRED",
    "CANCELLED",
    "EXCEPTION",
)
ELIGIBILITY_RESULTS = ("PENDING", "PASS", "REVIEW_REQUIRED", "FAIL")
REVIEW_STATUSES = ("NOT_REQUIRED", "PENDING", "APPROVED", "REJECTED", "INFO_REQUESTED")
REVIEW_DECISIONS = ("APPROVE", "REJECT", "REQUEST_INFORMATION")
POLICY_STATUSES = ("DRAFT", "PUBLISHED", "RETIRED")
MEDIA_PURPOSES = ("DONATION_IMAGE", "ORG_VERIFICATION", "INCIDENT_EVIDENCE", "OTHER")


def _now_col() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class FoodCategory(Base):
    """DATABASE_SCHEMA.md §4.1 — admin-controlled; a category is never a food-safety approval."""

    __tablename__ = "food_categories"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = _now_col()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class MeasurementUnit(Base):
    """DATABASE_SCHEMA.md §4.2 — units are never interchangeable without an approved conversion."""

    __tablename__ = "measurement_units"
    code: Mapped[str] = mapped_column(String(24), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(60), nullable=False)
    dimension: Mapped[str] = mapped_column(String(24), nullable=False)
    decimal_places: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class EligibilityPolicy(UUIDPrimaryKey, Timestamps, Base):
    """Versioned, admin-entered ruleset. Only a PUBLISHED version is evaluated; published rules are immutable."""

    __tablename__ = "eligibility_policies"
    __table_args__ = (
        CheckConstraint(_in("status", POLICY_STATUSES), name="status"),
        Index("uq_eligibility_policies_one_published", "status", unique=True, postgresql_where=text("status = 'PUBLISHED'")),
    )
    version: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="DRAFT")
    rules: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    notes: Mapped[str | None] = mapped_column(Text)
    approved_by_name: Mapped[str | None] = mapped_column(String(200))
    approval_reference: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    published_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Donation(UUIDPrimaryKey, Timestamps, Base):
    """DATABASE_SCHEMA.md §7.1. Status changes only through service actions (no generic status patch)."""

    __tablename__ = "donations"
    __table_args__ = (
        CheckConstraint(_in("status", DONATION_STATUSES), name="status"),
        CheckConstraint("available_until > available_from", name="availability_window"),
        Index("ix_donations_donor_status", "donor_organization_id", "status", "created_at"),
    )
    reference: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        unique=True,
        server_default=text("'DN-' || lpad(nextval('donation_reference_seq')::text, 6, '0')"),
    )
    donor_organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="DRAFT")
    pickup_address_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    pickup_location = mapped_column(Geography(geometry_type="POINT", srid=4326, spatial_index=True), nullable=True)
    available_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    available_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    donor_notes: Mapped[str | None] = mapped_column(Text)
    # Donor-confirmed declaration codes of the policy version they were shown: {"policy_version", "codes"}.
    declarations: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    items: Mapped[list["DonationItem"]] = relationship(order_by="DonationItem.position", lazy="selectin")


class DonationItem(UUIDPrimaryKey, Timestamps, Base):
    """DATABASE_SCHEMA.md §7.2."""

    __tablename__ = "donation_items"
    __table_args__ = (
        CheckConstraint("quantity_value > 0", name="quantity_positive"),
        UniqueConstraint("id", "donation_id", name="uq_donation_items_id_donation"),
    )
    donation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("donations.id"), nullable=False, index=True)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    food_category_code: Mapped[str] = mapped_column(String(40), ForeignKey("food_categories.code"), nullable=False)
    food_description: Mapped[str] = mapped_column(String(500), nullable=False)
    quantity_value: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_code: Mapped[str] = mapped_column(String(24), ForeignKey("measurement_units.code"), nullable=False)
    prepared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    declared_use_by_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handling_notes: Mapped[str | None] = mapped_column(Text)


class FoodEligibilityCheck(UUIDPrimaryKey, Base):
    """DATABASE_SCHEMA.md §7.3 — one immutable evaluation per submission / information response."""

    __tablename__ = "food_eligibility_checks"
    __table_args__ = (
        CheckConstraint(_in("overall_result", ELIGIBILITY_RESULTS), name="overall_result"),
        CheckConstraint(_in("review_status", REVIEW_STATUSES), name="review_status"),
        Index("ix_eligibility_checks_donation", "donation_id", "created_at"),
    )
    donation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("donations.id"), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    overall_result: Mapped[str] = mapped_column(String(20), nullable=False)
    submitted_facts_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    review_reason: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now_col()

    rule_results: Mapped[list["EligibilityRuleResult"]] = relationship(lazy="selectin")


class EligibilityRuleResult(UUIDPrimaryKey, Base):
    """DATABASE_SCHEMA.md §7.4 — append-only."""

    __tablename__ = "eligibility_rule_results"
    __table_args__ = (CheckConstraint(_in("result", ("PASS", "REVIEW_REQUIRED", "FAIL")), name="result"),)
    eligibility_check_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("food_eligibility_checks.id"), nullable=False, index=True
    )
    rule_code: Mapped[str] = mapped_column(String(60), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(40), nullable=False)
    result: Mapped[str] = mapped_column(String(20), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(60), nullable=False)
    safe_message: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_reference: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _now_col()


class EligibilityReviewEvent(UUIDPrimaryKey, Base):
    """DATABASE_SCHEMA.md §7.5 — append-only admin decisions."""

    __tablename__ = "eligibility_review_events"
    __table_args__ = (CheckConstraint(_in("decision", REVIEW_DECISIONS), name="decision"),)
    eligibility_check_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("food_eligibility_checks.id"), nullable=False, index=True
    )
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    requested_information: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    reviewed_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = _now_col()


class DonationEvent(UUIDPrimaryKey, Base):
    """Append-only donation timeline (status transitions and donor/admin actions)."""

    __tablename__ = "donation_events"
    __table_args__ = (Index("ix_donation_events_donation", "donation_id", "created_at"),)
    donation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("donations.id"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str | None] = mapped_column(String(32))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _now_col()


class MediaAsset(UUIDPrimaryKey, Base):
    """DATABASE_SCHEMA.md §13.3 — metadata only; binaries live in private object storage."""

    __tablename__ = "media_assets"
    __table_args__ = (
        CheckConstraint(_in("purpose", MEDIA_PURPOSES), name="purpose"),
        CheckConstraint("file_size_bytes > 0", name="file_size_positive"),
    )
    owner_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("organizations.id"))
    donation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("donations.id"), index=True)
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    provider_asset_id: Mapped[str] = mapped_column(String(255), nullable=False)
    secure_url: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str] = mapped_column(String(80), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = _now_col()
