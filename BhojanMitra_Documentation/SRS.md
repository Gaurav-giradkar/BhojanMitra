# BhojanMitra — Software Requirements Specification (SRS)

**Version:** 1.1  
**Status:** Synchronized MVP implementation baseline  
**Parent documents:** `PRD.md`, `MVP_SCOPE.md`

## 1. Purpose

This SRS defines testable software behavior for the BhojanMitra MVP. It translates product needs into functional and non-functional requirements. It does not replace the food-safety policy that must be supplied and approved by qualified personnel.

## 2. Scope

The system is a responsive web application for Donors, NGOs, Volunteers and Admins. It supports donation registration, configured eligibility checks, recipient demand/inventory management, demand reconciliation, matching, allocation reservations, volunteer assignment, pickup/delivery, OTP handover verification, distribution recording and administrative oversight.

## 3. Definitions

| Term | Definition |
|---|---|
| Donation | Donor-submitted surplus food availability record |
| Donation item | A line within a donation with category/description, quantity and unit |
| Recipient | Verified NGO or community kitchen receiving an allocation |
| Requirement | Recipient's requested quantity for a compatible food category/item and period |
| Inventory lot | Food quantity already available to the recipient, tracked by category/item, quantity, unit and relevant date/status |
| Confirmed incoming | Quantity already accepted/reserved for that recipient and not yet included in usable inventory |
| Net demand | Remaining unmet requirement after fulfilled distribution, usable inventory and confirmed incoming are deducted |
| Outstanding offer reservation | Unexpired offered quantity reserved against an NGO requirement but not yet accepted |
| Offerable demand | Net demand remaining after outstanding offer reservations are deducted |
| Receiving-capacity window | Recipient-defined maximum incoming quantity for a category/unit and time interval |
| Presented quantity | Volunteer-reported amount brought to the recipient location before recipient confirmation |
| Match | Candidate relationship between eligible donation supply and recipient demand |
| Allocation | A reserved quantity of a donation item offered/assigned to a recipient |
| Handover | Recorded transfer of custody from volunteer/donor side to recipient organization |
| Distribution | Recipient's subsequent record of food issued to beneficiaries or community members |
| Exception | An operational event that prevents or changes the normal workflow |

## 4. User classes

- Donor member of an approved donor organization.
- NGO member of an approved recipient organization.
- Volunteer with an active volunteer profile.
- Admin with platform-level permissions.

A user may have multiple active organization memberships and may also have a volunteer profile. The MVP must make the active organization/task context explicit, authorize each request against that context, and never infer permission from the UI alone.

## 5. Functional requirements

Priority notation: **M** = mandatory for MVP; **S** = should-have after core MVP; **F** = future.

### 5.1 Identity and access

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-AUTH-001 | M | The system shall authenticate users through the configured identity provider. | Valid identity can access protected routes; invalid/expired identity is denied. |
| FR-AUTH-002 | M | The backend shall verify identity tokens on every protected API request. | Requests without a valid token return 401. |
| FR-AUTH-003 | M | The system shall maintain an application user profile mapped to provider identity. | Authenticated provider ID maps to exactly one active user record. |
| FR-AUTH-004 | M | The system shall enforce role and organization membership permissions on the backend. | Cross-role and cross-organization access tests are denied. |
| FR-AUTH-005 | M | Admin privileges shall be assigned explicitly and separately from ordinary organization membership. | A user cannot self-assign Admin. |
| FR-AUTH-006 | M | Suspended or deactivated accounts shall be blocked from protected operations. | Suspended account cannot create/accept/complete operations. |

### 5.2 Organization onboarding

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-ORG-001 | M | Donor and recipient organizations shall be registerable with required profile and contact data. | Valid organization profile is stored with correct type. |
| FR-ORG-002 | M | New organizations shall have a non-verified status until reviewed by Admin. | Unverified organization cannot publish or accept operational records. |
| FR-ORG-003 | M | Admin shall approve, reject or request more information for an organization. | Each decision records actor, timestamp and reason. |
| FR-ORG-004 | M | The system shall store organization address and geospatial point when supplied/validated. | Location can be used in geographic queries only when valid. |

### 5.3 Donation management

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-DON-001 | M | Donor shall create a donation draft with one or more food items. | Draft and item rows persist with quantities and units. |
| FR-DON-002 | M | Each item shall include category/description, quantity and unit. | Missing or invalid required values are rejected. |
| FR-DON-003 | M | Donation shall capture availability window and pickup location. | Submission fails when required scheduling/location fields are missing. |
| FR-DON-004 | M | Donor shall submit a draft for eligibility validation. | Submission triggers configured eligibility workflow. |
| FR-DON-005 | M | Donor shall view donations belonging to their organization. | Donor cannot view another organization's private donation details. |
| FR-DON-006 | M | Donor shall edit a draft; changes to a submitted donation shall be restricted by status and recorded. | Submitted/allocated records cannot be silently changed. |
| FR-DON-007 | M | System shall expire unallocated donations after their configured availability deadline. | Expired donation cannot be newly allocated. |
| FR-DON-008 | M | System shall maintain a donation status history. | Every status change has actor/time/reason or a documented system actor. |

### 5.4 Eligibility validation

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-ELG-001 | M | System shall validate required food and donation information. | Missing mandatory fields produce actionable validation errors. |
| FR-ELG-002 | M | System shall run only approved, configured eligibility rules. | Rule version and result are stored for each check. |
| FR-ELG-003 | M | Eligibility result shall be PASS, REVIEW_REQUIRED or FAIL. | Result is explicit and cannot be inferred from text alone. |
| FR-ELG-004 | M | REVIEW_REQUIRED cases shall be routed to authorized Admin review. | Case appears in review queue and is not allocatable. |
| FR-ELG-005 | M | FAIL cases shall be blocked from matching and allocation. | Allocation endpoint rejects failed donation. |
| FR-ELG-006 | M | Admin review decision shall record reviewer, time, reason and policy reference. | Review history is auditable. |
| FR-ELG-007 | M | AI output shall not independently certify food safety or override a failed rule. | API and workflow prevent AI-only approval. |
| FR-ELG-008 | S | System may extract structured food fields from text/image/voice input for user confirmation. | Extracted values remain marked as machine-suggested until confirmed. |

### 5.5 NGO requirements and inventory

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-NGO-001 | M | Verified recipient organization shall create/update food requirements. | Requirement has category/item, quantity, unit and needed-by window. |
| FR-NGO-002 | M | Recipient shall record available inventory. | Inventory changes are auditable and quantity cannot become negative. |
| FR-NGO-003 | M | Recipient shall maintain receiving capacity. | Allocation cannot exceed remaining capacity. |
| FR-NGO-004 | M | Recipient shall view incoming offers and respond accept/reject. | Response is restricted to recipient organization and valid offer state. |
| FR-NGO-005 | M | Recipient shall record actual received quantity after handover. | Receipt quantity is distinct from offered quantity. |
| FR-NGO-006 | M | Recipient shall record distribution and remaining/rejected/disposed quantities. | Distribution quantities reconcile against received quantities within configured tolerance. |
| FR-NGO-007 | M | Recipient shall maintain receiving-capacity windows by applicable food category/unit and time interval. | Offers and accepted allocations reserve capacity; receipt replaces pending commitment with actual received quantity. |
| FR-NGO-008 | M | Recipient shall record opening inventory balances and audited stock adjustments. | Opening balances and adjustments create append-only inventory movement records; no lot balance becomes negative. |
| FR-NGO-009 | M | Recipient shall record distribution as append-only inventory events linked to a requirement item. | Distributed movement reduces inventory and increases fulfilled requirement quantity; disposed movement does not fulfil demand. |

### 5.6 Demand, matching and allocation

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-MAT-001 | M | System shall calculate net demand from requirement, fulfilled distribution, usable inventory and confirmed incoming supply. | Unit-compatible calculation matches test vectors; distribution does not reopen the same requirement. |
| FR-MAT-002 | M | System shall exclude unverified, suspended or ineligible recipients from matching. | Ineligible recipient never appears as allocatable candidate. |
| FR-MAT-003 | M | System shall check food compatibility, offerable demand, receiving capacity and delivery feasibility. | Candidate reason codes identify pass/fail filters. |
| FR-MAT-004 | M | System shall rank eligible candidates deterministically. | Identical inputs yield identical ordering. |
| FR-MAT-005 | M | System shall reserve demand for unexpired outstanding offers separately from accepted incoming supply. | Two concurrent offers cannot reserve more than a requirement item's net demand; acceptance moves reservation to confirmed incoming atomically. |
| FR-MAT-006 | M | MVP shall prevent overlapping active requirement items for the same recipient/category/unit demand bucket. | Duplicate active demand bucket is rejected or consolidated before matching. |
| FR-ALC-001 | M | System shall create reservations within available supply, net demand and receiving capacity. | No tested allocation exceeds any constraint. |
| FR-ALC-002 | M | System shall support splitting one donation item across multiple recipients. | Total active reservations remain within supply quantity. |
| FR-ALC-003 | M | System shall prevent duplicate/concurrent over-reservation. | Parallel allocation tests preserve invariants. |
| FR-ALC-004 | M | Recipient shall accept or reject an offer within its configured response window. | Only a valid, unexpired offer can be accepted/rejected. |
| FR-ALC-005 | M | Rejected, expired or cancelled offers shall release their reservation. | Released quantity becomes allocatable again. |
| FR-ALC-006 | M | System shall record matching and allocation decisions. | Decision record includes inputs/reason codes and actor/time. |
| FR-ALC-007 | S | System may use OR-Tools to improve constrained allocation. | Optimization output must satisfy the same hard constraints and be explainable. |
| FR-ALC-008 | M | Every automated allocation item shall reference an applicable active receiving-capacity window. | Allocation is blocked when no valid capacity window overlaps the expected delivery window. |

### 5.7 Volunteer and logistics

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-VOL-001 | M | Volunteer shall maintain profile and availability. | Only active volunteers are assignable. |
| FR-VOL-002 | M | Volunteer/vehicle capacity shall be recorded where applicable. | Assignment cannot exceed recorded capacity. |
| FR-VOL-003 | M | Admin shall assign a volunteer to an accepted allocation/pickup task. | Assignment records actor and time. |
| FR-VOL-004 | M | Volunteer shall accept or decline an assignment. | Decline returns task to admin queue and records reason. |
| FR-VOL-005 | M | Volunteer shall update task progress and actual pickup quantity. | Invalid/out-of-order task transitions are rejected. |
| FR-VOL-006 | M | Volunteer shall record delivery progress and handover attempt. | Status and event history are persisted. |
| FR-VOL-007 | S | System may recommend feasible routes using a map/routing provider. | Route suggestion is labelled as recommendation, not proof of assignment. |
| FR-VOL-008 | S | System may recommend backup volunteers after cancellation. | Recommendation does not auto-assign without configured authorization. |
| FR-VOL-009 | M | System shall create at most one MVP pickup task per accepted allocation. | Task creation is idempotent and a duplicate request returns the existing task. |

### 5.8 Delivery verification and distribution

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-VER-001 | M | System shall issue a one-time handover OTP for an active delivery. | OTP is linked to allocation/delivery and has expiry. |
| FR-VER-002 | M | Only an authorized recipient representative shall confirm handover. | Unauthorized or wrong-organization confirmation is denied. |
| FR-VER-003 | M | OTP shall be single-use, attempt-limited and stored securely. | Reuse, expired and over-attempt codes are rejected. |
| FR-VER-004 | M | Delivery attempt shall capture volunteer-reported presented quantity and timestamp before handover. | Presented quantity is separate from collected and recipient-confirmed received quantities. |
| FR-VER-005 | M | Authorized recipient shall confirm receipt after valid handover verification and record received, rejected and unaccounted quantities. | `Presented = Received + Rejected + Unaccounted`; only received quantity creates usable inventory; reasons are required for rejected/unaccounted amounts. |
| FR-VER-006 | M | Quantity mismatch shall create an exception or reconciliation event. | Presented, received, rejected and unaccounted quantities reconcile and mismatches are visible/audited. |

### 5.9 Admin and audit

| ID | Priority | Requirement | Acceptance condition |
|---|---|---|---|
| FR-ADM-001 | M | Admin shall view operational queues and aggregate metrics. | Dashboard totals reconcile with underlying records. |
| FR-ADM-002 | M | Admin shall review organization verification and eligibility cases. | Decisions are authorized and audited. |
| FR-ADM-003 | M | Admin shall monitor donations, allocations, assignments and exceptions. | Filters and statuses reflect current records. |
| FR-AUD-001 | M | System shall log critical state changes and privileged actions. | Audit event identifies actor/system, action, entity and timestamp. |
| FR-AUD-002 | M | Ordinary users shall not modify or delete audit records. | API rejects such operations. |
| FR-SCH-001 | M | System shall process expired donations, allocation offers and handover challenges through an internal scheduled job. | Repeated/concurrent job runs expire records and release reservations exactly once; the job is not publicly callable. |

## 6. Data and business constraints

1. Quantities are numeric values paired with explicit units. Incompatible units must not be summed.
2. All timestamps are stored in UTC and displayed in the user's configured/local timezone.
3. Allocation must satisfy: all non-released reservations/commitments ≤ eligible available supply.
4. Outstanding offered reservations must not exceed current net demand; net demand already deducts fulfilled distribution, usable inventory and accepted incoming quantity.
5. Net demand = required quantity − fulfilled distribution − usable inventory − confirmed incoming, floored at zero. Offerable demand additionally subtracts unexpired offered reservations.
6. Every automatic allocation item must reference an active compatible receiving-capacity window; supply, demand and capacity reservations commit atomically.
7. A failed or review-pending eligibility record is not allocatable.
8. Presented quantity must reconcile to recipient-confirmed received, rejected and unaccounted quantities.
9. A handover confirmation does not imply distribution or consumption.
10. Every workflow transition must be validated server-side.
11. Location-based recommendations require valid coordinates; missing coordinates must be surfaced rather than fabricated.

## 7. Non-functional requirements

| ID | Category | Requirement | Verification |
|---|---|---|---|
| NFR-SEC-001 | Security | Use provider-managed authentication and server-side token verification. | Auth integration tests |
| NFR-SEC-002 | Security | Enforce least-privilege access by role and organization. | RBAC and cross-tenant tests |
| NFR-SEC-003 | Security | Store secrets only in environment/secret manager, never source code. | Repository scan and deployment review |
| NFR-SEC-004 | Security | Validate and sanitize user input; use parameterized ORM/database operations. | Security tests/code review |
| NFR-SEC-005 | Security | Protect OTP using hashing, expiry and attempt limits. | Verification tests |
| NFR-PRV-001 | Privacy | Collect only operationally necessary personal data. | Data inventory review |
| NFR-PRV-002 | Privacy | Restrict beneficiary-level data; aggregate counts are preferred. | Schema and permission review |
| NFR-REL-001 | Reliability | Critical allocation changes shall be transactional. | Concurrency/integration tests |
| NFR-REL-002 | Reliability | Critical operations shall be idempotent where client retries are possible. | Retry tests |
| NFR-REL-003 | Reliability | Failed operations shall not silently become successful. | State-machine tests |
| NFR-REL-004 | Reliability | Expiry processing shall be idempotent and safe under repeated/concurrent execution. | Scheduled-job retry/concurrency tests |
| NFR-DAT-001 | Integrity | Quantity and status invariants shall be enforced in application and database where feasible. | Constraint and property tests |
| NFR-AUD-001 | Auditability | Critical actions shall retain actor, timestamp, entity and reason. | Audit assertions |
| NFR-PERF-001 | Performance | Common list/detail/API interactions should target p95 response under 2 seconds under the agreed pilot load, excluding third-party latency. | Load test; target to be revisited after pilot sizing |
| NFR-PERF-002 | Performance | List endpoints shall paginate and cap page size. | API tests |
| NFR-USE-001 | Usability | Primary flows shall be responsive on mobile and desktop browsers. | Browser/device testing |
| NFR-USE-002 | Accessibility | Forms shall have labels, keyboard access, focus visibility and meaningful errors. | Accessibility review |
| NFR-MNT-001 | Maintainability | Backend shall be organized as a modular monolith with separated domain modules. | Architecture/code review |
| NFR-MNT-002 | Maintainability | Database changes shall use versioned migrations. | Clean-install migration test |
| NFR-OBS-001 | Observability | Application shall log errors and important workflow events without exposing secrets/OTP. | Log review and failure tests |
| NFR-PORT-001 | Portability | Application configuration shall be environment-driven to avoid hardcoded provider credentials. | Environment deployment test |

## 8. External interfaces

- Firebase Authentication (proposed) for identity.
- PostgreSQL/PostGIS for relational and geospatial data.
- Cloudinary (proposed) for uploaded images/documents; store only provider asset identifiers and safe metadata in application DB.
- MapLibre/OpenStreetMap-based map display (proposed); geocoding/routing provider selection remains deployment configuration.
- Optional Redis/Celery for queued background work after the core MVP.

## 9. Assumptions and open configuration

- Pilot geography is TBD.
- Food-safety policy values must be supplied by qualified reviewers; no safety thresholds are invented in this SRS.
- Initial categories and units are configurable.
- Suggested reservation expiry is 15 minutes; suggested OTP expiry is 15 minutes with 5 failed attempts. Both must be configuration values and approved before live use.
- MVP has one active demand bucket per recipient/category/unit to avoid double-counting shared inventory and incoming quantities.
- Capacity-window overlap and category-specific precedence follow `BUSINESS_LOGIC.md` and `DATABASE_SCHEMA.md`.
- Expiry runs through an internal scheduled job; Redis/Celery are not mandatory for this job.
- Admin-reviewed organization verification is the MVP process.
- Route optimization, AI extraction and forecasting are not P0 dependencies.

## 10. Requirement traceability

Each FR/NFR ID should be referenced by at least one implementation task and one test case. New v1.1 requirement groups include `FR-NGO-007..009`, `FR-MAT-005..006`, `FR-ALC-008`, `FR-VOL-009`, `FR-VER-007..009` and `FR-SCH-001`. A requirement is not complete because a screen exists; its server-side behavior and acceptance condition must pass.
