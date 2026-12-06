import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.integrations import object_storage
from app.modules.auth.service import Principal
from app.modules.donations.models import Donation, MediaAsset

ALLOWED = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
MAX_BYTES = 5 * 1024 * 1024
MAX_PER_DONATION = 6


def media_list(db: Session, donation_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.scalars(select(MediaAsset).where(MediaAsset.donation_id == donation_id, ~MediaAsset.is_deleted)
                      .order_by(MediaAsset.created_at)).all()  # fmt: skip
    return [
        {"id": str(m.id), "media_type": m.media_type, "file_size_bytes": m.file_size_bytes,
         "original_filename": m.original_filename, "content_url": m.secure_url,
         "created_at": m.created_at.isoformat()}  # fmt: skip
        for m in rows
    ]


def upload(db: Session, p: Principal, d: Donation, filename: str | None, content_type: str, data: bytes) -> dict:
    if d.status != "DRAFT":
        raise AppError("INVALID_STATE_TRANSITION", "Photos can only be added while the donation is a draft.", 409)
    if content_type not in ALLOWED:
        raise AppError("VALIDATION_ERROR", "Only JPEG, PNG or WebP images are accepted.", 422,
                       [{"field": "file", "reason": "Unsupported file type."}])  # fmt: skip
    if not data or len(data) > MAX_BYTES:
        raise AppError("VALIDATION_ERROR", "Images must be between 1 byte and 5 MB.", 422,
                       [{"field": "file", "reason": "File size out of range."}])  # fmt: skip
    if len(media_list(db, d.id)) >= MAX_PER_DONATION:
        raise AppError("VALIDATION_ERROR", f"At most {MAX_PER_DONATION} photos per donation.", 422)
    mid = uuid.uuid4()
    path = object_storage.put_object(
        f"{object_storage.APP_PREFIX}/donations/{d.id}/{mid}.{ALLOWED[content_type]}", data, content_type
    )
    m = MediaAsset(id=mid, owner_user_id=p.user.id, organization_id=d.donor_organization_id, donation_id=d.id,
                   provider="EMERGENT_OBJECT_STORAGE", provider_asset_id=path,
                   secure_url=f"/donations/{d.id}/media/{mid}/content", media_type=content_type,
                   file_size_bytes=len(data), original_filename=(filename or "")[:255] or None,
                   purpose="DONATION_IMAGE")  # fmt: skip
    db.add(m)
    db.flush()
    return next(x for x in media_list(db, d.id) if x["id"] == str(mid))


def _asset(db: Session, d: Donation, media_id: uuid.UUID) -> MediaAsset:
    m = db.get(MediaAsset, media_id)
    if m is None or m.donation_id != d.id or m.is_deleted:
        raise AppError("RESOURCE_NOT_FOUND", "Photo not found.", 404)
    return m


def content(db: Session, d: Donation, media_id: uuid.UUID) -> tuple[bytes, str]:
    m = _asset(db, d, media_id)
    return object_storage.get_object(m.provider_asset_id), m.media_type


def remove(db: Session, d: Donation, media_id: uuid.UUID) -> None:
    if d.status != "DRAFT":
        raise AppError("INVALID_STATE_TRANSITION", "Photos can only be removed while the donation is a draft.", 409)
    _asset(db, d, media_id).is_deleted = True
