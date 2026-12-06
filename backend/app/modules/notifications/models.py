import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func, select, text
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.types import Uuid

from app.db.base import Base
from app.modules.organizations.models import OrganizationMembership
from app.modules.users.models import PlatformAdmin


class Notification(Base):
    """DATABASE_SCHEMA.md §13.2 — in-app only; never contains OTPs/secrets; does not grant access."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_recipient_created", "recipient_user_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    recipient_user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    notification_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String(40))
    resource_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


def notify(
    db: Session, user_ids: set[uuid.UUID], *, kind: str, title: str, message: str, org_id: uuid.UUID
) -> None:
    for uid in user_ids:
        db.add(
            Notification(
                recipient_user_id=uid,
                notification_type=kind,
                title=title[:160],
                message=message,
                resource_type="organization",
                resource_id=org_id,
            )
        )


def org_managers(db: Session, org_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        db.scalars(
            select(OrganizationMembership.user_id).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.status == "ACTIVE",
                OrganizationMembership.membership_role.in_(("OWNER", "MANAGER")),
            )
        )
    )


def active_admins(db: Session) -> set[uuid.UUID]:
    return set(db.scalars(select(PlatformAdmin.user_id).where(PlatformAdmin.status == "ACTIVE")))
