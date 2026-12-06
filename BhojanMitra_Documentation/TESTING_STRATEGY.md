# BhojanMitra — Testing Strategy

**Version:** 1.1  
**Status:** Synchronized MVP quality baseline  
**Related:** `SRS.md`, `BUSINESS_LOGIC.md`, `API_SPECIFICATION.md`

## 1. Testing objectives

Testing must establish that the platform is secure by role, respects eligibility/demand/allocation rules, preserves quantity integrity, handles state transitions correctly and completes the full donation lifecycle. A visually working screen is not proof that its workflow is correct.

## 2. Test levels

### 2.1 Unit tests

Test pure/domain logic independently:
- Required-field validation.
- Eligibility ruleset result aggregation.
- Net-demand, fulfilled-demand and offerable-demand calculations.
- Outstanding offer reservation and acceptance transition.
- Unit compatibility.
- Matching hard filters and deterministic ranking.
- Allocation quantity calculation across supply, demand reservations and capacity windows.
- Donation/allocation/task state-transition validation.
- Presented/received/rejected/unaccounted reconciliation.
- Inventory movement ledger reconciliation.
- Distribution-to-requirement fulfillment accounting.
- OTP expiry/attempt validation.
- Expiry-job idempotency and concurrent execution.

### 2.2 API and integration tests

Test FastAPI endpoints with a test database and identity-provider test tokens/stubs:
- Authentication and authorization.
- Organization ownership.
- CRUD and action endpoints.
- Database transactions and rollbacks.
- Audit record creation.
- Provider adapter failures.
- Idempotency and duplicate requests.

### 2.3 Database tests

- Alembic upgrade from clean database.
- Foreign-key and unique constraints.
- Quantity and time check constraints.
- Geospatial indexes/queries.
- Transaction isolation for concurrent allocation.
- Backup/restore rehearsal before pilot.

### 2.4 Frontend tests

- Form validation and error states.
- Role-based navigation rendering.
- Correct API payloads.
- Status and next-action rendering.
- Loading, empty, conflict, permission and failure states.
- Responsive layout and keyboard interaction.

### 2.5 End-to-end tests

Run complete workflows across Donor, Admin, NGO and Volunteer contexts, including success and failure branches.

### 2.6 Security and privacy tests

- Cross-organization IDOR checks.
- Cross-role privilege escalation.
- Suspended account access.
- Token expiry and invalid token.
- OTP brute-force/expiry/reuse.
- Input validation and injection checks.
- File upload type/size/access restrictions.
- Secret/PII leakage in logs and responses.

## 3. Test environments

- **Local:** isolated development database and mocked external services.
- **CI/test:** ephemeral or dedicated test database; deterministic fixtures.
- **Staging:** deployment-like environment with synthetic data and provider sandbox credentials.
- **Pilot/production:** real records only after policy, access, backup and operational readiness review.

Do not use real donor, NGO, beneficiary or personal information in ordinary development fixtures.

## 4. Synthetic test data

Use clearly labelled synthetic entities. Example fixtures can include:
- Donor Organization A.
- Recipient Organization B and C.
- Volunteer A with a test vehicle.
- Admin A.
- One donation item with `100 PORTION`.
- Recipient B requirement `40 PORTION`; Recipient C requirement `60 PORTION`.
- Separate inventory/incoming records to test reconciliation.

These are test values only and do not represent actual pilot partners or food-safety rules.

## 5. Core business-rule test cases

| Test ID | Scenario | Expected result |
|---|---|---|
| T-ELG-001 | Donation has all required facts and all configured rules pass | Eligibility PASS; donation may become AVAILABLE |
| T-ELG-002 | Required field missing | Submission blocked with field-level validation |
| T-ELG-003 | Rule outcome requires human judgment | REVIEW_REQUIRED; donation cannot be matched |
| T-ELG-004 | Mandatory rule fails | FAIL; allocation endpoint blocks operation |
| T-ELG-005 | Admin attempts undocumented override of failed mandatory rule | Rejected; audit/security event recorded |
| T-DMD-001 | Required 100, usable inventory 20, confirmed incoming 30, same unit | Net demand = 50 |
| T-DMD-002 | Tentative offer not accepted | It is not deducted as confirmed incoming |
| T-DMD-003 | Incoming accepted then received into inventory | Amount is counted once, not twice |
| T-DMD-004 | Units are incompatible | Calculation rejected or separated; no implicit conversion |
| T-DMD-005 | Requirement 50; first unexpired offer 40; second offer requested | Second offerable quantity is at most 10; outstanding offers reserve demand before acceptance |
| T-DMD-006 | Offer 40 accepted | Outstanding offered reservation decreases by 40 and confirmed incoming increases by 40 atomically; total demand reservation is unchanged |
| T-DMD-007 | Accepted 40 is received as 38 received, 1 rejected, 1 unaccounted | Incoming commitment decreases by 40; inventory increases by 38; unaccounted incident is created |
| T-DMD-008 | 20 portions distributed from a linked inventory lot | Inventory decreases by 20 and fulfilled quantity increases by 20; net demand does not reopen |
| T-DMD-009 | Two active requirement items for same recipient/category/unit | Second active demand bucket is rejected or consolidated |
| T-MAT-001 | Recipient not verified | Excluded from candidates |
| T-MAT-002 | Recipient has zero net demand | Excluded from candidates |
| T-MAT-003 | Food category incompatible | Excluded with reason code |
| T-MAT-004 | Inputs identical | Deterministic candidate ordering |
| T-CAP-001 | No active applicable capacity window | Automated allocation offer is blocked |
| T-CAP-002 | Two same-scope capacity windows overlap | Second window is rejected |
| T-CAP-003 | Category-specific and organization-wide windows overlap | Category-specific window takes precedence; capacities are not added |
| T-CAP-004 | Offer is created and later rejected/expired | Capacity reservation is released exactly once |
| T-CAP-005 | Offer is accepted then receipt is verified | Pending capacity reservation is replaced by actual received quantity |
| T-CAP-006 | Capacity window update would fall below existing commitments | Update is rejected |
| T-ALC-001 | Supply 100, net demand 40, capacity 50 | Maximum offer is 40 |
| T-ALC-002 | Supply 30, demand 50, capacity 40 | Maximum offer is 30 |
| T-ALC-003 | Offer rejected | Reservation released once |
| T-ALC-004 | Offer expires | Reservation released once; expired offer cannot be accepted |
| T-ALC-005 | Two concurrent requests reserve same supply | Combined active reservations never exceed supply |
| T-ALC-006 | Same idempotency key retried | Original result returned; no duplicate allocation |
| T-VOL-001 | Inactive volunteer assigned | Assignment rejected |
| T-VOL-002 | Volunteer declines task | Task returns to dispatch queue with reason |
| T-VOL-003 | Invalid task transition | Backend returns state conflict/validation error |
| T-VER-001 | Correct, active OTP used by authorized NGO representative | Handover verified once |
| T-VER-002 | Wrong OTP | Denied and attempt counter updated |
| T-VER-003 | Expired or consumed OTP | Denied |
| T-VER-004 | User from another NGO tries to verify | Forbidden |
| T-QTY-001 | Registered 100, collected 96, presented 95, received 94, distributed 80 | Each lifecycle quantity remains distinct and traceable |
| T-QTY-002 | Distribution exceeds received quantity | Rejected or routed to documented reconciliation workflow |
| T-QTY-003 | Presented amount differs from recipient-confirmed received amount | Mismatch exception created |
| T-QTY-004 | Presented 38, received 37, rejected 1, unaccounted 0 | Receipt succeeds and only 37 enters usable inventory |
| T-QTY-005 | Presented 38, received 36, rejected 1, unaccounted 1 without reason | Receipt is rejected for missing discrepancy reason |
| T-INV-001 | Opening balance creates a lot | Positive ADJUSTMENT_IN movement and lot balance are created atomically |
| T-INV-002 | Distribution movement reduces a lot | Inventory movement and balance change atomically; negative balance is impossible |
| T-INV-003 | Ledger sum differs from stored lot balance | Reconciliation incident is raised; no silent correction |
| T-DIST-001 | Distributed event references same-org lot and requirement item | Inventory decreases and requirement fulfillment increases by same amount |
| T-DIST-002 | Disposed event is recorded | Inventory decreases but requirement fulfillment does not increase |
| T-DIST-003 | Distribution references another NGO's lot/requirement | Request is forbidden or not found; no movement is created |
| T-DIST-004 | Distribution is recorded against an already fulfilled/historical requirement belonging to same NGO | Event is retained and inventory/fulfilled totals reconcile; no new active demand is created |
| T-EXP-001 | Offer expiry job executes twice | Reservation releases once; allocation remains EXPIRED |
| T-EXP-002 | Accepted allocation is past original offer expiry | Job does not release accepted commitment |
| T-EXP-003 | Donation availability window expires | Unallocated supply expires; committed allocation history is preserved |
| T-EXP-004 | Two expiry workers process same offer concurrently | Exactly one expiry transition/release is recorded |

## 6. Role and authorization test matrix

For every resource, test both allowed and denied paths:

- Donor A cannot read or update Donor B's donation.
- Donor cannot edit NGO demand or inventory.
- NGO A cannot read NGO B's private demand, inventory or distribution details.
- NGO cannot change donor-submitted food facts.
- Volunteer sees only assigned tasks and necessary related details.
- Volunteer cannot confirm NGO handover or record distribution.
- Non-admin cannot review eligibility or verify organizations.
- User cannot promote self to Admin or alter own organization verification status.
- Suspended user/organization cannot perform new operational actions.

## 7. End-to-end acceptance scenarios

### E2E-001 — Successful lifecycle

1. Donor creates a donation with synthetic eligible facts.
2. Eligibility result is PASS.
3. NGO requirement/inventory records produce positive net demand.
4. Matching identifies the NGO and provides reasons.
5. Allocation offer is created within constraints.
6. NGO accepts.
7. Admin assigns an active volunteer.
8. Volunteer accepts and records pickup quantity.
9. Volunteer initiates handover.
10. Authorized NGO representative verifies OTP.
11. NGO records received and distributed/remaining quantities.
12. Admin can inspect the timeline and aggregate metrics.

Expected: every status and quantity is consistent; audit records identify actors/times; no stage is implicitly inferred from another.

### E2E-002 — Eligibility review branch

1. Donor submits data requiring human review.
2. Donation remains unavailable to matching.
3. Admin reviews and requests information.
4. Donor supplies required information.
5. System reruns applicable rules.
6. Donation proceeds only when configured gates pass.

Expected: no allocation is possible while review remains pending.

### E2E-003 — Rejected offer and rematch

1. Match and offer donation to NGO A.
2. NGO A rejects.
3. Reservation is released exactly once.
4. System recalculates and offers eligible quantity to NGO B.

Expected: no duplicate or over-reserved quantity.

### E2E-004 — Volunteer cancellation

1. Admin assigns volunteer A.
2. Volunteer A declines/cancels.
3. Task returns to dispatch queue.
4. Admin assigns volunteer B.

Expected: old assignment remains in history; only one active assignment exists.

### E2E-005 — Quantity mismatch

1. Donation and allocation are accepted.
2. Volunteer records a lower collected quantity.
3. Delivery and recipient receipt record actual quantities.
4. System creates a mismatch exception.

Expected: mismatch is visible; dashboard does not report registered or presented quantity as recipient-confirmed received.

### E2E-006 — Unauthorized handover

1. Active delivery has OTP.
2. User from another organization attempts confirmation.

Expected: forbidden; OTP remains unconsumed; security event logged without revealing OTP.

### E2E-007 — Multiple donors competing for one NGO demand bucket

1. NGO creates one active requirement for 50 portions and a valid receiving-capacity window.
2. Two eligible donations are matched against the same requirement.
3. First offer reserves 40 portions.
4. Second offer is created only for the remaining offerable demand (at most 10).
5. First offer is accepted; offered reservation moves to confirmed incoming.

Expected: accepted incoming plus outstanding offers never exceeds net demand; total capacity reservations never exceed the window.

### E2E-008 — Opening inventory through verified distribution

1. NGO records a synthetic opening balance of 20 portions.
2. NGO creates a 50-portion requirement.
3. System calculates net demand of 30 portions.
4. NGO records 10 portions distributed from the opening lot, linked to the requirement.
5. System reduces inventory by 10 and increases fulfilled quantity by 10.

Expected: net demand remains 30; distribution is not double-counted and the opening-balance movement is auditable.

### E2E-009 — Delivery attempt and receipt accounting

1. Volunteer creates a delivery attempt and reports 38 portions presented.
2. Authorized NGO representative verifies the handover.
3. NGO records 36 received, 1 rejected and 1 unaccounted with reason.

Expected: receipt equation balances; only 36 portions become inventory; rejected/unaccounted portions are not reported as received rescue volume; an incident is created for the unaccounted portion.

## 8. Performance and reliability tests

- Test pagination and filtering with representative synthetic data volume.
- Measure p95 response time for common read/write paths against the SRS target under an agreed pilot workload.
- Test allocation contention with concurrent requests.
- Test retry after network timeout for idempotent endpoints.
- Test database outage and recovery behavior.
- Test optional media/map/notification provider failure without corrupting core donation state.

## 9. Accessibility and usability tests

- Keyboard-only navigation for all primary flows.
- Visible focus state and proper input labels.
- Screen-reader meaningful names for icon actions.
- Error messages associated with form fields.
- Color-independent status communication.
- Mobile viewport validation for donor registration and volunteer task flows.

## 10. Release quality gates

A release candidate is blocked if:
- Any critical authorization or cross-organization data exposure test fails.
- Failed/review-required eligibility can be allocated.
- Supply, demand or capacity allocation invariants can be violated.
- OTP can be reused or confirmed by an unauthorized recipient.
- Presented/received/distributed quantities are falsely inferred from registered quantities or one another.
- Critical state transitions are not audited.
- Database migrations fail on a clean database.
- Critical unresolved/high defects affect the core lifecycle.

## 11. Defect severity

- **Critical:** data exposure, unauthorized access, unsafe allocation bypass, quantity corruption, OTP bypass or system-wide outage.
- **High:** core lifecycle cannot complete, allocation/verification state corrupt, significant data loss.
- **Medium:** non-critical feature failure or workaround available.
- **Low:** cosmetic issue or minor usability defect.

## 12. Test traceability

Use SRS requirement IDs in test names or test management records. Each mandatory FR/NFR needs at least one verification method and a recorded result. Every code change should identify impacted requirements and rerun relevant regression tests.


## 13. Requirement-to-test traceability baseline

| SRS requirement group | Primary test coverage |
|---|---|
| `FR-AUTH-*` | Authentication, token expiry, suspended account and role/tenant authorization tests |
| `FR-ORG-*` | Organization onboarding, verification decision, unverified organization access tests |
| `FR-DON-*` | Donation draft, field validation, submission, amendment, expiry and status-history tests |
| `FR-ELG-*` | `T-ELG-*`, including review-required and hard-fail blocks |
| `FR-NGO-*` | Requirement, inventory movement, capacity-window, opening-balance and distribution-ledger tests |
| `FR-MAT-*` | `T-DMD-*`, `T-MAT-*` and demand-reservation tests |
| `FR-ALC-*` | `T-ALC-*`, parallel reservation and idempotency tests |
| `FR-VOL-*` | `T-VOL-*`, task assignment and state-transition tests |
| `FR-VER-*` | `T-VER-*`, `T-QTY-*`, presented/receipt reconciliation and handover permissions |
| `FR-SCH-*` | `T-EXP-*`, repeated/concurrent expiry and reservation-release tests |
| `FR-ADM-*` / `FR-AUD-*` | Admin queue, privileged action and append-only audit tests |
| `NFR-SEC-*` / `NFR-PRV-*` | Security, data exposure, log and privacy review |
| `NFR-REL-*` / `NFR-DAT-*` | Transaction, concurrency, idempotency and quantity invariant tests |
| `NFR-PERF-*` | Pagination, API latency and representative pilot-load tests |
| `NFR-USE-*` | Responsive browser, keyboard, form and screen-reader checks |
| `NFR-MNT-*` / `NFR-PORT-*` / `NFR-OBS-*` | Architecture review, migration test, environment and log checks |

This matrix is the starting traceability map. During implementation, add concrete automated test file names and test run links for each requirement ID. Any mandatory requirement without a passing verification result blocks MVP acceptance.
