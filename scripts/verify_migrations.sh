#!/usr/bin/env bash
# Migration verification against an isolated, throwaway database (never the dev or test DB).
# Usage: MIG_DB_URL=postgresql+psycopg://user:pass@127.0.0.1:5432/bhojanmitra_migtest scripts/verify_migrations.sh
# The database must already contain data at head (e.g. populated by running part of the pytest suite against it).
set -euo pipefail
cd "$(dirname "$0")/../backend"
: "${MIG_DB_URL:?MIG_DB_URL must point to an isolated database}"
PSQL_URL="${MIG_DB_URL/postgresql+psycopg/postgresql}"
q() { psql "$PSQL_URL" -qtAc "$1"; }
alembic_run() { python - "$@" <<'PY'
import sys, os
from alembic import command
from alembic.config import Config
cfg = Config("alembic.ini"); cfg.attributes["database_url"] = os.environ["MIG_DB_URL"]
getattr(command, sys.argv[1])(cfg, sys.argv[2])
PY
}
echo "== at head: allocations=$(q 'select count(*) from allocations') reservations=$(q 'select count(*) from allocation_item_reservations')"
echo "== downgrade to 0010 (pre-provenance)"; alembic_run downgrade 0010
echo "   reservations table present: $(q "select count(*) from information_schema.tables where table_name='allocation_item_reservations'")"
echo "   allocations preserved: $(q 'select count(*) from allocations')  receipts preserved: $(q 'select count(*) from receipt_items')"
echo "== upgrade to head (runs conservative backfill)"; alembic_run upgrade head
echo "   verified=$(q "select count(*) from allocations where provenance_status='VERIFIED'") legacy=$(q "select count(*) from allocations where provenance_status='LEGACY_UNRESOLVED'")"
echo "   verified with total mismatch (must be 0): $(q "select count(*) from allocations a where provenance_status='VERIFIED' and quantity_value <> (select coalesce(sum(quantity_value),0) from allocation_item_reservations r where r.allocation_id=a.id)")"
echo "   verified from multi-item bucket (must be 0): $(q "select count(*) from allocations a where provenance_status='VERIFIED' and (select count(*) from donation_items di where di.donation_id=a.donation_id and di.food_category_code=a.food_category_code and di.unit_code=a.unit_code) > 1")"
echo "   legacy from single-item bucket with no receipt conflict (expected 0): $(q "select count(*) from allocations a where provenance_status='LEGACY_UNRESOLVED' and (select count(*) from donation_items di where di.donation_id=a.donation_id and di.food_category_code=a.food_category_code and di.unit_code=a.unit_code) = 1 and not exists (select 1 from receipt_items ri join pickup_tasks t on t.id=ri.task_id where t.allocation_id=a.id)")"
echo "   receipt lines linked: $(q 'select count(*) from receipt_items where reservation_id is not null') / $(q 'select count(*) from receipt_items')"
echo "   triggers: $(q "select string_agg(tgname, ',' order by tgname) from pg_trigger where tgname like 'trg_%'")"
echo "== second downgrade 0010 -> upgrade head round trip"; alembic_run downgrade 0010; alembic_run upgrade head
echo "   head revision: $(q 'select version_num from alembic_version')"
