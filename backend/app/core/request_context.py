import logging
import uuid
from contextvars import ContextVar

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

REQUEST_ID_HEADER = "X-Request-Id"
_request_id: ContextVar[str] = ContextVar("request_id", default="")
logger = logging.getLogger("bhojanmitra.errors")


def get_request_id() -> str:
    return _request_id.get()


def _valid_or_new(candidate: str | None) -> str:
    if candidate:
        try:
            return str(uuid.UUID(candidate))
        except ValueError:
            pass
    return str(uuid.uuid4())


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Accepts a client UUID request id or replaces it, and echoes it on every response (including 500s)."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        token = _request_id.set(_valid_or_new(request.headers.get(REQUEST_ID_HEADER)))
        try:
            try:
                response = await call_next(request)
            except Exception as exc:
                logger.exception("Unhandled error: %s", type(exc).__name__)
                response = JSONResponse(
                    {
                        "error": {
                            "code": "INTERNAL_ERROR",
                            "message": "An unexpected error occurred.",
                            "details": [],
                        },
                        "meta": {"request_id": get_request_id()},
                    },
                    status_code=500,
                )
            response.headers[REQUEST_ID_HEADER] = get_request_id()
            return response
        finally:
            _request_id.reset(token)
