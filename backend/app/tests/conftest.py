import os
from collections.abc import Iterator

import pytest
from dotenv import dotenv_values

from app.core.config import BACKEND_DIR

# Tests always run against the dedicated test database, never the development database.
_env = dotenv_values(BACKEND_DIR / ".env")
_test_url = os.environ.get("TEST_DATABASE_URL") or _env.get("TEST_DATABASE_URL")
if not _test_url:
    raise RuntimeError("TEST_DATABASE_URL must be set for the test suite")
os.environ["DATABASE_URL"] = _test_url

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import get_engine, get_sessionmaker  # noqa: E402
from app.integrations.firebase import get_firebase_adapter  # noqa: E402


def alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = _test_url
    return cfg


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> Iterator[None]:
    for cached in (get_settings, get_engine, get_sessionmaker, get_firebase_adapter):
        cached.cache_clear()
    command.upgrade(alembic_config(), "head")
    yield
    get_engine().dispose()


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def db():
    with get_sessionmaker()() as session:
        yield session
