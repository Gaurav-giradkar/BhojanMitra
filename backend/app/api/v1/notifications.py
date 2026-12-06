import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.responses import envelope
from app.db.session import get_db
from app.modules.auth.dependencies import get_current_principal
from app.modules.auth.service import Principal
from app.modules.notifications.models import Notification

router = APIRouter()


def _out(n: Notification) -> dict:
    return {
        "id": str(n.id),
        "notification_type": n.notification_type,
        "title": n.title,
        "message": n.message,
        "resource_type": n.resource_type,
        "resource_id": str(n.resource_id) if n.resource_id else None,
        "read_at": n.read_at.isoformat() if n.read_at else None,
        "created_at": n.created_at.isoformat(),
    }


@router.get("/notifications")
def list_notifications(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
    unread_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    base = select(Notification).where(Notification.recipient_user_id == principal.user.id)
    if unread_only:
        base = base.where(Notification.read_at.is_(None))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    unread = db.scalar(
        select(func.count()).where(
            Notification.recipient_user_id == principal.user.id, Notification.read_at.is_(None)
        )
    )
    rows = db.scalars(
        base.order_by(Notification.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return envelope([_out(n) for n in rows], page=page, page_size=page_size, total=total, unread=unread)


@router.post("/notifications/{notification_id}/read")
def mark_read(
    notification_id: uuid.UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    n = db.get(Notification, notification_id)
    if n is None or n.recipient_user_id != principal.user.id:
        raise AppError("RESOURCE_NOT_FOUND", "Notification not found.", 404)
    if n.read_at is None:
        n.read_at = datetime.now(UTC)
        db.commit()
    return envelope(_out(n))


@router.post("/notifications/read-all")
def mark_all_read(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict:
    rows = db.scalars(
        select(Notification)
        .where(Notification.recipient_user_id == principal.user.id, Notification.read_at.is_(None))
        .with_for_update()
    ).all()
    now = datetime.now(UTC)
    for n in rows:
        n.read_at = now
    db.commit()
    return envelope({"marked_read": len(rows)})
