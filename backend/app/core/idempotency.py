import hashlib
import json
from collections.abc import Callable
from typing import Any

from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.idempotency import IdempotencyRecord
from app.modules.auth.service import Principal


def run_idempotent(
    db: Session,
    p: Principal,
    scope: str,
    key: str | None,
    payload: dict[str, Any],
    status: int,
    fn: Callable[[], dict],
) -> JSONResponse:
    """Executes fn once per (user, scope, key); replays the stored response for the same request."""
    if not key:
        body = fn()
        db.commit()
        return JSONResponse(body, status_code=status)
    if len(key) > 128:
        raise AppError("VALIDATION_ERROR", "Idempotency-Key is too long.", 422)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()

    def existing() -> IdempotencyRecord | None:
        return db.scalars(
            select(IdempotencyRecord).where(
                IdempotencyRecord.actor_user_id == p.user.id,
                IdempotencyRecord.scope == scope,
                IdempotencyRecord.idempotency_key == key,
            )
        ).first()

    def replay(rec: IdempotencyRecord) -> JSONResponse:
        if rec.request_hash != digest:
            raise AppError("IDEMPOTENCY_KEY_REUSE", "This Idempotency-Key was used with a different request.", 409)
        return JSONResponse(rec.response_body, status_code=rec.response_status)

    if rec := existing():
        return replay(rec)
    body = fn()
    db.add(
        IdempotencyRecord(
            actor_user_id=p.user.id,
            scope=scope,
            idempotency_key=key,
            request_hash=digest,
            response_status=status,
            response_body=body,
        )
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        rec = existing()
        if rec is None:
            raise AppError("STATE_CONFLICT", "Concurrent request conflict; retry.", 409) from None
        return replay(rec)
    return JSONResponse(body, status_code=status)
