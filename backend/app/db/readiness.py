from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text

from app.core.config import BACKEND_DIR

ALEMBIC_INI = Path(BACKEND_DIR) / "alembic.ini"


def alembic_head() -> str | None:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return ScriptDirectory.from_config(cfg).get_current_head()


def check_database(engine: Engine) -> dict[str, dict[str, str]]:
    """Runs database, PostGIS and migration checks; returns only safe status strings."""
    checks: dict[str, dict[str, str]] = {}
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            checks["database"] = {"status": "ok"}
            postgis = conn.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'postgis'")).scalar()
            checks["postgis"] = (
                {"status": "ok", "version": str(postgis)}
                if postgis
                else {"status": "error", "detail": "PostGIS extension is not installed"}
            )
            current = MigrationContext.configure(conn).get_current_revision()
            head = alembic_head()
            checks["migrations"] = (
                {"status": "ok", "revision": current or ""}
                if current == head
                else {"status": "error", "detail": "Database is not at the latest migration"}
            )
    except Exception:  # noqa: BLE001 - readiness must report, not raise
        checks.setdefault("database", {"status": "error", "detail": "Database is unreachable"})
        checks.setdefault("postgis", {"status": "unknown"})
        checks.setdefault("migrations", {"status": "unknown"})
    return checks
