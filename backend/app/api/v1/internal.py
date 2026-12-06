import hmac
import logging

from fastapi import APIRouter, BackgroundTasks, Header, Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.jobs import process_expiries

router = APIRouter()
log = logging.getLogger("bhojanmitra.cron")


def _run_expiries(run_id: str) -> None:
    try:
        result = process_expiries.main()
        log.info("cron expiries run_id=%s result=%s", run_id, result)
    except Exception:  # observable failure; the next scheduled run retries (work is idempotent)
        log.exception("cron expiries failed run_id=%s", run_id)


@router.post("/internal/cron/expiries", include_in_schema=False)
async def cron_expiries(
    request: Request,
    background: BackgroundTasks,
    authorization: str | None = Header(default=None),
    x_webhook_id: str | None = Header(default=None),
) -> JSONResponse:
    # Cron endpoints must ack 2xx immediately; enqueue/background the actual work.
    secret = get_settings().webhook_cron_secret
    token = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
    if not secret or not hmac.compare_digest(token.encode(), secret.encode()):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        envelope = await request.json() if await request.body() else {}
    except ValueError:
        return JSONResponse({"error": "invalid body"}, status_code=400)
    run_id = x_webhook_id or (envelope or {}).get("run_id") or "manual"
    background.add_task(_run_expiries, str(run_id))
    return JSONResponse({"accepted": True, "run_id": run_id}, status_code=202)
