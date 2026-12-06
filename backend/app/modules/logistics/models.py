import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.db.base import Base
from app.db.mixins import Timestamps, UUIDPrimaryKey
from app.modules.users.models import _in

TASK_STATUSES = ("UNASSIGNED", "ASSIGNED", "ACCEPTED", "PICKED_UP", "IN_TRANSIT", "DELIVERED", "HANDOVER_VERIFIED",
                 "RECEIVED", "CANCELLED")  # fmt: skip
LOT_STATUSES = ("USABLE", "QUARANTINED")
MOVEMENT_TYPES = ("RECEIPT", "DISTRIBUTED", "DISPOSED")
DISTRIBUTION_STATUSES = ("RESERVED", "CONFIRMED", "CANCELLED")
INCIDENT_TYPES = ("FOOD_QUALITY", "SPOILAGE", "QUANTITY_DISCREPANCY", "MISSED_PICKUP", "DELIVERY_ISSUE")
INCIDENT_SEVERITIES = ("LOW", "HIGH", "CRITICAL")
INCIDENT_STATUSES = ("OPEN", "INVESTIGATING", "RESOLVED")
_QTY = Numeric(14, 3)


class PickupTask(UUIDPrimaryKey, Timestamps, Base):
    """One pickup/delivery task per accepted allocation."""

    __tablename__ = "pickup_tasks"
    __table_args__ = (CheckConstraint(_in("status", TASK_STATUSES), name="status"),)
    allocation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("allocations.id"), nullable=False, unique=True)
    donor_organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), nullable=False)
    recipient_organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id"), nullable=False, index=True
    )
    volunteer_profile_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("volunteer_profiles.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="UNASSIGNED")
    picked_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TaskEvent(UUIDPrimaryKey, Base):
    """Append-only delivery timeline / decision log."""

    __tablename__ = "task_events"
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("pickup_tasks.id"), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str | None] = mapped_column(String(20))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class HandoverOtp(UUIDPrimaryKey, Base):
    """Only a salted hash is stored; the code is shown once to the receiving NGO."""

    __tablename__ = "handover_otps"
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("pickup_tasks.id"), nullable=False, index=True)
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    salt: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="5")
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ReceiptItem(UUIDPrimaryKey, Base):
    """Per donation item: presented (by volunteer at OTP) and accepted/rejected/unaccounted (by NGO)."""

    __tablename__ = "receipt_items"
    __table_args__ = (
        Index("uq_receipt_items_task_item", "task_id", "donation_item_id", unique=True),
        CheckConstraint("presented_quantity >= 0", name="presented_nonneg"),
        CheckConstraint("accepted_quantity IS NULL OR accepted_quantity + rejected_quantity + unaccounted_quantity "
                        "= presented_quantity", name="reconciled"),  # fmt: skip
    )
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("pickup_tasks.id"), nullable=False)
    donation_item_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("donation_items.id"), nullable=False)
    # Exact allocation reservation this receipt row was presented against (NULL only for pre-provenance rows).
    reservation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("allocation_item_reservations.id"), index=True
    )
    presented_quantity: Mapped[Decimal] = mapped_column(_QTY, nullable=False)
    accepted_quantity: Mapped[Decimal | None] = mapped_column(_QTY)
    rejected_quantity: Mapped[Decimal | None] = mapped_column(_QTY)
    unaccounted_quantity: Mapped[Decimal | None] = mapped_column(_QTY)
    discrepancy_reason: Mapped[str | None] = mapped_column(Text)
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InventoryLot(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "inventory_lots"
    __table_args__ = (CheckConstraint(_in("status", LOT_STATUSES), name="status"),)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), nullable=False, index=True)
    receipt_item_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("receipt_items.id"), nullable=False, unique=True)
    food_category_code: Mapped[str] = mapped_column(String(40), ForeignKey("food_categories.code"), nullable=False)
    food_description: Mapped[str] = mapped_column(Text, nullable=False)
    unit_code: Mapped[str] = mapped_column(String(24), ForeignKey("measurement_units.code"), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="USABLE")


class InventoryMovement(UUIDPrimaryKey, Base):
    """Append-only; balance = sum(quantity_delta). Unique source key prevents duplicate movements."""

    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint(_in("movement_type", MOVEMENT_TYPES), name="movement_type"),
        Index("uq_inventory_movements_source", "lot_id", "source_key", unique=True),
    )
    lot_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("inventory_lots.id"), nullable=False, index=True)
    movement_type: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity_delta: Mapped[Decimal] = mapped_column(_QTY, nullable=False)
    source_key: Mapped[str] = mapped_column(String(80), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Distribution(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "distributions"
    __table_args__ = (
        CheckConstraint(_in("status", DISTRIBUTION_STATUSES), name="status"),
        CheckConstraint("beneficiary_count >= 0", name="beneficiaries_nonneg"),
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("organizations.id"), nullable=False, index=True)
    request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("ngo_food_requests.id"))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    beneficiary_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="RESERVED")
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)


class DistributionItem(UUIDPrimaryKey, Base):
    __tablename__ = "distribution_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),
                      Index("uq_distribution_items_lot", "distribution_id", "lot_id", unique=True))  # fmt: skip
    distribution_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("distributions.id"), nullable=False, index=True)
    lot_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("inventory_lots.id"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(_QTY, nullable=False)


class Incident(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(_in("incident_type", INCIDENT_TYPES), name="incident_type"),
        CheckConstraint(_in("severity", INCIDENT_SEVERITIES), name="severity"),
        CheckConstraint(_in("status", INCIDENT_STATUSES), name="status"),
    )
    incident_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="OPEN")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("organizations.id"), index=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("pickup_tasks.id"))
    lot_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("inventory_lots.id"))
    reported_by: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    resolution: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
