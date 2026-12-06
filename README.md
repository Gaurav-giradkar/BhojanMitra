# BhojanMitra

*From surplus to verified delivery.* A food-rescue coordination platform — see the product and engineering
baseline in [`BhojanMitra_Documentation/`](BhojanMitra_Documentation/README.md) (pack v1.2). That directory is
the source of truth and is not modified by implementation work.

## Status

Foundation, Firebase identity, organization onboarding/verification, donations + eligibility, NGO demand,
matching/allocation (item-level provenance, M0), volunteer logistics with OTP handover, receipt reconciliation,
inventory ledger, distribution, incidents/quarantine and in-app notifications are implemented.
Verification status is tracked per milestone in `memory/PRD.md`; live Firebase sign-in is not configured in this
environment, so browser end-to-end flows are not verified here.

| Area | State |
|---|---|
| Backend (FastAPI modular monolith) | `/api/v1/*`; OpenAPI at `/api/v1/docs` |
| PostgreSQL 15 + PostGIS 3.3 | Migrations `0001`–`0013` |
| Firebase Authentication | Admin SDK verifies ID tokens; requires `FIREBASE_*` / `VITE_FIREBASE_*` configuration |
| Frontend (React + Vite + TypeScript + Tailwind) | Role-based shell, donor / NGO / volunteer / admin workspaces |

## Repository layout

```text
BhojanMitra_Documentation/   # product & engineering baseline (read-only)
backend/
  server.py                  # process entrypoint (uvicorn server:app)
  alembic.ini, alembic/      # migrations (versions/)
  app/
    main.py                  # app factory, CORS, request-id, error envelope
    core/                    # settings, logging, errors, request context, response envelopes
    api/v1/                  # routers (system: health/ready)
    modules/<16 domains>/    # auth, users, organizations, donations, eligibility, demand, matching,
                             # allocations, volunteers, tasks, verification, distribution,
                             # incidents, notifications, analytics, audit  (empty placeholders)
    db/                      # Declarative base, session, model registry, readiness checks
    integrations/firebase.py # Firebase Admin ID-token verification adapter
    jobs/                    # scheduled jobs (process_expiries comes later)
    tests/                   # pytest suite (runs against a real PostgreSQL test DB)
frontend/
  src/app/                   # router, shell, navigation
  src/components/            # shared UI (no domain rules)
  src/features/<domain>/     # feature folders per SYSTEM_ARCHITECTURE §5.3
  src/lib/                   # env, API client, Firebase client
  src/types/, src/styles/, src/test/
scripts/
  dev_postgres.sh            # idempotent local PostgreSQL+PostGIS bootstrap
  check.sh                   # all lint/format/type/test/build checks
```

## Prerequisites

- Python 3.11+, Node 20+ with Yarn 1.x
- PostgreSQL 15 with PostGIS 3 (Debian/Ubuntu: `postgresql-15 postgresql-15-postgis-3 postgresql-contrib`)
- A Firebase project (for authentication; required from the next milestone)

## Configuration

Copy the examples and fill in values. Real `.env` files are git-ignored; never commit secrets.

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

**backend/.env**

| Variable | Required | Purpose |
|---|---|---|
| `APP_ENV` | yes | `development` / `staging` / `production` |
| `DATABASE_URL` | yes | `postgresql+psycopg://user:pass@host:5432/bhojanmitra` |
| `TEST_DATABASE_URL` | tests | Separate database used only by pytest |
| `CORS_ORIGINS` | yes | Comma-separated allowed frontend origins |
| `FIREBASE_PROJECT_ID` | for auth | Firebase project ID; readiness reports `not_configured` until set |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | for auth | Service-account JSON **content**, set via the platform secret store (never committed) |
| `FIREBASE_SERVICE_ACCOUNT_FILE` | optional | Local-dev alternative: path to a service-account JSON kept outside the repo |

**frontend/.env**

| Variable | Purpose |
|---|---|
| `REACT_APP_BACKEND_URL` | Backend origin; the client calls `${REACT_APP_BACKEND_URL}/api/v1` |
| `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_APP_ID` | Firebase Web SDK config (required) |
| `VITE_FIREBASE_STORAGE_BUCKET`, `VITE_FIREBASE_MESSAGING_SENDER_ID`, `VITE_FIREBASE_MEASUREMENT_ID` | Optional (Analytics is non-blocking) |

## Install and start

```bash
# 1. Database (creates role + bhojanmitra and bhojanmitra_test DBs from backend/.env, enables PostGIS)
./scripts/dev_postgres.sh

# 2. Backend
cd backend
pip install -r requirements.txt
alembic upgrade head
uvicorn server:app --host 0.0.0.0 --port 8001 --reload

# 3. Frontend
cd ../frontend
yarn install
yarn start            # Vite on http://localhost:3000
```

Check: `curl http://localhost:8001/api/v1/health` and `curl -i http://localhost:8001/api/v1/ready`.
`/ready` returns **503** until every required dependency (database, PostGIS, migrations at head, Firebase) is OK.

> In the Emergent preview container the backend and frontend are run by supervisor; PostgreSQL is started with
> `./scripts/dev_postgres.sh` (data in `/app/.pgdata`, git-ignored). Re-run that script after a container restart.

## Authentication model

- Firebase proves identity only. `GET /api/v1/me` verifies the Bearer ID token (Admin SDK) and maps `uid` to exactly one
  PostgreSQL `users` row (created on first sign-in, audited as `USER_PROVISIONED`).
- Roles live in PostgreSQL: `organization_memberships` (active membership in a VERIFIED + ACTIVE org), `volunteer_profiles`
  (ACTIVE), `platform_admins` (ACTIVE). `/me` returns `capabilities {donor, ngo, volunteer, admin}` computed server-side;
  frontend route guards use exactly these values.
- Backend dependencies: `get_current_principal`, `require_admin`, `active_organization(<type>)` (validates
  `X-Active-Organization-Id`). Errors: 401 `AUTH_REQUIRED` / `AUTH_INVALID`, 403 `FORBIDDEN`, 503 when Firebase is down.
- Platform Admin is granted only by a trusted operator: `python -m app.cli grant-admin --email <e> --reason "<why>"`.
- `audit_logs` is append-only (database trigger blocks UPDATE/DELETE).

## Google sign-in on non-Firebase domains

- Default: `VITE_FIREBASE_AUTH_DOMAIN=<project>.firebaseapp.com`; Google uses a popup and falls back to a full-page
  redirect only when the popup is blocked.
- The Vite dev server proxies `/__/auth/*` and `/__/firebase/*` to `<project>.firebaseapp.com` so the auth handler can be
  served from the app's own origin (recommended by Firebase for browsers that partition third-party storage).
- To switch to same-origin auth: add `https://<app-host>/__/auth/handler` as an **Authorized redirect URI** on the
  "Web client (auto created by Google Service)" OAuth client in Google Cloud Console → APIs & Services → Credentials,
  then set `VITE_FIREBASE_AUTH_DOMAIN=same-origin`.
- Inside an embedded preview iframe, open the app in a new tab for Google sign-in.

## Organization onboarding & verification

- `POST /organizations` (optional `Idempotency-Key`), `GET/PATCH /organizations/{id}`, `GET /organizations/{id}/members`,
  `GET /admin/organizations` (filters `review_state`, `organization_type`, `q`, pagination), `POST /admin/organizations/{id}/verification-decisions`,
  `GET /notifications`, `POST /notifications/{id}/read`.
- `review_state` is computed by the backend from canonical statuses plus the latest decision: PENDING_VERIFICATION,
  INFORMATION_REQUESTED, INFORMATION_PROVIDED, VERIFIED_ACTIVE, VERIFIED_INACTIVE, REJECTED, SUSPENDED.
- `organization_verification_events` is append-only (database trigger).

## Database migrations

```bash
cd backend
alembic upgrade head                       # apply
alembic revision --autogenerate -m "..."   # after adding models to app/db/models.py
alembic downgrade -1                       # roll back one
```

`scripts/verify_migrations.sh` (with `MIG_DB_URL` pointing to a throwaway database that already holds data at
head) round-trips `0013 → 0010 → 0013` and reports the conservative item-provenance backfill results.

PostGIS is not a trusted extension: on managed hosts a superuser must run `CREATE EXTENSION postgis` (migration
`0001` uses `IF NOT EXISTS`).

## Quality checks

```bash
./scripts/check.sh            # everything below
cd backend && ruff check . && ruff format --check . && pytest
cd frontend && yarn lint && yarn format:check && yarn typecheck && yarn test && yarn build
```

Backend tests run against the real `TEST_DATABASE_URL` database (PostGIS, NUMERIC precision, migration
round-trip, readiness), not mocks.

## API conventions (from `API_SPECIFICATION.md`)

- Base path `/api/v1`; responses `{ "data": …, "meta": { "request_id": … } }`; errors
  `{ "error": { "code", "message", "details" }, "meta": … }`.
- `X-Request-Id` is accepted (UUID) or generated, and returned on every response.
- `Authorization: Bearer <Firebase ID token>`, `X-Active-Organization-Id`, `Idempotency-Key` headers are
  allowed by CORS and supported by the frontend API client; enforcement arrives with the auth milestone.
