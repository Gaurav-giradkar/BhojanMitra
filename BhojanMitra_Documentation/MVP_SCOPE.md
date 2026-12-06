# BhojanMitra — MVP Scope

**Version:** 1.1  
**Status:** Baseline for first release  
**Parent:** `PRD.md`

## 1. MVP objective

Deliver a working, responsive web application that demonstrates one complete food rescue operation from donor registration to NGO-confirmed handover and distribution recording. The MVP proves operational correctness and traceability; it does not need advanced predictive AI.

## 2. Target roles

- **Donor:** registers surplus food and tracks donation status.
- **NGO:** manages requirements, inventory, capacity and received food.
- **Volunteer:** accepts and executes assigned collection/delivery tasks.
- **Admin:** verifies organizations, reviews cases, assigns resources and monitors operations.
- **Beneficiaries:** served through NGOs; no direct platform account in MVP.

## 3. P0 — Required for MVP acceptance

| Module | Included capabilities |
|---|---|
| Authentication | Sign-in, user profile, role/organization context, backend authorization |
| Organization onboarding | Donor/recipient organization profile, admin review and verification status |
| Donor portal | Create, edit draft, submit and track donation; food items, quantity/unit, available window and pickup location |
| NGO portal | Requirements, inventory, receiving capacity, incoming offers, accept/reject, receipt and distribution records |
| Eligibility | Required-field validation, configurable rule checks, pass/review/fail, admin review and audit history |
| Demand | Reconcile requirement, usable available inventory and confirmed incoming quantity |
| Matching | Hard eligibility filters and deterministic ranking with reason codes |
| Allocation | Quantity reservation, acceptance/rejection, expiry/release and concurrency protection |
| Volunteer | Profile, availability, basic vehicle/capacity record and task status updates |
| Assignment | Admin-assisted assignment and volunteer acceptance/decline |
| Delivery | Pickup attempts, collected quantity, delivery attempts with presented quantity, OTP handover, recipient-confirmed received/rejected/unaccounted quantities |
| Distribution | NGO records distributed, remaining, rejected and disposed quantities |
| Admin | Operations dashboard, organization review, pending eligibility reviews, exceptions and basic metrics |
| Audit | Critical state changes and actor/time/reason records |

## 4. P1 — After the core workflow is stable

- AI-assisted extraction from donor text, voice or images, always subject to donor confirmation.
- OR-Tools-based constrained allocation recommendation.
- Map-based route visualization and route recommendations.
- Automated backup volunteer recommendations.
- External email/SMS/WhatsApp/push integrations.
- More advanced operational analytics.

## 5. P2 — Future scope, not MVP dependencies

- Surplus prediction and donor-pattern models.
- NGO demand forecasting.
- Predictive logistics.
- Real-time fleet tracking.
- IoT temperature monitoring.
- Full offline-first workflows.
- POS and enterprise integrations.
- Multi-city operation.
- Native iOS/Android apps.
- Beneficiary-facing accounts or distribution app.

## 6. MVP simplifications

| Concern | MVP decision |
|---|---|
| Donation input | Manual form; AI extraction deferred |
| Eligibility | Configured rules plus human review; no image-based safety certification |
| Demand | NGO-maintained requirements and inventory |
| Matching | Deterministic filters and explainable ordering |
| Allocation | Simple constrained allocation, not a global optimization solver |
| Dispatch | Admin-assisted assignment |
| Routing | Record pickup/drop-off locations; map/route optimization can follow core lifecycle |
| Handover | OTP as default; QR is a later alternative |
| Notifications | In-app status notifications; external channels optional |
| Forecasting | Not included |
| Architecture | Modular monolith, not microservices |

## 7. Explicit exclusions

No payment processing, beneficiary personal-data management, real-time tracking, IoT devices, automated food-safety certification, advanced forecasting, multi-city tenancy or enterprise integration is required for MVP acceptance.

## 8. Definition of done

A test operation must be able to complete these steps with persistent records:

1. Donor creates and submits a donation.
2. System performs required-field and configured eligibility checks.
3. Admin can resolve a review-required case; failed eligibility remains blocked.
4. NGO has a current requirement and inventory record.
5. System calculates net demand without double-counting confirmed incoming supply.
6. System identifies eligible recipients and explains why they qualify.
7. Allocation reserves no more than eligible available supply, NGO net demand and receiving capacity.
8. NGO accepts/rejects the offer; rejection/expiry releases the reservation.
9. Admin assigns a volunteer and the volunteer accepts or declines.
10. Volunteer records collected quantity and creates a delivery attempt with presented quantity.
11. Authorized NGO representative verifies handover by OTP and records received/rejected/unaccounted quantities.
12. NGO records distribution and disposal as inventory movements linked to the relevant requirement item.
13. Admin can inspect the operation, its audit trail and exceptions.
14. Automated tests cover critical rules, permissions, state transitions and concurrency-sensitive allocation.

## 9. MVP release gates

- All P0 acceptance criteria pass.
- No unresolved critical/high severity defect affecting authorization, eligibility, allocation or quantity integrity.
- Food-safety policy configuration has been reviewed before any real-food pilot.
- Secrets are not committed to source control.
- Database migrations can be applied to a clean environment.
- Backup/restore and deployment procedure are documented for the selected hosting setup.
- Emergent Standard account capabilities and usage limits are checked before using plan-dependent integrations or deployment features.
