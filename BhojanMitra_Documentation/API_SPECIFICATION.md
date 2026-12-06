# BhojanMitra — API Specification

**Version:** 1.2  
**Status:** Synchronized development baseline  
**API style:** REST / JSON  
**Base path:** `/api/v1`  
**Authentication:** Firebase Authentication ID token, verified by FastAPI  
**Related documents:** `SRS.md`, `USER_ROLES.md`, `USER_FLOWS.md`, `BUSINESS_LOGIC.md`, `DATABASE_SCHEMA.md`

---

## 1. Purpose and API design principles

This document defines the MVP HTTP API contract used by the React frontend and FastAPI modular monolith.

The API must:

1. Enforce authentication, role and organization membership on the backend.
2. Keep business rules in backend domain services, not frontend code.
3. Use explicit action endpoints for workflow transitions; clients cannot patch arbitrary status fields.
4. Preserve the difference between registered, offered, accepted, collected, presented, recipient-confirmed received, rejected, unaccounted and distributed quantities.
5. Recheck eligibility, demand, capacity and availability at the moment an allocation is committed.
6. Use database transactions and idempotency protection for operations that can be retried.
7. Return stable, typed responses and safe errors.
8. Keep external providers behind replaceable adapters.

The API is a contract baseline. FastAPI schemas and generated OpenAPI output must be reviewed against this file before a release.

## 2. Base URL, versioning and transport

- Base path: `/api/v1`.
- Local development may use HTTP; all deployed environments must use HTTPS.
- Breaking contract changes require a version strategy and coordinated frontend migration.
- JSON is the default request/response format.
- File upload uses a documented upload-intent or signed-upload workflow; do not send large binary files through ordinary JSON endpoints.
- Resource identifiers are UUID strings.
- Server timestamps are UTC and ISO 8601 with timezone, e.g. `2026-12-05T10:30:00Z`.
- Decimal quantities are serialized as strings and always include a `unit_code`, e.g. `{ "quantity": "12.500", "unit_code": "PORTION" }`.

## 3. Authentication and organization context

### 3.1 Authentication

Protected endpoints require:

```http
Authorization: Bearer <Firebase-ID-token>
```

FastAPI verifies the token signature, issuer, audience and expiry using the supported Firebase Admin verification library. The backend maps the verified Firebase UID to a local `users` record and loads active organization memberships, volunteer profile and platform-admin grant.

Never trust a client-supplied `user_id`, role, `firebase_uid`, verification status or permission flag.

### 3.2 Active organization context

For endpoints acting on behalf of one of a user's organizations, the frontend may send:

```http
X-Active-Organization-Id: <organization-uuid>
```

The backend must verify that the authenticated user has an active membership in that organization and that its type is valid for the operation. This header is context, not authorization by itself. Resource ownership and state must still be checked.

Admin endpoints do not require this header unless the endpoint explicitly operates in an organization context.

### 3.3 Role model

- **Donor:** active member of a verified/active `DONOR` organization.
- **NGO:** active member of a verified/active `RECIPIENT` organization.
- **Volunteer:** active user with an active volunteer profile; may have an organization membership too.
- **Admin:** active row in `platform_admins`; separate from organization membership.

## 4. Common headers

| Header | Required | Purpose |
|---|---|---|
| `Authorization` | Protected endpoints | Firebase ID token |
| `Content-Type: application/json` | JSON requests | Request format |
| `X-Active-Organization-Id` | Organization-scoped actions where needed | Selects a membership context; server validates it |
| `Idempotency-Key` | Critical create/commit operations | Safe retry of a non-repeatable operation |
| `X-Request-Id` | Optional | Client correlation ID; server validates or replaces it |

The server returns `X-Request-Id` on every response. Do not place secrets or personal data in request IDs.

## 5. Standard response envelopes

### 5.1 Single resource / action response

```json
{
  "data": {
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "status": "AVAILABLE"
  },
  "meta": {
    "request_id": "9e1bd3d0-9a20-4a1b-9c1e-a9d8a5b5bb31"
  }
}
```

### 5.2 Collection response

```json
{
  "data": [],
  "meta": {
    "request_id": "9e1bd3d0-9a20-4a1b-9c1e-a9d8a5b5bb31",
    "page": 1,
    "page_size": 20,
    "total": 0
  }
}
```

### 5.3 Error response

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "The request could not be processed.",
    "details": [
      {
        "field": "available_until",
        "reason": "Must be later than available_from."
      }
    ]
  },
  "meta": {
    "request_id": "9e1bd3d0-9a20-4a1b-9c1e-a9d8a5b5bb31"
  }
}
```

Do not return stack traces, SQL details, provider tokens, OTP values, secret configuration or private data in error responses.

## 6. HTTP status codes

| Status | Meaning |
|---|---|
| `200` | Successful read or action |
| `201` | Resource created |
| `202` | Accepted for asynchronous processing |
| `204` | Successful action with no response body |
| `400` | Malformed request or invalid action payload |
| `401` | Missing, invalid or expired authentication token |
| `403` | Authenticated but not authorized |
| `404` | Resource does not exist or is intentionally concealed by access policy |
| `409` | State conflict, stale data, duplicate operation or idempotency-key reuse |
| `422` | Valid JSON that fails field or business validation |
| `429` | Rate limit exceeded |
| `500` | Unexpected server error |
| `503` | Required dependency unavailable |

## 7. Pagination, filtering and sorting

Collection endpoints may support:

- `page` — default `1`.
- `page_size` — default `20`, maximum `100`.
- `sort_by` and `sort_order` — allowlisted per endpoint.
- `status` — endpoint-specific status filter.
- `from` and `to` — time range filters.

Unknown filter or sort values return a validation error. All collection endpoints must apply authorization scope before pagination and counting.

## 8. Identity and user endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| `GET` | `/health` | Public | Liveness check |
| `GET` | `/ready` | Internal/public-safe | Readiness check; exposes no secrets or sensitive configuration |
| `GET` | `/reference/food-categories` | Public | List active food category codes and labels |
| `GET` | `/reference/measurement-units` | Public | List active unit codes, labels and dimensions |
| `GET` | `/me` | User | Current user profile, memberships, volunteer/admin capabilities |
| `PATCH` | `/me` | User | Update editable profile fields only |

`PATCH /me` cannot update Firebase UID, account status, platform role, membership role, organization verification or admin permissions.

## 9. Organization and membership endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| `POST` | `/organizations` | Authenticated user | Register a donor or recipient organization and create the owner's membership |
| `GET` | `/organizations/{organization_id}` | Active member / Admin | Read authorized organization profile |
| `PATCH` | `/organizations/{organization_id}` | Owner/Manager/Admin | Update editable organization fields |
| `GET` | `/organizations/{organization_id}/members` | Owner/Manager/Admin | List organization memberships |
| `POST` | `/organizations/{organization_id}/members` | Owner/Manager/Admin | Create an invitation for an existing platform user; membership starts as `INVITED` |
| `POST` | `/organizations/{organization_id}/members/{membership_id}/accept` | Invited user | Accept own pending membership invitation |
| `PATCH` | `/organizations/{organization_id}/members/{membership_id}` | Owner/Manager/Admin | Change membership role/status within policy |
| `GET` | `/admin/organizations` | Admin | List organizations for verification/oversight |
| `POST` | `/admin/organizations/{organization_id}/verification-decisions` | Admin | Approve, reject, request information, suspend or reinstate; writes verification event |
| `POST` | `/media/upload-intents` | Authenticated user; configured provider | Create a short-lived signed upload intent for an allowed asset purpose |
| `POST` | `/media/assets/complete` | Authenticated uploader | Verify completed provider upload and create `media_assets` metadata |
| `GET` | `/media/assets/{media_asset_id}` | Owner / authorized organization member / Admin | Read authorized asset metadata or a short-lived access URL |

### 9.1 Organization creation request

```json
{
  "organization_type": "DONOR",
  "legal_name": "Example Food Services Pvt Ltd",
  "display_name": "Example Kitchen",
  "email": "operations@example.invalid",
  "phone": "+910000000000",
  "address": {
    "line1": "Example Road",
    "line2": null,
    "locality": "Example Locality",
    "city": "Example City",
    "region": "Example State",
    "postal_code": "000000",
    "country_code": "IN"
  },
  "location": {
    "latitude": 19.0000,
    "longitude": 73.0000
  }
}
```

The backend sets verification to `PENDING_VERIFICATION`, operational status to `INACTIVE`, and creates the initial `OWNER` membership. The client cannot request `VERIFIED` or `ACTIVE` status.

### 9.2 Verification decision request

```json
{
  "decision": "APPROVE",
  "reason": "Required organization checks completed.",
  "reference_ids": []
}
```

Allowed decisions: `APPROVE`, `REJECT`, `REQUEST_INFORMATION`, `SUSPEND`, `REINSTATE`. The decision and current organization status update occur in one transaction. `APPROVE` sets `verification_status=VERIFIED` and, if not separately blocked, `operational_status=ACTIVE`; `REJECT` sets `REJECTED`; `SUSPEND` sets the relevant suspended state; `REINSTATE` requires a prior suspended/reviewed state and an explicit reason. `REQUEST_INFORMATION` keeps the organization non-operational. Every decision creates an append-only `organization_verification_events` row.

## 10. Donation endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| `POST` | `/donations` | Donor | Create donation draft with item lines |
| `GET` | `/donations` | Donor/Admin | List donations in authorized scope |
| `GET` | `/donations/{donation_id}` | Donor owner / addressed NGO for permitted fields / Admin | Read donation detail |
| `PATCH` | `/donations/{donation_id}` | Owning Donor; `DRAFT` only | Update draft fields/items |
| `POST` | `/donations/{donation_id}/submit` | Owning Donor | Submit draft and run configured eligibility validation |
| `GET` | `/donations/{donation_id}/eligibility-checks` | Owning Donor/Admin | Read immutable eligibility evaluations and safe reasons |
| `POST` | `/donations/{donation_id}/eligibility-information` | Owning Donor | Submit only the additional fields requested by an Admin review; triggers a new eligibility evaluation |
| `GET` | `/admin/eligibility-reviews` | Admin | List pending/recent eligibility cases for the review queue |
| `POST` | `/admin/donations/{donation_id}/eligibility-reviews` | Admin | Record review decision |
| `POST` | `/donations/{donation_id}/cancel` | Owning Donor/Admin under state policy | Cancel donation and release valid uncommitted reservations |

### 10.1 Donation create request

```json
{
  "pickup_address": {
    "line1": "Example Street",
    "line2": null,
    "locality": "Example Locality",
    "city": "Example City",
    "region": "Example State",
    "postal_code": "000000",
    "country_code": "IN"
  },
  "pickup_location": {
    "latitude": 19.0000,
    "longitude": 73.0000
  },
  "available_from": "2026-12-05T10:00:00Z",
  "available_until": "2026-12-05T13:00:00Z",
  "items": [
    {
      "food_category_code": "PREPARED_MEAL",
      "food_description": "Vegetarian meal portions",
      "quantity_value": "100.000",
      "unit_code": "PORTION",
      "prepared_at": "2026-12-05T08:00:00Z",
      "declared_use_by_at": null,
      "handling_notes": null
    }
  ],
  "donor_notes": "Synthetic example data"
}
```

Example values are synthetic and are not food-safety guidance. The address is required for submission. Coordinates are required for automatic geospatial matching; where coordinates are unavailable, only an explicitly authorized manual workflow may proceed.

### 10.2 Submit and eligibility behavior

`POST /donations/{id}/submit` validates required fields and runs the active configured eligibility ruleset.

- `PASS`: donation may move to `AVAILABLE`.
- `REVIEW_REQUIRED`: donation moves to `UNDER_REVIEW`; it cannot be matched or allocated.
- `FAIL`: donation is `REJECTED`; it cannot be matched or allocated.

The response includes the eligibility check ID, overall result, policy version and safe reason codes. Never expose internal food-safety policy notes that should not be user-visible.

### 10.3 Donor response to information request

When the latest review event is `REQUEST_INFORMATION`, the donor may call `POST /donations/{id}/eligibility-information` with values only for the fields/questions listed in `requested_information`. The backend must reject fields that were not requested, append the new donor facts to the eligibility history, create a new immutable facts snapshot and run the active ruleset again. A donation remains blocked until the new evaluation result is `PASS`. This is a narrowly controlled review response, not general editing of a submitted donation.

### 10.4 Admin review request

```json
{
  "decision": "REQUEST_INFORMATION",
  "reason": "Additional declared handling information is required.",
  "policy_version": "configured-policy-version"
}
```

Allowed eligibility-review decisions: `APPROVE`, `REJECT`, `REQUEST_INFORMATION`. An Admin cannot override a failed mandatory rule through an undocumented exception. An approval proceeds only after the configured hard gates pass.

### 10.5 Amendment rule

For MVP, a submitted donation cannot have food facts, quantities, availability window or pickup address silently edited. The donor may cancel when state rules permit and create a replacement donation. A future controlled amendment workflow requires a separate requirement and audit design.

## 11. NGO demand and inventory endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| `POST` | `/requirements` | NGO | Create requirement header and item lines |
| `GET` | `/requirements` | NGO/Admin | List requirements in authorized scope |
| `GET` | `/requirements/{requirement_id}` | Owning NGO/Admin | Read requirement |
| `PATCH` | `/requirements/{requirement_id}` | Owning NGO; active and policy-permitted state only | Update requirement/items |
| `POST` | `/requirements/{requirement_id}/cancel` | Owning NGO | Cancel requirement |
| `GET` | `/demand/summary` | NGO/Admin | Read calculated net-demand summary |
| `GET` | `/inventory/lots` | NGO/Admin | List inventory lots in authorized scope |
| `POST` | `/inventory/opening-balances` | NGO; reason and audit required | Record initial stock not received through BhojanMitra |
| `GET` | `/inventory/lots/{lot_id}` | Owning NGO/Admin | Read lot and balance |
| `POST` | `/inventory-adjustments` | NGO; reason required | Record consumption, disposal or stock adjustment for one or more lots |
| `GET` | `/inventory-adjustments` | NGO/Admin | List adjustment records |
| `POST` | `/recipient-capacity-windows` | NGO | Create receiving-capacity window |
| `GET` | `/recipient-capacity-windows` | NGO/Admin | List capacity windows |
| `PATCH` | `/recipient-capacity-windows/{capacity_window_id}` | Owning NGO | Update future/uncommitted capacity window; reject reductions below commitments |
| `POST` | `/recipient-capacity-windows/{capacity_window_id}/cancel` | Owning NGO | Cancel window if no active or already-received commitment uses it |

### 11.1 Requirement request

```json
{
  "priority": "NORMAL",
  "needed_by_at": "2026-12-05T16:00:00Z",
  "items": [
    {
      "food_category_code": "PREPARED_MEAL",
      "item_description": "Vegetarian meal portions",
      "required_quantity": "60.000",
      "unit_code": "PORTION"
    }
  ],
  "notes": null
}
```

The recipient organization is taken from the validated active organization context, not trusted from the request body. Before commit, the backend rejects or consolidates a second active requirement item for the same recipient/category/unit MVP demand bucket; callers must update the existing line instead of creating overlapping demand.

### 11.2 Demand calculation

The client cannot submit trusted `net_demand`, `fulfilled_quantity` or `offerable_demand` values. The backend calculates these from authoritative records for the single active requirement bucket:

- `FulfilledQuantity`: sum of `DISTRIBUTED` distribution movements linked to the requirement item.
- `UsableInventory`: remaining quantity of compatible `USABLE` inventory lots for the recipient.
- `ConfirmedIncomingQuantity`: accepted allocation quantity not yet accounted for by verified receipt outcomes.
- `NetDemand = MAX(0, RequiredQuantity - FulfilledQuantity - UsableInventory - ConfirmedIncomingQuantity)`.
- `OutstandingOfferedQuantity`: unexpired `OFFERED` quantities reserved against this requirement item.
- `OfferableDemand = MAX(0, NetDemand - OutstandingOfferedQuantity)`.

Only compatible category/item and unit quantities are combined. Tentative match candidates do not reserve demand. Unaccepted offers reserve `OfferableDemand` but are not confirmed incoming. On acceptance, the quantity moves from outstanding offer reservation to confirmed incoming atomically. On receipt, accepted incoming decreases by the amount accounted for as received/rejected/unaccounted, while received food creates inventory. On distribution, usable inventory decreases and fulfilled quantity increases by the same quantity. Disposal and inventory adjustment-out do not count as fulfilled demand.

For MVP, each recipient may have only one active requirement item for the same food category and unit at a time. Consolidate overlapping requests into that line; this prevents the same inventory/incoming quantity being deducted from multiple active demand lines. The active food-category catalogue must be granular enough to express important compatibility differences.

### 11.3 Opening balance request

```json
{
  "items": [
    {
      "food_category_code": "PACKAGED_FOOD",
      "item_description": "Packaged food stock",
      "quantity": "25.000",
      "unit_code": "PACKAGE",
      "originated_at": "2026-12-05T08:00:00Z",
      "declared_use_by_at": null
    }
  ],
  "reason": "Initial inventory registration"
}
```

The backend creates inventory lots with `origin_type=OPENING_BALANCE`, an `inventory_adjustment_records` header, `ADJUSTMENT_IN` items and corresponding positive inventory movement records in one transaction. The top-level reason is copied to each opening-balance adjustment item unless an item-specific reason is supplied. The actor and reason are audited. `originated_at` is the time the NGO declares the opening balance entered its ledger; it is not represented as a BhojanMitra delivery.

### 11.4 Inventory adjustment request

```json
{
  "reason": "Stock consumed outside the platform distribution workflow",
  "items": [
    {
      "inventory_lot_id": "550e8400-e29b-41d4-a716-446655440001",
      "movement_type": "CONSUMPTION",
      "quantity": "3.000",
      "unit_code": "PACKAGE"
    }
  ]
}
```

Allowed movement types for this endpoint: `CONSUMPTION`, `DISPOSAL`, `ADJUSTMENT_IN`, `ADJUSTMENT_OUT`. Do not use this endpoint to record food distribution to beneficiaries; use the distribution endpoint. The backend creates an `inventory_adjustment_records` header and `inventory_adjustment_items`, validates lot ownership, unit, non-negative resulting balance and required reason, and appends matching `inventory_movements` rows in one transaction.

### 11.5 Receiving capacity request

```json
{
  "food_category_code": "PREPARED_MEAL",
  "unit_code": "PORTION",
  "window_start_at": "2026-12-05T10:00:00Z",
  "window_end_at": "2026-12-05T18:00:00Z",
  "max_incoming_quantity": "100.000"
}
```

Receiving capacity means the maximum additional incoming quantity the NGO can accept in the defined window. It is not current inventory or storage capacity. Remaining capacity is `MAX(0, MaxIncomingQuantity - OutstandingOfferedQuantity - AcceptedNotYetReceiptedQuantity - ActualReceivedQuantityInWindow)`. Offered and accepted allocations reserve capacity until receipt; when receipt is confirmed, the pending commitment is replaced by the actual recipient-confirmed received quantity for that window. Rejected and unaccounted quantities are not counted as received capacity. For MVP, active windows with the same recipient, category scope and unit must not overlap. A category-specific window takes precedence over an organization-wide (category-null) window; capacities are not added together. Every automated allocation item must reference a capacity window. Without a valid window, no automated allocation offer may be created.

## 12. Matching and allocation endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| `POST` | `/donations/{donation_id}/match-runs` | Admin / authorized system workflow | Run matching and persist candidate snapshots |
| `GET` | `/match-runs/{match_run_id}` | Admin; donor-safe summary where permitted | Read run status and candidates |
| `POST` | `/match-runs/{match_run_id}/allocation-offers` | Admin | Create offers for selected candidate IDs; server calculates quantities |
| `GET` | `/allocations` | Donor/NGO/Admin by authorized scope | List relevant allocations |
| `GET` | `/allocations/{allocation_id}` | Donor owner / addressed NGO / Admin | Read allocation detail |
| `POST` | `/allocations/{allocation_id}/accept` | Addressed NGO member | Accept a valid, unexpired offer |
| `POST` | `/allocations/{allocation_id}/reject` | Addressed NGO member | Reject offer and release reservation |
| `POST` | `/allocations/{allocation_id}/cancel` | Admin or policy-authorized actor | Cancel and release only where allowed |

### 12.1 Run matching

`POST /donations/{id}/match-runs` request body may contain optional matching preferences allowed by policy, but cannot bypass hard filters.

The backend filters candidates by:

1. Recipient organization is `VERIFIED` and `ACTIVE`.
2. Donation eligibility is `PASS`.
3. Food category/item and unit are compatible.
4. `OfferableDemand` is positive after outstanding offers are reserved.
5. Receiving capacity is positive in a valid capacity window.
6. Donation availability and capacity-window timing overlap; final task timing is revalidated when scheduled.
7. Recipient is not suspended or blocked.

MVP ranking is deterministic: urgency, earlier needed-by deadline, greater compatible net demand, shorter verified distance, then stable recipient ID. If location/time evidence is missing, return an unknown reason and do not claim automated feasibility.

### 12.2 Match run response example

```json
{
  "data": {
    "id": "match-run-uuid",
    "status": "COMPLETED",
    "candidates": [
      {
        "id": "candidate-uuid",
        "recipient_organization_id": "recipient-uuid",
        "rank_position": 1,
        "proposed_quantity": "40.000",
        "unit_code": "PORTION",
        "is_allocatable": true,
        "reason_codes": ["VERIFIED_RECIPIENT", "POSITIVE_NET_DEMAND", "CAPACITY_AVAILABLE", "DELIVERY_WINDOW_FEASIBLE"]
      }
    ]
  },
  "meta": { "request_id": "request-uuid" }
}
```

Candidate values are a preview snapshot, not a committed reservation.

### 12.3 Create allocation offers request

```json
{
  "candidate_ids": ["candidate-uuid-1", "candidate-uuid-2"]
}
```

The client does not submit authoritative allocation quantities. The backend re-reads and locks the relevant donation items, requirement items, outstanding offered allocations, accepted incoming allocations, inventory, fulfilled distribution events and capacity windows. It calculates each offer quantity as the minimum of remaining eligible supply, current `OfferableDemand` (not raw `NetDemand`) and remaining receiving capacity. Demand reservations and supply/capacity reservations are committed in the same transaction. Selected candidates for the same recipient organization are grouped into one allocation with multiple `allocation_items`; each selected candidate becomes one allocation item line. If state has changed, the server returns a conflict or creates only offers that still satisfy all constraints, with clear per-candidate results.

### 12.4 Offer response

Accept request:

```json
{ "reason": null }
```

Reject request:

```json
{ "reason": "Receiving capacity is no longer available." }
```

NGO acceptance means acceptance of the full offered quantity in MVP; partial acceptance is not supported. On acceptance, the backend sets each `allocation_items.accepted_quantity` equal to its `offered_quantity`. If the NGO cannot accept the full offer, it rejects with a reason. The backend checks expiry and current state before changing allocation status. Reject/expire/cancel releases the reservation and capacity exactly once.

## 13. Volunteer, vehicle and pickup-task endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| `POST` | `/volunteers/profile` | Authenticated user | Create volunteer profile request |
| `GET` | `/admin/volunteers` | Admin | List active/pending volunteers and availability for assignment |
| `GET` | `/admin/vehicles` | Admin | List usable vehicles in authorized pilot scope |
| `POST` | `/admin/volunteers/{volunteer_profile_id}/verification-decisions` | Admin | Activate, reject or suspend a volunteer profile |
| `GET` | `/volunteers/me` | Volunteer | Read own volunteer profile |
| `PATCH` | `/volunteers/me` | Volunteer | Update editable profile fields |
| `PUT` | `/volunteers/me/availability` | Volunteer | Replace availability windows/status |
| `POST` | `/volunteers/me/vehicles` | Volunteer | Add a vehicle/capacity record |
| `PATCH` | `/volunteers/me/vehicles/{vehicle_id}` | Owning Volunteer | Update own vehicle details |
| `GET` | `/tasks` | Volunteer/Admin | List own assigned or admin-visible tasks |
| `GET` | `/tasks/{task_id}` | Assigned Volunteer / relevant Donor or NGO summary / Admin | Read authorized task detail |
| `POST` | `/allocations/{allocation_id}/pickup-task` | Admin | Create the one MVP pickup task after allocation acceptance |
| `POST` | `/admin/tasks/{task_id}/assignments` | Admin | Assign volunteer and optional vehicle |
| `POST` | `/tasks/{task_id}/accept` | Assigned Volunteer | Accept assignment |
| `POST` | `/tasks/{task_id}/decline` | Assigned Volunteer | Decline with reason; task returns to dispatch queue |
| `POST` | `/tasks/{task_id}/cancel` | Admin | Cancel task under state policy |
| `POST` | `/tasks/{task_id}/pickup-records` | Assigned Volunteer | Record pickup attempt and actual collected item quantities |
| `GET` | `/tasks/{task_id}/pickup-records` | Assigned Volunteer / relevant NGO or Donor summary / Admin | Read pickup records |
| `POST` | `/tasks/{task_id}/start-transit` | Assigned Volunteer | Move a pickup-confirmed task into transit |

### 13.1 Create pickup task

The MVP creates one task per accepted allocation. The task snapshots donor pickup and NGO drop-off address/location. A unique constraint on `pickup_tasks.allocation_id` prevents duplicates. If the endpoint is retried with the same idempotency key, it returns the original task.

### 13.2 Assign volunteer request

```json
{
  "volunteer_profile_id": "volunteer-uuid",
  "vehicle_id": "vehicle-uuid",
  "scheduled_start_at": "2026-12-05T11:00:00Z",
  "scheduled_end_at": "2026-12-05T13:00:00Z"
}
```

The server validates active volunteer status, availability overlap, task conflict, vehicle ownership/status and compatible carrying capacity. Admin assignment does not mean the volunteer accepted or completed the task. A declined assignment is retained in history and the task returns to `PENDING_ASSIGNMENT`; a replacement assignment is created only after the old active assignment is closed.

### 13.3 Pickup record request

```json
{
  "status": "CONFIRMED",
  "items": [
    {
      "allocation_item_id": "allocation-item-uuid",
      "collected_quantity": "38.000",
      "unit_code": "PORTION",
      "discrepancy_reason": "Two portions were unavailable at pickup."
    }
  ],
  "notes": null
}
```

Only the assigned volunteer may record pickup. The backend generates `attempt_number` and timestamps; the client cannot choose them. The backend checks cumulative successful collected quantity across all pickup attempts against the accepted allocation quantity; it cannot exceed that amount unless an authorized correction process exists. If it is less, retain the actual value and record the discrepancy.

## 14. Delivery and OTP handover endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| `POST` | `/tasks/{task_id}/delivery-records` | Assigned Volunteer | Create a delivery attempt and record volunteer-reported presented item quantities before handover |
| `GET` | `/delivery-records/{delivery_record_id}` | Assigned Volunteer / addressed NGO / Admin | Read authorized delivery attempt |
| `POST` | `/delivery-records/{delivery_record_id}/fail` | Assigned Volunteer / Admin | Mark an unsuccessful delivery attempt with reason; creates an incident where required |
| `POST` | `/delivery-records/{delivery_record_id}/handover-challenges` | Assigned Volunteer | Generate one-time code for the active recipient handover |
| `POST` | `/delivery-records/{delivery_record_id}/confirm-handover` | Authorized member of the addressed NGO | Verify OTP and record recipient-confirmed quantities |
| `GET` | `/delivery-records/{delivery_record_id}/receipt` | Addressed NGO / Donor-safe summary / Admin | Read verified receipt record |

### 14.1 Create delivery record request

```json
{
  "items": [
    {
      "allocation_item_id": "allocation-item-uuid",
      "presented_quantity": "38.000",
      "unit_code": "PORTION",
      "discrepancy_reason": null
    }
  ],
  "notes": null
}
```

This endpoint creates the `delivery_records` row and its `delivery_record_items` before OTP issuance. `presented_quantity` is the volunteer-reported amount brought to the recipient location; it is not yet confirmed as received or rescued. The backend assigns the next `attempt_number` and records server timestamps; the client cannot choose either. The task moves to `HANDOVER_PENDING` only after a valid delivery attempt has been created. For each allocation item, verified receipt outcomes across all delivery attempts cannot exceed the successfully collected quantity. A failed/cancelled attempt creates no receipt and does not reduce the quantity still available for a later attempt.

### 14.2 Issue handover challenge

The assigned volunteer requests a challenge for the active delivery attempt. The backend generates a cryptographically secure one-time code, stores only its secure hash, sets expiry and attempt limit, and returns the plaintext code once to the assigned volunteer for presentation at the physical handover.

Example response:

```json
{
  "data": {
    "delivery_record_id": "delivery-uuid",
    "challenge_id": "verification-uuid",
    "expires_at": "2026-12-05T11:45:00Z",
    "code": "482731"
  },
  "meta": { "request_id": "request-uuid" }
}
```

The code is returned only in this response and must not be logged (including request/response-body logging at the gateway), stored in `notifications`, analytics or audit payloads, or returned on subsequent reads. Rate-limit challenge generation. Suggested expiry and attempts are configuration values; initial suggested values are 15 minutes and 5 failed attempts.

### 14.3 Confirm handover request

```json
{
  "code": "482731",
  "received_items": [
    {
      "allocation_item_id": "allocation-item-uuid",
      "received_quantity": "37.000",
      "rejected_quantity": "1.000",
      "unaccounted_quantity": "0.000",
      "unit_code": "PORTION",
      "rejection_reason": "One portion was damaged during transit.",
      "discrepancy_reason": null
    }
  ],
  "notes": null
}
```

Only an authenticated active member of the recipient organization on the allocation may confirm. The backend validates challenge hash, expiry, attempts, unused state, delivery state and organization context, then atomically consumes the challenge and creates `receipt_records`/`receipt_items`. Each positive received quantity creates an `inventory_lot` (`origin_type=RECEIPT`) and receipt movement in the same transaction. Rejected quantity requires a reason. The quantities must satisfy `presented = received + rejected + unaccounted`; any positive unaccounted quantity requires a discrepancy reason and creates an incident. Rejected and unaccounted quantities do not enter usable inventory.

OTP confirms the recorded custody handover. It does not certify safety, quality or consumption.

## 15. Distribution and inventory adjustment endpoints

| Method | Path | Access | Purpose |
|---|---|---|---|
| `POST` | `/distribution-records` | Active member of recipient organization | Record a distribution batch linked to inventory lots and requirement items |
| `GET` | `/distribution-records` | Owning NGO/Admin | List distribution batches in authorized scope, with pagination/filters |
| `GET` | `/distribution-records/{distribution_record_id}` | Owning NGO/Admin | Read a distribution batch and its items |
| `GET` | `/inventory/lots/{lot_id}/movements` | Owning NGO/Admin | Read inventory ledger for a lot |

### 15.1 Distribution request

```json
{
  "items": [
    {
      "inventory_lot_id": "inventory-lot-uuid",
      "requirement_item_id": "requirement-item-uuid",
      "movement_type": "DISTRIBUTED",
      "quantity": "30.000",
      "unit_code": "PORTION",
      "reason": null
    },
    {
      "inventory_lot_id": "inventory-lot-uuid-2",
      "requirement_item_id": "requirement-item-uuid",
      "movement_type": "DISPOSED",
      "quantity": "1.000",
      "unit_code": "PORTION",
      "reason": "Documented quality concern."
    }
  ],
  "notes": null
}
```

Allowed movement types are `DISTRIBUTED` and `DISPOSED`. Each item must reference a lot and an existing requirement item owned by the same recipient organization, with compatible food category and unit. The requirement may be historical or fulfilled; its status does not prevent recording a real distribution event. The backend validates available lot balance and required reason, creates an organization-scoped `distribution_records` header, `distribution_items`, corresponding inventory movements and balance updates atomically. `DISTRIBUTED` reduces usable inventory and increases fulfilled quantity for the linked requirement item; `DISPOSED` reduces inventory but does not count as beneficiary fulfilment. The record is append-only. The server sets its timestamp; the client cannot submit `remaining_quantity` or a trusted fulfilled total.

A negative balance is rejected. Distribution quantities must never exceed the lot balance. Corrections require audited inventory adjustment events rather than editing prior distribution entries.

## 16. Incidents, notifications and analytics

| Method | Path | Access | Purpose |
|---|---|---|---|
| `POST` | `/incidents` | Authorized participant | Report an operational incident |
| `GET` | `/incidents` | Admin / reporter within authorized scope | List incidents |
| `GET` | `/incidents/{incident_id}` | Admin / authorized participant | Read incident detail |
| `POST` | `/admin/incidents/{incident_id}/assign` | Admin | Assign incident owner |
| `POST` | `/admin/incidents/{incident_id}/resolve` | Admin | Resolve with reason/evidence reference |
| `GET` | `/notifications` | User | List own notifications |
| `POST` | `/notifications/{notification_id}/read` | Notification owner | Mark notification read |
| `GET` | `/admin/dashboard/summary` | Admin | Read aggregate platform metrics |
| `GET` | `/admin/dashboard/operations` | Admin | Read filtered operation list |
| `GET` | `/organizations/{organization_id}/dashboard/summary` | Active member / Admin | Read own organization metrics |

Analytics must derive from authoritative records and label registered, offered, accepted, collected, presented, received, rejected, unaccounted and distributed amounts separately. Do not infer distribution from handover.

## 17. Status changes and transition policy

There is no generic endpoint such as `PATCH /donations/{id}/status`. Use the action endpoints defined above. The backend validates each transition against the canonical status model in `DATABASE_SCHEMA.md` and `BUSINESS_LOGIC.md`.

Important states include:

- Donation: `DRAFT`, `PENDING_ELIGIBILITY`, `UNDER_REVIEW`, `AVAILABLE`, `PARTIALLY_ALLOCATED`, `ALLOCATED`, `PICKUP_IN_PROGRESS`, `PARTIALLY_COLLECTED`, `COLLECTED`, `DELIVERY_IN_PROGRESS`, `PARTIALLY_DELIVERED`, `DELIVERED`, `CLOSED`, `REJECTED`, `EXPIRED`, `CANCELLED`, `EXCEPTION`.
- Eligibility: `PENDING`, `PASS`, `REVIEW_REQUIRED`, `FAIL`.
- Allocation: `OFFERED`, `ACCEPTED`, `REJECTED`, `EXPIRED`, `CANCELLED`, `PICKUP_ASSIGNED`, `PARTIALLY_COLLECTED`, `COLLECTED`, `IN_TRANSIT`, `PARTIALLY_DELIVERED`, `DELIVERED`, `PARTIALLY_RECEIVED`, `RECEIVED`, `PARTIALLY_DISTRIBUTED`, `DISTRIBUTED`, `EXCEPTION`.
- Pickup task: `PENDING_ASSIGNMENT`, `ASSIGNED`, `ACCEPTED`, `PICKUP_CONFIRMED`, `IN_TRANSIT`, `HANDOVER_PENDING`, `DELIVERED`, `FAILED`, `CANCELLED`, `EXCEPTION`.
- Delivery attempt: `INITIATED`, `HANDOVER_PENDING`, `VERIFIED`, `PARTIAL_RECEIPT`, `REJECTED`, `FAILED`, `CANCELLED`.

Donation status is an aggregate view. The child allocation/task/delivery/receipt records are the source of recipient-level detail and quantities.

## 18. Scheduled expiry and background processing

Expiry is required but does not require Redis/Celery in the initial MVP.

Provide an internal application job/management command such as:

`python -m app.jobs.process_expiries`

Run it on a configured schedule (initially every 1–5 minutes, subject to hosting support). It must:

1. Find donations whose `available_until` has passed and that have no valid active allocation path; mark the applicable donation state `EXPIRED`.
2. Find `OFFERED` allocations past `offer_expires_at`; mark them `EXPIRED` and release their reservations/capacity exactly once.
3. Find expired handover challenges; mark/invalidate them so they cannot be consumed.
4. Record system actor, timestamps and audit events.
5. Be safe to run repeatedly and concurrently; use row locks/idempotent updates.

Do not expose this job as a public endpoint. If a hosted scheduler is unavailable, the same service may be invoked by a protected worker process. Do not add Redis/Celery solely for this small expiry job.

## 19. Validation rules

- Reject unknown category/unit codes.
- Reject non-positive required quantities and negative event quantities.
- Reject incompatible units unless an approved conversion rule is used.
- Reject `available_until <= available_from`.
- Reject capacity/availability windows where end is not later than start.
- Require pickup address for donation submission.
- Require valid coordinates for automatic geographic matching.
- Reject stale or invalid state transitions.
- Recheck eligibility, supply, net demand, outstanding offer reservations and capacity before allocation commit.
- Enforce one active requirement item per recipient/category/unit in the MVP demand bucket.
- Enforce `presented_quantity = received_quantity + rejected_quantity + unaccounted_quantity` at verified handover.
- Enforce organization membership and task assignment ownership.
- Enforce file size/type limits for uploaded assets.
- Require reasons for rejection, disposal and administrative adjustment where specified.
- Sanitize user-provided text before rendering and enforce maximum lengths.

## 20. Concurrency, idempotency and atomicity

Use `Idempotency-Key` for create/commit operations that can be retried, including:

- Donation creation when the client may retry after timeout.
- Allocation offer creation.
- Pickup task creation.
- Volunteer assignment.
- Pickup record creation.
- Delivery record creation.
- Handover confirmation.
- Receipt and distribution writes.

Behavior:

- Same actor + same operation scope + same key + same request hash returns the original response.
- Reusing the same key in the same scope with different request content returns `409 IDEMPOTENCY_KEY_REUSE`.
- Do not persist plaintext OTP values in idempotency response bodies; handover challenge issuance is deliberately re-issued with a new code after a lost response.
- Allocation and capacity checks occur inside a transaction using row locks or equivalent.
- OTP verification/consumption and receipt creation are one transaction.
- Inventory movement and balance update are one transaction.
- On stale data, return `409 STATE_CONFLICT` or a specific conflict code and require the client to refresh.

## 21. Standard error codes

| Code | Meaning |
|---|---|
| `AUTH_REQUIRED` | Authentication token missing |
| `AUTH_INVALID` | Authentication token invalid/expired |
| `FORBIDDEN` | Role, membership or resource scope denied |
| `RESOURCE_NOT_FOUND` | Resource absent or not visible to caller |
| `VALIDATION_ERROR` | Request field or format invalid |
| `ORGANIZATION_NOT_VERIFIED` | Organization cannot perform operation yet |
| `ELIGIBILITY_BLOCKED` | Eligibility failed or is not `PASS` |
| `REVIEW_REQUIRED` | Human review must be completed |
| `NO_ELIGIBLE_RECIPIENTS` | Matching returned no allocatable candidate |
| `DEMAND_CHANGED` | Recipient net demand changed since preview |
| `INSUFFICIENT_SUPPLY` | Donation supply changed or is insufficient |
| `CAPACITY_EXCEEDED` | Recipient receiving capacity exceeded |
| `DEMAND_RESERVED` | Demand is already reserved by outstanding offers |
| `CAPACITY_WINDOW_UNAVAILABLE` | No applicable active receiving-capacity window exists |
| `RECEIPT_RECONCILIATION_FAILED` | Presented, received, rejected and unaccounted quantities do not reconcile |
| `OFFER_EXPIRED` | Allocation offer is past its expiry |
| `INVALID_STATE_TRANSITION` | Action not allowed from current state |
| `STATE_CONFLICT` | State changed concurrently; refresh required |
| `UNIT_MISMATCH` | Incompatible units |
| `OTP_INVALID` | Handover code does not match |
| `OTP_EXPIRED` | Handover code expired |
| `OTP_CONSUMED` | Handover code already used |
| `OTP_ATTEMPTS_EXCEEDED` | Challenge attempt limit reached |
| `QUANTITY_MISMATCH` | Quantities do not reconcile; incident/exception required |
| `IDEMPOTENCY_KEY_REUSE` | Same key reused with different request content |
| `RATE_LIMITED` | Rate limit exceeded |
| `DEPENDENCY_UNAVAILABLE` | Required provider/service unavailable |

## 22. Rate limits and sensitive operations

Apply rate limits to authentication-adjacent endpoints, OTP challenge generation/verification, file upload intents and high-volume list queries. OTP challenge endpoints require per-user, per-delivery and per-IP throttling as appropriate. Do not reveal whether a private resource exists when the caller lacks access.

## 23. API-to-database mapping

| API capability | Primary tables |
|---|---|
| User identity / `/me` | `users`, `organization_memberships`, `platform_admins`, `volunteer_profiles` |
| Organization onboarding / verification | `organizations`, `organization_memberships`, `organization_verification_events`, `media_assets` |
| Reference data | `food_categories`, `measurement_units`, `unit_conversion_rules` |
| Donation lifecycle | `donations`, `donation_items`, `audit_logs` |
| Eligibility | `food_eligibility_checks`, `eligibility_rule_results`, `eligibility_review_events`, `audit_logs` |
| NGO requirement / demand | `ngo_requirements`, `requirement_items`, `inventory_lots`, `inventory_movements`, `inventory_adjustment_records`, `inventory_adjustment_items` |
| Receiving capacity | `recipient_capacity_windows`, `allocations`, `allocation_items` |
| Matching | `match_runs`, `match_candidates` |
| Allocation offers | `allocations`, `allocation_items`, `idempotency_records`, `audit_logs` |
| Volunteer / tasks | `volunteer_profiles`, `volunteer_availability`, `vehicles`, `pickup_tasks`, `task_assignments` |
| Pickup | `pickup_records`, `pickup_record_items` |
| Delivery / handover | `delivery_records`, `delivery_record_items`, `handover_verifications` |
| Recipient receipt | `receipt_records`, `receipt_items`, `inventory_lots`, `inventory_movements` |
| Distribution | `distribution_records`, `distribution_items`, `inventory_movements`, `requirement_items` (fulfilled quantity derived from `DISTRIBUTED` items) |
| Exceptions | `incidents` |
| Notifications | `notifications` |
| Audit / retries | `audit_logs`, `idempotency_records` |

## 24. Open configuration items — not API design blockers

The following values must be configured before a real-food pilot; do not hardcode assumed values in endpoint code:

1. Pilot geography and any distance threshold.
2. Food categories and approved measurement units.
3. Approved food eligibility policy/version and qualified reviewer process.
4. Offer TTL and expiry job cadence.
5. Handover OTP expiry, attempt limit and rate limits.
6. Operational quantity discrepancy tolerance, if any.
7. Map/geocoding/routing provider.
8. Secure OTP presentation/delivery UX and whether an external channel is required.
9. Organization verification evidence requirements.
10. Retention periods and incident escalation timing.

## 25. Change control and implementation rules

- All MVP endpoints must be implemented with typed Pydantic request/response schemas.
- Generate OpenAPI from FastAPI and compare it against this specification.
- Keep API behavior synchronized with `DATABASE_SCHEMA.md`, `BUSINESS_LOGIC.md` and `SRS.md`.
- Breaking or material changes require a decision entry and updates to impacted tests/documents.
- The frontend must use API responses as the source of truth for statuses and permitted actions.
- No module may create a hidden alternate path that bypasses eligibility, allocation, authorization, audit or quantity invariants.

**End of `API_SPECIFICATION.md` — Version 1.2**
