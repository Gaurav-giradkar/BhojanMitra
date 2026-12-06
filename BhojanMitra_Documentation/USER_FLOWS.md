# BhojanMitra — User Flows

**Version:** 1.1  
**Status:** Synchronized MVP baseline  
**Related:** `USER_ROLES.md`, `BUSINESS_LOGIC.md`, `UI_UX_SPECIFICATION.md`

## 1. Platform-level journey

`DONOR REGISTERS → ELIGIBILITY CHECK → DEMAND RECONCILIATION → MATCHING → ALLOCATION OFFER → NGO ACCEPTS → VOLUNTEER ASSIGNED → PICKUP → DELIVERY → OTP HANDOVER → DISTRIBUTION RECORD`

An operation can branch to human review, rejection, cancellation, expiry or exception handling. A branch must not silently be treated as success.

## 2. Account onboarding flow

### Donor/NGO organization

1. User signs in through the configured identity provider.
2. User chooses/registers an organization type: Donor or Recipient.
3. User enters organization identity, contact, address and location information.
4. User accepts applicable platform terms and submits the profile.
5. System creates organization with `PENDING_VERIFICATION` status.
6. Admin reviews the profile and required evidence.
7. Admin approves, rejects or requests more information.
8. On approval, organization becomes `VERIFIED`; authorized members can use operational features.

**Alternative paths:**
- Missing data → return actionable validation errors.
- More information required → status remains non-operational until updated and reviewed.
- Rejected/suspended organization → cannot publish donations or receive allocations.

### Volunteer

1. User signs in.
2. User completes volunteer profile and contact details.
3. User adds optional vehicle/capacity information.
4. Admin or configured verification workflow activates the profile.
5. Volunteer sets availability.

## 3. Donor donation flow

1. Donor opens **Create Donation**.
2. Donor enters one or more food items, category/description, quantity and unit.
3. Donor enters required food details/declarations defined by the approved policy configuration.
4. Donor enters availability start/end, pickup address and location.
5. Donor saves as `DRAFT` or submits.
6. On submission, backend validates required fields and creates an eligibility check.
7. Eligibility result branches:
   - `PASS`: donation becomes `AVAILABLE`.
   - `REVIEW_REQUIRED`: donation becomes `UNDER_REVIEW`; it is not matchable.
   - `FAIL`: donation becomes `REJECTED`; reason is shown to donor.
8. Donor monitors the donation and related allocation/pickup/delivery status.

**Change control:** Once the donation has an active reservation or accepted allocation, donor changes to food facts, quantity or availability must go through a controlled amendment/cancellation workflow. The system must recalculate eligibility and allocations as required.

## 4. Eligibility review flow

1. System places a review-required donation in the Admin queue.
2. Admin opens submitted facts, source/declaration information and rule results.
3. Admin may request additional information, approve under the configured policy, or reject.
4. Admin enters a reason and policy/rule reference.
5. System records reviewer, timestamp and decision.
6. If approved, donation proceeds only if all required hard gates pass; otherwise it remains blocked.
7. If rejected, it remains unavailable and the donor is informed.

Admin review cannot waive a failed mandatory safety rule unless the governing policy itself is formally corrected and the donation is re-evaluated under the updated version.

## 5. NGO demand, inventory and capacity flow

1. NGO opens **Demand & Inventory**.
2. NGO creates/updates one active requirement item per food category and unit; overlapping active demand buckets for the same category/unit are consolidated.
3. NGO records opening inventory balances, current inventory lots and receiving-capacity windows.
4. The system calculates usable inventory from `USABLE` lots and excludes held, expired or disposed stock.
5. The system calculates fulfilled quantity from append-only `DISTRIBUTED` events linked to the requirement item.
6. The system calculates `NetDemand = MAX(0, Required - Fulfilled - UsableInventory - ConfirmedIncoming)`.
7. The system separately calculates `OfferableDemand = MAX(0, NetDemand - OutstandingOfferedQuantity)`.
8. NGO reviews the demand breakdown and updates stale quantities/capacity windows.
9. Opening balances and adjustments create inventory movement records; NGO cannot directly overwrite authoritative lot balances.
10. A distribution event reduces inventory and increases fulfilled quantity by the same amount, preventing the same requirement from reopening after distribution. Disposal reduces stock but does not fulfil demand.


## 6. Matching and allocation flow

1. Admin/system initiates matching for an eligible, available donation item.
2. System filters recipients using hard constraints: verified/active organization, eligibility `PASS`, compatible category/unit, positive offerable demand, active capacity window and timing feasibility.
3. System ranks remaining candidates deterministically and records reason codes and calculation snapshots.
4. System proposes quantities no greater than remaining supply, offerable demand and receiving capacity.
5. System creates an allocation offer and reserves supply, demand and capacity in one transaction.
6. NGO receives an in-app offer and reviews offered quantity, unit, relevant location/window and expiry.
7. NGO accepts or rejects the full offer; partial acceptance is not supported in MVP.
8. On acceptance, the offered-demand reservation moves to confirmed incoming atomically; it is not counted twice.
9. On rejection/expiry/cancellation, the system releases supply, demand and capacity reservations exactly once and may re-run matching.
10. If supply remains, another recipient may be offered a quantity only from the remaining supply and demand/capacity availability.

**Demand protection:** unexpired `OFFERED` quantities reserve demand even before acceptance. Two donors cannot create offers that together exceed the same requirement item's net demand.

**Capacity protection:** every allocation item references a selected capacity window. Admin rechecks that window against the scheduled task interval before assigning a volunteer.

Alternative paths:
- No eligible/offerable recipient → donation stays in the unallocated queue until expiry or Admin action.
- Candidate demand/capacity becomes stale → re-read and recalculate before offer creation/acceptance.
- Concurrent allocation attempt → one transaction succeeds; competing request receives a conflict and refreshes.
- No valid capacity window → automated allocation is blocked; NGO must update capacity.


## 7. Volunteer assignment and pickup flow

1. Accepted allocation enters the dispatch queue.
2. System creates at most one pickup task for the accepted allocation; repeated requests return the existing task.
3. Admin views pickup/drop-off snapshots, accepted quantities, selected capacity window and schedule.
4. Admin revalidates the capacity window against the proposed receiving schedule.
5. Admin selects an active available volunteer and a suitable vehicle/resource.
6. System validates volunteer availability, task conflicts and compatible carrying capacity. If units are not comparable, the system must not infer feasibility; Admin must resolve the operational check explicitly.
7. Volunteer receives the assignment and accepts or declines.
8. If accepted, task becomes active; if declined/cancelled, the old assignment remains in history and the task returns to `PENDING_ASSIGNMENT`.
9. Volunteer records pickup arrival and a pickup attempt.
10. Volunteer records actual collected quantity by allocation item and any discrepancy.
11. System prevents cumulative successful collection from exceeding accepted allocation quantity and creates an exception for material mismatch.


## 8. Delivery and OTP handover flow

1. After pickup confirmation, the volunteer travels to the assigned recipient organization.
2. Volunteer creates a delivery-attempt record and records `presented_quantity` by allocation item. This is an amount presented at the receiving location, not yet recipient-confirmed.
3. System issues a one-time handover challenge for that delivery attempt. The code is shown once to the assigned volunteer for presentation at handover; it is never logged or stored in plaintext.
4. Authorized NGO representative opens the incoming delivery and enters the code while authenticated in the correct recipient organization context.
5. Backend validates identity, organization, code hash, expiry, attempts, active delivery state and single-use status.
6. On success, the code is consumed atomically and the NGO confirms `received_quantity`, `rejected_quantity` and any `unaccounted_quantity` for each item.
7. System enforces `presented = received + rejected + unaccounted`. Positive unaccounted quantity requires a reason and creates an incident.
8. Positive received quantity creates an inventory lot/movement in the same transaction. Rejected and unaccounted quantities do not enter usable inventory.
9. Failed/cancelled delivery attempts create no receipt and do not consume collected quantity, allowing a later attempt where policy permits.

OTP confirms the recorded handover outcome; it does not certify safety, quality or consumption. Only recipient-confirmed `received_quantity` counts toward verified rescue metrics.


## 9. Distribution recording flow

1. NGO opens **Inventory & Distribution**.
2. NGO selects a usable inventory lot and the requirement item associated with the service need being fulfilled; historical/fulfilled requirement items remain selectable for accurate reporting. Both must belong to the same recipient organization and have compatible category/unit.
3. NGO records a distribution quantity or a disposal event. The system does not accept a client-supplied remaining balance.
4. For `DISTRIBUTED`, the inventory ledger decreases and fulfilled requirement quantity increases by the same amount.
5. For `DISPOSED`, inventory decreases but requirement fulfilment does not increase.
6. The system validates lot balance and appends an immutable distribution record/item plus inventory movement.
7. Requirement net demand and NGO dashboard metrics are recalculated.
8. Corrections use an audited adjustment event; prior distribution events are not edited or deleted.


## 10. Admin operations flow

Admin dashboard contains queues for:
- Organization verification.
- Eligibility review.
- Available/unallocated donations.
- Offers awaiting response.
- Assignments awaiting volunteer response.
- Active pickups/deliveries.
- Quantity mismatches and operational exceptions.

Admin opens a queue item, reviews context, performs only authorized actions, enters a reason where required and submits. Every action is audited.

## 11. Exception flows

| Trigger | Flow |
|---|---|
| Donation fails eligibility | Block allocation, notify donor, preserve rule result and reason |
| Eligibility uncertain | Hold donation, request review, no matching until resolved |
| NGO rejects offer | Release reservation, recalculate demand, rematch if possible |
| Offer expires | Release reservation, mark expired, notify relevant parties |
| Volunteer declines/cancels | Return task to dispatch queue; Admin assigns replacement |
| No available volunteer | Keep assignment pending and escalate; do not mark pickup as scheduled/complete |
| No capacity window | Block automated offer; ask NGO to define a valid receiving window |
| Outstanding offers reserve all demand | Show zero offerable demand until an offer is accepted, rejected or expires |
| Pickup quantity mismatch | Record actual quantity, create exception and recalculate remaining supply |
| Delivery delay | Reassess time feasibility; Admin decides continue/reassign/cancel |
| OTP invalid/expired | Deny confirmation, show safe error, allow configured retry or Admin-assisted exception |
| Recipient reports concern | Hold affected quantity/lot from distribution as applicable and create incident |
| Delivery fails | Record failed attempt; create no receipt; quantity remains in custody for a later authorized attempt |
| Receipt quantities do not reconcile | Reject confirmation or require corrected quantities; positive unaccounted quantity creates an incident |
| Expiry job runs more than once | Process idempotently; release each offer reservation exactly once |
| Network interruption | Do not create duplicate writes on retry; MVP requires online authorization for allocation and handover confirmation |

## 12. Status-driven navigation

The interface should present the next available action based on the current state. It must not expose actions that the backend would reject, and the backend remains authoritative. Examples:

- Draft donation → Edit / Submit.
- Under review → View review status; no allocation actions.
- Available → View matching/offer status.
- Offer pending → NGO Accept / Reject.
- Assignment pending → Volunteer Accept / Decline.
- Pickup active → Update pickup status/quantity.
- Delivery pending → Start handover.
- Handover verified → NGO Record Distribution.
- Exception → View issue and authorized resolution action.
