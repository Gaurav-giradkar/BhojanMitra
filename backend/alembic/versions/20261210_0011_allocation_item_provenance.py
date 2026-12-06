"""allocation item provenance

Additive and non-destructive. Existing allocations are marked LEGACY_UNRESOLVED and are only
backfilled to VERIFIED when their donation has exactly one item in the allocation's
(category, unit) bucket, that item covers the allocated quantity, and no existing receipt row
references a different item. No allocation, receipt or inventory row is deleted.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-10 10:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0011'
down_revision: str | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


TOTAL_CHECK_FN = """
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

BACKFILL = """
WITH bucket AS (
    SELECT a.id AS allocation_id, a.donation_id, a.quantity_value, (array_agg(di.id))[1] AS item_id,
           count(di.id) AS n, max(di.quantity_value) AS item_qty
    FROM allocations a
    JOIN donation_items di ON di.donation_id = a.donation_id
        AND di.food_category_code = a.food_category_code AND di.unit_code = a.unit_code
    GROUP BY a.id, a.donation_id, a.quantity_value
), provable AS (
    SELECT b.* FROM bucket b
    WHERE b.n = 1 AND b.item_qty >= b.quantity_value
      AND NOT EXISTS (
          SELECT 1 FROM receipt_items ri JOIN pickup_tasks t ON t.id = ri.task_id
          WHERE t.allocation_id = b.allocation_id AND ri.donation_item_id <> b.item_id)
)
INSERT INTO allocation_item_reservations (allocation_id, donation_id, donation_item_id, quantity_value, created_at)
SELECT allocation_id, donation_id, item_id, quantity_value, now() FROM provable
"""


def upgrade() -> None:
    op.create_unique_constraint('uq_donation_items_id_donation', 'donation_items', ['id', 'donation_id'])
    op.create_unique_constraint('uq_allocations_id_donation', 'allocations', ['id', 'donation_id'])
    op.add_column('allocations', sa.Column('provenance_status', sa.String(length=24),
                                           server_default='LEGACY_UNRESOLVED', nullable=False))
    op.create_check_constraint(op.f('ck_allocations_provenance_status'), 'allocations',
                               "provenance_status IN ('VERIFIED', 'LEGACY_UNRESOLVED')")
    op.create_table('allocation_item_reservations',
    sa.Column('allocation_id', sa.Uuid(), nullable=False),
    sa.Column('donation_id', sa.Uuid(), nullable=False),
    sa.Column('donation_item_id', sa.Uuid(), nullable=False),
    sa.Column('quantity_value', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.CheckConstraint('quantity_value > 0', name=op.f('ck_allocation_item_reservations_quantity_positive')),
    sa.ForeignKeyConstraint(['allocation_id', 'donation_id'], ['allocations.id', 'allocations.donation_id'],
                            name='fk_allocation_item_reservations_allocation_donation'),
    sa.ForeignKeyConstraint(['donation_item_id', 'donation_id'], ['donation_items.id', 'donation_items.donation_id'],
                            name='fk_allocation_item_reservations_item_donation'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_allocation_item_reservations')),
    sa.UniqueConstraint('allocation_id', 'donation_item_id', name='uq_allocation_item_reservations_allocation_item'),
    )
    op.create_index('ix_allocation_item_reservations_allocation_id', 'allocation_item_reservations', ['allocation_id'])
    op.create_index('ix_allocation_item_reservations_donation_item_id', 'allocation_item_reservations',
                    ['donation_item_id'])
    op.add_column('receipt_items', sa.Column('reservation_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_receipt_items_reservation_id_allocation_item_reservations'), 'receipt_items',
                          'allocation_item_reservations', ['reservation_id'], ['id'])
    op.create_index(op.f('ix_receipt_items_reservation_id'), 'receipt_items', ['reservation_id'], unique=False)

    # Backfill only provably unambiguous historical allocations; the rest stay LEGACY_UNRESOLVED.
    op.execute(BACKFILL)
    op.execute("UPDATE allocations SET provenance_status = 'VERIFIED' WHERE id IN "
               "(SELECT allocation_id FROM allocation_item_reservations)")
    op.execute("UPDATE receipt_items ri SET reservation_id = r.id FROM pickup_tasks t, allocation_item_reservations r "
               "WHERE t.id = ri.task_id AND r.allocation_id = t.allocation_id AND r.donation_item_id = ri.donation_item_id")
    # New allocations must be set explicitly by the application (model default VERIFIED).
    op.alter_column('allocations', 'provenance_status', server_default=None)

    op.execute(TOTAL_CHECK_FN)
    op.execute("CREATE CONSTRAINT TRIGGER trg_allocation_reservation_total_items "
               "AFTER INSERT OR UPDATE OR DELETE ON allocation_item_reservations "
               "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION allocation_reservation_total_check()")
    op.execute("CREATE CONSTRAINT TRIGGER trg_allocation_reservation_total_alloc "
               "AFTER INSERT OR UPDATE OF quantity_value, provenance_status ON allocations "
               "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION allocation_reservation_total_check()")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_allocation_reservation_total_alloc ON allocations")
    op.execute("DROP TRIGGER IF EXISTS trg_allocation_reservation_total_items ON allocation_item_reservations")
    op.execute("DROP FUNCTION IF EXISTS allocation_reservation_total_check()")
    op.drop_index(op.f('ix_receipt_items_reservation_id'), table_name='receipt_items')
    op.drop_constraint(op.f('fk_receipt_items_reservation_id_allocation_item_reservations'), 'receipt_items',
                       type_='foreignkey')
    op.drop_column('receipt_items', 'reservation_id')
    op.drop_index('ix_allocation_item_reservations_donation_item_id', table_name='allocation_item_reservations')
    op.drop_index('ix_allocation_item_reservations_allocation_id', table_name='allocation_item_reservations')
    op.drop_table('allocation_item_reservations')
    op.drop_constraint(op.f('ck_allocations_provenance_status'), 'allocations', type_='check')
    op.drop_column('allocations', 'provenance_status')
    op.drop_constraint('uq_allocations_id_donation', 'allocations', type_='unique')
    op.drop_constraint('uq_donation_items_id_donation', 'donation_items', type_='unique')
