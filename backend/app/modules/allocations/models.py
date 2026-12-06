import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.db.base import Base
from app.db.mixins import Timestamps, UUIDPrimaryKey
from app.modules.users.models import _in

REQUEST_STATUSES = ("OPEN", "FULFILLED", "CANCELLED")
WINDOW_STATUSES = ("ACTIVE", "CANCELLED")
ALLOCATION_STATUSES = ("OFFERED", "ACCEPTED", "REJECTED", "WITHDRAWN", "EXPIRED")
RESERVING = ("OFFERED", "ACCEPTED")
COORDINATION_STATUSES = ("CONTACTS_SHARED", "PICKUP_ARRANGED", "HANDED_OVER")
PROVENANCE_STATUSES = ("VERIFIED", "LEGACY_UNRESOLVED")


class NgoFoodRequest(UUIDPrimaryKey, Timestamps, Base):
    """A verified recipient organization's food requirement."""

    __tablename__ = "ngo_food_requests"
    __table_args__ = (
        CheckConstraint(_in("status", REQUEST_STATUSES), name="status"),
        CheckConstraint("quantity_value > 0", name="quantity_positive"),
        Index("ix_ngo_food_requests_org_status", "recipient_organization_id", "status"),
        Index("uq_ngo_food_requests_active_bucket", "recipient_organization_id", "food_category_code", "unit_code",
              unique=True, postgresql_where=text("status = 'OPEN'")),  # fmt: skip
    )
    recipient_organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    food_category_code: Mapped[str] = mapped_column(String(40), ForeignKey("food_categories.code"), nullable=False)
    quantity_value: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_code: Mapped[str] = mapped_column(String(24), ForeignKey("measurement_units.code"), nullable=False)
    required_by: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="OPEN")
    status_reason: Mapped[str | None] = mapped_column(Text)


class ReceivingCapacityWindow(UUIDPrimaryKey, Timestamps, Base):
    """When a recipient can receive food and how much, per unit."""

    __tablename__ = "receiving_capacity_windows"
    __table_args__ = (
        CheckConstraint(_in("status", WINDOW_STATUSES), name="status"),
        CheckConstraint("max_quantity > 0", name="max_positive"),
        CheckConstraint("ends_at > starts_at", name="window_order"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), nullable=False, index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    max_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit_code: Mapped[str] = mapped_column(String(24), ForeignKey("measurement_units.code"), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="ACTIVE")


class Allocation(UUIDPrimaryKey, Timestamps, Base):
    """Admin-authorized offer of part of a donation to one NGO request, within one capacity window."""

    __tablename__ = "allocations"
    __table_args__ = (
        CheckConstraint(_in("status", ALLOCATION_STATUSES), name="status"),
        CheckConstraint("quantity_value > 0", name="quantity_positive"),
        CheckConstraint(_in("provenance_status", PROVENANCE_STATUSES), name="provenance_status"),
        UniqueConstraint("id", "donation_id", name="uq_allocations_id_donation"),
        Index("uq_allocations_live_pair", "donation_id", "request_id", unique=True,
              postgresql_where=text("status IN ('OFFERED', 'ACCEPTED')")),  # fmt: skip
    )
    donation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("donations.id"), nullable=False, index=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("ngo_food_requests.id"), nullable=False, index=True)
    capacity_window_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("receiving_capacity_windows.id"), nullable=False, index=True
    )
    donor_organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), nullable=False)
    recipient_organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False, index=True
    )
    food_category_code: Mapped[str] = mapped_column(String(40), ForeignKey("food_categories.code"), nullable=False)
    unit_code: Mapped[str] = mapped_column(String(24), ForeignKey("measurement_units.code"), nullable=False)
    quantity_value: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="OFFERED")
    authorized_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    authorization_reason: Mapped[str] = mapped_column(Text, nullable=False)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    # LEGACY_UNRESOLVED: pre-provenance allocation whose donation items could not be proven; never guessed.
    provenance_status: Mapped[str] = mapped_column(String(24), nullable=False, default="VERIFIED")


class AllocationItemReservation(UUIDPrimaryKey, Base):
    """Exact donation item and quantity reserved by an allocation; active while the allocation is OFFERED/ACCEPTED."""

    __tablename__ = "allocation_item_reservations"
    __table_args__ = (
        CheckConstraint("quantity_value > 0", name="quantity_positive"),
        UniqueConstraint("allocation_id", "donation_item_id", name="uq_allocation_item_reservations_allocation_item"),
        ForeignKeyConstraint(["allocation_id", "donation_id"], ["allocations.id", "allocations.donation_id"],
                             name="fk_allocation_item_reservations_allocation_donation"),  # fmt: skip
        ForeignKeyConstraint(["donation_item_id", "donation_id"], ["donation_items.id", "donation_items.donation_id"],
                             name="fk_allocation_item_reservations_item_donation"),  # fmt: skip
        Index("ix_allocation_item_reservations_donation_item_id", "donation_item_id"),
        Index("ix_allocation_item_reservations_allocation_id", "allocation_id"),
    )
    allocation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    donation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    donation_item_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    quantity_value: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class FoodCategoryCompatibility(UUIDPrimaryKey, Timestamps, Base):
    """Explicitly configured cross-category pair: donated food of one category may serve a request of another.

    Same-category matches need no row. Unlisted pairs are incompatible. Directional by design.
    """

    __tablename__ = "food_category_compatibilities"
    __table_args__ = (
        CheckConstraint("donation_category_code <> request_category_code", name="distinct_pair"),
        Index("uq_food_category_compatibilities_pair", "donation_category_code", "request_category_code", unique=True),
    )
    donation_category_code: Mapped[str] = mapped_column(String(40), ForeignKey("food_categories.code"), nullable=False)
    request_category_code: Mapped[str] = mapped_column(String(40), ForeignKey("food_categories.code"), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    policy_reference: Mapped[str] = mapped_column(Text, nullable=False)


class AllocationEvent(UUIDPrimaryKey, Base):
    """Append-only decision log for allocations and connections."""

    __tablename__ = "allocation_events"
    allocation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("allocations.id"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class DonorNgoConnection(UUIDPrimaryKey, Timestamps, Base):
    """Created only when an NGO accepts an allocation; unlocks both organizations' contact details."""

    __tablename__ = "donor_ngo_connections"
    __table_args__ = (CheckConstraint(_in("coordination_status", COORDINATION_STATUSES), name="coordination_status"),)
    allocation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("allocations.id"), nullable=False, unique=True)
    donation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("donations.id"), nullable=False)
    donor_organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False, index=True
    )
    recipient_organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False, index=True
    )
    coordination_status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="CONTACTS_SHARED")
