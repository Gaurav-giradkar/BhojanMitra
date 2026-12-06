# BhojanMitra — Product & Engineering Documentation

**Documentation pack:** v1.2  
**Status:** Synchronized pre-development baseline  
**Prepared:** 5 December 2026  
**Development environment constraint:** Emergent Standard plan  
**Platform target:** Responsive web application  
**Architecture:** Modular monolith

---

## 1. Document index and versions

| File | Version | Purpose | Primary consumers |
|---|---:|---|---|
| `PRD.md` | 1.1 | Product vision, problem, objectives and product scope | Product owner, team |
| `MVP_SCOPE.md` | 1.1 | First-release inclusions, exclusions and definition of done | Product owner, developers |
| `SRS.md` | 1.1 | Testable functional and non-functional requirements | Developers, QA |
| `USER_ROLES.md` | 1.1 | Roles, permission model and access rules | UX, backend, QA |
| `USER_FLOWS.md` | 1.1 | User journeys, demand/capacity flow and exception paths | UX, frontend, backend, QA |
| `BUSINESS_LOGIC.md` | 1.1 | Eligibility, demand reservations, matching, allocation, capacity, receipts and distribution rules | Backend, QA, product owner |
| `SYSTEM_ARCHITECTURE.md` | 1.1 | Application structure, components, integrations, expiry processing and deployment approach | Technical lead, developers |
| `DATABASE_SCHEMA.md` | 1.2 | Logical data model, entities, relationships, constraints and transaction boundaries | Backend, data, QA |
| `API_SPECIFICATION.md` | 1.2 | REST API conventions, endpoints, request/response contracts | Frontend, backend, QA |
| `UI_UX_SPECIFICATION.md` | 1.1 | Information architecture, screens, states and interaction requirements | UX, frontend, QA |
| `TESTING_STRATEGY.md` | 1.1 | Test levels, scenarios, traceability and release gates | QA, developers |
| `CHANGELOG.md` | 1.2 | Version history and synchronized corrections | Product owner, developers |

## 2. How to use this pack

1. Treat this pack as the current product and engineering baseline.
2. Use `PRD.md` and `MVP_SCOPE.md` for product scope and priorities.
3. Use requirement IDs from `SRS.md` in every implementation task and test.
4. Implement business rules from `BUSINESS_LOGIC.md`; do not duplicate decision logic in UI components.
5. Treat `DATABASE_SCHEMA.md` as the source of truth for entities, ownership, quantity ledgers, relationships and database constraints.
6. Treat `API_SPECIFICATION.md` as the frontend/backend contract. Generate FastAPI Pydantic schemas and OpenAPI from the implementation, then compare the result against this file.
7. Use `USER_ROLES.md`, `USER_FLOWS.md` and `UI_UX_SPECIFICATION.md` together when implementing each role workspace.
8. Use `TESTING_STRATEGY.md` to define tests before or alongside implementation.
9. Update all affected documents when an approved decision changes; never silently change status or quantity semantics.
10. Build in small, independently testable prompts in Emergent. Ask it to inspect and plan before editing code, then approve one bounded task at a time.

## 3. Shared baseline decisions

- The MVP is a responsive web application, not separate native mobile applications.
- Initial application roles are Donor, NGO/Recipient, Volunteer and Admin. Beneficiaries have no direct accounts in MVP.
- Backend architecture is a modular monolith using FastAPI and PostgreSQL/PostGIS.
- Proposed frontend: React + Vite + TypeScript + Tailwind CSS.
- Proposed backend: Python + FastAPI + SQLAlchemy + Alembic.
- Firebase Authentication is proposed for identity; local database records govern BhojanMitra application roles and organization membership.
- Food eligibility is a hard gate. AI extraction cannot certify food safety or override failed policy rules.
- MVP matching/allocation are deterministic and explainable; advanced OR-Tools optimization is deferred until the core workflow is stable.
- Every automatic allocation item references an active receiving-capacity window. There is no silent capacity bypass.
- Outstanding unexpired offers reserve NGO demand separately from accepted incoming quantity.
- One active requirement item per recipient/category/unit is allowed in MVP; requirement create/update is serialized with an organization/category/unit transaction lock.
- Receiving-capacity window create/update is serialized by recipient/category-scope/unit and rejects overlapping active windows.
- Distribution is an append-only inventory event linked to a requirement item. `DISTRIBUTED` reduces inventory and increases fulfilled demand; `DISPOSED` reduces inventory but does not fulfil demand.
- Volunteer reports `presented_quantity`; recipient confirms `received_quantity`, `rejected_quantity` and `unaccounted_quantity`. Only recipient-confirmed received quantity contributes to verified-rescue reporting.
- Admin-assisted volunteer assignment is the MVP baseline. The MVP creates one pickup task per accepted allocation.
- OTP is the default handover verification method; QR is deferred.
- Expiry is processed by an internal scheduled application job; Redis/Celery are not mandatory for this task.
- Registered, offered, accepted, collected, presented, received, rejected, distributed and remaining quantities are distinct records.

## 4. Key demand and quantity formulas

`NetDemand = MAX(0, RequiredQuantity - FulfilledQuantity - UsableInventory - ConfirmedIncomingQuantity)`

`OfferableDemand = MAX(0, NetDemand - OutstandingOfferedQuantity)`

`RemainingCapacity = MAX(0, MaxIncomingQuantity - OutstandingOfferedQuantity - AcceptedNotYetReceiptedQuantity - ActualReceivedQuantityInWindow)`

`PresentedQuantity = ReceivedQuantity + RejectedQuantity + UnaccountedQuantity`

`RemainingInventory = SUM(all inventory movement deltas for the lot)`

All arithmetic requires compatible food category/item and unit. Approved conversions only; never infer meal portions from mass or volume.

## 5. Assumptions and decisions requiring confirmation before a live pilot

These are not confirmed operational or regulatory facts:

1. **Pilot geography:** Not yet selected. Distance thresholds, operating windows and map provider must be set for the selected pilot area.
2. **Food-safety policy:** A qualified food-safety professional must define and approve actual eligibility rules, prohibited categories, time/temperature requirements and handling procedures against currently applicable requirements. This pack deliberately does not invent safe time limits.
3. **Food categories and units:** The active reference catalogue and category granularity must be approved. Categories must distinguish material compatibility, including relevant dietary differences.
4. **Receiving-capacity defaults:** NGO capacity windows and category/unit configuration must be selected for the pilot. Capacity is an incoming limit, not a generalized storage measurement.
5. **OTP settings:** Suggested expiry is 15 minutes with 5 failed attempts. Treat both as configuration values and approve before live use.
6. **Offer expiry:** Suggested initial offer hold is 15 minutes, configurable and approved before implementation.
7. **Organization verification:** Admin-reviewed verification is the MVP process. Evidence requirements and review criteria remain to be defined for the chosen jurisdiction.
8. **Provider choices:** Firebase, Cloudinary, map tiles/geocoding/routing, email and notification providers require account-level configuration, privacy/terms review and secret management.
9. **Emergent Standard:** Confirm the live account's supported integrations, deployment, scheduling, GitHub/export workflow, environment secrets, file limits and credit usage before relying on plan-dependent capabilities. No unverified plan quota is hardcoded.
10. **Hosting scheduler:** Confirm whether the selected deployment provides scheduled commands. If not, run the same idempotent expiry command through an appropriately secured external scheduler/worker.
11. **Retention and privacy:** Define data retention periods and incident evidence access before live operations.

## 6. Cross-document contract rules

- `DATABASE_SCHEMA.md` and `API_SPECIFICATION.md` are jointly versioned to v1.2.
- `BUSINESS_LOGIC.md`, `SRS.md`, `USER_FLOWS.md`, `SYSTEM_ARCHITECTURE.md`, `UI_UX_SPECIFICATION.md` and `TESTING_STRATEGY.md` are aligned to those contracts at v1.1.
- `PRD.md`, `MVP_SCOPE.md` and `USER_ROLES.md` are v1.1. Their product scope and role definitions were clarified and versioned as part of this documentation baseline.
- The API distribution workflow is organization/requirement scoped; distribution items reference both an inventory lot and the requirement item fulfilled.
- The delivery API records volunteer-reported presented quantity before handover and recipient-confirmed receipt quantities after OTP verification.
- Allocation transactions must reserve eligible supply, NGO offerable demand and receiving capacity together.
- Inventory receipt, distribution and adjustment operations append ledger movements and update the stored balance in the same transaction.

## 7. Change control

For every material change, record: decision ID, date, change, reason, affected documents, schema migration impact, API impact, test impact and approver. The database and API contracts must be changed together. Status codes, quantity semantics, permissions and food eligibility gates must never change silently.

## 8. Suggested implementation order

`SRS → USER_ROLES → USER_FLOWS → BUSINESS_LOGIC → UI_UX_SPECIFICATION → SYSTEM_ARCHITECTURE → DATABASE_SCHEMA → API_SPECIFICATION → TESTING_STRATEGY → bounded Emergent implementation prompts`

The dependency order is a planning guide. A module may be prototyped earlier only when its high-risk rules and interfaces are clear and the prototype is not treated as production-ready.

## 9. v1.2 synchronization changelog

- Corrected the inventory-lot balance constraint; lot balance reconciles to movement deltas and may exceed initial quantity only through documented positive adjustment.
- Added outstanding-offer demand reservations and explicit offerable-demand calculation.
- Added a single active recipient/category/unit demand bucket rule for the MVP.
- Linked distribution items to requirement items so distributed quantity fulfils demand without causing demand to reopen.
- Made receiving-capacity window references mandatory for automatic allocation.
- Separated volunteer-reported presented quantity from recipient-confirmed received/rejected/unaccounted quantities.
- Added idempotent scheduled expiry behavior without requiring Redis/Celery.
- Synchronized the SRS, business logic, flows, architecture and testing strategy.
- Added the full UI/UX specification.

**Documentation pack v1.2 — End of README**
