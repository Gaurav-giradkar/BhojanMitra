# BhojanMitra — Working PRD / Progress

## Original problem statement
Build BhojanMitra from scratch, following `BhojanMitra_Documentation/` (pack v1.2), which is the source of truth.
Stack (mandated): React + Vite + TypeScript + Tailwind; FastAPI + SQLAlchemy + Alembic; PostgreSQL + PostGIS;
Firebase Authentication; modular monolith. Do not swap in MongoDB, and do not swap Firebase without approval. No mocks. No invented business rules.

## Personas
Donor, NGO/Recipient, Volunteer, Admin (beneficiaries have no accounts in the MVP).

## Milestones
- [x] **M1 Project foundation** (2026-12-06)
  - Backend: app factory, request-id middleware, error envelope, settings (fails fast), SQLAlchemy base with naming conventions, session, readiness checks, Firebase Admin adapter, 16 empty module packages, `/api/v1/health`, `/api/v1/ready`
  - Alembic: env with GeoAlchemy2 helpers; migration 0001 adds the postgis, pgcrypto and citext extensions
  - Local PostgreSQL 15 + PostGIS 3.3.2 via `scripts/dev_postgres.sh` (data in /app/.pgdata)
  - Frontend: Vite shell, sidebar and workspaces, live System Status page, API client, Firebase client init
  - Tooling: ruff, prettier, eslint, tsc, pytest (20, real PG), vitest (8), public regression suite (11), `scripts/check.sh`
- [x] **M2 Firebase Authentication & identity** (2026-12-06)
  - Admin SDK (service-account JSON via secret store), token verification with revocation and disabled-user checks, 10s clock skew
  - Migration 0002: users, platform_admins, organizations, organization_memberships, volunteer_profiles, audit_logs (append-only trigger)
  - GET/PATCH /api/v1/me, principal and capabilities, require_admin, active_organization() dependency, grant-admin CLI
  - Frontend: Email/Password + Google sign-in, AuthProvider, RequireAuth (server capabilities), Account page, sign-out, optional Analytics
  - Tests: backend 32 (incl. live Firebase), public 27, frontend 12; testing agent iteration_2 passed (2 minor fixes applied)
- [x] **M3 UI/UX shell, onboarding, admin verification** (2026-12-06)
  - Google: popup + redirect fallback, error mapping, iframe notice, /__/auth proxy; same-origin mode needs the OAuth redirect URI added by the user
  - Design system (Button, Field, Card, Banner, Badge, Dialog, PageHeader, Skeleton/Empty/Error), role-based shell, org selector, notifications, banners
  - Onboarding wizard (local draft and idempotent submit), org detail and edit, admin queue and detail with decisions and history
  - Backend: migrations 0003 (verification events, notifications, idempotency) and 0004 (member_updated_at); 44 backend, 44 public and 16 frontend tests
- [ ] Later: organizations → donations/eligibility → demand/inventory/capacity → matching/allocation → tasks → delivery/OTP/receipt → distribution → admin/incidents/audit → expiry job

## Blockers / open decisions
- Open: email uniqueness, and whether unverified emails are blocked (not decided by the docs).
- Production PostgreSQL+PostGIS host not chosen. The Emergent deploy target does not provide PostgreSQL.
- Documentation contradictions G1–G4 from the analysis are still unresolved (e.g. pickup shortfall, net vs offerable ranking).

## 2026-12-06 — Same-origin auth prep + multi-org Donor/NGO contexts
- Google OAuth client now accepts redirect URI `<preview>/__/auth/handler` (createAuthUri probe → 302 to account chooser, no redirect_uri_mismatch).
- Vite proxies `/__/auth/*` to `bhojanmitra-4b958.firebaseapp.com` (handler, handler.js, iframe → 200).
- Pending: set secret VITE_FIREBASE_AUTH_DOMAIN=`same-origin` (firebase.ts resolves it to window.location.host), restart frontend, then user verifies Google sign-in in a normal tab. Google sign-in NOT marked complete.
- Multi-org: sidebar workspace entry follows the ACTIVE org (Locked/Access); selector shows type; switching on /donor↔/ngo navigates; workspace pages check active-org context and offer switch; NGO/Donor modules listed as "Not available yet"; active org stored per user id.
- Tested: iteration_5 (all flows pass; backend 44+44+25).
- Remaining modules (not built): donation registration & eligibility, NGO demand, inventory + ledger, receiving capacity windows, matching & allocation, incoming offers, pickup & delivery, OTP receipt, NGO distribution, volunteer onboarding/tasks.
- Open: platform terms acceptance step (USER_FLOWS §2 step 4) needs terms text; no way to archive test organizations.
- 2026-12-06 (later): secure-settings save for VITE_FIREBASE_AUTH_DOMAIN never arrived (card skipped twice). Same-origin enabled via preview-only flag VITE_FIREBASE_AUTH_SAME_ORIGIN=true in git-ignored frontend/.env. Production builds lack the /__/auth proxy and the flag, so they fall back to firebaseapp.com.
- iteration_6: popup + redirect both route via <preview>/__/auth/handler; Google accepts redirect_uri; /me 200 with token, 401 without/invalid. Awaiting user's manual Google sign-in in a normal Chrome tab.

## 2026-12-06 — Donor Workspace (frontend on existing donation/eligibility APIs)
- Routes: /donor (dashboard), /donor/donations (list, status filter, search, paging), /donor/donations/new, /donor/donations/:id, /donor/donations/:id/edit
- Dashboard: total + per-status counts (backend summary now returns total_donations, status_counts), recent 5, no-policy banner, empty/loading/error states
- Form: multiple items (category/qty/unit/prepared/use-by/handling notes), pickup address (prefilled from org) + window, notes, policy declarations; Save draft / Submit with Idempotency-Key + double-click guard
- Detail: items, pickup, eligibility checks + rule reasons, reviewer notes, timeline, photos (existing Emergent object storage, draft only), cancel (reason unless draft), info-request response, re-run eligibility with declaration confirmation
- Tests: backend 7 new (test_donor_workspace.py), all backend pass; frontend 10 new, 26 total pass
- Blockers: Firebase config/service account absent in this environment (browser sign-in impossible, UI not verified e2e); no donation-level title field in schema; expiry job not scheduled; evaluator gaps (missing use-by passes, missing prepared_at downgrades FAIL to review) are pre-existing backend logic
- 2026-12-06 (later): Firebase web config + service account added; /ready firebase_auth ok (revocation checks on). Browser-verified: sign-in, dashboard, multi-item create+submit, list badges, re-run eligibility dialog -> rule reasons + history. Seeded local test donor (see test_credentials.md), org "E2E Test Kitchen" (verified), synthetic policy "e2e-test-1" published in local dev DB only. Testing agent iteration_2 aborted (no findings).

## 2026-12-06 — Admin Operations + NGO–Donor connection (migration 0006)
- Tables: ngo_food_requests, receiving_capacity_windows, allocations (partial unique live pair), allocation_events (append-only), donor_ngo_connections
- APIs: /ngo/requests, /ngo/capacity-windows, /ngo/offers (+accept/reject), /connections (+coordination), /admin/operations/overview, /admin/matching/donations(+/candidates), /admin/ngo-requests, /admin/allocations (GET, POST authorize w/ Idempotency-Key)
- Rules: same-unit matching (any category), partial split, eligibility PASS/APPROVED, supply/demand/capacity checked under row locks, no overrides, admin conflict-of-interest block (also on eligibility review), contacts only after acceptance
- UI: /admin (Operations), /admin/eligibility, /admin/matching/:id, /ngo, /connections/:id, connections card on donor dashboard + NGO workspace
- Tests: backend all pass (6 new in test_allocations.py); frontend 26 pass; browser E2E verified by main agent; testing agent iteration_3 aborted (no findings)
- Not built: offer withdrawal by admin, expiry of offers, notification deep links, pickup/delivery/OTP modules

## 2026-12-06 — Runtime fix
- Root cause: pod restart; PostgreSQL was started manually (pg_ctl) and not supervisor-managed, so it stayed down -> /ready 503, /me 500. 502/404 + Vite disconnect were transient during restart.
- Fix: /etc/supervisor/conf.d/bhojanmitra-postgres.conf runs postgres from /app/.pgdata/data (autostart/autorestart). If /etc is ever reset, rerun `bash /app/scripts/dev_postgres.sh`.

## 2026-12-06 — Allocation integrity (P0–P2) + eligibility + offer lifecycle (migrations 0007, 0008)
- Category compatibility: same category implicit; cross-category only via active rows in food_category_compatibilities (directional, policy_reference required; none seeded). Enforced in candidates and authorize (CATEGORY_INCOMPATIBLE). Allocations carry food_category_code (donation-side bucket); supply is per (category, unit), never pooled.
- Capacity windows: org-wide scope; advisory lock per org/unit + overlap check (CAPACITY_WINDOW_OVERLAP); legacy overlaps block allocation (CAPACITY_CONFIGURATION_CONFLICT); window row lock prevents over-allocation.
- Demand bucket: one OPEN request per org/category/unit (advisory lock + partial unique index); DUPLICATE_ACTIVE_REQUIREMENT returns existing id; POST /ngo/requests/{id}/increase (qty + reason, audited before/after/added).
- Eligibility: missing use-by / preparation facts never pass; take rule missing_outcome or outcome.
- Offers: WITHDRAWN (admin, reason) and EXPIRED (expires_at; default OFFER_EXPIRY_MINUTES=120, per-offer expires_in_minutes); accept after expiry -> OFFER_EXPIRED; expire job idempotent (SKIP LOCKED); cron .emergent/crons.yml every 15 min -> POST /api/v1/internal/cron/expiries (WEBHOOK_CRON_SECRET).
- Tests: backend 85 pass (14 new in test_integrity.py); frontend 26 pass.
- Remaining (not built): volunteer/pickup/delivery/OTP, receipt, inventory, distribution, judge demo mode, Google profile autofill, event donations, policy admin UI.

## 2026-12-06 — Logistics, inventory, distribution, incidents, landing + demo (migrations 0009, 0010) — UNTESTED by user request
- Volunteer profile (service area, transport, capacity, availability) + admin verification; /volunteer workspace
- Pickup task auto-created on NGO acceptance (unique per allocation); admin assign/reassign; volunteer accept/decline, PICKED_UP → IN_TRANSIT → DELIVERED; append-only task_events timeline
- OTP: NGO issues 6-digit code (salted SHA-256 stored, 30 min, 5 attempts, single use, superseded on reissue); volunteer verifies + presented qty per donation item; NGO confirms accepted/rejected/unaccounted (must sum to presented); only accepted creates inventory lots + RECEIPT movement; discrepancy auto-incident
- Inventory: lots with use-by, append-only movements (unique source key), balance derived; dispose with reason; quarantined/expired lots blocked
- Distribution: RESERVED (reserves stock) → CONFIRMED (deducts) / CANCELLED (releases); beneficiary count
- Incidents: report (org/volunteer), admin investigate/resolve, CRITICAL food-quality/spoilage quarantines lot, resolve can release lot
- Landing page at / with lifecycle + demo; POST /api/v1/demo/session (DEMO_MODE_ENABLED) creates per-click Firebase custom-token user + fictional demo org (is_demo); demo/real boundary in matching and volunteer assignment; DEMO MODE banner with reset; no admin demo

## M0 — Core data integrity (Prompt 1 of 5) — implemented 2026-12, NOT executed/tested (Codex verifies)
- F-01: `allocation_item_reservations` (composite FKs enforce same donation; deferred trigger enforces sum == allocation qty), `allocations.provenance_status` (VERIFIED | LEGACY_UNRESOLVED), `receipt_items.reservation_id`. Migration 0011 (additive, conservative backfill). Admin matching UI pre-fills items by earliest use-by; admin must confirm. Tasks/OTP/receipt use only reserved items; legacy unresolved allocations blocked from accept/assign/progress/OTP/receipt.
- F-02: confirm_distribution rechecks expiry/quarantine/stock under lot locks (LOT_EXPIRED / LOT_NOT_DISTRIBUTABLE).
- F-03: quarantine release blocked while other unresolved CRITICAL FOOD_QUALITY/SPOILAGE incidents exist (QUARANTINE_RELEASE_BLOCKED); lot-then-incident lock order.
- F-06: `_check_unit` enforces unit decimal_places (trailing zeros ignored, never rounds), positivity; applied to allocation items, OTP, receipt.
- Tests added (not run): app/tests/test_f01_item_provenance.py, test_f02_distribution_expiry.py, test_f03_quarantine_release.py, test_f06_unit_precision.py, helper m0_flow.py
- Next: Prompt 2 (F-04, F-05, F-07 ...) after Codex audit.

## M0 correction (legacy reservation integrity) — implemented, NOT executed/tested
- Legacy bucket holds subtracted in item allocatable_quantity (matching UI), explicit LEGACY_HOLD_CONFLICT check in authorize.
- Admin workflow: GET /api/admin/allocations/legacy-unresolved, POST /api/admin/allocations/{id}/resolve-provenance (provenance.py); audit via allocation_events PROVENANCE_RESOLVED + audit_logs before/after. UI: Operations → Unresolved historical allocations.
- Trigger fix: 0011 function corrected + migration 0012 re-applies (validates OLD and NEW allocation on move).
- Tests: app/tests/test_m0_legacy_resolution.py

## Consolidated M1–M4 pass (2026-12) — executed against local isolated PostgreSQL 15/PostGIS
- Env: local cluster via scripts/dev_postgres.sh (/app/.pgdata); backend/.env + frontend/.env created locally (gitignored).
- Added: receipt-shortfall reconciliation (request reopen / shortfall record), volunteer UNAVAILABLE + duplicate-assignment guard with row lock,
  admin category-compatibility API + UI, notifications read-all, legacy-unresolved pagination, migration 0013 (movement sign + non-negative lot balance trigger),
  scripts/verify_migrations.sh, isDemoSession guard when Firebase unconfigured.
- Results: backend 140 passed / 3 skipped (Firebase live) twice consecutively; frontend typecheck/lint/format/vitest 26/26/build OK; migration round-trip 0013→0010→0013 OK.
- BLOCKED: browser E2E + /app/tests public suites (Firebase config missing).
- Open questions (undocumented, not built): volunteer service-area/transport-capacity/scheduling overlap rules; inventory adjustments/transfers/consumption semantics; NGO request field editing beyond increase/cancel; user/role management UI; policy re-evaluation of already-evaluated donations; BhojanMitra_Documentation/ pack missing from repo.
