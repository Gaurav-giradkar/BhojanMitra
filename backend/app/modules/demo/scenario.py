"""Seeds each demo workspace with a small, fictional scenario by driving the real domain services.

Every record is attached to is_demo organizations/users, so matching keeps it apart from real data. Counterpart
organizations are owned by a shared, non-loginable demo "partner" user (no Firebase account; custom tokens are only
ever minted for the session user). Admin-only steps (allocation authorization, volunteer assignment) are executed
in-process by a demo "coordinator" principal that is never persisted as a PlatformAdmin and never receives a token.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.allocations import service as alloc
from app.modules.allocations.schemas import AllocationIn, AllocationItemIn, RequestIn, WindowIn
from app.modules.auth.service import Principal
from app.modules.donations import service as donations
from app.modules.donations.models import DonationItem
from app.modules.donations.schemas import DonationIn, DonationItemIn
from app.modules.logistics import service as logistics
from app.modules.logistics.models import PickupTask
from app.modules.organizations.models import Organization, OrganizationMembership
from app.modules.organizations.schemas import Address
from app.modules.users.models import User
from app.modules.volunteers.models import VolunteerProfile

PARTNER_UID = "demo-system-partner"  # owns fictional counterpart orgs and acts as their volunteer
COORDINATOR_UID = "demo-system-coordinator"  # performs admin-only demo steps in-process
MENU = [("Veg biryani trays (demo)", Decimal(60)), ("Dal, rice and sabzi (demo)", Decimal(40))]


def _bot(db: Session, uid: str, name: str) -> User:
    u = db.scalar(select(User).where(User.firebase_uid == uid).with_for_update())
    if u is None:
        u = User(firebase_uid=uid, email=None, display_name=name, status="ACTIVE", is_demo=True)
        db.add(u)
        db.flush()
    return u


def _coordinator(db: Session) -> Principal:
    return Principal(_bot(db, COORDINATOR_UID, "Demo coordinator (system)"), [], None, True)


def _partner_volunteer(db: Session) -> Principal:
    u = _bot(db, PARTNER_UID, "Demo partner (system)")
    v = db.scalar(select(VolunteerProfile).where(VolunteerProfile.user_id == u.id))
    if v is None:
        v = VolunteerProfile(user_id=u.id, verification_status="ACTIVE", availability_status="AVAILABLE",
                             service_area="Demo city", vehicle_type="TWO_WHEELER", vehicle_capacity="2 crates")  # fmt: skip
        db.add(v)
        db.flush()
    return Principal(u, [], v, False)


def owner(db: Session, user: User, org: Organization) -> Principal:
    m = OrganizationMembership(organization_id=org.id, user_id=user.id, membership_role="OWNER", status="ACTIVE")
    db.add(m)
    db.flush()
    db.refresh(m)
    return Principal(user, [m], None, False)


def partner_owner(db: Session, org: Organization) -> Principal:
    return owner(db, _bot(db, PARTNER_UID, "Demo partner (system)"), org)


def ngo_needs(db: Session, p: Principal, org: Organization, qty: int = 80) -> tuple[dict, dict]:
    now = datetime.now(UTC)
    req = alloc.create_request(db, p, org.id, RequestIn(food_category_code="PREPARED_MEAL", quantity_value=Decimal(qty),
                                                         unit_code="PORTION", required_by=now + timedelta(hours=8),
                                                         notes="Demo requirement for evening meal service"))  # fmt: skip
    win = alloc.create_window(db, p, org.id, WindowIn(starts_at=now, ends_at=now + timedelta(hours=8),
                                                       max_quantity=Decimal(100), unit_code="PORTION"))  # fmt: skip
    return req, win


def donation(db: Session, p: Principal, org: Organization) -> dict[str, Any]:
    """A two-item prepared-meal donation submitted through the published eligibility policy."""
    now = datetime.now(UTC)
    policy = donations.active_policy(db)
    codes = [r["code"] for r in (policy.rules if policy else []) if r.get("type") == "DECLARATION"]
    body = DonationIn(
        pickup_address=Address(line1="Fictional demo kitchen", city=org.city, region="Demo", country_code="IN"),
        available_from=now, available_until=now + timedelta(hours=5), declaration_codes=codes,
        donor_notes="Fictional demo donation",
        items=[DonationItemIn(food_category_code="PREPARED_MEAL", food_description=desc, quantity_value=q,
                              unit_code="PORTION", prepared_at=now - timedelta(minutes=30),
                              declared_use_by_at=now + timedelta(hours=6)) for desc, q in MENU])  # fmt: skip
    d = donations.create(db, p, org.id, body)
    return donations.submit(db, p, org.id, uuid.UUID(d["id"]), codes)


def offer(db: Session, d: dict, req: dict, win: dict, item_pos: int, qty: int) -> dict[str, Any]:
    item = db.scalars(select(DonationItem).where(DonationItem.donation_id == uuid.UUID(d["id"]))
                      .order_by(DonationItem.position)).all()[item_pos]  # fmt: skip
    body = AllocationIn(donation_id=uuid.UUID(d["id"]), request_id=uuid.UUID(req["id"]),
                        capacity_window_id=uuid.UUID(win["id"]), quantity_value=Decimal(qty),
                        reason="Demo match: same category, within capacity", expires_in_minutes=2880,
                        items=[AllocationItemIn(donation_item_id=item.id, quantity_value=Decimal(qty))])  # fmt: skip
    return alloc.authorize(db, _coordinator(db), body)


def accepted_task(db: Session, ngo: Principal, ngo_org: Organization, a: dict) -> PickupTask:
    alloc.accept(db, ngo, ngo_org.id, uuid.UUID(a["id"]), "Demo: we can receive this")
    return db.scalars(select(PickupTask).where(PickupTask.allocation_id == uuid.UUID(a["id"]))).one()


def assign(db: Session, t: PickupTask, v: VolunteerProfile) -> None:
    logistics.assign(db, _coordinator(db), t.id, v.id, "Demo assignment")


def deliver_and_verify(db: Session, ngo: Principal, ngo_org: Organization, t: PickupTask, qty: int) -> None:
    """Partner volunteer completes pickup and the real OTP handover, leaving receipt confirmation to the NGO."""
    vol = _partner_volunteer(db)
    assign(db, t, vol.volunteer_profile)  # type: ignore[arg-type]
    logistics.respond(db, vol, t.id, True, None)
    for s in ("PICKED_UP", "IN_TRANSIT", "DELIVERED"):
        logistics.progress(db, vol, t.id, s, None)
    code = logistics.issue_otp(db, ngo, ngo_org.id, t.id)["code"]
    item = logistics.task_dict(db, t)["items"][0]
    logistics.verify_otp(db, vol, t.id, code, [{"donation_item_id": item["donation_item_id"], "presented_quantity": qty}])


def ngo_principal_for(db: Session, org_id: uuid.UUID) -> Principal:
    m = db.scalar(select(OrganizationMembership).where(OrganizationMembership.organization_id == org_id,
                                                       OrganizationMembership.status == "ACTIVE"))  # fmt: skip
    return Principal(db.get(User, m.user_id), [m], None, False)  # type: ignore[arg-type, union-attr]
