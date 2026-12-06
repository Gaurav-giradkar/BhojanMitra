# BhojanMitra — UI/UX Specification

**Version:** 1.1  
**Status:** Synchronized MVP design baseline  
**Platform:** Responsive web application  
**Related documents:** `PRD.md`, `MVP_SCOPE.md`, `USER_ROLES.md`, `USER_FLOWS.md`, `SRS.md`, `API_SPECIFICATION.md`

---

## 1. UX goals

1. Make role-specific work obvious and fast.
2. Make every donation, offer, task, delivery attempt and incident understandable by status and next action.
3. Prevent users from entering quantities without units or confusing registered, offered, collected, presented, received and distributed amounts.
4. Make food eligibility review, demand reservations and receiving capacity visible.
5. Reduce data-entry errors with clear field labels, examples, validation and confirmation summaries.
6. Support mobile browsers for donors and volunteers; support desktop/tablet for NGO inventory and Admin operations.
7. Never imply that an operation succeeded until the backend confirms it.

## 2. Experience principles

- **Role-first navigation:** show the workspace appropriate to the active membership or volunteer context.
- **Context clarity:** show the active organization and allow switching only among memberships the backend confirms.
- **Status-driven actions:** display only actions valid for the current record state; backend authorization remains authoritative.
- **One primary action per view:** avoid competing primary buttons.
- **Explainable decisions:** show matching and allocation reasons without exposing another NGO's private demand or inventory.
- **Safety-first presentation:** `PASS`, `REVIEW_REQUIRED` and `FAIL` must be visually and textually distinct. Do not label a donation “safe” merely because it was submitted.
- **Quantity precision:** always show value and unit together; distinguish volunteer-reported presented quantity from recipient-confirmed received quantity.
- **Append-only records:** show distribution and inventory movements as a timeline/ledger; corrections are new audited events, not silent edits.
- **Accessible responsive design:** keyboard support, labels, focus states, useful errors and mobile-friendly touch targets.

## 3. Information architecture

### Public and account
- Sign in / account creation.
- Organization onboarding.
- Volunteer onboarding.
- Pending verification / more information requested / suspended account states.

### Donor workspace
- Overview.
- Register surplus.
- My donations.
- Donation detail and timeline.
- Organization profile and members.
- Contribution history.

### NGO workspace
- Overview.
- Demand requirements.
- Inventory lots and movements.
- Receiving-capacity windows.
- Incoming offers.
- Incoming deliveries and receipts.
- Distribution records.
- Organization profile and members.

### Volunteer workspace
- Availability.
- Assigned tasks.
- Task detail.
- Pickup attempts.
- Delivery attempts and handover challenge.
- Task history.
- Vehicle information.

### Admin workspace
- Operations overview.
- Organization verification queue.
- Eligibility review queue.
- Donations and unallocated supply.
- Matching runs and allocation offers.
- Volunteer and vehicle dispatch.
- Active pickup/delivery operations.
- Incidents and exceptions.
- User/organization administration.
- Platform analytics and audit views.

## 4. Global application shell

- BhojanMitra wordmark and product name.
- Active organization/context selector when the user has more than one active membership.
- Role-appropriate sidebar on desktop; drawer or compact bottom navigation on mobile.
- Notification indicator for in-app notifications.
- User menu, profile and sign-out.
- Page title, breadcrumb/context and one primary action.
- Persistent status banner for pending verification, suspended access or unresolved high-priority incidents where relevant.

Never treat a hidden UI control as a security boundary. The API must enforce permissions for every operation.

## 5. Shared component and data standards

### 5.1 Status labels

Use readable labels with the canonical backend code available in diagnostics/admin detail. At minimum distinguish:

- Organization: Pending verification, Verified, Rejected, Suspended.
- Eligibility: Pending, Passed, Review required, Failed.
- Donation: Draft, Under review, Available, Partially allocated, Allocated, Pickup in progress, Collected, Delivery in progress, Delivered, Closed, Expired, Cancelled, Exception.
- Allocation: Offer pending, Accepted, Rejected, Expired, Pickup assigned, In transit, Partially received, Received, Distributed, Exception.
- Task: Pending assignment, Assigned, Accepted, Pickup confirmed, In transit, Handover pending, Delivered, Failed, Cancelled, Exception.

Do not create front-end-only status values. Display statuses returned by the backend.

### 5.2 Quantity presentation

- Always display `quantity + unit_code`, e.g. `38.000 PORTION`.
- Never convert kg/packages/litres into portions without an approved conversion rule.
- Label `Registered`, `Offered`, `Accepted`, `Collected`, `Presented`, `Received`, `Rejected`, `Unaccounted`, `Distributed` and `Remaining` as different measures.
- Do not show volunteer-reported `presented_quantity` as verified rescued quantity.
- Display remaining inventory from the backend ledger balance; it is read-only in normal forms.

### 5.3 Form behavior

- Show required markers and field-level validation.
- Preserve user input after recoverable API errors.
- Show server validation details in plain language.
- Prevent duplicate submission while a request is in progress.
- Use an idempotency key for supported create/commit actions and retain it during retries of the same user action.
- Show a confirmation step for cancellation, rejection, disposal and other consequential actions.

## 6. Authentication and onboarding screens

### 6.1 Sign in

Elements:
- Firebase-managed sign-in experience as configured.
- Loading state while session and `/me` are verified.
- Invalid/expired session message.
- Disabled/suspended account message.
- Return-to-origin behavior after successful authentication.

Acceptance:
- No protected data is rendered before the session and backend user context are validated.
- An expired session returns to sign-in without losing a safe draft where possible.

### 6.2 Organization onboarding

Fields:
- Organization type: Donor or Recipient.
- Legal name and display name.
- Contact email/phone.
- Address.
- Map/location selection where available.
- Registration/reference information where applicable.
- Supporting document upload only when required by the configured review policy.

States:
- Draft/incomplete.
- Submitted / pending verification.
- More information requested.
- Verified and active.
- Rejected or suspended.

The client must not let users set their own verified/active status.

### 6.3 Volunteer onboarding

Fields:
- Name and contact details.
- Optional home/base location.
- Availability windows.
- Vehicle type and capacity/unit where applicable.

Show verification status and explain why a pending/suspended profile cannot accept tasks.

## 7. Donor screens

### 7.1 Donor dashboard

Summary cards:
- Active donations.
- Donations under eligibility review.
- Available quantity.
- Allocated quantity.
- Pickup/delivery in progress.
- Completed donations with verified receipt.

Primary action: **Register Surplus Food**.

Donation table/cards:
- Donation reference.
- Food category/description.
- Registered quantity + unit.
- Availability deadline.
- Eligibility result.
- Current status.
- Next action.

### 7.2 Donation registration

Sections:
1. Food items: category, description, quantity and unit.
2. Required declarations/facts defined by the active policy configuration.
3. Preparation and availability times where applicable.
4. Pickup address and location.
5. Availability start/end.
6. Optional notes/media.

Actions:
- Save draft.
- Review details.
- Submit for eligibility validation.

Behavior:
- Require pickup address before submission.
- Require verified coordinates for automatic geospatial matching; when missing, explain that only an authorized manual workflow can be considered.
- Show exact unit beside quantity.
- Do not invent food-safety thresholds or state that an image proves safety.
- After submission, freeze facts for MVP; changes require cancellation and a replacement donation under the API contract.

### 7.3 Donation detail and timeline

Display:
- Donation reference and current status.
- Food items and registered quantity.
- Eligibility result, policy version and user-safe reason codes.
- Allocation offers and accepted allocations in donor-safe form.
- Pickup task and volunteer progress.
- Collected, presented and recipient-confirmed received amounts separately.
- Exceptions and final resolution.
- Chronological timeline with actor/time where the donor is authorized to see it.

## 8. NGO screens

### 8.1 NGO dashboard

Summary cards:
- Active requirement buckets.
- Net demand by category/unit.
- Offerable demand after outstanding offers.
- Usable inventory.
- Pending offers.
- Incoming deliveries.
- Verified received quantity.
- Distributed quantity.

Primary actions:
- Update Demand.
- Add Opening Inventory.
- Manage Capacity.
- Review Offers.
- Record Distribution.

### 8.2 Demand management

Fields:
- Food category (configured reference data).
- Description (informational).
- Required quantity + unit.
- Needed-by date/time.
- Priority (configured values).
- Notes.

MVP constraint:
- One active requirement item per recipient/category/unit. If a matching active bucket exists, prompt the NGO to update/consolidate it rather than create a duplicate.

Read-only demand breakdown:
- Required quantity.
- Fulfilled quantity (from `DISTRIBUTED` events linked to the requirement).
- Usable inventory.
- Confirmed incoming.
- Net demand.
- Outstanding offered reservations.
- Offerable demand.

Do not allow the NGO to type a trusted net-demand or offerable-demand value.

### 8.3 Inventory lots and movements

Inventory list:
- Lot reference.
- Category/description.
- Origin: receipt or opening balance.
- Initial quantity + unit.
- Remaining quantity + unit.
- Status.
- Relevant declared date/use-by field where available.

Actions:
- Record opening balance.
- Record consumption outside platform distribution.
- Record disposal.
- Record audited stock adjustment in/out.
- View movement ledger.

Behavior:
- Opening balance creates a lot and positive adjustment movement.
- Remaining balance is read-only and derived from the ledger.
- Every adjustment requires a reason.
- Held/expired/disposed lots are excluded from usable inventory.

### 8.4 Receiving-capacity windows

Fields:
- Food category or organization-wide scope.
- Unit.
- Window start/end.
- Maximum incoming quantity.

Display:
- Maximum capacity.
- Outstanding offered quantity.
- Accepted not-yet-receipted quantity.
- Actual received quantity in the window.
- Remaining capacity.

Behavior:
- Do not allow overlapping active windows with the same recipient/category scope/unit.
- A category-specific window takes precedence over an organization-wide window; do not add capacities.
- Block reducing/cancelling capacity below active commitments.
- Explain that receiving capacity is an incoming limit, not current inventory or a general warehouse-size field.

### 8.5 Incoming offer review

Show:
- Donation reference and permitted donor details.
- Food category/description, offered quantity and unit.
- Eligibility passed indicator.
- Pickup/receiving time information.
- Applicable capacity window and remaining capacity.
- Offer expiry.
- Accept and Reject actions.

Before acceptance:
- Refresh net demand, outstanding reservations and capacity.
- If stale or expired, show conflict and require refresh.
- MVP accepts or rejects the full offer; partial acceptance is not supported.

### 8.6 Incoming delivery and receipt

Show:
- Allocation and delivery-attempt reference.
- Volunteer-reported presented quantity by item.
- Handover challenge entry.
- Recipient entry of received, rejected and unaccounted quantities.
- Required reason for rejected or unaccounted amounts.

Before confirmation, show the reconciliation equation:

`Presented = Received + Rejected + Unaccounted`

Only successful backend confirmation changes the UI to **Handover verified**. The system must not show this as proof of safety or consumption.

### 8.7 Distribution entry

Fields:
- Inventory lot.
- Requirement item associated with the service need being fulfilled.
- Movement type: Distributed or Disposed.
- Quantity + unit.
- Reason for disposal.

Behavior:
- Lot and requirement must belong to the same NGO and have compatible category/unit. Historical/fulfilled requirements remain selectable for distribution reporting.
- Show current lot balance.
- Show post-transaction projected balance and fulfilled quantity.
- Do not accept a user-entered remaining balance.
- Distribution entries are append-only; corrections require an audited adjustment.
- `DISTRIBUTED` increases fulfilled demand; `DISPOSED` does not.

## 9. Volunteer screens

### 9.1 Volunteer dashboard

- Availability status and time windows.
- Assigned tasks.
- Task status and scheduled time.
- Completed/failed task history.

### 9.2 Task detail

Display only information required for the assigned task:
- Pickup address and instructions.
- Recipient/drop-off address and instructions.
- Food items and accepted quantity.
- Schedule and relevant contact instructions.
- Vehicle/resource expectation.
- Task timeline.

Actions:
- Accept assignment.
- Decline with reason.
- Record pickup attempt and actual collected quantities.
- Start transit.
- Create delivery attempt and report presented quantities.
- Request handover challenge.

Mobile behavior:
- Large touch targets.
- Minimal typing.
- Confirmation before critical status changes.
- Show explicit network/API failure state; do not claim success until server confirmation.
- MVP requires online authorization for allocation and handover confirmation; do not simulate offline success.

### 9.3 Handover challenge

- Show the one-time code only in the response to the assigned volunteer's authorized request.
- Explain that the volunteer must present it to an authenticated NGO representative.
- Do not store the code in client local storage or logs.
- Do not show a previously issued code after navigation/reload.
- Show expiry time and request a new challenge only after the prior one is invalidated/expired according to backend rules.

## 10. Admin operations console

### 10.1 Overview

Cards/charts:
- Active donations.
- Donations under review.
- Unallocated eligible supply.
- Outstanding offers.
- Accepted allocations.
- Pending assignments.
- Pickups/deliveries in progress.
- Open incidents.
- Verified received portions and distributions (separate values).

### 10.2 Work queues

Queues:
- Organization verification.
- Eligibility reviews.
- Unallocated supply/no eligible recipient.
- Offers awaiting response.
- Assignments awaiting volunteer response.
- Pickup/delivery operations.
- Quantity mismatches and incidents.

Each queue item should show age, priority/severity, current owner and next authorized action.

### 10.3 Matching/allocation monitor

Show:
- Matching run reference and time.
- Eligible candidates and reason codes.
- Net demand, outstanding offers and offerable demand (only information permitted for Admin).
- Chosen capacity window and remaining capacity.
- Offered quantity.
- Allocation reservation state.

Admin cannot bypass eligibility, demand or capacity invariants through a manual quantity field.

### 10.4 Dispatch console

Show:
- Accepted allocations without pickup task/assignment.
- Task pickup/drop-off snapshots.
- Volunteer availability and schedule conflicts.
- Vehicle/resource details and comparable capacity units.
- Selected capacity window and scheduled receiving interval.

Actions:
- Create pickup task if not already created.
- Assign/reassign volunteer and vehicle.
- Resolve a declined assignment.
- Record a documented operational exception.

### 10.5 Incident and audit views

Show affected donation/allocation/task/lot, incident type, severity, reported time, actor, assigned owner, status and resolution. Audit events are read-only. Corrections create new events with before/after values and reasons.

## 11. Loading, empty, error and exception states

Every primary screen must define:

- Loading/skeleton state.
- Empty state with a meaningful next action.
- Field-validation state.
- Permission-denied state.
- Not-found/expired state.
- Network/dependency failure state.
- Stale-data/conflict state (`409`): refresh authoritative values before retry.
- Pending review state.
- Partial/exception state.
- Success state that names the actual completed event (for example, “Receipt verified” rather than “Food distributed”).

Do not hide business-rule errors behind generic “Something went wrong” text when a safe reason code is available.

## 12. Responsive behavior and accessibility

- Mobile-first layouts for donor registration and volunteer tasks.
- Desktop/tablet tables may become stacked cards on narrow screens.
- Use semantic headings, explicit form labels and associated inline errors.
- Maintain visible keyboard focus and logical focus order.
- Icon-only controls require accessible names.
- Status must not be communicated by color alone.
- Interactive targets should be comfortably usable by touch.
- Support zoom and text resizing without losing essential controls.
- Maps are supplementary; provide textual address/directions as an alternative.

## 13. UI acceptance criteria

1. User sees only relevant navigation for active role/context.
2. User can identify the next permitted action from every primary record detail page.
3. All quantities display explicit units and distinct lifecycle labels.
4. NGO can see net demand, offered reservations and offerable demand as separate values.
5. NGO can manage receiving-capacity windows and see remaining capacity.
6. Donor can register a donation and inspect eligibility result/timeline.
7. Volunteer can accept/decline a task, record pickup and create a delivery attempt.
8. NGO can verify handover and record received/rejected/unaccounted quantities.
9. NGO can record distribution against a lot and requirement item.
10. Admin can review organizations/eligibility and coordinate dispatch/exceptions.
11. Every critical action shows server-confirmed success or a clear failure/conflict state.
12. Primary flows work on mobile and desktop; keyboard and basic screen-reader checks pass.

---

**End of `UI_UX_SPECIFICATION.md` — Version 1.1**
