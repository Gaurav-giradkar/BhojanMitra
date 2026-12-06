"""Judge demo sessions: each click gets a fresh Firebase user and its own fictional organization.

Isolation relies on the existing organization RBAC (a demo user only belongs to its own demo org) plus an
is_demo boundary in matching so demo and real organizations are never matched. No demo user is ever a PlatformAdmin.
"""

import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from firebase_admin import auth
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.integrations.firebase import get_firebase_adapter
from app.modules.auth.service import Principal
from app.modules.demo import scenario
from app.modules.logistics import service as logistics
from app.modules.logistics.models import PickupTask
from app.modules.organizations.models import Organization
from app.modules.users.models import User
from app.modules.volunteers.models import VolunteerProfile

DONORS = [("Annapurna Wedding Caterers", "Pune"), ("Celebration Events", "Mumbai"), ("Urban Feast Catering", "Bengaluru"),
          ("Green Leaf Restaurant", "Pune"), ("Sunrise Banquet Hall", "Nagpur"), ("Sweet Crumbs Bakery", "Mumbai")]  # fmt: skip
NGOS = [("Aahar Seva Foundation", "Pune"), ("Annapurna Community Kitchen", "Mumbai"),
        ("Sneh Social Welfare Trust", "Nagpur"), ("Helping Hands Food Foundation", "Bengaluru")]  # fmt: skip
COORDS = {"Pune": (18.52, 73.85), "Mumbai": (19.07, 72.87), "Bengaluru": (12.97, 77.59), "Nagpur": (21.15, 79.09)}
HOURLY_CAP = 300
logger = logging.getLogger(__name__)


def _org(db: Session, kind: str, name: str, city: str, tag: str) -> Organization:
    lat, lng = COORDS[city]
    o = Organization(organization_type=kind, legal_name=f"{name} (Demo {tag})", display_name=f"{name} · Demo",
                     address_line1="Fictional demo address, not a real location", city=city, region="Demo",
                     country_code="IN", email=f"demo-{tag}@example.invalid", phone="+91 00000 00000",
                     verification_status="VERIFIED", operational_status="ACTIVE", is_demo=True,
                     location=f"SRID=4326;POINT({lng} {lat})")  # fmt: skip
    db.add(o)
    db.flush()
    return o


def _seed(db: Session, role: str, user: User, tag: str) -> list[str]:
    """Builds the role's fictional scenario with real services; returns human-readable seeded steps."""
    city = secrets.choice(list(COORDS))
    if role == "DONOR":
        me = _org(db, "DONOR", secrets.choice(DONORS)[0], city, tag)
        mine = scenario.owner(db, user, me)
        partner = _org(db, "RECIPIENT", secrets.choice(NGOS)[0], city, tag + "p")
        req, win = scenario.ngo_needs(db, scenario.partner_owner(db, partner), partner, 50)
        d = scenario.donation(db, mine, me)
        if d["status"] != "AVAILABLE":
            return ["donation submitted (awaiting eligibility review)"]
        scenario.offer(db, d, req, win, 0, 30)
        return ["donor profile", "donation with two items", "eligibility passed", "offer to a fictional NGO"]
    if role == "NGO":
        me = _org(db, "RECIPIENT", secrets.choice(NGOS)[0], city, tag)
        mine = scenario.owner(db, user, me)
        req, win = scenario.ngo_needs(db, mine, me, 80)
        partner = _org(db, "DONOR", secrets.choice(DONORS)[0], city, tag + "p")
        partner_p = scenario.partner_owner(db, partner)
        d, d2 = scenario.donation(db, partner_p, partner), scenario.donation(db, partner_p, partner)
        if d["status"] != "AVAILABLE" or d2["status"] != "AVAILABLE":
            return ["food requirement and receiving window"]
        scenario.offer(db, d, req, win, 0, 40)  # left OFFERED for the visitor to accept or reject
        t = scenario.accepted_task(db, mine, me, scenario.offer(db, d2, req, win, 1, 30))
        scenario.deliver_and_verify(db, mine, me, t, 30)  # visitor confirms receipt, then inventory/distribution
        return ["requirement + capacity", "open offer", "delivery awaiting receipt confirmation"]
    profile = VolunteerProfile(user_id=user.id, verification_status="ACTIVE", availability_status="AVAILABLE",
                               service_area=f"{city} (demo)", vehicle_type="TWO_WHEELER", vehicle_capacity="2 crates")  # fmt: skip
    db.add(profile)
    db.flush()
    donor = _org(db, "DONOR", secrets.choice(DONORS)[0], city, tag + "d")
    ngo = _org(db, "RECIPIENT", secrets.choice(NGOS)[0], city, tag + "n")
    ngo_p = scenario.partner_owner(db, ngo)
    req, win = scenario.ngo_needs(db, ngo_p, ngo, 50)
    d = scenario.donation(db, scenario.partner_owner(db, donor), donor)
    if d["status"] != "AVAILABLE":
        return ["volunteer profile"]
    t = scenario.accepted_task(db, ngo_p, ngo, scenario.offer(db, d, req, win, 0, 25))
    scenario.assign(db, t, profile)
    return ["volunteer profile", "pickup assignment awaiting your response"]


def start_session(db: Session, role: str) -> dict[str, Any]:
    if not get_settings().demo_mode_enabled:
        raise AppError("DEMO_DISABLED", "Demo mode is not enabled on this server.", 404)
    since = datetime.now(UTC) - timedelta(hours=1)
    if (db.scalar(select(func.count()).select_from(User).where(User.is_demo.is_(True), User.created_at >= since)) or 0) > HOURLY_CAP:
        raise AppError("RATE_LIMITED", "Too many demo sessions right now. Please try again shortly.", 429)
    adapter = get_firebase_adapter()
    if not adapter.configured:
        raise AppError("DEMO_UNAVAILABLE", "Demo sign-in needs the Firebase service account.", 503)
    tag = secrets.token_hex(4)
    uid = f"demo-{role.lower()}-{tag}"
    user = User(firebase_uid=uid, email=None, display_name=f"Demo {role.title()} {tag[:4]}", status="ACTIVE", is_demo=True)
    db.add(user)
    db.flush()
    try:
        seeded = _seed(db, role, user, tag)
    except AppError as e:  # all-or-nothing: a half-built workspace is never handed out
        db.rollback()
        logger.warning("demo seed failed role=%s code=%s", role, e.code)
        raise AppError("DEMO_SEED_FAILED", "The demo workspace could not be prepared. Please try again.", 503) from e
    db.commit()
    token = auth.create_custom_token(uid, {"bm_demo": True}, app=adapter._app)
    return {"custom_token": token.decode() if isinstance(token, bytes) else token, "role": role, "seeded": seeded}


def handover_code(db: Session, p: Principal, tid: uuid.UUID) -> dict[str, Any]:
    """Demo-only stand-in for the fictional NGO showing its code: issues the real OTP for a demo volunteer's task."""
    if not get_settings().demo_mode_enabled:
        raise AppError("DEMO_DISABLED", "Demo mode is not enabled on this server.", 404)
    t = db.get(PickupTask, tid)
    vp = p.volunteer_profile
    if not p.user.is_demo or vp is None or t is None or t.volunteer_profile_id != vp.id:
        raise AppError("RESOURCE_NOT_FOUND", "Task not found.", 404)
    ngo = db.get(Organization, t.recipient_organization_id)
    if ngo is None or not ngo.is_demo:
        raise AppError("RESOURCE_NOT_FOUND", "Task not found.", 404)
    return logistics.issue_otp(db, scenario.ngo_principal_for(db, ngo.id), ngo.id, t.id)
