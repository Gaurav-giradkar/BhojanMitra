"""inventory movement integrity: signed deltas per movement type and no negative lot balance

Additive. The sign check is added NOT VALID so historical rows are never rewritten or rejected; it applies
to every new or updated row. The balance trigger is deferred so multi-row transactions are checked at commit.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-14 10:00:00.000000
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0013'
down_revision: str | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BALANCE_FN = """
CREATE OR REPLACE FUNCTION inventory_lot_balance_check() RETURNS trigger AS $$
DECLARE
    lid uuid;
    bal numeric;
BEGIN
    IF TG_OP = 'DELETE' THEN
        lid := OLD.lot_id;
    ELSE
        lid := NEW.lot_id;
    END IF;
    SELECT coalesce(sum(quantity_delta), 0) INTO bal FROM inventory_movements WHERE lot_id = lid;
    IF bal < 0 THEN
        RAISE EXCEPTION 'inventory lot % balance would be negative (%)', lid, bal USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    op.execute("ALTER TABLE inventory_movements ADD CONSTRAINT ck_inventory_movements_delta_sign CHECK ("
               "(movement_type = 'RECEIPT' AND quantity_delta > 0) OR "
               "(movement_type IN ('DISTRIBUTED', 'DISPOSED') AND quantity_delta < 0)) NOT VALID")
    op.execute(BALANCE_FN)
    op.execute("CREATE CONSTRAINT TRIGGER trg_inventory_lot_balance AFTER INSERT OR UPDATE OR DELETE "
               "ON inventory_movements DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
               "EXECUTE FUNCTION inventory_lot_balance_check()")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_inventory_lot_balance ON inventory_movements")
    op.execute("DROP FUNCTION IF EXISTS inventory_lot_balance_check()")
    op.execute("ALTER TABLE inventory_movements DROP CONSTRAINT IF EXISTS ck_inventory_movements_delta_sign")
