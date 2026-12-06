# BhojanMitra Documentation — Change Log

## v1.2 — Synchronized pre-development baseline

**Scope:** Align the product/engineering documentation with Database Schema v1.2 and API Specification v1.2.

### Corrected
- Removed the invalid `inventory_lots.remaining_quantity <= received_quantity` constraint. The lot balance is non-negative and reconciles to inventory movement deltas; it may exceed initial quantity only after a documented adjustment-in.
- Added demand reservation for outstanding unexpired allocation offers. `OfferableDemand` is calculated separately from `NetDemand`.
- Added the MVP rule of one active requirement item per recipient/category/unit to prevent the same stock and incoming quantity from being deducted across multiple concurrent demand lines.
- Defined fulfilment accounting: `DISTRIBUTED` reduces inventory and increases linked requirement fulfilment; `DISPOSED` reduces inventory but does not fulfil demand.
- Made a valid receiving-capacity-window reference mandatory for automatic allocation.
- Separated volunteer-reported `presented_quantity` from recipient-confirmed `received_quantity`, `rejected_quantity` and `unaccounted_quantity`; updated PRD/MVP measurement language.
- Defined organization/requirement-scoped append-only distribution records. Each distribution item references an inventory lot and the requirement item it fulfils.
- Defined task/delivery attempt and receipt sequencing. Failed delivery attempts do not count as received quantity.
- Added idempotent scheduled expiry behavior without requiring Redis/Celery.

### Documents updated
- `DATABASE_SCHEMA.md` — v1.2
- `API_SPECIFICATION.md` — v1.2
- `PRD.md` — v1.1
- `MVP_SCOPE.md` — v1.1
- `USER_ROLES.md` — v1.1
- `BUSINESS_LOGIC.md` — v1.1
- `SRS.md` — v1.1
- `USER_FLOWS.md` — v1.1
- `SYSTEM_ARCHITECTURE.md` — v1.1
- `TESTING_STRATEGY.md` — v1.1
- `UI_UX_SPECIFICATION.md` — v1.1 (added as the missing design specification)
- `README.md` — pack v1.2

`PRD.md` and `MVP_SCOPE.md` are v1.1 with clarified quantity terminology. `USER_ROLES.md` is v1.1 with clarified quantity-integrity responsibilities; the role model was retained.

## v1.1 — Database/API alignment

- Added NGO receiving capacity windows, delivery attempt creation, receipt records and inventory adjustment records to the database/API design.

## v1.0 — Initial product and engineering baseline

- Established the product definition, MVP scope, role model, business workflows and proposed technical architecture.
