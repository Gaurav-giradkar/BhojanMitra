# BhojanMitra — Product Requirements Document (PRD)

**Version:** 1.1  
**Status:** Baseline for MVP planning  
**Date:** 5 December 2026

## 1. Product summary

**BhojanMitra** is an AI-powered food rescue and redistribution ecosystem that coordinates surplus food from donors with verified recipient organizations such as NGOs and community kitchens. It manages the operational journey from donation registration and eligibility review through demand reconciliation, matching, allocation, collection, delivery verification and distribution recording.

**Tagline:** *From surplus to verified delivery.*

BhojanMitra is not merely a donor-to-NGO directory. Its product value is the coordination of supply, verified demand, allocation, logistics and traceable outcomes in one workflow.

## 2. Problem

Restaurants, hotels, caterers, bakeries, supermarkets, event organizers and institutional kitchens may have surplus food while nearby recipient organizations have unmet demand. The process is often fragmented across calls, messaging and manual coordination. This creates several problems:

- Donors cannot easily identify suitable recipients with current demand.
- NGO demand and inventory may be stale or incomplete.
- The same supply or demand may be promised more than once.
- Allocation may ignore receiving capacity or delivery feasibility.
- Collection resources may be unavailable or cancelled.
- Actual collected, presented-at-drop-off, recipient-confirmed received and distributed quantities may not be reconciled.
- Operators have limited visibility into failed operations and measurable impact.

## 3. Product vision and mission

**Vision:** Build a reliable and intelligent food rescue ecosystem that helps eligible surplus food reach organizations with genuine demand through coordinated, transparent and verifiable operations.

**Mission:** Reduce avoidable food wastage by making food rescue operations organized, demand-driven, efficient and traceable.

## 4. Product objectives

1. Provide a structured process for registering surplus food.
2. Apply configured eligibility checks before any allocation.
3. Maintain current recipient demand, inventory and receiving capacity.
4. Identify suitable recipient organizations using transparent criteria.
5. Allocate available supply without exceeding supply, demand or capacity.
6. Coordinate collection and delivery assignments.
7. Verify handover and record downstream distribution.
8. Maintain an auditable history of decisions, quantities and exceptions.
9. Report operational outcomes without overstating rescued or distributed food.

## 5. Users and stakeholders

| Actor | Needs | Main platform responsibility |
|---|---|---|
| Donor | Register surplus and know its status | Create and manage donations |
| NGO / community kitchen | Declare need and receive suitable food | Manage demand, inventory, offers and distribution |
| Volunteer / driver | Receive clear, feasible tasks | Execute assigned collection and delivery |
| Admin / operator | Oversee trust, safety and operations | Verify organizations, review exceptions and monitor operations |
| Beneficiary | Receive food through a recipient organization | No direct account required in MVP |

## 6. Product principles

- **Safety before optimization:** Eligibility is a hard gate; no ranking or allocation score can override a failed check.
- **Demand before volume:** Match against reconciled unmet demand, not just an NGO's raw request.
- **Feasible operations:** A recommendation is not a confirmed pickup until an authorized resource accepts the task.
- **Traceable quantities:** Registered, reserved, collected, presented, recipient-confirmed received and distributed amounts are distinct facts.
- **Human accountability:** Uncertain eligibility and exceptional cases go to authorized human review.
- **Evidence-based impact:** Do not count uncollected, unpresented, rejected, unaccounted or undistributed food as a completed outcome.
- **Privacy by design:** Keep beneficiary personal data out of the MVP unless operationally necessary and authorized.

## 7. Product scope

### 7.1 MVP capabilities

- Authentication and role-based access for Donor, NGO, Volunteer and Admin.
- Organization onboarding and admin-reviewed verification.
- Donor portal for manual surplus registration and status tracking.
- NGO portal for demand, inventory, capacity and offer response.
- Configurable food-information and eligibility checks with human review.
- Demand reconciliation.
- Deterministic, explainable NGO matching.
- Rule-based allocation and reservation management.
- Admin-assisted volunteer assignment.
- Pickup, delivery and OTP handover recording.
- NGO distribution recording.
- Admin operations dashboard and basic analytics.
- Audit trail and exception management.

### 7.2 Deferred capabilities

- AI-assisted text, voice and image extraction.
- Advanced optimization using OR-Tools.
- Automated dispatch and multi-stop route optimization.
- Surplus and NGO-demand forecasting.
- Real-time vehicle GPS and IoT temperature monitoring.
- POS/enterprise integrations and multi-city operations.
- Dedicated native mobile applications and full offline operation.

See `MVP_SCOPE.md` for the binding scope boundary.

## 8. End-to-end product lifecycle

`REGISTER → VALIDATE → RECONCILE → MATCH → ALLOCATE → ASSIGN → COLLECT → DELIVER → VERIFY → DISTRIBUTE`

1. Donor registers surplus details and declares the required information.
2. System validates completeness and applies configured eligibility rules.
3. Uncertain cases enter human review; failed cases cannot be allocated.
4. System calculates recipient net demand from requirement, inventory and confirmed incoming supply.
5. System filters and ranks eligible recipients.
6. System creates quantity reservations/offers within supply, demand and capacity constraints.
7. NGO accepts or rejects an offer.
8. Admin assigns an available volunteer/vehicle; volunteer accepts the task.
9. Actual collected and volunteer-reported presented quantities are recorded; recipient-confirmed received quantities are recorded separately after verified handover.
10. Authorized NGO representative confirms handover using OTP.
11. NGO records distribution and any remaining, rejected or disposed amount.
12. Admin dashboard reports outcomes and exceptions.

## 9. Success measures

The principal outcome metric is **Verified Meals Rescued**: meal portions recorded as collected and recipient-confirmed as received through a verified handover. Use `receipt_items.received_quantity` for this measure; do not count volunteer-reported presented, rejected or unaccounted quantities. Do not infer portions from kilograms or packages without a documented conversion.

Supporting metrics:

- Quantities registered, reserved, collected, presented, received and distributed, each reported separately.
- Percentage of allocated offers accepted.
- Pickup and delivery completion rates.
- Average time from donation availability to pickup.
- Recipient demand fulfillment rate.
- Quantity mismatch rate.
- Number and age of unresolved exceptions.
- Repeat donor and recipient participation.

## 10. MVP boundaries

The initial product is a responsive web application for one pilot geography. No city, partner, volume, regulatory approval or operating threshold is assumed to be confirmed. The first release prioritizes an end-to-end reliable workflow over advanced AI.

## 11. Risks and dependencies

- Food eligibility criteria require qualified review and must be configurable.
- Demand quality depends on timely NGO updates.
- Logistics depend on real volunteer and vehicle availability.
- Concurrency can cause duplicate allocation unless reservations are transactional.
- Pilot outcomes depend on adequate donor/NGO density.
- External providers require credentials, privacy and availability review.
- Emergent Standard plan capabilities and usage limits must be verified in the user's live account before deployment decisions.

## 12. Product acceptance

The product meets its MVP purpose when a donor can register a donation and the platform can safely progress an eligible donation through demand-based allocation, collection, delivery verification and distribution recording, while accurately recording rejected, cancelled, delayed and failed operations.

See `SRS.md`, `MVP_SCOPE.md` and `TESTING_STRATEGY.md` for testable acceptance requirements.
