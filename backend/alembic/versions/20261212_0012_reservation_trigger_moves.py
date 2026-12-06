"""allocation reservation trigger: validate both old and new allocation when a reservation moves

Re-applies the corrected allocation_reservation_total_check() for databases already at 0011.
Triggers are unchanged (still DEFERRABLE INITIALLY DEFERRED, AFTER INSERT OR UPDATE OR DELETE FOR EACH ROW).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-12 10:00:00.000000
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0012'
down_revision: str | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PREVIOUS_FN = """
CREATE OR REPLACE FUNCTION allocation_reservation_total_check() RETURNS trigger AS $$
DECLARE
    aid uuid;
    a_qty numeric;
    a_prov text;
    total numeric;
BEGIN
    IF TG_TABLE_NAME = 'allocations' THEN
        aid := NEW.id;
    ELSIF TG_OP = 'DELETE' THEN
        aid := OLD.allocation_id;
    ELSE
        aid := NEW.allocation_id;
    END IF;
    SELECT quantity_value, provenance_status INTO a_qty, a_prov FROM allocations WHERE id = aid;
    IF NOT FOUND OR a_prov <> 'VERIFIED' THEN
        RETURN NULL;
    END IF;
    SELECT coalesce(sum(quantity_value), 0) INTO total FROM allocation_item_reservations WHERE allocation_id = aid;
    IF total <> a_qty THEN
        RAISE EXCEPTION 'allocation % item reservations total % but allocation quantity is %', aid, total, a_qty
            USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    op.execute(CORRECTED_FN)  # identical to the corrected function in 0011


def downgrade() -> None:
    op.execute(PREVIOUS_FN)


CORRECTED_FN = """
CREATE OR REPLACE FUNCTION allocation_reservation_total_check() RETURNS trigger AS $$
DECLARE
    ids uuid[];
    aid uuid;
    a_qty numeric;
    a_prov text;
    total numeric;
BEGIN
    IF TG_TABLE_NAME = 'allocations' THEN
        ids := ARRAY[NEW.id];
    ELSIF TG_OP = 'INSERT' THEN
        ids := ARRAY[NEW.allocation_id];
    ELSIF TG_OP = 'DELETE' THEN
        ids := ARRAY[OLD.allocation_id];
    ELSIF NEW.allocation_id IS DISTINCT FROM OLD.allocation_id THEN
        ids := ARRAY[OLD.allocation_id, NEW.allocation_id];
    ELSE
        ids := ARRAY[NEW.allocation_id];
    END IF;
    FOREACH aid IN ARRAY ids LOOP
        SELECT quantity_value, provenance_status INTO a_qty, a_prov FROM allocations WHERE id = aid;
        CONTINUE WHEN NOT FOUND OR a_prov <> 'VERIFIED';
        SELECT coalesce(sum(quantity_value), 0) INTO total FROM allocation_item_reservations WHERE allocation_id = aid;
        IF total <> a_qty THEN
            RAISE EXCEPTION 'allocation % item reservations total % but allocation quantity is %', aid, total, a_qty
                USING ERRCODE = '23514';
        END IF;
    END LOOP;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;
"""
