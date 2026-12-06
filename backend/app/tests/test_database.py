from alembic import command
from sqlalchemy import text

from app.db.readiness import alembic_head, check_database
from app.db.session import get_engine
from app.tests.conftest import alembic_config


def test_postgis_geography_works():
    with get_engine().connect() as conn:
        # ST_MakePoint(longitude, latitude) per DATABASE_SCHEMA.md §2.1; distance in metres on geography.
        metres = conn.execute(
            text("SELECT ST_Distance(ST_MakePoint(73.0, 19.0)::geography, ST_MakePoint(73.01, 19.0)::geography)")
        ).scalar()
    assert 1000 < metres < 1100


def test_required_extensions_installed():
    with get_engine().connect() as conn:
        names = set(conn.execute(text("SELECT extname FROM pg_extension")).scalars())
    assert {"postgis", "pgcrypto", "citext"} <= names


def test_numeric_quantities_keep_decimal_precision():
    with get_engine().connect() as conn:
        value = conn.execute(text("SELECT CAST('0.1' AS NUMERIC(14,3)) + CAST('0.2' AS NUMERIC(14,3))")).scalar()
    assert str(value) == "0.300"


def test_migrations_roundtrip_and_readiness_detects_pending_migration():
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    assert check_database(get_engine())["migrations"]["status"] == "error"
    command.upgrade(cfg, "head")
    checks = check_database(get_engine())
    assert checks["migrations"] == {"status": "ok", "revision": alembic_head()}
