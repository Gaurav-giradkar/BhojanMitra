"""Organization onboarding and verification (USER_FLOWS §2, API_SPECIFICATION §9, DATABASE_SCHEMA §5)."""

import uuid
from typing import Any

from geoalchemy2 import Geometry
from geoalchemy2.elements import WKTElement
from sqlalchemy import Select, and_, case, cast, func, or_, select, true
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.audit.models import record_audit
from app.modules.auth.service import Principal
from app.modules.notifications.models import active_admins, notify, org_managers
from app.modules.organizations.models import Organization, OrganizationMembership, OrganizationVerificationEvent
from app.modules.organizations.schemas import DecisionIn, OrganizationCreate, OrganizationUpdate
from app.modules.users.models import User

E = OrganizationVerificationEvent
O = Organization  # noqa: E741
REVIEW_STATES = (
    "PENDING_VERIFICATION",
    "INFORMATION_REQUESTED",
    "INFORMATION_PROVIDED",
    "VERIFIED_ACTIVE",
    "VERIFIED_INACTIVE",
    "REJECTED",
    "SUSPENDED",
)
REASON_REQUIRED = {"REJECT", "SUSPEND", "REINSTATE"}
MANAGE_ROLES = {"OWNER", "MANAGER"}
_FIELDS = ("legal_name", "display_name", "registration_reference", "email", "phone")
_ADDR = ("line1", "line2", "locality", "city", "region", "postal_code", "country_code")

_latest = (
    select(E.decision.label("last_decision"), E.reason.label("last_reason"), E.created_at.label("last_at"))
    .where(E.organization_id == O.id)
    .order_by(E.created_at.desc())
    .limit(1)
    .lateral("latest_event")
)
_review_state = case(
    (or_(O.operational_status == "SUSPENDED", O.verification_status == "SUSPENDED"), "SUSPENDED"),
    (O.verification_status == "REJECTED", "REJECTED"),
    (and_(O.verification_status == "VERIFIED", O.operational_status == "ACTIVE"), "VERIFIED_ACTIVE"),
    (O.verification_status == "VERIFIED", "VERIFIED_INACTIVE"),
    (
        and_(_latest.c.last_decision == "REQUEST_INFORMATION", O.member_updated_at > _latest.c.last_at),
        "INFORMATION_PROVIDED",
    ),
    (_latest.c.last_decision == "REQUEST_INFORMATION", "INFORMATION_REQUESTED"),
    else_="PENDING_VERIFICATION",
).label("review_state")


def _base_query() -> Select:
    geom = cast(O.location, Geometry)
    return select(
        O,
        _review_state,
        _latest.c.last_decision,
        _latest.c.last_reason,
        _latest.c.last_at,
        func.ST_Y(geom).label("lat"),
        func.ST_X(geom).label("lng"),
    ).outerjoin(_latest, true())


def _row_to_dict(row: Any) -> dict[str, Any]:
    o: Organization = row[0]
    return {
        "id": str(o.id),
        "organization_type": o.organization_type,
        "legal_name": o.legal_name,
        "display_name": o.display_name,
        "registration_reference": o.registration_reference,
        "email": o.email,
        "phone": o.phone,
        "address": {k: getattr(o, "address_" + k if k == "line1" or k == "line2" else k) for k in _ADDR},
        "location": {"latitude": row.lat, "longitude": row.lng} if row.lat is not None else None,
        "verification_status": o.verification_status,
        "operational_status": o.operational_status,
        "review_state": row.review_state,
        "latest_decision": {
            "decision": row.last_decision,
            "reason": row.last_reason,
            "created_at": row.last_at.isoformat(),
        }
        if row.last_decision
        else None,
        "created_at": o.created_at.isoformat(),
        "updated_at": o.updated_at.isoformat(),
    }


def org_dict(db: Session, org_id: uuid.UUID) -> dict[str, Any]:
    row = db.execute(_base_query().where(O.id == org_id)).one()
    return _row_to_dict(row)


def _membership(db: Session, user_id: uuid.UUID, org_id: uuid.UUID) -> OrganizationMembership | None:
    return db.scalars(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == "ACTIVE",
        )
    ).first()


def authorize_org(db: Session, p: Principal, org_id: uuid.UUID, manage: bool = False) -> str | None:
    """Returns the caller's membership role (None for Admin). 404 hides organizations outside scope."""
    if db.get(Organization, org_id) is None:
        raise AppError("RESOURCE_NOT_FOUND", "Organization not found.", 404)
    m = _membership(db, p.user.id, org_id)
    if m is None and not p.is_platform_admin:
        raise AppError("RESOURCE_NOT_FOUND", "Organization not found.", 404)
    if manage and not p.is_platform_admin and (m is None or m.membership_role not in MANAGE_ROLES):
        raise AppError("FORBIDDEN", "Only organization owners or managers can do this.", 403)
    return m.membership_role if m else None


def _apply_fields(org: Organization, data: dict[str, Any]) -> None:
    for k in _FIELDS:
        if k in data:
            setattr(org, k, data[k])
    if data.get("address"):
        for k, v in data["address"].items():
            setattr(org, "address_" + k if k in ("line1", "line2") else k, v)
    if "location" in data:
        loc = data["location"]
        org.location = WKTElement(f"POINT({loc['longitude']} {loc['latitude']})", srid=4326) if loc else None


def create_organization(db: Session, p: Principal, payload: OrganizationCreate) -> dict[str, Any]:
    data = payload.model_dump(mode="json")
    org = Organization(
        organization_type=data["organization_type"],
        verification_status="PENDING_VERIFICATION",
        operational_status="INACTIVE",
    )
    _apply_fields(org, data)
    db.add(org)
    db.flush()
    db.add(
        OrganizationMembership(organization_id=org.id, user_id=p.user.id, membership_role="OWNER", status="ACTIVE")
    )
    record_audit(
        db,
        action="ORGANIZATION_REGISTERED",
        entity_type="organization",
        entity_id=org.id,
        actor_user_id=p.user.id,
        actor_type="USER",
        after={"organization_type": org.organization_type, "display_name": org.display_name},
    )
    notify(
        db,
        active_admins(db) - {p.user.id},
        kind="ORG_VERIFICATION_REQUESTED",
        title=f"New organization awaiting verification: {org.display_name}",
        message=f"{org.display_name} registered as {org.organization_type.lower()} and needs verification.",
        org_id=org.id,
    )
    db.flush()
    return org_dict(db, org.id)


def update_organization(
    db: Session, p: Principal, org_id: uuid.UUID, payload: OrganizationUpdate
) -> dict[str, Any]:
    authorize_org(db, p, org_id, manage=True)
    org = db.get(Organization, org_id, with_for_update=True)
    if org is None:
        raise AppError("RESOURCE_NOT_FOUND", "Organization not found.", 404)
    data = payload.model_dump(mode="json", exclude_unset=True)
    for required in ("legal_name", "display_name", "address"):
        if required in data and data[required] is None:
            raise AppError(
                "VALIDATION_ERROR",
                "The request could not be processed.",
                422,
                [{"field": required, "reason": "required"}],
            )
    before = org_dict(db, org_id)
    _apply_fields(org, data)
    db.flush()
    after = org_dict(db, org_id)
    changed = {k: after[k] for k in after if after[k] != before[k] and k not in ("updated_at", "review_state")}
    if not changed:
        return before
    is_member = _membership(db, p.user.id, org_id) is not None
    if is_member:
        org.member_updated_at = func.clock_timestamp()
    record_audit(
        db,
        action="ORGANIZATION_UPDATED",
        entity_type="organization",
        entity_id=org_id,
        actor_user_id=p.user.id,
        actor_type="USER" if is_member else "ADMIN",
        before={k: before[k] for k in changed},
        after=changed,
    )
    if is_member and before["review_state"] == "INFORMATION_REQUESTED":
        notify(
            db,
            active_admins(db) - {p.user.id},
            kind="ORG_INFORMATION_PROVIDED",
            title=f"{org.display_name} updated their details",
            message="The organization updated its profile after an information request.",
            org_id=org_id,
        )
    db.flush()
    return org_dict(db, org_id)


def _transition(org: Organization, decision: str) -> None:
    v, o = org.verification_status, org.operational_status
    if decision in ("APPROVE", "REJECT", "REQUEST_INFORMATION"):
        if v != "PENDING_VERIFICATION":
            raise AppError("STATE_CONFLICT", f"{decision} is only allowed while verification is pending.", 409)
        if decision == "APPROVE":
            org.verification_status, org.operational_status = "VERIFIED", "ACTIVE"
        elif decision == "REJECT":
            org.verification_status, org.operational_status = "REJECTED", "INACTIVE"
    elif decision == "SUSPEND":
        if not (v == "VERIFIED" and o == "ACTIVE"):
            raise AppError("STATE_CONFLICT", "Only verified, active organizations can be suspended.", 409)
        org.operational_status = "SUSPENDED"
    elif decision == "REINSTATE":
        if not (v == "VERIFIED" and o == "SUSPENDED"):
            raise AppError("STATE_CONFLICT", "Only suspended organizations can be reinstated.", 409)
        org.operational_status = "ACTIVE"


_DECISION_COPY = {
    "APPROVE": ("verified", "Your organization is verified and active."),
    "REJECT": ("not approved", "Your organization registration was rejected."),
    "REQUEST_INFORMATION": ("needs more information", "An administrator requested more information."),
    "SUSPEND": ("suspended", "Your organization has been suspended."),
    "REINSTATE": ("reinstated", "Your organization has been reinstated."),
}


def decide(db: Session, admin: Principal, org_id: uuid.UUID, payload: DecisionIn) -> dict[str, Any]:
    reason = (payload.reason or "").strip() or None
    if payload.decision in REASON_REQUIRED and not reason:
        raise AppError(
            "VALIDATION_ERROR",
            "A reason is required for this decision.",
            422,
            [{"field": "reason", "reason": "required"}],
        )
    org = db.get(Organization, org_id, with_for_update=True)
    if org is None:
        raise AppError("RESOURCE_NOT_FOUND", "Organization not found.", 404)
    before = {"verification_status": org.verification_status, "operational_status": org.operational_status}
    _transition(org, payload.decision)
    db.add(
        OrganizationVerificationEvent(
            organization_id=org.id,
            decision=payload.decision,
            reason=reason,
            reference_ids=payload.reference_ids,
            actor_user_id=admin.user.id,
        )
    )
    record_audit(
        db,
        action=f"ORGANIZATION_{payload.decision}",
        entity_type="organization",
        entity_id=org.id,
        actor_user_id=admin.user.id,
        actor_type="ADMIN",
        before=before,
        after={"verification_status": org.verification_status, "operational_status": org.operational_status},
        reason=reason,
    )
    word, lead = _DECISION_COPY[payload.decision]
    notify(
        db,
        org_managers(db, org.id),
        kind=f"ORG_{payload.decision}",
        title=f"{org.display_name} {word}",
        message=f"{lead}" + (f" Reason: {reason}" if reason else ""),
        org_id=org.id,
    )
    db.flush()
    return org_dict(db, org.id)


def review_states(db: Session, org_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not org_ids:
        return {}
    rows = db.execute(select(O.id, _review_state).outerjoin(_latest, true()).where(O.id.in_(org_ids))).all()
    return {r[0]: r[1] for r in rows}


def verification_history(db: Session, org_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.execute(
        select(E, User.display_name)
        .join(User, User.id == E.actor_user_id)
        .where(E.organization_id == org_id)
        .order_by(E.created_at.desc())
    ).all()
    return [
        {
            "id": str(e.id),
            "decision": e.decision,
            "reason": e.reason,
            "reference_ids": e.reference_ids,
            "actor_display_name": name,
            "created_at": e.created_at.isoformat(),
        }
        for e, name in rows
    ]


def list_members(db: Session, org_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.execute(
        select(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(OrganizationMembership.organization_id == org_id)
        .order_by(OrganizationMembership.created_at)
    ).all()
    return [
        {
            "id": str(m.id),
            "user_id": str(u.id),
            "display_name": u.display_name,
            "email": u.email,
            "membership_role": m.membership_role,
            "status": m.status,
        }
        for m, u in rows
    ]


def admin_list(
    db: Session,
    *,
    review_state: str | None,
    organization_type: str | None,
    q: str | None,
    page: int,
    page_size: int,
    sort_order: str,
) -> tuple[list[dict[str, Any]], int]:
    query = _base_query()
    if organization_type:
        query = query.where(O.organization_type == organization_type)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(O.display_name.ilike(like), O.legal_name.ilike(like), O.city.ilike(like)))
    if review_state:
        query = query.where(_review_state == review_state)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = O.created_at.asc() if sort_order == "asc" else O.created_at.desc()
    rows = db.execute(query.order_by(order).offset((page - 1) * page_size).limit(page_size)).all()
    return [_row_to_dict(r) for r in rows], total
