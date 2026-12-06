# BhojanMitra — Business Logic Specification

**Version:** 1.1  
**Status:** Synchronized development baseline  
**Related:** `SRS.md`, `DATABASE_SCHEMA.md`, `API_SPECIFICATION.md`

## 1. Purpose and governing principles

This document defines deterministic business rules for donation eligibility workflow, NGO demand reconciliation, matching, allocation, task execution, quantity reconciliation, handover verification and exceptions.

Principles:
1. Eligibility is a hard gate, never a ranking score.
2. Only verified active recipient organizations may receive offers.
3. Demand is calculated from compatible, unit-consistent records.
4. Supply reservations must be transaction-safe.
5. A recommendation is not an accepted allocation or completed delivery.
6. Every material decision and quantity change is traceable.

## 2. Quantity model

Each quantity is represented by a numeric value and a unit code. Initial supported units are configurable (for example portion, kg, g, L, mL or package), but units are not interchangeable by default.

Rules:
- Do not add or compare quantities with incompatible units.
- A conversion is allowed only when an explicit, approved conversion rule exists for the relevant item/category.
- Do not infer meal portions from kilograms, packages or volume.
- Preserve source quantity, unit and any normalized quantity separately if conversion is approved.
- Use decimal arithmetic suitable for measured quantities; avoid binary floating-point arithmetic for persisted quantity calculations.

## 3. Donation eligibility

### 3.1 Result states

- `PENDING`: validation has not completed.
- `PASS`: all configured mandatory eligibility conditions pass.
- `REVIEW_REQUIRED`: information is uncertain, incomplete in a reviewable way or requires human judgment.
- `FAIL`: one or more mandatory conditions fail.

### 3.2 Workflow

1. Validate required fields and formats.
2. Execute the active version of the approved eligibility ruleset.
3. Store rule version, individual rule outcomes and overall result.
4. `PASS` may make donation available.
5. `REVIEW_REQUIRED` places donation on hold and creates an Admin review item.
6. `FAIL` blocks matching and allocation.
7. Any material amendment to food facts, preparation/availability timing or relevant declarations triggers revalidation.

### 3.3 Policy boundary

The platform must not invent or hardcode food safety time/temperature thresholds, prohibited categories or handling instructions without an approved policy source. A qualified food-safety professional must define and review the active policy for the pilot jurisdiction. AI or image analysis may extract facts but cannot certify safety.

### 3.4 Admin review

Admin decisions are `APPROVE`, `REJECT` or `REQUEST_INFORMATION`. An approval only advances a case when every mandatory policy gate is satisfied. It cannot override a failed mandatory rule by an undocumented exception. Policy changes require versioning and a new evaluation.

## 4. Demand reconciliation and reservations

For one active requirement item and compatible food category/unit, calculate the following quantities separately:

- `FulfilledQuantity`: sum of append-only `DISTRIBUTED` distribution items linked to the requirement item. `DISPOSED`, `CONSUMPTION` and stock corrections do not count as beneficiary fulfilment.
- `UsableInventory`: sum of remaining quantity in compatible `USABLE` inventory lots owned by the recipient. `ON_HOLD`, `EXPIRED`, `CONSUMED` and `DISPOSED` lots are excluded.
- `ConfirmedIncomingQuantity`: accepted allocation quantity that has not yet been accounted for by a verified receipt outcome. For each accepted allocation item, subtract cumulative `received + rejected + unaccounted` quantities from its accepted quantity; floor at zero. A failed delivery attempt without a receipt does not reduce confirmed incoming.
- `OutstandingOfferedQuantity`: unexpired `OFFERED` allocation-item quantity reserved against this requirement item but not yet accepted.

Formulas:

`NetDemand = max(0, RequiredQuantity - FulfilledQuantity - UsableInventory - ConfirmedIncomingQuantity)`

`OfferableDemand = max(0, NetDemand - OutstandingOfferedQuantity)`

Rules:
- Requirement, inventory, distribution and incoming quantities must refer to compatible food category/item and unit.
- For MVP, a recipient may have only one active requirement item for the same food category and unit. Serialize create/update checks using a transaction-scoped advisory lock keyed by recipient/category/unit, then consolidate concurrent requests into that active item. Food categories must be granular enough to represent material compatibility differences; free-text descriptions alone do not establish compatibility.
- Tentative match candidates do not reserve demand. Unexpired `OFFERED` allocations reserve `OfferableDemand`, but are not confirmed incoming.
- When an offer is accepted, its amount moves atomically from outstanding offered quantity to confirmed incoming; it must not be counted twice.
- When a receipt is verified, the accepted incoming amount is reduced by `received + rejected + unaccounted`; positive received quantity becomes usable inventory. Rejected and unaccounted amounts do not become inventory.
- When food is distributed, usable inventory decreases and fulfilled quantity increases by the same amount, so a completed distribution does not reopen the same requirement. Distribution may be recorded against a fulfilled or historical requirement item; it must not be blocked merely because the demand window has closed.
- Disposal or an unexplained stock adjustment reduces inventory but does not count as fulfilled demand; the requirement may therefore show increased unmet demand.
- Do not let net or offerable demand become negative. Recalculate after requirement, inventory, offer, acceptance, receipt, distribution, cancellation or expiry changes.
- `ngo_requirements.status` is a maintained projection: set it to `FULFILLED` only when every requirement item has `NetDemand = 0`; reopen it to `ACTIVE` if a later rejection, cancellation or stock adjustment makes net demand positive again. A pending unaccepted offer does not fulfil demand.
- Stale demand must be rechecked immediately before allocation commit.


## 5. Matching

### 5.1 Hard filters

A recipient candidate is eligible only when all conditions are true:

1. Recipient organization status is `VERIFIED` and `ACTIVE`.
2. Donation eligibility is `PASS`.
3. Food category/item is compatible with recipient requirement.
4. Offerable demand is positive after outstanding offers are reserved.
5. A compatible active receiving-capacity window exists and has remaining capacity.
6. Donation availability and capacity-window timing overlap; exact scheduled delivery feasibility is rechecked when Admin schedules the task.
7. Recipient is not suspended or blocked for the relevant operation.

A missing location or missing operating-time information must be surfaced as unknown and routed to manual review/decision; do not fabricate a distance or feasible route.

### 5.2 Deterministic ranking for MVP

After hard filters, sort candidates using this lexicographic order:

1. Higher recipient urgency, where urgency is an explicitly declared and time-bounded requirement priority.
2. Earlier required-by deadline.
3. Greater offerable demand for the compatible item/unit.
4. Shorter verified geographic distance from pickup to recipient, when both coordinates are valid.
5. Stable recipient ID as the final tie-breaker.

Store the criteria and values used for each recommendation. Do not use an opaque AI score in MVP. Ordering can be revised after the pilot through a documented decision.

## 6. Receiving capacity windows

A receiving-capacity window defines the maximum additional incoming quantity a recipient can accept during a specified time interval. It is not current inventory or general storage capacity.

`RemainingCapacity = max(0, MaxIncomingQuantity - OutstandingOfferedQuantity - AcceptedNotYetReceiptedQuantity - ActualReceivedQuantityInWindow)`

Rules:
- Offered and accepted allocations reserve capacity. On verified receipt, the pending reservation is replaced by recipient-confirmed received quantity in that window.
- Rejected and unaccounted quantities are not counted as actual received capacity.
- Active windows with the same recipient, category scope and unit must not overlap; serialize capacity-window create/update checks with a transaction-scoped advisory lock keyed by recipient/category-scope/unit. A category-specific window takes precedence over an organization-wide (`food_category_code = null`) window; do not add the two limits together.
- The matching run selects an applicable window overlapping the donation availability interval as a provisional feasibility check. Admin must revalidate the selected window against the scheduled task interval before assignment.
- Every automatic MVP allocation item must reference a capacity window. Missing capacity blocks allocation until the NGO creates/updates a valid window.
- Capacity changes may not reduce a window below existing offered, accepted or received commitments.
- Lock the capacity window during allocation commit and receipt confirmation.

## 7. Allocation

### 7.1 Constraints

For every donation item:

`Sum(active_reserved_or_committed_allocations) <= eligible_available_quantity`

For every recipient requirement line:

`OutstandingOfferedQuantity <= NetDemandAtCommitTime` (where `NetDemand` already subtracts accepted incoming). Equivalently: `Fulfilled + UsableInventory + ConfirmedIncoming + OutstandingOffered <= RequiredQuantity`.

For each recipient:

`AllocationQuantity <= remaining_receiving_capacity`

All values must use compatible units.

### 7.2 MVP allocation procedure

1. Begin a transaction and lock/re-read the donation item, requirement item, inventory, accepted incoming, outstanding offers and selected capacity window.
2. Recalculate remaining eligible supply, `NetDemand`, `OfferableDemand` and remaining receiving capacity.
3. Calculate the candidate allocation quantity as the minimum of remaining eligible supply, candidate `OfferableDemand` and remaining receiving capacity.
4. Apply any configured operational minimum/maximum quantity, if one exists; do not invent one in code.
5. Create an offer/reservation with a unique allocation ID, mandatory capacity-window reference and configurable expiry.
6. Commit the supply, demand and capacity reservations in the same transaction only if all invariants still hold.
7. Continue to the next ranked recipient if supply and offerable demand remain.

### 7.3 Reservation lifecycle

- `OFFERED`: quantity is held temporarily while the NGO decides.
- `ACCEPTED`: NGO accepted; quantity becomes confirmed incoming/committed.
- `REJECTED`: release reservation.
- `EXPIRED`: release reservation after response deadline.
- `CANCELLED`: release only through authorized, audited cancellation.
- `PICKUP_ASSIGNED`, `PARTIALLY_COLLECTED`, `COLLECTED`, `IN_TRANSIT`, `PARTIALLY_DELIVERED`, `DELIVERED`, `PARTIALLY_RECEIVED`, `RECEIVED`, `PARTIALLY_DISTRIBUTED`, `DISTRIBUTED`: track subsequent execution at allocation/item level; these states do not release committed donor supply.
- `EXCEPTION`: operation requires resolution; quantities remain explicitly reconciled.

Suggested initial offer TTL is 15 minutes, configurable. Expiry must be processed idempotently and must not release a reservation that has already been accepted. There is no manual capacity bypass in the MVP: if no applicable active capacity window exists, an automated offer cannot be created.

### 7.4 Concurrency and retries

Allocation creation must run in a database transaction using row locking or an equivalent concurrency-safe strategy. Use idempotency keys for client retries where appropriate. A failed/competing request should return a conflict and refresh current availability; it must not create a second reservation.

### 7.5 Rejection and rematching

On rejection or expiry:
- Mark the offer with actor/time/reason.
- Release the held quantity exactly once.
- Recalculate recipient demand and donation availability.
- Re-run matching if donation is still eligible and within its availability window.

## 8. Volunteer and task assignment

### 8.1 Assignment checks

Before assignment, validate:
- Volunteer profile and user are active.
- Volunteer availability overlaps the task window.
- Volunteer is not already assigned to a conflicting task under the MVP scheduling rule.
- Vehicle capacity, if required, can carry the assigned quantity/handling unit.
- Pickup and drop-off information is complete.

Admin creates the assignment in MVP. Volunteer must accept or decline. An accepted assignment is not proof that pickup occurred.

### 8.2 Task and assignment states

Pickup task states:

`PENDING_ASSIGNMENT → ASSIGNED → ACCEPTED → PICKUP_CONFIRMED → IN_TRANSIT → HANDOVER_PENDING → DELIVERED`

Alternative task states: `FAILED`, `CANCELLED`, `EXCEPTION`.

Assignment states: `ASSIGNED`, `ACCEPTED`, `DECLINED`, `CANCELLED`, `COMPLETED`. Only one active assignment may exist per pickup task. When a volunteer declines, retain the old assignment as `DECLINED`, return the task to `PENDING_ASSIGNMENT`, and create a new assignment only after the old one is closed.

The MVP creates exactly one pickup task per accepted allocation. Multi-allocation route batching is deferred. The task snapshots donor pickup and NGO drop-off address/location. Admin must recheck the selected capacity window against the proposed schedule and recheck volunteer/vehicle feasibility before assignment.


## 9. Quantity reconciliation

Track these quantities independently:

- Registered quantity: donor-submitted quantity.
- Offered/reserved quantity: temporarily held for recipients.
- Accepted/committed quantity: accepted allocation amount.
- Collected quantity: amount physically recorded at pickup.
- Presented quantity: amount the volunteer reports presenting at the recipient location; not yet recipient-confirmed.
- Received quantity: amount accepted and confirmed by the recipient through the verified handover workflow.
- Distributed quantity: amount recipient records as distributed.
- Remaining quantity: amount still in recipient custody/inventory, derived from inventory lots and movements.
- Rejected/disposed quantity: amount not accepted or not retained, with reason.

Do not silently overwrite one quantity with another. For example, if a donor registers 100 portions, the volunteer collects 96, presents 95, the NGO confirms 94 received and 1 rejected, and the NGO later distributes 80, the system must preserve every amount and the remaining/unaccounted quantities rather than treating the registered 100 as received or distributed.

For each delivery item presented to the recipient, verified handover must satisfy:

`Presented = Received + Rejected + Unaccounted`

For each inventory lot:

`RemainingInventory = Sum(all inventory movement deltas)`

For each requirement item, `FulfilledQuantity` is the sum of `DISTRIBUTED` items linked to it. `DISPOSED` and adjustment movements reduce stock but do not satisfy beneficiary demand. `NetDemand` subtracts fulfilled quantity, usable inventory and confirmed incoming; `OfferableDemand` additionally subtracts unexpired offered reservations.

A reconciliation mismatch must create an exception rather than forcing a false balance.

## 10. Handover OTP

- Issue OTP only for an active, accepted delivery/allocation.
- Generate a cryptographically secure random code.
- Store only a salted/secure hash, not the plain OTP.
- Link the code to the allocation/delivery and intended recipient organization.
- Apply configurable expiry and attempt limit. Suggested initial values: 15-minute expiry and 5 attempts.
- Verify the caller is an authorized member of the intended recipient organization.
- Mark OTP consumed atomically on success; it cannot be reused.
- Expired, incorrect, consumed or excessive-attempt requests fail safely.
- Do not include OTP in logs, analytics or error traces.
- Admin-assisted exception verification must record identity, reason and evidence; it must not be a silent bypass.

## 11. Canonical status model

The database schema is the canonical source for status codes. API action endpoints validate all transitions; clients cannot patch status fields directly.

### Organization

- Verification: `PENDING_VERIFICATION`, `VERIFIED`, `REJECTED`, `SUSPENDED`.
- Operations: `ACTIVE`, `INACTIVE`, `SUSPENDED`.

### Donation aggregate

`DRAFT`, `PENDING_ELIGIBILITY`, `UNDER_REVIEW`, `AVAILABLE`, `PARTIALLY_ALLOCATED`, `ALLOCATED`, `PICKUP_IN_PROGRESS`, `PARTIALLY_COLLECTED`, `COLLECTED`, `DELIVERY_IN_PROGRESS`, `PARTIALLY_DELIVERED`, `DELIVERED`, `CLOSED`, `REJECTED`, `EXPIRED`, `CANCELLED`, `EXCEPTION`.

Donation status is an aggregate view derived from eligibility, allocation, task, pickup, delivery and receipt records.

### Eligibility

Result: `PENDING`, `PASS`, `REVIEW_REQUIRED`, `FAIL`.

Review status: `NOT_REQUIRED`, `PENDING`, `APPROVED`, `REJECTED`, `INFO_REQUESTED`.

### Allocation

`OFFERED`, `ACCEPTED`, `REJECTED`, `EXPIRED`, `CANCELLED`, `PICKUP_ASSIGNED`, `PARTIALLY_COLLECTED`, `COLLECTED`, `IN_TRANSIT`, `PARTIALLY_DELIVERED`, `DELIVERED`, `PARTIALLY_RECEIVED`, `RECEIVED`, `PARTIALLY_DISTRIBUTED`, `DISTRIBUTED`, `EXCEPTION`.

### Pickup task

`PENDING_ASSIGNMENT`, `ASSIGNED`, `ACCEPTED`, `PICKUP_CONFIRMED`, `IN_TRANSIT`, `HANDOVER_PENDING`, `DELIVERED`, `FAILED`, `CANCELLED`, `EXCEPTION`.

### Assignment

`ASSIGNED`, `ACCEPTED`, `DECLINED`, `CANCELLED`, `COMPLETED`.

### Delivery attempt

`INITIATED`, `HANDOVER_PENDING`, `VERIFIED`, `PARTIAL_RECEIPT`, `REJECTED`, `FAILED`, `CANCELLED`.

### Inventory lot

`USABLE`, `ON_HOLD`, `EXPIRED`, `CONSUMED`, `DISPOSED`.

### Distribution

Distribution is an append-only event ledger. There is no independently patched distribution status; aggregate status is derived from distributed movements and requirement fulfillment.


## 12. Exception management

Every exception should include category, affected donation/allocation/task, detected time, reported actor/source, severity, description, status, owner, resolution and resolution time.

Examples:
- Eligibility uncertainty/failure.
- No recipient candidate.
- Offer rejection/expiry.
- Volunteer decline/cancellation.
- No vehicle/resource.
- Delay beyond availability window.
- Pickup/delivery quantity mismatch.
- OTP failure.
- Recipient safety/quality concern.
- Failed delivery or rejected handover.

A safety concern should place affected quantity/lot on `ON_HOLD` from further distribution as applicable and trigger review. Inventory movement reconciliation must not silently change a lot balance. A route or volunteer issue must not be relabelled as a completed delivery.

## 13. Configurable values

The following must be configuration, not hardcoded assumptions:
- Active food eligibility ruleset and version.
- Offer/reservation TTL.
- OTP expiry and failed attempt limit.
- Geographic matching thresholds and pilot area.
- Operating windows and delivery feasibility constraints.
- Allowed food categories and unit codes.
- Operational quantity tolerances and minimums, if approved.
- Exception escalation timing.

## 14. Business decision log

| ID | Baseline decision | Status |
|---|---|---|
| BL-001 | Eligibility is a hard gate; no allocation on REVIEW_REQUIRED or FAIL | Baseline |
| BL-002 | Net demand deducts usable inventory and confirmed incoming only | Baseline |
| BL-003 | MVP matching uses deterministic filtering and lexicographic ranking | Baseline |
| BL-004 | MVP allocation uses constrained sequential reservation, not a global solver | Baseline |
| BL-005 | Admin-assisted assignment with volunteer acceptance | Baseline |
| BL-006 | OTP is primary handover mechanism for MVP; QR deferred | Baseline |
| BL-007 | Suggested offer TTL/OTP TTL/attempt count are configurable defaults | Requires product-owner confirmation |
| BL-008 | Units cannot be combined without explicit approved conversion | Baseline |
| BL-009 | Outstanding `OFFERED` quantities reserve demand separately from accepted incoming | Baseline |
| BL-010 | One active requirement item per recipient/category/unit in MVP | Baseline |
| BL-011 | `DISTRIBUTED` event reduces inventory and increases requirement fulfillment; disposal does not | Baseline |
| BL-012 | Every automated allocation item must reference an active capacity window | Baseline |
| BL-013 | Delivery records store presented quantity; receipt records store recipient-confirmed received/rejected/unaccounted quantities | Baseline |
