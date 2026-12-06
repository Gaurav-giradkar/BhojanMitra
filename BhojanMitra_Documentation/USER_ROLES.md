# BhojanMitra — User Roles and Permissions

**Version:** 1.1  
**Status:** MVP baseline  
**Related:** `SRS.md`, `USER_FLOWS.md`, `API_SPECIFICATION.md`

## 1. Role model

BhojanMitra has four application roles: **Donor, NGO, Volunteer and Admin**. A beneficiary is not an application role in the MVP.

A user identity is separate from an organization. Donor and NGO permissions are granted through an active membership in an organization of the matching type. Volunteer capability is granted through an active volunteer profile. Admin capability is granted explicitly by a trusted platform administrator.

### 1.1 Organization types

- `DONOR`: an organization that can publish surplus donations.
- `RECIPIENT`: an NGO, community kitchen or approved food recovery organization that can publish requirements, receive allocations and record distribution.

### 1.2 Organization membership roles

Within an organization, a user has one of these membership roles:

- `OWNER`: manages organization membership and profile; can perform all permitted organization operations.
- `MANAGER`: manages operational records and members if granted; cannot transfer ownership.
- `STAFF`: performs day-to-day tasks allowed for that organization type; cannot manage ownership or verification status.

These are organization-scoped permissions. An organization membership never grants platform Admin privileges.

### 1.3 Platform role

- `ADMIN`: explicit platform-level role with access to organization review, eligibility review, operational oversight and exception handling. Admin actions must be audited.

MVP can use one Admin role. The backend should centralize permission checks so finer-grained admin permissions can be introduced later without redesigning every endpoint.

## 2. Role definitions

### 2.1 Donor

**Purpose:** Publish surplus food and follow its rescue status.

Can:
- Manage the donor organization's profile within membership permissions.
- Create and edit draft donations.
- Submit donations for eligibility validation.
- View eligibility outcome and review requests.
- View offers/allocations associated with its donations.
- View pickup, collection and delivery progress.
- View donation history and organization-level contribution reports.

Cannot:
- Approve its own food eligibility review.
- View private data of unrelated donors or recipient organizations.
- Change an accepted allocation's quantity unilaterally.
- Confirm NGO receipt or enter NGO distribution records.
- Mark a delivery complete without recipient verification.

### 2.2 NGO / Recipient Organization

**Purpose:** Declare actual requirements, manage available stock and receive suitable allocations.

Can:
- Manage recipient organization profile within membership permissions.
- Create/update food requirements and receiving capacity.
- Record inventory additions, consumption, expiry or adjustments with reasons.
- View donation offers addressed to its organization.
- Accept or reject valid offers within the response window.
- View assigned pickup/delivery details relevant to its allocations.
- Confirm handover using the authorized OTP workflow.
- Record actual received quantity and subsequent distribution.
- View its own demand fulfillment and history.

Cannot:
- View another NGO's private requirements, inventory or allocations.
- Edit donor-submitted donation facts.
- Allocate supply to itself outside the system workflow.
- Confirm another recipient organization's handover.
- Alter audit history.

### 2.3 Volunteer

**Purpose:** Execute assigned collection and delivery work.

Can:
- Maintain personal profile and availability.
- Maintain assigned vehicle information where applicable.
- View tasks assigned to that volunteer.
- Accept or decline an assignment and provide a reason.
- View pickup/drop-off information required for the assigned task.
- Update allowed task progress states.
- Record actual pickup quantity and report discrepancies.
- Initiate handover at the recipient location.

Cannot:
- Browse all donor or NGO records.
- Change donation eligibility, NGO demand or allocation quantities.
- Reassign tasks to another volunteer.
- Confirm recipient handover on behalf of an NGO representative.
- Record distribution on behalf of the NGO.

### 2.4 Admin

**Purpose:** Maintain platform trust and coordinate exceptions.

Can:
- View and manage platform users and organizations.
- Approve, reject or request information for organization verification.
- Review uncertain eligibility cases using approved policy rules.
- View donations, matches, allocations, tasks, deliveries and incidents.
- Assign or reassign volunteers.
- Resolve operational exceptions with a recorded reason.
- View platform-wide operational analytics.
- Suspend/reactivate accounts when authorized.

Cannot:
- Bypass a configured failed food-safety rule without an approved policy-change/re-review process.
- Edit or delete audit events.
- Falsify collected, presented, recipient-confirmed received or distributed quantities.
- Use an Admin action without actor identity and audit record.

## 3. Permission matrix

Legend: **Own** = own organization or assigned task only; **All** = platform-wide; **Review** = review/decision permission; **—** = no permission.

| Capability | Donor | NGO | Volunteer | Admin |
|---|---|---|---|---|
| Manage own profile | Own | Own | Own | All |
| Manage organization profile | Own | Own | — | All |
| Manage organization members | Owner/Manager | Owner/Manager | — | All |
| Create donation | Own | — | — | Support/oversight |
| Edit draft donation | Own | — | — | Support/oversight |
| Submit donation | Own | — | — | — |
| View donation | Own | Offers addressed to own NGO | Assigned task context only | All |
| Review eligibility | — | — | — | Review |
| Manage demand | — | Own | — | Oversight |
| Manage inventory | — | Own | — | Oversight |
| View match/offer | Own donation status | Own offers | Task context only | All |
| Accept/reject offer | — | Own | — | Exception support |
| Create allocation | — | — | — | Authorized workflow only |
| Manage volunteer availability | — | — | Own | All |
| Assign/reassign volunteer | — | — | — | Yes |
| Update assigned task | — | — | Own | Oversight/exception |
| Confirm pickup | — | — | Assigned task | Oversight |
| Confirm NGO handover | — | Own authorized representative | Initiate only | Exception-assisted only |
| Record distribution | — | Own | — | Oversight/correction workflow |
| View platform analytics | Own summary | Own summary | Own task history | All |
| View/alter audit trail | No alteration | No alteration | No alteration | Read; append-only actions |

## 4. Authorization rules

1. Every protected API request must be authenticated and authorized server-side.
2. Organization data access must be scoped by an active membership in that organization.
3. A valid user ID alone is not sufficient to access organization records.
4. A donor may access only donations owned by their donor organization, except authorized Admins.
5. An NGO may access only its own requirements, inventory, offers, receipt and distribution records.
6. Volunteers may access only tasks assigned to them and the minimum related information needed to execute them.
7. Admin privileges must be stored separately from organization membership and cannot be self-assigned.
8. All write operations must check both permission and current record state.
9. Admin-assisted correction of operational data must preserve the original value, corrected value, reason, actor and timestamp.
10. UI hiding is not a security control; every API enforces the same rule.

## 5. Account and membership states

- User: `ACTIVE`, `SUSPENDED`, `DEACTIVATED`.
- Organization: `PENDING_VERIFICATION`, `VERIFIED`, `REJECTED`, `SUSPENDED`.
- Membership: `INVITED`, `ACTIVE`, `REVOKED`.
- Volunteer profile: `PENDING`, `ACTIVE`, `SUSPENDED`.

Only active users with the required active membership/profile and eligible organization state may perform operational actions.

## 6. Multi-role behavior

A person may be a member of more than one organization and may also have a volunteer profile. The application must make the active organization/task context visible. Permissions are evaluated against the context of the requested resource; privileges must not leak across contexts. Admin access remains a distinct platform-level grant.

## 7. Beneficiary data

MVP does not require beneficiary accounts or individual identity records. NGOs should record distribution using aggregate counts/quantities wherever possible. Any later beneficiary-level feature requires a separate privacy, purpose and access review.
