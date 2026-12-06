import uuid
from datetime import datetime

from sqlalchemy import Boolean, text, CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.db.base import Base
from app.db.mixins import Timestamps, UUIDPrimaryKey

USER_STATUSES = ("ACTIVE", "SUSPENDED", "DEACTIVATED")
ADMIN_STATUSES = ("ACTIVE", "REVOKED")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class User(UUIDPrimaryKey, Timestamps, Base):
    """DATABASE_SCHEMA.md §5.1 — local application profile mapped to a Firebase identity."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(_in("status", USER_STATUSES), name="status"),
        Index("ix_users_email", "email"),
    )

    firebase_uid: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # Email uniqueness is an open product decision (§14); indexed but not unique.
    email: Mapped[str | None] = mapped_column(String(320))
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ACTIVE")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlatformAdmin(Base):
    """DATABASE_SCHEMA.md §5.4 — explicit platform role, separate from organization membership."""

    __tablename__ = "platform_admins"
    __table_args__ = (
        CheckConstraint(_in("status", ADMIN_STATUSES), name="status"),
        CheckConstraint("admin_role = 'ADMIN'", name="admin_role"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), primary_key=True)
    admin_role: Mapped[str] = mapped_column(String(30), nullable=False, server_default="ADMIN")
    granted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="ACTIVE")
