"""Judge demo sessions: each click gets a fresh Firebase user and its own fictional organization.

Isolation relies on the existing organization RBAC (a demo user only belongs to its own demo org) plus an
is_demo boundary in matching so demo and real organizations are never matched. No demo user is ever a PlatformAdmin.
"""

import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from firebase_admin import auth
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.integrations.firebase import get_firebase_adapter
from app.modules.allocations import service as alloc
from app.modules.allocations.schemas import RequestIn, WindowIn
from app.modules.auth.service import Principal
from app.modules.organizations.models import Organization, OrganizationMembership
from app.modules.users.models import User
from app.modules.volunteers.models import VolunteerProfile

DONORS = [("Annapurna Wedding Caterers", "Pune"), ("Celebration Events", "Mumbai"), ("Urban Feast Catering", "Bengaluru"),
          ("Green Leaf Restaurant", "Pune"), ("Sunrise Banquet Hall", "Nagpur"), ("Sweet Crumbs Bakery", "Mumbai")]  # fmt: skip
NGOS = [("Aahar Seva Foundation", "Pune"), ("Annapurna Community Kitchen", "Mumbai"),
        ("Sneh Social Welfare Trust", "Nagpur"), ("Helping Hands Food Foundation", "Bengaluru")]  # fmt: skip
COORDS = {"Pune": (18.52, 73.85), "Mumbai": (19.07, 72.87), "Bengaluru": (12.97, 77.59), "Nagpur": (21.15, 79.09)}
HOURLY_CAP = 300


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


def start_session(db: Session, role: str) -> dict[str, str]:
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
    if role in ("DONOR", "NGO"):
        name, city = secrets.choice(DONORS if role == "DONOR" else NGOS)
        o = _org(db, "DONOR" if role == "DONOR" else "RECIPIENT", name, city, tag)
        m = OrganizationMembership(organization_id=o.id, user_id=user.id, membership_role="OWNER", status="ACTIVE")
        db.add(m)
        db.flush()
        if role == "NGO":  # a starting requirement and receiving window so matching has something to show
            p = Principal(user, [m], None, False)
            now = datetime.now(UTC)
            alloc.create_request(db, p, o.id, RequestIn(food_category_code="PREPARED_MEAL", quantity_value=Decimal(80),
                                                       unit_code="PORTION", required_by=now + timedelta(hours=8),
                                                       notes="Demo requirement for evening meal service"))  # fmt: skip
            alloc.create_window(db, p, o.id, WindowIn(starts_at=now, ends_at=now + timedelta(hours=8),
                                                     max_quantity=Decimal(100), unit_code="PORTION"))  # fmt: skip
    else:
        db.add(VolunteerProfile(user_id=user.id, verification_status="ACTIVE", availability_status="AVAILABLE",
                                service_area="Pune (demo)", vehicle_type="TWO_WHEELER", vehicle_capacity="2 crates"))  # fmt: skip
    db.commit()
    token = auth.create_custom_token(uid, {"bm_demo": True}, app=adapter._app)
    return {"custom_token": token.decode() if isinstance(token, bytes) else token, "role": role}
