import uuid
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from geoalchemy2.functions import ST_Distance
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.allocations.models import (
    COORDINATION_STATUSES,
    RESERVING,
    Allocation,
    AllocationEvent,
    DonorNgoConnection,
    NgoFoodRequest,
    ReceivingCapacityWindow,
)
from app.modules.allocations.schemas import AllocationIn, RequestIn, WindowIn
from app.modules.audit.models import record_audit
from app.modules.auth.service import Principal
from app.modules.donations import service as donations
from app.modules.donations.models import Donation, FoodCategory, MeasurementUnit
from app.modules.notifications.models import Notification, active_admins, org_managers
from app.modules.organizations.models import Organization

ALLOCATABLE = ("AVAILABLE", "PARTIALLY_ALLOCATED")
ZERO = Decimal(0)


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


def _q(v: Decimal) -> str:
    return str(v.quantize(Decimal("0.001")))


def _conflict(code: str, msg: str) -> AppError:
    return AppError(code, msg, 409)


def _invalid(field: str, reason: str) -> AppError:
    return AppError("VALIDATION_ERROR", "The request could not be processed.", 422, [{"field": field, "reason": reason}])


def _log(db: Session, a: Allocation, kind: str, p: Principal | None, reason: str | None = None,
         data: dict | None = None, admin: bool = False) -> None:  # fmt: skip
    actor_type = "SYSTEM" if p is None else ("ADMIN" if admin else "USER")
    uid = p.user.id if p else None
    db.add(AllocationEvent(allocation_id=a.id, event_type=kind, actor_user_id=uid, actor_type=actor_type,
                           reason=reason, data=data))  # fmt: skip
    record_audit(db, action=f"ALLOCATION_{kind}", entity_type="allocation", entity_id=a.id, actor_user_id=uid,
                 actor_type=actor_type, after={"status": a.status, **(data or {})}, reason=reason)  # fmt: skip


def _notify(db: Session, users: set[uuid.UUID], kind: str, rtype: str, rid: uuid.UUID, title: str, msg: str) -> None:
    for uid in users:
        db.add(Notification(recipient_user_id=uid, notification_type=kind, title=title[:160], message=msg,
                            resource_type=rtype, resource_id=rid))  # fmt: skip


def _check_unit(db: Session, code: str, qty: Decimal, field: str) -> MeasurementUnit:
    unit = db.get(MeasurementUnit, code)
    if unit is None or not unit.is_active:
        raise _invalid("unit_code", "Unknown or inactive measurement unit.")
    if -qty.as_tuple().exponent > unit.decimal_places:  # type: ignore[operator]
        raise _invalid(field, f"{unit.display_name} allows {unit.decimal_places} decimal places.")
    return unit


def _sum(db: Session, col, *where) -> Decimal:  # type: ignore[no-untyped-def]
    return db.scalar(select(func.coalesce(func.sum(Allocation.quantity_value), 0)).where(col, *where)) or ZERO


def _reserved(db: Session, col, value) -> Decimal:  # type: ignore[no-untyped-def]
    return _sum(db, col == value, Allocation.status.in_(RESERVING))


# ---------- NGO requests and capacity ----------


def create_request(db: Session, p: Principal, org_id: uuid.UUID, body: RequestIn) -> dict[str, Any]:
    cat = db.get(FoodCategory, body.food_category_code)
    if cat is None or not cat.is_active:
        raise _invalid("food_category_code", "Unknown or inactive food category.")
    _check_unit(db, body.unit_code, body.quantity_value, "quantity_value")
    if body.required_by <= _now():
        raise _invalid("required_by", "The required date must be in the future.")
    r = NgoFoodRequest(recipient_organization_id=org_id, created_by=p.user.id, **body.model_dump())
    db.add(r)
    db.flush()
    record_audit(db, action="NGO_REQUEST_CREATED", entity_type="ngo_food_request", entity_id=r.id,
                 actor_user_id=p.user.id, actor_type="USER", after=body.model_dump(mode="json"))  # fmt: skip
    return request_dict(db, r)


def request_dict(db: Session, r: NgoFoodRequest, org_name: str | None = None) -> dict[str, Any]:
    reserved = _reserved(db, Allocation.request_id, r.id)
    accepted = _sum(db, Allocation.request_id == r.id, Allocation.status == "ACCEPTED")
    return {
        "id": str(r.id), "recipient_organization_id": str(r.recipient_organization_id),
        "recipient_organization_name": org_name, "food_category_code": r.food_category_code,
        "quantity_value": _q(r.quantity_value), "unit_code": r.unit_code, "required_by": _iso(r.required_by),
        "notes": r.notes, "status": r.status, "status_reason": r.status_reason,
        "offered_or_accepted_quantity": _q(reserved), "accepted_quantity": _q(accepted),
        "remaining_quantity": _q(max(r.quantity_value - reserved, ZERO)), "created_at": _iso(r.created_at),
    }  # fmt: skip


def list_requests(db: Session, org_id: uuid.UUID | None, status: str | None) -> list[dict[str, Any]]:
    q = select(NgoFoodRequest, Organization.display_name).join(
        Organization, Organization.id == NgoFoodRequest.recipient_organization_id
    )
    if org_id:
        q = q.where(NgoFoodRequest.recipient_organization_id == org_id)
    if status:
        q = q.where(NgoFoodRequest.status == status)
    return [request_dict(db, r, n) for r, n in db.execute(q.order_by(NgoFoodRequest.created_at.desc()).limit(200))]


def cancel_request(db: Session, p: Principal, org_id: uuid.UUID, rid: uuid.UUID, reason: str) -> dict[str, Any]:
    r = db.scalars(select(NgoFoodRequest).where(NgoFoodRequest.id == rid,
                   NgoFoodRequest.recipient_organization_id == org_id).with_for_update()).first()  # fmt: skip
    if r is None:
        raise AppError("RESOURCE_NOT_FOUND", "Request not found.", 404)
    if r.status != "OPEN":
        raise _conflict("INVALID_STATE_TRANSITION", "Only open requests can be cancelled.")
    if _sum(db, Allocation.request_id == r.id, Allocation.status == "OFFERED") > 0:
        raise _conflict("OFFER_PENDING", "Accept or reject the pending offers for this request first.")
    r.status, r.status_reason = "CANCELLED", reason
    record_audit(db, action="NGO_REQUEST_CANCELLED", entity_type="ngo_food_request", entity_id=r.id,
                 actor_user_id=p.user.id, actor_type="USER", after={"status": "CANCELLED"}, reason=reason)  # fmt: skip
    db.flush()
    return request_dict(db, r)


def window_dict(db: Session, w: ReceivingCapacityWindow) -> dict[str, Any]:
    used = _reserved(db, Allocation.capacity_window_id, w.id)
    return {
        "id": str(w.id), "starts_at": _iso(w.starts_at), "ends_at": _iso(w.ends_at), "unit_code": w.unit_code,
        "max_quantity": _q(w.max_quantity), "reserved_quantity": _q(used),
        "remaining_quantity": _q(max(w.max_quantity - used, ZERO)), "notes": w.notes, "status": w.status,
    }  # fmt: skip


def create_window(db: Session, p: Principal, org_id: uuid.UUID, body: WindowIn) -> dict[str, Any]:
    _check_unit(db, body.unit_code, body.max_quantity, "max_quantity")
    if body.ends_at <= _now():
        raise _invalid("ends_at", "The window must end in the future.")
    w = ReceivingCapacityWindow(organization_id=org_id, created_by=p.user.id, **body.model_dump())
    db.add(w)
    db.flush()
    record_audit(db, action="CAPACITY_WINDOW_CREATED", entity_type="capacity_window", entity_id=w.id,
                 actor_user_id=p.user.id, actor_type="USER", after=body.model_dump(mode="json"))  # fmt: skip
    return window_dict(db, w)


def list_windows(db: Session, org_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.scalars(select(ReceivingCapacityWindow).where(ReceivingCapacityWindow.organization_id == org_id)
                      .order_by(ReceivingCapacityWindow.starts_at.desc()).limit(200))  # fmt: skip
    return [window_dict(db, w) for w in rows]


def cancel_window(db: Session, p: Principal, org_id: uuid.UUID, wid: uuid.UUID, reason: str) -> dict[str, Any]:
    w = db.scalars(select(ReceivingCapacityWindow).where(ReceivingCapacityWindow.id == wid,
                   ReceivingCapacityWindow.organization_id == org_id).with_for_update()).first()  # fmt: skip
    if w is None:
        raise AppError("RESOURCE_NOT_FOUND", "Capacity window not found.", 404)
    if w.status != "ACTIVE":
        raise _conflict("INVALID_STATE_TRANSITION", "This window is already cancelled.")
    if _sum(db, Allocation.capacity_window_id == w.id, Allocation.status == "OFFERED") > 0:
        raise _conflict("OFFER_PENDING", "Accept or reject the pending offers in this window first.")
    w.status = "CANCELLED"
    record_audit(db, action="CAPACITY_WINDOW_CANCELLED", entity_type="capacity_window", entity_id=w.id,
                 actor_user_id=p.user.id, actor_type="USER", after={"status": "CANCELLED"}, reason=reason)  # fmt: skip
    db.flush()
    return window_dict(db, w)


# ---------- admin matching ----------


def _eligible(db: Session, d: Donation) -> bool:
    c = donations._latest_check(db, d.id)
    return c is not None and (c.overall_result == "PASS" or c.review_status == "APPROVED")


def donation_remaining(db: Session, d: Donation) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for it in d.items:
        totals[it.unit_code] += it.quantity_value
    rows = db.execute(select(Allocation.unit_code, func.sum(Allocation.quantity_value))
                      .where(Allocation.donation_id == d.id, Allocation.status.in_(RESERVING))
                      .group_by(Allocation.unit_code)).all()  # fmt: skip
    for unit, qty in rows:
        totals[unit] -= qty
    return dict(totals)


def _sync_donation(db: Session, d: Donation, p: Principal, kind: str, admin: bool, data: dict) -> None:
    rem = donation_remaining(db, d)
    total = sum((it.quantity_value for it in d.items), ZERO)
    left = sum((max(v, ZERO) for v in rem.values()), ZERO)
    to = "ALLOCATED" if left == 0 else ("AVAILABLE" if left == total else "PARTIALLY_ALLOCATED")
    donations._event(db, d, kind, p, to=to if to != d.status else None, data=data, admin=admin)


def _donation_brief(db: Session, d: Donation, org: Organization | None) -> dict[str, Any]:
    loc = donations._point(db, d)
    return {
        **donations._summary(d, donations._latest_check(db, d.id)),
        "donor_organization_name": org.display_name if org else None,
        "pickup_city": d.pickup_address_snapshot.get("city"), "pickup_location": loc,
        "remaining": [{"unit_code": u, "quantity": _q(q)} for u, q in sorted(donation_remaining(db, d).items()) if q > 0],
    }  # fmt: skip


def matchable_donations(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(select(Donation, Organization).join(Organization, Organization.id == Donation.donor_organization_id)
                      .where(Donation.status.in_(ALLOCATABLE), Donation.available_until > _now())
                      .order_by(Donation.available_until)).all()  # fmt: skip
    out = [_donation_brief(db, d, o) for d, o in rows if _eligible(db, d)]
    return [x for x in out if x["remaining"]]


def _org_ok(o: Organization | None) -> bool:
    return o is not None and o.verification_status == "VERIFIED" and o.operational_status == "ACTIVE"


def _windows_for(db: Session, org_id: uuid.UUID, unit: str, d: Donation) -> list[ReceivingCapacityWindow]:
    return list(db.scalars(select(ReceivingCapacityWindow).where(
        ReceivingCapacityWindow.organization_id == org_id, ReceivingCapacityWindow.status == "ACTIVE",
        ReceivingCapacityWindow.unit_code == unit, ReceivingCapacityWindow.ends_at > _now(),
        ReceivingCapacityWindow.starts_at < d.available_until, ReceivingCapacityWindow.ends_at > d.available_from,
    ).order_by(ReceivingCapacityWindow.starts_at)))  # fmt: skip


def candidates(db: Session, donation_id: uuid.UUID) -> dict[str, Any]:
    d = donations._get(db, donation_id, None)
    if d.status not in ALLOCATABLE or not _eligible(db, d):
        raise _conflict("DONATION_NOT_ALLOCATABLE", "Only available donations with a passed eligibility check can be matched.")
    rem = {u: q for u, q in donation_remaining(db, d).items() if q > 0}
    rows = db.execute(select(NgoFoodRequest, Organization).join(Organization, Organization.id == NgoFoodRequest.recipient_organization_id)
                      .where(NgoFoodRequest.status == "OPEN", NgoFoodRequest.unit_code.in_(list(rem)),
                             NgoFoodRequest.required_by >= d.available_from)
                      .order_by(NgoFoodRequest.required_by)).all()  # fmt: skip
    out = []
    for r, o in rows:
        req = request_dict(db, r, o.display_name)
        if not _org_ok(o) or Decimal(req["remaining_quantity"]) <= 0:
            continue
        dist = None
        if d.pickup_location is not None and o.location is not None:
            dist = round(db.scalar(select(ST_Distance(d.pickup_location, o.location))) / 1000, 1)
        wins = [w for w in (window_dict(db, w) for w in _windows_for(db, o.id, r.unit_code, d))
                if Decimal(w["remaining_quantity"]) > 0]  # fmt: skip
        cap = max((Decimal(w["remaining_quantity"]) for w in wins), default=ZERO)
        out.append({**req, "recipient_city": o.city, "distance_km": dist, "capacity_windows": wins,
                    "max_offer_quantity": _q(min(rem[r.unit_code], Decimal(req["remaining_quantity"]), cap)),
                    "same_category": r.food_category_code in {it.food_category_code for it in d.items}})  # fmt: skip
    org = db.get(Organization, d.donor_organization_id)
    return {"donation": _donation_brief(db, d, org), "candidates": out}


def authorize(db: Session, admin: Principal, body: AllocationIn) -> dict[str, Any]:
    d = donations._get(db, body.donation_id, None, lock=True)
    r = db.scalars(select(NgoFoodRequest).where(NgoFoodRequest.id == body.request_id).with_for_update()).first()
    w = db.scalars(select(ReceivingCapacityWindow).where(ReceivingCapacityWindow.id == body.capacity_window_id)
                   .with_for_update()).first()  # fmt: skip
    if r is None or w is None:
        raise AppError("RESOURCE_NOT_FOUND", "Request or capacity window not found.", 404)
    now, qty = _now(), body.quantity_value
    mine = {m.organization_id for m in admin.memberships if m.status == "ACTIVE"}
    if mine & {d.donor_organization_id, r.recipient_organization_id}:
        raise AppError("CONFLICT_OF_INTEREST", "Admins cannot authorize allocations involving their own organization.", 403)
    if d.status not in ALLOCATABLE or d.available_until <= now:
        raise _conflict("DONATION_NOT_ALLOCATABLE", "The donation is not available for allocation.")
    if not _eligible(db, d):
        raise _conflict("ELIGIBILITY_NOT_PASSED", "The donation has not passed eligibility.")
    if r.status != "OPEN" or not _org_ok(db.get(Organization, r.recipient_organization_id)):
        raise _conflict("REQUEST_NOT_OPEN", "The NGO request is not open or the NGO is not verified and active.")
    if r.required_by < d.available_from:
        raise _conflict("REQUEST_DATE_MISMATCH", "The NGO needs the food before the donation becomes available.")
    _check_unit(db, r.unit_code, qty, "quantity_value")
    if qty > donation_remaining(db, d).get(r.unit_code, ZERO):
        raise _conflict("SUPPLY_EXCEEDED", "The quantity exceeds what is left of this donation in that unit.")
    if qty > r.quantity_value - _reserved(db, Allocation.request_id, r.id):
        raise _conflict("DEMAND_EXCEEDED", "The quantity exceeds the NGO's remaining requirement.")
    if (w.organization_id != r.recipient_organization_id or w.status != "ACTIVE" or w.unit_code != r.unit_code
            or w.ends_at <= now or w.starts_at >= d.available_until or w.ends_at <= d.available_from):  # fmt: skip
        raise _conflict("CAPACITY_WINDOW_INVALID", "The capacity window does not fit this NGO, unit or pickup time.")
    if qty > w.max_quantity - _reserved(db, Allocation.capacity_window_id, w.id):
        raise _conflict("CAPACITY_EXCEEDED", "The quantity exceeds the NGO's remaining receiving capacity.")
    dup = db.scalar(select(func.count()).select_from(Allocation).where(Allocation.donation_id == d.id,
                    Allocation.request_id == r.id, Allocation.status.in_(RESERVING)))  # fmt: skip
    if dup:
        raise _conflict("DUPLICATE_ALLOCATION", "This donation already has a live offer for this request.")
    a = Allocation(donation_id=d.id, request_id=r.id, capacity_window_id=w.id, donor_organization_id=d.donor_organization_id,
                   recipient_organization_id=r.recipient_organization_id, unit_code=r.unit_code, quantity_value=qty,
                   authorized_by=admin.user.id, authorization_reason=body.reason)  # fmt: skip
    db.add(a)
    db.flush()
    _log(db, a, "OFFERED", admin, body.reason, {"quantity": _q(qty), "unit_code": a.unit_code}, admin=True)
    _sync_donation(db, d, admin, "ALLOCATION_OFFERED", True, {"allocation_id": str(a.id), "quantity": _q(qty)})
    _notify(db, org_managers(db, a.recipient_organization_id), "ALLOCATION_OFFERED", "allocation", a.id,
            f"New food offer: {d.reference}", f"{_q(qty)} {a.unit_code} offered for your request.")  # fmt: skip
    db.flush()
    return allocation_dict(db, a)


# ---------- NGO decisions ----------


def _own_offer(db: Session, org_id: uuid.UUID, aid: uuid.UUID) -> Allocation:
    a = db.scalars(select(Allocation).where(Allocation.id == aid, Allocation.recipient_organization_id == org_id)
                   .with_for_update()).first()  # fmt: skip
    if a is None:
        raise AppError("RESOURCE_NOT_FOUND", "Offer not found.", 404)
    if a.status != "OFFERED":
        raise _conflict("INVALID_STATE_TRANSITION", f"This offer is already {a.status.lower()}.")
    return a


def accept(db: Session, p: Principal, org_id: uuid.UUID, aid: uuid.UUID, reason: str | None) -> dict[str, Any]:
    a = _own_offer(db, org_id, aid)
    d = donations._get(db, a.donation_id, None, lock=True)
    if d.status not in ("PARTIALLY_ALLOCATED", "ALLOCATED") or d.available_until <= _now():
        raise _conflict("OFFER_STALE", "The donation is no longer available; this offer cannot be accepted.")
    a.status, a.decided_by, a.decided_at, a.decision_reason = "ACCEPTED", p.user.id, _now(), reason
    c = DonorNgoConnection(allocation_id=a.id, donation_id=d.id, donor_organization_id=a.donor_organization_id,
                           recipient_organization_id=a.recipient_organization_id)  # fmt: skip
    db.add(c)
    db.flush()
    _log(db, a, "ACCEPTED", p, reason, {"connection_id": str(c.id)})
    donations._event(db, d, "ALLOCATION_ACCEPTED", p, data={"allocation_id": str(a.id)})
    r = db.scalars(select(NgoFoodRequest).where(NgoFoodRequest.id == a.request_id).with_for_update()).one()
    if _sum(db, Allocation.request_id == r.id, Allocation.status == "ACCEPTED") >= r.quantity_value:
        r.status = "FULFILLED"
    users = org_managers(db, a.donor_organization_id) | {d.created_by} | org_managers(db, a.recipient_organization_id)
    _notify(db, users, "CONNECTION_CONFIRMED", "connection", c.id, f"Donor–NGO connection confirmed: {d.reference}",
            "The offer was accepted. Contact details are now shared to coordinate pickup.")  # fmt: skip
    db.flush()
    return allocation_dict(db, a)


def reject(db: Session, p: Principal, org_id: uuid.UUID, aid: uuid.UUID, reason: str) -> dict[str, Any]:
    a = _own_offer(db, org_id, aid)
    d = donations._get(db, a.donation_id, None, lock=True)
    a.status, a.decided_by, a.decided_at, a.decision_reason = "REJECTED", p.user.id, _now(), reason
    db.flush()
    _log(db, a, "REJECTED", p, reason)
    if d.status in ALLOCATABLE + ("ALLOCATED",):
        _sync_donation(db, d, p, "ALLOCATION_REJECTED", False, {"allocation_id": str(a.id)})
    _notify(db, active_admins(db), "ALLOCATION_REJECTED", "allocation", a.id, f"Offer rejected: {d.reference}", reason)
    db.flush()
    return allocation_dict(db, a)


# ---------- read models ----------


def allocation_dict(db: Session, a: Allocation, *, recipient_view: bool = False) -> dict[str, Any]:
    d = db.get(Donation, a.donation_id)
    names = donations._org_names(db, {a.donor_organization_id, a.recipient_organization_id})
    w = db.get(ReceivingCapacityWindow, a.capacity_window_id)
    conn = db.scalar(select(DonorNgoConnection).where(DonorNgoConnection.allocation_id == a.id))
    events = db.scalars(select(AllocationEvent).where(AllocationEvent.allocation_id == a.id)
                        .order_by(AllocationEvent.created_at, AllocationEvent.id)).all()  # fmt: skip
    return {
        "id": str(a.id), "status": a.status, "quantity_value": _q(a.quantity_value), "unit_code": a.unit_code,
        "donation": {"id": str(d.id), "reference": d.reference, "status": d.status,  # type: ignore[union-attr]
                     "food_description": d.items[0].food_description if d.items else None,  # type: ignore[union-attr]
                     "items": [{"food_category_code": i.food_category_code, "food_description": i.food_description,
                                "quantity_value": _q(i.quantity_value), "unit_code": i.unit_code,
                                "declared_use_by_at": _iso(i.declared_use_by_at)} for i in d.items],  # type: ignore[union-attr]
                     "available_from": _iso(d.available_from), "available_until": _iso(d.available_until),  # type: ignore[union-attr]
                     "pickup_city": d.pickup_address_snapshot.get("city")},  # type: ignore[union-attr]
        "request_id": str(a.request_id), "capacity_window": window_dict(db, w) if w else None,
        "donor_organization_id": str(a.donor_organization_id),
        "donor_organization_name": names.get(a.donor_organization_id),
        "recipient_organization_id": str(a.recipient_organization_id),
        "recipient_organization_name": names.get(a.recipient_organization_id),
        "authorization_reason": None if recipient_view else a.authorization_reason,
        "decision_reason": a.decision_reason, "decided_at": _iso(a.decided_at), "created_at": _iso(a.created_at),
        "connection_id": str(conn.id) if conn else None,
        "coordination_status": conn.coordination_status if conn else None,
        "events": [{"event_type": e.event_type, "actor_type": e.actor_type, "reason": e.reason,
                    "created_at": _iso(e.created_at)} for e in events],
    }  # fmt: skip


def list_allocations(db: Session, *, recipient: uuid.UUID | None = None, status: str | None = None) -> list[dict]:
    q = select(Allocation)
    if recipient:
        q = q.where(Allocation.recipient_organization_id == recipient)
    if status:
        q = q.where(Allocation.status == status)
    rows = db.scalars(q.order_by(Allocation.created_at.desc()).limit(200))
    return [allocation_dict(db, a, recipient_view=recipient is not None) for a in rows]


# ---------- connections ----------


def _contact(o: Organization) -> dict[str, Any]:
    return {"id": str(o.id), "display_name": o.display_name, "legal_name": o.legal_name, "email": o.email,
            "phone": o.phone, "address": {"line1": o.address_line1, "line2": o.address_line2, "locality": o.locality,
                                          "city": o.city, "region": o.region, "postal_code": o.postal_code,
                                          "country_code": o.country_code}}  # fmt: skip


def connection_dict(db: Session, c: DonorNgoConnection) -> dict[str, Any]:
    a = db.get(Allocation, c.allocation_id)
    d = db.get(Donation, c.donation_id)
    return {
        "id": str(c.id), "coordination_status": c.coordination_status, "created_at": _iso(c.created_at),
        "updated_at": _iso(c.updated_at), "donor": _contact(db.get(Organization, c.donor_organization_id)),  # type: ignore[arg-type]
        "recipient": _contact(db.get(Organization, c.recipient_organization_id)),  # type: ignore[arg-type]
        "pickup_address": d.pickup_address_snapshot, "donor_notes": d.donor_notes,  # type: ignore[union-attr]
        "allocation": allocation_dict(db, a),  # type: ignore[arg-type]
    }  # fmt: skip


def connection_scope(p: Principal, org_header: uuid.UUID | None) -> uuid.UUID | None:
    """Returns the caller's organization, or None (all connections) for a platform Admin."""
    if p.is_platform_admin:
        return None
    if org_header is not None:
        if any(m.organization_id == org_header for m in p.active_memberships()):
            return org_header
        if not p.is_platform_admin:
            raise AppError("FORBIDDEN", "No active membership in this verified organization.", 403)
    if p.is_platform_admin:
        return None
    raise AppError("FORBIDDEN", "An organization context is required.", 403)


def _scoped(q, org_id: uuid.UUID | None):  # type: ignore[no-untyped-def]
    if org_id is None:
        return q
    return q.where((DonorNgoConnection.donor_organization_id == org_id)
                   | (DonorNgoConnection.recipient_organization_id == org_id))  # fmt: skip


def list_connections(db: Session, org_id: uuid.UUID | None) -> list[dict[str, Any]]:
    q = _scoped(select(DonorNgoConnection), org_id).order_by(DonorNgoConnection.created_at.desc()).limit(200)
    return [connection_dict(db, c) for c in db.scalars(q)]


def get_connection(db: Session, org_id: uuid.UUID | None, cid: uuid.UUID, lock: bool = False) -> DonorNgoConnection:
    q = _scoped(select(DonorNgoConnection).where(DonorNgoConnection.id == cid), org_id)
    c = db.scalars(q.with_for_update() if lock else q).first()
    if c is None:
        raise AppError("RESOURCE_NOT_FOUND", "Connection not found.", 404)
    return c


def update_coordination(db: Session, p: Principal, org_id: uuid.UUID | None, cid: uuid.UUID, status: str,
                        note: str | None) -> dict[str, Any]:  # fmt: skip
    c = get_connection(db, org_id, cid, lock=True)
    order = COORDINATION_STATUSES.index
    if order(status) <= order(c.coordination_status):
        raise _conflict("INVALID_STATE_TRANSITION", "Coordination status can only move forward.")
    before, c.coordination_status = c.coordination_status, status
    a = db.get(Allocation, c.allocation_id)
    _log(db, a, f"COORDINATION_{status}", p, note, {"from": before, "to": status}, admin=org_id is None)  # type: ignore[arg-type]
    other = c.recipient_organization_id if org_id == c.donor_organization_id else c.donor_organization_id
    _notify(db, org_managers(db, other), "CONNECTION_UPDATED", "connection", c.id,
            f"Coordination update: {status.replace('_', ' ').lower()}", note or "Coordination status updated.")  # fmt: skip
    db.flush()
    return connection_dict(db, c)


def overview(db: Session) -> dict[str, Any]:
    def count(model, *where) -> int:  # type: ignore[no-untyped-def]
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    coord = dict(db.execute(select(DonorNgoConnection.coordination_status, func.count())
                            .group_by(DonorNgoConnection.coordination_status)).all())  # fmt: skip
    return {
        "organizations_pending_verification": count(Organization, Organization.verification_status == "PENDING_VERIFICATION"),
        "eligibility_reviews_open": donations.review_queue(db, "OPEN", 1, 1)[1],
        "matchable_donations": len(matchable_donations(db)),
        "open_ngo_requests": count(NgoFoodRequest, NgoFoodRequest.status == "OPEN"),
        "offers_pending_ngo_decision": count(Allocation, Allocation.status == "OFFERED"),
        "accepted_allocations": count(Allocation, Allocation.status == "ACCEPTED"),
        "connections_by_status": {s: coord.get(s, 0) for s in COORDINATION_STATUSES},
    }  # fmt: skip
