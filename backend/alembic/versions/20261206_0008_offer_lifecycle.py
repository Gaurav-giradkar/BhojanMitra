"""offer lifecycle: WITHDRAWN/EXPIRED statuses and offer expiry

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

NEW = "status IN ('OFFERED', 'ACCEPTED', 'REJECTED', 'WITHDRAWN', 'EXPIRED')"
OLD = "status IN ('OFFERED', 'ACCEPTED', 'REJECTED')"


def upgrade() -> None:
    op.add_column("allocations", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_allocations_expires_at"), "allocations", ["expires_at"])
    # Existing unanswered offers get the default 2-hour expiry from creation, capped at the donation window.
    op.execute(
        "UPDATE allocations a SET expires_at = LEAST(a.created_at + interval '120 minutes', d.available_until) "
        "FROM donations d WHERE d.id = a.donation_id AND a.status = 'OFFERED'"
    )
    op.drop_constraint(op.f("ck_allocations_status"), "allocations", type_="check")
    op.create_check_constraint(op.f("ck_allocations_status"), "allocations", NEW)


def downgrade() -> None:
    # Lossy by necessity: the pre-0008 schema has no WITHDRAWN/EXPIRED. Both are closed, non-accepted offers that
    # released their reservations, which pre-0008 code represents as REJECTED; decision_reason is kept.
    op.drop_constraint(op.f("ck_allocations_status"), "allocations", type_="check")
    op.execute("UPDATE allocations SET status = 'REJECTED' WHERE status IN ('WITHDRAWN', 'EXPIRED')")
    op.create_check_constraint(op.f("ck_allocations_status"), "allocations", OLD)
    op.drop_index(op.f("ix_allocations_expires_at"), table_name="allocations")
    op.drop_column("allocations", "expires_at")
