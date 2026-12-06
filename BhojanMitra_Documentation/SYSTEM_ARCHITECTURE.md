# BhojanMitra — System Architecture

**Version:** 1.1  
**Status:** Synchronized implementation baseline  
**Related:** `SRS.md`, `DATABASE_SCHEMA.md`, `API_SPECIFICATION.md`

## 1. Architecture goals

- Deliver the MVP using a small, understandable architecture.
- Keep business rules centralized in the backend.
- Maintain strong relational integrity for supply, demand, allocation and quantity records.
- Support geospatial filtering without prematurely introducing distributed services.
- Keep external providers replaceable behind adapters.
- Fit an incremental, prompt-by-prompt workflow in Emergent Standard.

## 2. Architecture decision

Use a **modular monolith** with a responsive web frontend and a single FastAPI backend. Domain modules are separated in code, but deploy as one backend application and use one PostgreSQL database for the MVP.

Microservices, event streaming platforms and a complex multi-cloud setup are explicitly out of scope.

## 3. Logical architecture

```mermaid
flowchart TB
  subgraph Client[Client layer]
    WEB[React + Vite + TypeScript]
    ROLE[Donor / NGO / Volunteer / Admin views]
  end
  subgraph Backend[FastAPI modular monolith]
    API[API routers and request validation]
    AUTH[Authentication and authorization]
    DOMAIN[Domain services]
    ELIG[Eligibility service]
    DEMAND[Demand and inventory service]
    MATCH[Matching and allocation service]
    OPS[Volunteer, pickup and delivery service]
    AUDIT[Audit and notification service]
  end
  DB[(PostgreSQL + PostGIS)]
  IDP[Firebase Authentication]
  MEDIA[Cloudinary - optional media storage]
  MAP[Map tiles / geocoding / routing provider]
  WEB --> API
  ROLE --> WEB
  WEB --> IDP
  API --> AUTH
  AUTH --> IDP
  API --> DOMAIN
  DOMAIN --> ELIG
  DOMAIN --> DEMAND
  DOMAIN --> MATCH
  DOMAIN --> OPS
  DOMAIN --> AUDIT
  DOMAIN --> DB
  API -. signed upload / asset metadata .-> MEDIA
  WEB -. map display .-> MAP
```

## 4. Technology baseline

| Layer | Proposed technology | Use |
|---|---|---|
| Frontend | React + Vite | Responsive single-page web application |
| Language | TypeScript | Frontend type safety |
| Styling | Tailwind CSS | Responsive UI and shared design tokens |
| Backend | Python + FastAPI | REST API and domain services |
| Database | PostgreSQL + PostGIS | Transactional records and geographic queries |
| ORM | SQLAlchemy | Persistence and query layer |
| Migrations | Alembic | Versioned database changes |
| Authentication | Firebase Authentication | User identity and token issuance |
| Media | Cloudinary | Optional uploaded image/document assets |
| Maps | MapLibre + OpenStreetMap-compatible services | Map display; geocoding/routing provider to be selected |
| Background jobs | Redis + Celery | Optional later for asynchronous tasks |
| Optimization | Google OR-Tools | Optional later for constrained allocation/routing |
| Frontend hosting | Vercel or compatible host | Web application deployment |
| Backend hosting | Render or compatible host | API deployment |

This is a proposed stack, not a claim that every service is automatically provisioned by Emergent. Confirm the actual Emergent Standard account's supported integrations, export/GitHub workflow, environment-secret support, hosting and credit usage before selecting plan-dependent implementation paths.

## 5. Frontend architecture

### 5.1 Application areas

- Public/authentication pages.
- Donor workspace.
- NGO workspace.
- Volunteer task workspace.
- Admin operations console.

### 5.2 Frontend responsibilities

- Render role-specific screens and navigation.
- Collect and validate basic form input for usability.
- Call versioned backend APIs.
- Display backend-authoritative statuses and allowed actions.
- Keep loading, empty, error, permission-denied and offline/network-error states visible.
- Never implement security or critical business constraints only in the browser.

### 5.3 Suggested project structure

```text
frontend/
  src/
    app/                 # router, providers, app shell
    components/          # shared UI components
    features/
      auth/
      organizations/
      donations/
      eligibility/
      ngo-demand/
      inventory/
      matching/
      allocations/
      volunteers/
      deliveries/
      distribution/
      admin/
    lib/                 # API client, auth client, formatters
    types/               # shared frontend types
    styles/
```

Feature folders should own their screens, API calls, types and UI components. Shared components should not contain domain rules.

## 6. Backend modular monolith

### 6.1 Backend modules

- `auth`: identity-token verification and current-user context.
- `users`: user profiles and account state.
- `organizations`: organization profiles, memberships and verification.
- `donations`: donation and item lifecycle.
- `eligibility`: rule execution, review queue and results.
- `demand`: NGO requirements, inventory, fulfilled quantity, net-demand and offerable-demand calculations.
- `matching`: hard filters, candidate ranking and reason codes.
- `allocations`: supply, demand and capacity reservations, acceptance, release and concurrency safeguards.
- `volunteers`: profiles, availability and vehicles.
- `tasks`: assignment and pickup/delivery task state machine.
- `verification`: OTP issue and confirmation.
- `distribution`: receipt ledger, append-only distribution events and requirement fulfilment.
- `incidents`: exception and incident management.
- `notifications`: in-app notifications.
- `analytics`: read-only operational aggregates.
- `audit`: append-only audit events.

### 6.2 Suggested backend structure

```text
backend/
  app/
    main.py
    core/                # settings, logging, errors, security
    api/v1/              # routers and dependency injection
    modules/
      auth/
      users/
      organizations/
      donations/
      eligibility/
      demand/
      matching/
      allocations/
      volunteers/
      tasks/
      verification/
      distribution/
      incidents/
      notifications/
      analytics/
      audit/
    db/                  # SQLAlchemy models, session, migrations
    integrations/        # Firebase, Cloudinary, maps adapters
    tests/
  alembic/
```

Each module should separate API schemas, domain/service logic and persistence models. API handlers should be thin and must not embed large business algorithms.

## 7. Request and identity flow

1. User signs in using Firebase Authentication.
2. Frontend receives an identity token from the identity provider.
3. Frontend sends token as `Authorization: Bearer <token>` to the API.
4. FastAPI verifies token signature, issuer, audience and expiry using the provider's supported verification library.
5. Backend maps provider identity to the local `users` record.
6. Backend loads active membership/volunteer/admin context.
7. Endpoint checks resource ownership, role and current state.
8. Domain service performs the operation in a database transaction.
9. The API returns a typed response and records audit events for critical actions.

The backend must not trust user ID, role, organization ID or status supplied only in a request body.

## 8. Database architecture

- PostgreSQL is the system of record for operational data.
- PostGIS stores and queries verified organization and pickup coordinates.
- SQLAlchemy handles persistence; Alembic manages schema versions.
- Use foreign keys, unique constraints, check constraints and transactions.
- Use `NUMERIC` for quantities, not binary floating-point.
- Store timestamps in UTC (`TIMESTAMPTZ`).
- Keep audit and state-history records separate from mutable current-state columns.
- Use database transactions/row locking for supply, demand and capacity reservations, inventory movements, receipt creation and OTP consumption.
- Enforce the requirement-bucket rule and derive fulfilled demand from distribution ledger events.

See `DATABASE_SCHEMA.md` for the logical schema.

## 9. Integration boundaries

### Authentication

Firebase Authentication is the proposed identity provider. The backend adapter verifies tokens; local application permissions remain in the BhojanMitra database.

### Media storage

If Cloudinary is used, clients should upload through a controlled signed/direct-upload process. The application stores provider asset ID, secure URL and metadata, not binary media in relational tables. Uploaded images are supporting evidence or extraction input, never proof of food safety.

### Maps and geospatial

Use PostGIS for nearby-recipient filtering. MapLibre can render maps. Tile, geocoding and routing providers must be chosen and configured separately; OpenStreetMap data attribution and provider usage policies must be respected. A map route is a recommendation, not confirmation of vehicle availability.

### Notifications

MVP uses in-app notifications and status views. External email/SMS/WhatsApp/push providers are adapters and can be added later. Do not hardwire provider calls into domain logic.

### Background work and scheduled expiry

The MVP must run an internal expiry processor for donation availability windows, unexpired allocation offers and handover challenges. Implement the business operation as an idempotent application service/management command, for example `python -m app.jobs.process_expiries`. Invoke it on a configured schedule using a hosting-supported scheduler or a small protected worker process. Do not expose it as a public HTTP endpoint.

The job must use database transactions/row locks, safe system-actor audit events and exactly-once release semantics. Repeated or concurrent executions must not release an accepted allocation or release the same reservation twice.

Redis/Celery are not mandatory for this expiry job. Add them only if the application later needs meaningful asynchronous queues, retries or higher-volume scheduled work. If external side effects are introduced, persist critical state first and consider an outbox pattern.

### Optimization

MVP uses deterministic matching and constrained sequential allocation. OR-Tools is an optional enhancement; all hard eligibility, supply, demand and capacity constraints remain enforced by the backend regardless of solver output.

## 10. Security and privacy architecture

- Verify all identity tokens server-side.
- Enforce resource-level authorization in every endpoint.
- Store secrets in environment variables or a managed secret store.
- Do not log identity tokens, OTPs, passwords or sensitive declarations.
- Use HTTPS in deployed environments.
- Validate file type/size and restrict upload access.
- Keep beneficiary personal data out of the initial schema.
- Apply least privilege to database and provider credentials.
- Record privileged decisions and quantity adjustments in audit history.

## 11. Deployment environments

Minimum environments:

- `local/development`: developer test data and local services.
- `staging`: integration and acceptance validation using non-production data.
- `production/pilot`: restricted access and real operational data after policy review.

Configuration must be environment-based. No production secrets or personal data should be copied into prompts, public repositories or test fixtures.

A deployment plan must identify: frontend host, backend host, PostgreSQL host, backup procedure, environment variables, domain/TLS, monitoring and rollback method. Confirm these options against the current Emergent Standard plan before relying on an Emergent-hosted deployment.

## 12. Observability

Log:
- Request correlation ID.
- Endpoint and response status.
- Authenticated actor ID (not token).
- Domain event ID and entity reference.
- Error class and safe diagnostic context.
- Duration and dependency failures.

Audit logs and application logs serve different purposes. Audit records are structured business evidence; technical logs support diagnosis. Never expose OTP or private user data in either.

## 13. Architecture quality gates

- All business rules are centralized in domain services.
- All protected endpoints use shared auth/authorization dependencies.
- Cross-organization access tests exist.
- Allocation uses transaction-safe supply, outstanding-demand and capacity reservations.
- State changes are validated server-side.
- Database migrations can build a clean database.
- Integration adapters can be disabled/replaced through configuration.
- Core lifecycle works without AI, predictive models or paid mapping features.
