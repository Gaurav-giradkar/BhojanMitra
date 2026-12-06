"""Foundation: required PostgreSQL extensions (PostGIS, pgcrypto, citext).

No business tables are created in this revision.

Revision ID: 0001
Revises:
Create Date: 2026-12-06
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EXTENSIONS = ("postgis", "pgcrypto", "citext")


def upgrade() -> None:
    # PostGIS is not a trusted extension: on managed hosts a superuser must pre-create it.
    for ext in EXTENSIONS:
        op.execute(f"CREATE EXTENSION IF NOT EXISTS {ext}")


def downgrade() -> None:
    # Extensions are shared database infrastructure owned by the superuser; they are intentionally not dropped.
    pass
