import uuid

from geoalchemy2 import Geography
from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.db.base import Base
from app.db.mixins import Timestamps, UUIDPrimaryKey
from app.modules.users.models import _in

VOLUNTEER_VERIFICATION = ("PENDING", "ACTIVE", "REJECTED", "SUSPENDED")
VOLUNTEER_AVAILABILITY = ("AVAILABLE", "UNAVAILABLE", "ON_TASK")


class VolunteerProfile(UUIDPrimaryKey, Timestamps, Base):
    """DATABASE_SCHEMA.md §6.1. Profile endpoints arrive in the volunteer milestone."""

    __tablename__ = "volunteer_profiles"
    __table_args__ = (
        CheckConstraint(_in("verification_status", VOLUNTEER_VERIFICATION), name="verification_status"),
        CheckConstraint(_in("availability_status", VOLUNTEER_AVAILABILITY), name="availability_status"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False, unique=True)
    verification_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="PENDING")
    availability_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="UNAVAILABLE")
    home_location = mapped_column(Geography(geometry_type="POINT", srid=4326, spatial_index=True), nullable=True)
    emergency_contact: Mapped[str | None] = mapped_column(String(32))
    service_area: Mapped[str | None] = mapped_column(String(200))
    vehicle_type: Mapped[str | None] = mapped_column(String(20))
    vehicle_capacity: Mapped[str | None] = mapped_column(String(200))
    availability_notes: Mapped[str | None] = mapped_column(String(500))
