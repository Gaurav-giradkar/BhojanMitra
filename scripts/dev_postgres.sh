#!/usr/bin/env bash
# Idempotent local PostgreSQL + PostGIS bootstrap for the development container.
# Reads DB credentials from backend/.env (DATABASE_URL / TEST_DATABASE_URL); never prints them.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT_DIR/backend/.env"
PG_BIN="/usr/lib/postgresql/15/bin"
PGDATA="${BHOJANMITRA_PGDATA:-/app/.pgdata/data}"
PGLOG="${BHOJANMITRA_PGLOG:-/app/.pgdata/postgres.log}"

if [ ! -x "$PG_BIN/pg_ctl" ]; then
  echo "Installing PostgreSQL 15 + PostGIS 3..."
  DEBIAN_FRONTEND=noninteractive apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq postgresql-15 postgresql-15-postgis-3 postgresql-contrib
fi

[ -f "$ENV_FILE" ] || { echo "Missing $ENV_FILE (copy backend/.env.example and fill it in)"; exit 1; }

read_url() { grep -E "^$1=" "$ENV_FILE" | head -1 | cut -d '=' -f2-; }
DATABASE_URL="$(read_url DATABASE_URL)"
TEST_DATABASE_URL="$(read_url TEST_DATABASE_URL)"

parse() {
  python3 - "$1" <<'PY'
import sys
from urllib.parse import urlsplit, unquote
u = urlsplit(sys.argv[1].replace("postgresql+psycopg", "postgresql"))
print(unquote(u.username or ""), unquote(u.password or ""), u.port or 5432, u.path.lstrip("/"))
PY
}
read -r DB_USER DB_PASS DB_PORT DB_NAME <<<"$(parse "$DATABASE_URL")"
read -r _ _ _ TEST_DB_NAME <<<"$(parse "$TEST_DATABASE_URL")"

mkdir -p "$(dirname "$PGDATA")"
chown postgres:postgres "$(dirname "$PGDATA")"
if [ ! -f "$PGDATA/PG_VERSION" ]; then
  echo "Initialising cluster at $PGDATA"
  install -d -o postgres -g postgres "$PGDATA"
  su postgres -c "$PG_BIN/initdb -D '$PGDATA' --auth-local=peer --auth-host=scram-sha-256 -E UTF8 --locale=C.UTF-8" >/dev/null
fi
touch "$PGLOG" && chown postgres:postgres "$PGLOG"

if ! su postgres -c "$PG_BIN/pg_ctl -D '$PGDATA' status" >/dev/null 2>&1; then
  su postgres -c "$PG_BIN/pg_ctl -D '$PGDATA' -l '$PGLOG' -o \"-c listen_addresses=127.0.0.1 -p $DB_PORT -k /tmp\" -w start" >/dev/null
fi

psql_su() { su postgres -c "psql -h /tmp -p $DB_PORT -v ON_ERROR_STOP=1 -qtA $*"; }

if [ "$(psql_su "-c \"SELECT 1 FROM pg_roles WHERE rolname='$DB_USER'\"")" != "1" ]; then
  psql_su "-c \"CREATE ROLE \\\"$DB_USER\\\" LOGIN PASSWORD '$DB_PASS'\""
fi
for db in "$DB_NAME" "$TEST_DB_NAME"; do
  if [ "$(psql_su "-c \"SELECT 1 FROM pg_database WHERE datname='$db'\"")" != "1" ]; then
    psql_su "-c \"CREATE DATABASE \\\"$db\\\" OWNER \\\"$DB_USER\\\"\""
  fi
  # PostGIS is not a trusted extension, so the superuser pre-creates it; migrations use IF NOT EXISTS.
  psql_su "-d \"$db\" -c \"CREATE EXTENSION IF NOT EXISTS postgis; CREATE EXTENSION IF NOT EXISTS pgcrypto; CREATE EXTENSION IF NOT EXISTS citext;\""
done

echo "PostgreSQL is running on 127.0.0.1:$DB_PORT (databases: $DB_NAME, $TEST_DB_NAME)"
