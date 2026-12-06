from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app import __version__
from app.core.config import get_settings
from app.core.responses import envelope
from app.db.readiness import check_database
from app.db.session import get_engine
from app.integrations.firebase import get_firebase_adapter

router = APIRouter()


@router.get("/health")
def health() -> dict:
    """Liveness: the process is up. Does not touch dependencies."""
    return envelope({"status": "ok", "service": "bhojanmitra-api", "version": __version__})


@router.get("/ready")
def ready() -> JSONResponse:
    """Readiness: required dependencies are reachable and correctly configured. Exposes no secrets."""
    checks = check_database(get_engine())
    checks["firebase_auth"] = get_firebase_adapter().status()
    is_ready = all(c["status"] == "ok" for c in checks.values())
    body = envelope(
        {
            "status": "ready" if is_ready else "not_ready",
            "environment": get_settings().app_env,
            "checks": checks,
        }
    )
    return JSONResponse(body, status_code=200 if is_ready else 503)
