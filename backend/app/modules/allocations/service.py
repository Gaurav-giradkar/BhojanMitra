import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from geoalchemy2.functions import ST_Distance
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.allocations.models import (
    COORDINATION_STATUSES,
    RESERVING,
    Allocation,
    AllocationEvent,
    DonorNgoConnection,
    FoodCategoryCompatibility,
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
    _advisory_lock(db, "ngo-demand", org_id, body.food_category_code, body.unit_code)
    existing = db.scalar(select(NgoFoodRequest).where(
        NgoFoodRequest.recipient_organization_id == org_id, NgoFoodRequest.status == "OPEN",
        NgoFoodRequest.food_category_code == body.food_category_code, NgoFoodRequest.unit_code == body.unit_code))  # fmt: skip
    if existing is not None:
        raise _duplicate_request(existing.id)
    r = NgoFoodRequest(recipient_organization_id=org_id, created_by=p.user.id, **body.model_dump())
    try:
        with db.begin_nested():
            db.add(r)
            db.flush()
    except IntegrityError as exc:  # defence in depth: partial unique index on the active bucket
        raise _duplicate_request(None) from exc
    record_audit(db, action="NGO_REQUEST_CREATED", entity_type="ngo_food_request", entity_id=r.id,
                 actor_user_id=p.user.id, actor_type="USER", after=body.model_dump(mode="json"))  # fmt: skip
    return request_dict(db, r)


def _advisory_lock(db: Session, *key: object) -> None:
    """Transaction-scoped lock serializing checks for one logical bucket (released at commit/rollback)."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(":".join(map(str, key)), 0))))


def _duplicate_request(existing_id: uuid.UUID | None) -> AppError:
    details = [{"field": "food_category_code",
                "reason": "An open request already exists for this category and unit. Use Increase requirement on it."}]  # fmt: skip
    if existing_id is not None:
        details.append({"field": "existing_request_id", "reason": str(existing_id)})
    return AppError("DUPLICATE_ACTIVE_REQUIREMENT", "You already have an open request for this food category and unit.",
                    409, details)  # fmt: skip


def increase_request(db: Session, p: Principal, org_id: uuid.UUID, rid: uuid.UUID, added: Decimal,
                     reason: str) -> dict[str, Any]:  # fmt: skip
    r = db.scalars(select(NgoFoodRequest).where(NgoFoodRequest.id == rid,
                   NgoFoodRequest.recipient_organization_id == org_id).with_for_update()).first()  # fmt: skip
    if r is None:
        raise AppError("RESOURCE_NOT_FOUND", "Request not found.", 404)
    if r.status != "OPEN":
        raise _conflict("INVALID_STATE_TRANSITION", "Only open requests can be increased; create a new request instead.")
    _check_unit(db, r.unit_code, added, "additional_quantity")
    before = r.quantity_value
    r.quantity_value = before + added
    record_audit(db, action="NGO_REQUEST_INCREASED", entity_type="ngo_food_request", entity_id=r.id,
                 actor_user_id=p.user.id, actor_type="USER", before={"quantity_value": _q(before)},
                 after={"quantity_value": _q(r.quantity_value), "added_quantity": _q(added)}, reason=reason)  # fmt: skip
    db.flush()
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
    # Windows are organization-wide (no category scope); one active window per org/unit at any instant.
    _advisory_lock(db, "capacity-window", org_id, "ALL", body.unit_code)
    clash = _overlapping_windows(db, org_id, body.unit_code, body.starts_at, body.ends_at)
    if clash:
        raise AppError("CAPACITY_WINDOW_OVERLAP", "This window overlaps an active capacity window for the same unit.", 409,
                       [{"field": "starts_at", "reason": f"Overlaps window {fmt.id} ({_iso(fmt.starts_at)} – {_iso(fmt.ends_at)})."}
                        for fmt in clash])  # fmt: skip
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


def compatible_pairs(db: Session) -> set[tuple[str, str]]:
    """Explicitly configured (donation_category, request_category) pairs; same-category is implicit."""
    rows = db.execute(select(FoodCategoryCompatibility.donation_category_code, FoodCategoryCompatibility.request_category_code)
                      .where(FoodCategoryCompatibility.is_active.is_(True))).all()  # fmt: skip
    return {(x, y) for x, y in rows}


def is_compatible(pairs: set[tuple[str, str]], donation_cat: str, request_cat: str) -> bool:
    return donation_cat == request_cat or (donation_cat, request_cat) in pairs


def bucket_remaining(db: Session, d: Donation) -> dict[tuple[str, str], Decimal]:
    """Unreserved supply per (food category, unit) of a donation."""
    out: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for it in d.items:
        out[(it.food_category_code, it.unit_code)] += it.quantity_value
    rows = db.execute(select(Allocation.food_category_code, Allocation.unit_code, func.sum(Allocation.quantity_value))
                      .where(Allocation.donation_id == d.id, Allocation.status.in_(RESERVING))
                      .group_by(Allocation.food_category_code, Allocation.unit_code)).all()  # fmt: skip
    for cat, unit, qty in rows:
        out[(cat, unit)] -= qty
    return dict(out)


def donation_remaining(db: Session, d: Donation) -> dict[str, Decimal]:
    per_unit: dict[str, Decimal] = defaultdict(Decimal)
    for (_, unit), q in bucket_remaining(db, d).items():
        per_unit[unit] += q
    return dict(per_unit)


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
        "remaining_by_category": [{"food_category_code": c, "unit_code": u, "quantity": _q(q)}
                                  for (c, u), q in sorted(bucket_remaining(db, d).items()) if q > 0],
    }  # fmt: skip


def matchable_donations(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(select(Donation, Organization).join(Organization, Organization.id == Donation.donor_organization_id)
                      .where(Donation.status.in_(ALLOCATABLE), Donation.available_until > _now())
                      .order_by(Donation.available_until)).all()  # fmt: skip
    out = [_donation_brief(db, d, o) for d, o in rows if _eligible(db, d)]
    return [x for x in out if x["remaining"]]


def _org_ok(o: Organization | None) -> bool:
    return o is not None and o.verification_status == "VERIFIED" and o.operational_status == "ACTIVE"


def _overlapping_windows(db: Session, org_id: uuid.UUID, unit: str, starts: datetime, ends: datetime,
                         exclude: uuid.UUID | None = None) -> list[ReceivingCapacityWindow]:  # fmt: skip
    q = select(ReceivingCapacityWindow).where(
        ReceivingCapacityWindow.organization_id == org_id, ReceivingCapacityWindow.unit_code == unit,
        ReceivingCapacityWindow.status == "ACTIVE", ReceivingCapacityWindow.starts_at < ends,
        ReceivingCapacityWindow.ends_at > starts,
    )  # fmt: skip
    if exclude is not None:
        q = q.where(ReceivingCapacityWindow.id != exclude)
    return list(db.scalars(q))


def _windows_for(db: Session, org_id: uuid.UUID, unit: str, d: Donation) -> list[ReceivingCapacityWindow]:
    wins = [w for w in _overlapping_windows(db, org_id, unit, d.available_from, d.available_until) if w.ends_at > _now()]
    # Legacy overlapping windows make effective capacity ambiguous: never offer against them.
    return [w for w in wins if not _overlapping_windows(db, org_id, unit, w.starts_at, w.ends_at, exclude=w.id)]


def candidates(db: Session, donation_id: uuid.UUID) -> dict[str, Any]:
    d = donations._get(db, donation_id, None)
    if d.status not in ALLOCATABLE or not _eligible(db, d):
        raise _conflict("DONATION_NOT_ALLOCATABLE", "Only available donations with a passed eligibility check can be matched.")
    buckets = {k: q for k, q in bucket_remaining(db, d).items() if q > 0}
    donor_is_demo = db.get(Organization, d.donor_organization_id).is_demo  # type: ignore[union-attr]
    pairs = compatible_pairs(db)
    rows = db.execute(select(NgoFoodRequest, Organization).join(Organization, Organization.id == NgoFoodRequest.recipient_organization_id)
                      .where(NgoFoodRequest.status == "OPEN", NgoFoodRequest.unit_code.in_({u for _, u in buckets}),
                             NgoFoodRequest.required_by >= d.available_from)
                      .order_by(NgoFoodRequest.required_by)).all()  # fmt: skip
    out = []
    for r, o in rows:
        req = request_dict(db, r, o.display_name)
        if not _org_ok(o) or o.is_demo != donor_is_demo or Decimal(req["remaining_quantity"]) <= 0:
            continue
        dist = None
        if d.pickup_location is not None and o.location is not None:
            dist = round(db.scalar(select(ST_Distance(d.pickup_location, o.location))) / 1000, 1)
        wins = [w for w in (window_dict(db, w) for w in _windows_for(db, o.id, r.unit_code, d))
                if Decimal(w["remaining_quantity"]) > 0]  # fmt: skip
        cap = max((Decimal(w["remaining_quantity"]) for w in wins), default=ZERO)
        for (cat, unit), supply in sorted(buckets.items()):
            if unit != r.unit_code or not is_compatible(pairs, cat, r.food_category_code):
                continue
            out.append({**req, "recipient_city": o.city, "distance_km": dist, "capacity_windows": wins,
                        "donation_category_code": cat, "same_category": cat == r.food_category_code,
                        "max_offer_quantity": _q(min(supply, Decimal(req["remaining_quantity"]), cap))})  # fmt: skip
    org = db.get(Organization, d.donor_organization_id)
    return {"donation": _donation_brief(db, d, org), "candidates": out}


def _pick_bucket(db: Session, d: Donation, r: NgoFoodRequest, chosen: str | None) -> str:
    pairs = compatible_pairs(db)
    if chosen is not None:
        if (chosen, r.unit_code) not in {(it.food_category_code, it.unit_code) for it in d.items}:
            raise _invalid("donation_category_code", "The donation has no food of that category in this unit.")
        if not is_compatible(pairs, chosen, r.food_category_code):
            raise _conflict("CATEGORY_INCOMPATIBLE",
                            f"{chosen} food is not configured as compatible with {r.food_category_code} requests.")  # fmt: skip
        return chosen
    options = {it.food_category_code for it in d.items if it.unit_code == r.unit_code
               and is_compatible(pairs, it.food_category_code, r.food_category_code)}  # fmt: skip
    if not options:
        raise _conflict("CATEGORY_INCOMPATIBLE", "No food in this donation is compatible with the request's category.")
    if len(options) > 1:
        raise _invalid("donation_category_code", "Choose which donated food category to allocate.")
    return options.pop()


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
    recipient = db.get(Organization, r.recipient_organization_id)
    if recipient is not None and recipient.is_demo != db.get(Organization, d.donor_organization_id).is_demo:  # type: ignore[union-attr]
        raise _conflict("DEMO_BOUNDARY", "Demo and real organizations can never be matched.")
    if r.status != "OPEN" or not _org_ok(recipient):
        raise _conflict("REQUEST_NOT_OPEN", "The NGO request is not open or the NGO is not verified and active.")
    if r.required_by < d.available_from:
        raise _conflict("REQUEST_DATE_MISMATCH", "The NGO needs the food before the donation becomes available.")
    cat = _pick_bucket(db, d, r, body.donation_category_code)
    _check_unit(db, r.unit_code, qty, "quantity_value")
    if qty > bucket_remaining(db, d).get((cat, r.unit_code), ZERO):
        raise _conflict("SUPPLY_EXCEEDED", "The quantity exceeds what is left of this donation in that category and unit.")
    if qty > r.quantity_value - _reserved(db, Allocation.request_id, r.id):
        raise _conflict("DEMAND_EXCEEDED", "The quantity exceeds the NGO's remaining requirement.")
    if (w.organization_id != r.recipient_organization_id or w.status != "ACTIVE" or w.unit_code != r.unit_code
            or w.ends_at <= now or w.starts_at >= d.available_until or w.ends_at <= d.available_from):  # fmt: skip
        raise _conflict("CAPACITY_WINDOW_INVALID", "The capacity window does not fit this NGO, unit or pickup time.")
    if _overlapping_windows(db, w.organization_id, w.unit_code, w.starts_at, w.ends_at, exclude=w.id):
        raise _conflict("CAPACITY_CONFIGURATION_CONFLICT",
                        "This NGO has overlapping active capacity windows for this unit; resolve them before allocating.")  # fmt: skip
    if qty > w.max_quantity - _reserved(db, Allocation.capacity_window_id, w.id):
        raise _conflict("CAPACITY_EXCEEDED", "The quantity exceeds the NGO's remaining receiving capacity.")
    dup = db.scalar(select(func.count()).select_from(Allocation).where(Allocation.donation_id == d.id,
                    Allocation.request_id == r.id, Allocation.status.in_(RESERVING)))  # fmt: skip
    if dup:
        raise _conflict("DUPLICATE_ALLOCATION", "This donation already has a live offer for this request.")
    minutes = body.expires_in_minutes or get_settings().offer_expiry_minutes
    expires = min(now + timedelta(minutes=minutes), d.available_until)
    a = Allocation(donation_id=d.id, request_id=r.id, capacity_window_id=w.id, donor_organization_id=d.donor_organization_id,
                   recipient_organization_id=r.recipient_organization_id, food_category_code=cat, unit_code=r.unit_code,
                   quantity_value=qty, authorized_by=admin.user.id, authorization_reason=body.reason,
                   expires_at=expires)  # fmt: skip
    db.add(a)
    db.flush()
    _log(db, a, "OFFERED", admin, body.reason,
         {"quantity": _q(qty), "unit_code": a.unit_code, "food_category_code": cat}, admin=True)  # fmt: skip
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
    if a.expires_at is not None and a.expires_at <= _now():
        raise _conflict("OFFER_EXPIRED", "This offer has expired and can no longer be accepted.")
    d = donations._get(db, a.donation_id, None, lock=True)
    if d.status not in ("PARTIALLY_ALLOCATED", "ALLOCATED") or d.available_until <= _now():
        raise _conflict("OFFER_STALE", "The donation is no longer available; this offer cannot be accepted.")
    a.status, a.decided_by, a.decided_at, a.decision_reason = "ACCEPTED", p.user.id, _now(), reason
    c = DonorNgoConnection(allocation_id=a.id, donation_id=d.id, donor_organization_id=a.donor_organization_id,
                           recipient_organization_id=a.recipient_organization_id)  # fmt: skip
    db.add(c)
    db.flush()
    _log(db, a, "ACCEPTED", p, reason, {"connection_id": str(c.id)})
    from app.modules.logistics.service import create_task_for  # local import avoids a module cycle

    create_task_for(db, a)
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


def _release(db: Session, a: Allocation, status: str, p: Principal | None, reason: str, admin: bool) -> Donation:
    """Closes an OFFERED allocation; its supply, demand and capacity reservations are released exactly once."""
    d = donations._get(db, a.donation_id, None, lock=True)
    a.status, a.decided_at, a.decision_reason = status, _now(), reason
    a.decided_by = p.user.id if p else None
    db.flush()
    _log(db, a, status, p, reason, admin=admin)
    if d.status in ALLOCATABLE + ("ALLOCATED",):
        _sync_donation(db, d, p, f"ALLOCATION_{status}", admin, {"allocation_id": str(a.id)})  # type: ignore[arg-type]
    return d


def withdraw(db: Session, admin: Principal, aid: uuid.UUID, reason: str) -> dict[str, Any]:
    a = db.scalars(select(Allocation).where(Allocation.id == aid).with_for_update()).first()
    if a is None:
        raise AppError("RESOURCE_NOT_FOUND", "Allocation not found.", 404)
    mine = {m.organization_id for m in admin.memberships if m.status == "ACTIVE"}
    if mine & {a.donor_organization_id, a.recipient_organization_id}:
        raise AppError("CONFLICT_OF_INTEREST", "Admins cannot act on allocations involving their own organization.", 403)
    if a.status != "OFFERED":
        raise _conflict("INVALID_STATE_TRANSITION", f"Only offered allocations can be withdrawn (this one is {a.status.lower()}).")
    d = _release(db, a, "WITHDRAWN", admin, reason, admin=True)
    _notify(db, org_managers(db, a.recipient_organization_id), "ALLOCATION_WITHDRAWN", "allocation", a.id,
            f"Offer withdrawn: {d.reference}", reason)  # fmt: skip
    db.flush()
    return allocation_dict(db, a)


def expire_offers(db: Session, now: datetime | None = None) -> int:
    """Idempotent: only OFFERED rows are touched, under SKIP LOCKED, so concurrent runs never double-release."""
    now = now or _now()
    due = db.scalars(select(Allocation).join(Donation, Donation.id == Allocation.donation_id)
                     .where(Allocation.status == "OFFERED",
                            (Allocation.expires_at <= now) | (Donation.available_until <= now))
                     .with_for_update(of=Allocation, skip_locked=True)).all()  # fmt: skip
    for a in due:
        d = _release(db, a, "EXPIRED", None, "Offer expired without an NGO decision.", admin=False)
        _notify(db, org_managers(db, a.recipient_organization_id) | active_admins(db), "ALLOCATION_EXPIRED",
                "allocation", a.id, f"Offer expired: {d.reference}", "The offer expired without a decision.")  # fmt: skip
    db.flush()
    return len(due)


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
        "expires_at": _iso(a.expires_at), "food_category_code": a.food_category_code,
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
        "offers_expired": count(Allocation, Allocation.status == "EXPIRED"),
        "offers_withdrawn": count(Allocation, Allocation.status == "WITHDRAWN"),
        "accepted_allocations": count(Allocation, Allocation.status == "ACCEPTED"),
        "connections_by_status": {s: coord.get(s, 0) for s in COORDINATION_STATUSES},
    }  # fmt: skip
