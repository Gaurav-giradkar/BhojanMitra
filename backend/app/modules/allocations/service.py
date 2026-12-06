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
    AllocationItemReservation,
    DonorNgoConnection,
    FoodCategoryCompatibility,
    NgoFoodRequest,
    ReceivingCapacityWindow,
)
from app.modules.allocations.schemas import AllocationIn, RequestIn, WindowIn
from app.modules.audit.models import record_audit
from app.modules.auth.service import Principal
from app.modules.donations import service as donations
from app.modules.donations.models import Donation, DonationItem, FoodCategory, MeasurementUnit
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


def decimal_places_of(qty: Decimal) -> int:
    """Significant fractional digits (trailing zeros ignored); never rounds."""
    exp = qty.normalize().as_tuple().exponent
    return max(0, -exp)  # type: ignore[operator]


def _check_unit(db: Session, code: str, qty: Decimal, field: str, *, allow_zero: bool = False) -> MeasurementUnit:
    """Validates a quantity against the unit's configured decimal_places without rounding or truncating."""
    unit = db.get(MeasurementUnit, code)
    if unit is None or not unit.is_active:
        raise _invalid("unit_code", "Unknown or inactive measurement unit.")
    if not isinstance(qty, Decimal) or not qty.is_finite():
        raise _invalid(field, "Quantity must be a finite decimal number.")
    if qty < 0 or (qty == 0 and not allow_zero):
        raise _invalid(field, "Quantity must be greater than zero." if not allow_zero else "Quantity cannot be negative.")
    if decimal_places_of(qty) > unit.decimal_places:
        whole = "whole numbers only" if unit.decimal_places == 0 else f"at most {unit.decimal_places} decimal places"
        raise _invalid(field, f"{unit.display_name} ({unit.code}) allows {whole}; {qty} is not accepted and is never rounded.")
    return unit


def _sum(db: Session, col, *where) -> Decimal:  # type: ignore[no-untyped-def]
    return db.scalar(select(func.coalesce(func.sum(Allocation.quantity_value), 0)).where(col, *where)) or ZERO


def _reserved(db: Session, col, value) -> Decimal:  # type: ignore[no-untyped-def]
    return _sum(db, col == value, Allocation.status.in_(RESERVING))


def request_shortfall(db: Session, rid: uuid.UUID) -> Decimal:
    """Accepted-but-not-received quantity of a request's completed deliveries (allocated minus accepted at receipt).

    Rejected or unaccounted food must never count towards fulfilling the NGO's demand.
    """
    from app.modules.logistics.models import PickupTask, ReceiptItem  # local import avoids a module cycle

    accepted_at_receipt = (select(func.coalesce(func.sum(ReceiptItem.accepted_quantity), 0))
                           .where(ReceiptItem.task_id == PickupTask.id).correlate(PickupTask).scalar_subquery())  # fmt: skip
    gap = db.scalar(select(func.coalesce(func.sum(Allocation.quantity_value - accepted_at_receipt), 0))
                    .join(PickupTask, PickupTask.allocation_id == Allocation.id)
                    .where(Allocation.request_id == rid, Allocation.status == "ACCEPTED",
                           PickupTask.status == "RECEIVED"))  # fmt: skip
    return max(gap or ZERO, ZERO)


def request_committed(db: Session, rid: uuid.UUID) -> Decimal:
    """Offered + accepted quantity still counting towards a request, net of receipt shortfalls."""
    return _reserved(db, Allocation.request_id, rid) - request_shortfall(db, rid)


def reconcile_request_after_receipt(db: Session, p: Principal, rid: uuid.UUID) -> None:
    """Reopens a FULFILLED request when a receipt shortfall means its demand is no longer met."""
    r = db.scalars(select(NgoFoodRequest).where(NgoFoodRequest.id == rid).with_for_update()).one()
    short = request_shortfall(db, rid)
    if short <= 0 or r.status != "FULFILLED":
        return
    accepted = _sum(db, Allocation.request_id == rid, Allocation.status == "ACCEPTED") - short
    if accepted >= r.quantity_value:
        return
    other_open = db.scalar(select(func.count()).select_from(NgoFoodRequest).where(
        NgoFoodRequest.recipient_organization_id == r.recipient_organization_id, NgoFoodRequest.status == "OPEN",
        NgoFoodRequest.food_category_code == r.food_category_code, NgoFoodRequest.unit_code == r.unit_code))  # fmt: skip
    note = f"Receipt shortfall of {_q(short)} {r.unit_code}; demand is not fully met."
    if other_open:  # one open request per bucket: keep FULFILLED but make the shortfall explicit
        r.status_reason = note + " Another open request already covers this category and unit."
        action = "NGO_REQUEST_SHORTFALL_RECORDED"
    else:
        try:
            with db.begin_nested():  # a concurrently created OPEN request for the bucket wins the partial unique index
                r.status, r.status_reason = "OPEN", note + " Reopened automatically."
                db.flush()
            action = "NGO_REQUEST_REOPENED"
        except IntegrityError:
            db.refresh(r)
            r.status_reason = note + " Another open request already covers this category and unit."
            action = "NGO_REQUEST_SHORTFALL_RECORDED"
    record_audit(db, action=action, entity_type="ngo_food_request", entity_id=r.id, actor_user_id=p.user.id,
                 actor_type="USER", before={"status": "FULFILLED"},
                 after={"status": r.status, "shortfall_quantity": _q(short)}, reason=note)  # fmt: skip
    _notify(db, org_managers(db, r.recipient_organization_id), "REQUEST_SHORTFALL", "ngo_food_request", r.id,
            "Request not fully met after receipt", r.status_reason)  # fmt: skip
    db.flush()


# ---------- item-level reservations ----------


def item_reserved(db: Session, item_ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """Active (OFFERED/ACCEPTED) reserved quantity per donation item; released allocations never count."""
    if not item_ids:
        return {}
    rows = db.execute(select(AllocationItemReservation.donation_item_id, func.sum(AllocationItemReservation.quantity_value))
                      .join(Allocation, Allocation.id == AllocationItemReservation.allocation_id)
                      .where(AllocationItemReservation.donation_item_id.in_(item_ids), Allocation.status.in_(RESERVING))
                      .group_by(AllocationItemReservation.donation_item_id)).all()  # fmt: skip
    return {iid: qty for iid, qty in rows}


def legacy_held(db: Session, d: Donation) -> dict[tuple[str, str], Decimal]:
    """Active legacy allocations without proven items: they still hold supply at bucket level."""
    rows = db.execute(select(Allocation.food_category_code, Allocation.unit_code, func.sum(Allocation.quantity_value))
                      .where(Allocation.donation_id == d.id, Allocation.status.in_(RESERVING),
                             Allocation.provenance_status == "LEGACY_UNRESOLVED")
                      .group_by(Allocation.food_category_code, Allocation.unit_code)).all()  # fmt: skip
    return {(c, u): q for c, u, q in rows}


def item_availability(db: Session, d: Donation) -> list[dict[str, Any]]:
    """Per item: original quantity minus active verified reservations.

    allocatable_quantity additionally caps each item at its bucket's remainder after unresolved legacy holds,
    which are never attributed to a specific item.
    """
    reserved = item_reserved(db, [it.id for it in d.items])
    bucket_free = bucket_remaining(db, d)
    return [{"donation_item_id": str(it.id), "position": it.position, "food_category_code": it.food_category_code,
             "food_description": it.food_description, "unit_code": it.unit_code,
             "quantity_value": _q(it.quantity_value), "reserved_quantity": _q(reserved.get(it.id, ZERO)),
             "available_quantity": _q(max(it.quantity_value - reserved.get(it.id, ZERO), ZERO)),
             "allocatable_quantity": _q(max(min(it.quantity_value - reserved.get(it.id, ZERO),
                                                bucket_free.get((it.food_category_code, it.unit_code), ZERO)), ZERO)),
             "declared_use_by_at": _iso(it.declared_use_by_at)} for it in d.items]  # fmt: skip


def reserved_items(db: Session, allocation_id: uuid.UUID) -> list[tuple[AllocationItemReservation, DonationItem]]:
    rows = db.execute(select(AllocationItemReservation, DonationItem)
                      .join(DonationItem, DonationItem.id == AllocationItemReservation.donation_item_id)
                      .where(AllocationItemReservation.allocation_id == allocation_id)
                      .order_by(DonationItem.position, DonationItem.id)).all()  # fmt: skip
    return [(r, i) for r, i in rows]


def require_verified_provenance(a: Allocation) -> None:
    if a.provenance_status != "VERIFIED":
        raise _conflict("PROVENANCE_UNRESOLVED",
                        "This historical allocation has no verified item-level reservation; it cannot enter pickup, "
                        "handover or receipt processing until an administrator resolves it.")  # fmt: skip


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
    short = request_shortfall(db, r.id)
    reserved = _reserved(db, Allocation.request_id, r.id) - short
    accepted = _sum(db, Allocation.request_id == r.id, Allocation.status == "ACCEPTED")
    return {
        "id": str(r.id), "recipient_organization_id": str(r.recipient_organization_id),
        "recipient_organization_name": org_name, "food_category_code": r.food_category_code,
        "quantity_value": _q(r.quantity_value), "unit_code": r.unit_code, "required_by": _iso(r.required_by),
        "notes": r.notes, "status": r.status, "status_reason": r.status_reason,
        "offered_or_accepted_quantity": _q(reserved), "accepted_quantity": _q(accepted),
        "received_shortfall_quantity": _q(short),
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


# ---------- admin: category compatibility (explicit, directional pairs) ----------


def compat_dict(c: FoodCategoryCompatibility) -> dict[str, Any]:
    return {"id": str(c.id), "donation_category_code": c.donation_category_code,
            "request_category_code": c.request_category_code, "is_active": c.is_active,
            "policy_reference": c.policy_reference, "updated_at": _iso(c.updated_at)}  # fmt: skip


def list_compat(db: Session) -> list[dict[str, Any]]:
    rows = db.scalars(select(FoodCategoryCompatibility).order_by(FoodCategoryCompatibility.donation_category_code,
                                                                 FoodCategoryCompatibility.request_category_code))  # fmt: skip
    return [compat_dict(c) for c in rows]


def create_compat(db: Session, admin: Principal, donation_cat: str, request_cat: str, policy_reference: str) -> dict:
    if donation_cat == request_cat:
        raise _invalid("request_category_code", "Same-category matching is always allowed and needs no pair.")
    for field, code in (("donation_category_code", donation_cat), ("request_category_code", request_cat)):
        cat = db.get(FoodCategory, code)
        if cat is None or not cat.is_active:
            raise _invalid(field, "Unknown or inactive food category.")
    exists = db.scalar(select(FoodCategoryCompatibility).where(
        FoodCategoryCompatibility.donation_category_code == donation_cat,
        FoodCategoryCompatibility.request_category_code == request_cat).with_for_update())  # fmt: skip
    if exists is not None:
        raise _conflict("COMPATIBILITY_EXISTS", "This pair already exists; activate or deactivate it instead.")
    c = FoodCategoryCompatibility(donation_category_code=donation_cat, request_category_code=request_cat,
                                  policy_reference=policy_reference)  # fmt: skip
    try:
        with db.begin_nested():  # a concurrent create of the same pair hits the unique index
            db.add(c)
            db.flush()
    except IntegrityError:
        raise _conflict("COMPATIBILITY_EXISTS", "This pair already exists; activate or deactivate it instead.") from None
    record_audit(db, action="CATEGORY_COMPATIBILITY_CREATED", entity_type="food_category_compatibility", entity_id=c.id,
                 actor_user_id=admin.user.id, actor_type="ADMIN", after=compat_dict(c), reason=policy_reference)  # fmt: skip
    return compat_dict(c)


def set_compat_active(db: Session, admin: Principal, cid: uuid.UUID, active: bool, reason: str) -> dict:
    c = db.scalars(select(FoodCategoryCompatibility).where(FoodCategoryCompatibility.id == cid).with_for_update()).first()
    if c is None:
        raise AppError("RESOURCE_NOT_FOUND", "Compatibility pair not found.", 404)
    if c.is_active == active:
        raise _conflict("INVALID_STATE_TRANSITION", f"The pair is already {'active' if active else 'inactive'}.")
    before, c.is_active = c.is_active, active
    db.flush()
    record_audit(db, action="CATEGORY_COMPATIBILITY_" + ("ACTIVATED" if active else "DEACTIVATED"),
                 entity_type="food_category_compatibility", entity_id=c.id, actor_user_id=admin.user.id,
                 actor_type="ADMIN", before={"is_active": before}, after={"is_active": active}, reason=reason)  # fmt: skip
    return compat_dict(c)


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
        "items": item_availability(db, d),
        "legacy_unresolved_by_category": [{"food_category_code": c, "unit_code": u, "quantity": _q(q)}
                                          for (c, u), q in sorted(legacy_held(db, d).items()) if q > 0],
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


def _selected_items(db: Session, d: Donation, r: NgoFoodRequest, body: AllocationIn) -> list[tuple[DonationItem, Decimal]] | None:
    """Validates client-chosen items (ownership, unit, duplicates) under row locks; never trusts them blindly."""
    if body.items is None:
        return None
    ids = [x.donation_item_id for x in body.items]
    if len(set(ids)) != len(ids):
        raise _invalid("items", "Each donation item may be selected only once.")
    found = {it.id: it for it in db.scalars(select(DonationItem).where(DonationItem.id.in_(ids))
                                            .order_by(DonationItem.id).with_for_update())}  # fmt: skip
    out = []
    for n, x in enumerate(body.items):
        it = found.get(x.donation_item_id)
        if it is None or it.donation_id != d.id:
            raise _invalid(f"items.{n}.donation_item_id", "This item does not belong to the selected donation.")
        if it.unit_code != r.unit_code:
            raise _invalid(f"items.{n}.donation_item_id", f"Item unit {it.unit_code} does not match the request unit {r.unit_code}.")
        out.append((it, x.quantity_value))
    if len({it.food_category_code for it, _ in out}) > 1:
        raise _invalid("items", "All selected items must share one food category.")
    return out


def _default_items(db: Session, d: Donation, cat: str, unit: str, qty: Decimal) -> list[tuple[DonationItem, Decimal]]:
    """Only an unambiguous single-item bucket may be reserved without an explicit selection."""
    bucket = [it for it in d.items if it.food_category_code == cat and it.unit_code == unit]
    if len(bucket) != 1:
        raise _invalid("items", "This donation has several items in that category and unit; "
                                "choose the exact items and quantities to reserve.")  # fmt: skip
    db.scalars(select(DonationItem).where(DonationItem.id == bucket[0].id).with_for_update()).one()
    return [(bucket[0], qty)]


def _check_item_reservations(db: Session, d: Donation, sel: list[tuple[DonationItem, Decimal]], cat: str,
                             qty: Decimal) -> None:  # fmt: skip
    total = ZERO
    for n, (it, q) in enumerate(sel):
        if it.food_category_code != cat:
            raise _invalid(f"items.{n}.donation_item_id", f"Item category {it.food_category_code} does not match {cat}.")
        _check_unit(db, it.unit_code, q, f"items.{n}.quantity_value")
        total += q
    if total != qty:
        raise _invalid("items", f"Item quantities total {_q(total)} but the allocation quantity is {_q(qty)}; they must match exactly.")
    reserved = item_reserved(db, [it.id for it, _ in sel])
    for it, q in sel:
        free = it.quantity_value - reserved.get(it.id, ZERO)
        if q > free:
            raise _conflict("ITEM_SUPPLY_EXCEEDED",
                            f"Only {_q(max(free, ZERO))} {it.unit_code} of '{it.food_description}' is still unreserved.")  # fmt: skip
    # Unresolved legacy holds are bucket-level: they consume aggregate quantity of every item in the bucket.
    unit = sel[0][0].unit_code
    held = legacy_held(db, d).get((cat, unit), ZERO)
    bucket = [it for it in d.items if it.food_category_code == cat and it.unit_code == unit]
    all_reserved = item_reserved(db, [it.id for it in bucket])
    verified_free = sum((it.quantity_value - all_reserved.get(it.id, ZERO) for it in bucket), ZERO)
    if qty > verified_free - held:
        raise _conflict("LEGACY_HOLD_CONFLICT",
                        f"Only {_q(max(verified_free - held, ZERO))} {unit} can be reserved: unresolved historical "
                        f"allocations still hold {_q(held)} {unit} of this category.")  # fmt: skip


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
    selected = _selected_items(db, d, r, body)
    hint = body.donation_category_code or (selected[0][0].food_category_code if selected else None)
    cat = _pick_bucket(db, d, r, hint)
    _check_unit(db, r.unit_code, qty, "quantity_value")
    if qty > bucket_remaining(db, d).get((cat, r.unit_code), ZERO):
        held = legacy_held(db, d).get((cat, r.unit_code), ZERO)
        extra = f" Unresolved historical allocations hold {_q(held)} {r.unit_code} of it." if held > 0 else ""
        raise _conflict("SUPPLY_EXCEEDED", "The quantity exceeds what is left of this donation in that category and unit."
                        + extra)  # fmt: skip
    if selected is None:
        selected = _default_items(db, d, cat, r.unit_code, qty)
    _check_item_reservations(db, d, selected, cat, qty)
    if qty > r.quantity_value - request_committed(db, r.id):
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
                   expires_at=expires, provenance_status="VERIFIED")  # fmt: skip
    db.add(a)
    db.flush()
    for it, q in selected:
        db.add(AllocationItemReservation(allocation_id=a.id, donation_id=d.id, donation_item_id=it.id, quantity_value=q))
    db.flush()
    _log(db, a, "OFFERED", admin, body.reason,
         {"quantity": _q(qty), "unit_code": a.unit_code, "food_category_code": cat,
          "items": [{"donation_item_id": str(it.id), "quantity": _q(q)} for it, q in selected]}, admin=True)  # fmt: skip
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
    require_verified_provenance(a)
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
    if _sum(db, Allocation.request_id == r.id, Allocation.status == "ACCEPTED") - request_shortfall(db, r.id) >= r.quantity_value:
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
    reserved = reserved_items(db, a.id)
    return {
        "id": str(a.id), "status": a.status, "quantity_value": _q(a.quantity_value), "unit_code": a.unit_code,
        "donation": {"id": str(d.id), "reference": d.reference, "status": d.status,  # type: ignore[union-attr]
                     "food_description": d.items[0].food_description if d.items else None,  # type: ignore[union-attr]
                     "items": [{"id": str(i.id), "food_category_code": i.food_category_code, "food_description": i.food_description,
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
        "provenance_status": a.provenance_status, "reservation_active": a.status in RESERVING,
        "reserved_items": [{"donation_item_id": str(i.id), "food_category_code": i.food_category_code,
                            "food_description": i.food_description, "unit_code": i.unit_code,
                            "quantity_value": _q(rv.quantity_value), "declared_use_by_at": _iso(i.declared_use_by_at)}
                           for rv, i in reserved],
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
