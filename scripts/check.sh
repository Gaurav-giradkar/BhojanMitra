#!/usr/bin/env bash
# Runs every lint, format, type and test check for both apps. Requires PostgreSQL (scripts/dev_postgres.sh).
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"

echo "== Backend: ruff lint" && (cd "$ROOT_DIR/backend" && "$PY" -m ruff check .)
echo "== Backend: ruff format" && (cd "$ROOT_DIR/backend" && "$PY" -m ruff format --check .)
echo "== Backend: pytest" && (cd "$ROOT_DIR/backend" && "$PY" -m pytest)
echo "== Frontend: prettier" && (cd "$ROOT_DIR/frontend" && yarn -s format:check)
echo "== Frontend: eslint" && (cd "$ROOT_DIR/frontend" && yarn -s lint)
echo "== Frontend: typecheck" && (cd "$ROOT_DIR/frontend" && yarn -s typecheck)
echo "== Frontend: vitest" && (cd "$ROOT_DIR/frontend" && yarn -s test)
echo "== Frontend: build" && (cd "$ROOT_DIR/frontend" && yarn -s build)
echo "All checks passed."
