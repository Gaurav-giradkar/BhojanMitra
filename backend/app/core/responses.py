from typing import Any

from app.core.request_context import get_request_id


def meta(**extra: Any) -> dict[str, Any]:
    return {"request_id": get_request_id(), **extra}


def envelope(data: Any, **extra_meta: Any) -> dict[str, Any]:
    """Standard single-resource envelope from API_SPECIFICATION.md §5.1."""
    return {"data": data, "meta": meta(**extra_meta)}


def error_body(code: str, message: str, details: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Standard error envelope from API_SPECIFICATION.md §5.3."""
    return {"error": {"code": code, "message": message, "details": details or []}, "meta": meta()}
