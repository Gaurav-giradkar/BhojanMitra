import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.allocations.models import Allocation, AllocationItemReservation, DonorNgoConnection
from app.modules.allocations.service import (
    _check_unit,
    _conflict,
    _invalid,
    _iso,
    _notify,
    _now,
    _q,
    reconcile_request_after_receipt,
    require_verified_provenance,
    reserved_items,
)
from app.modules.audit.models import record_audit
from app.modules.auth.service import Principal
from app.modules.donations.models import Donation, DonationItem
from app.modules.logistics.models import (
    Distribution,
    DistributionItem,
    HandoverOtp,
    Incident,
    InventoryLot,
    InventoryMovement,
    PickupTask,
    ReceiptItem,
    TaskEvent,
)
from app.modules.notifications.models import active_admins, org_managers
from app.modules.organizations.models import Organization
from app.modules.users.models import User
from app.modules.volunteers.models import VolunteerProfile

ZERO = Decimal(0)
OTP_TTL = timedelta(minutes=30)
PROGRESS = {"ACCEPTED": "PICKED_UP", "PICKED_UP": "IN_TRANSIT", "IN_TRANSIT": "DELIVERED"}
QUARANTINE_TYPES = ("FOOD_QUALITY", "SPOILAGE")


def requires_quarantine(incident_type: str, severity: str) -> bool:
    """Existing rule: a critical food-quality or spoilage incident on a lot quarantines it."""
    return incident_type in QUARANTINE_TYPES and severity == "CRITICAL"


def _ev(db: Session, t: PickupTask, kind: str, p: Principal | None, to: str | None = None, note: str | None = None,
        data: dict | None = None, admin: bool = False) -> None:  # fmt: skip
    actor = "SYSTEM" if p is None else ("ADMIN" if admin else "USER")
    db.add(TaskEvent(task_id=t.id, event_type=kind, from_status=t.status if to else None, to_status=to,
                     actor_user_id=p.user.id if p else None, actor_type=actor, note=note, data=data))  # fmt: skip
    record_audit(db, action=f"TASK_{kind}", entity_type="pickup_task", entity_id=t.id, actor_user_id=p.user.id if p else None,
                 actor_type=actor, after={"status": to or t.status, **(data or {})}, reason=note)  # fmt: skip
    if to:
        t.status = to


def _404(what: str) -> AppError:
    return AppError("RESOURCE_NOT_FOUND", f"{what} not found.", 404)


# ---------- volunteers ----------


def profile_dict(v: VolunteerProfile, u: User | None = None) -> dict[str, Any]:
    return {"id": str(v.id), "user_id": str(v.user_id), "display_name": u.display_name if u else None,
            "verification_status": v.verification_status, "availability_status": v.availability_status,
            "service_area": v.service_area, "vehicle_type": v.vehicle_type, "vehicle_capacity": v.vehicle_capacity,
            "availability_notes": v.availability_notes, "emergency_contact": v.emergency_contact}  # fmt: skip


def upsert_profile(db: Session, p: Principal, body: dict) -> dict[str, Any]:
    v = db.scalars(select(VolunteerProfile).where(VolunteerProfile.user_id == p.user.id).with_for_update()).first()
    if v is None:
        v = VolunteerProfile(user_id=p.user.id)
        db.add(v)
    for k, val in body.items():
        setattr(v, k, val)
    db.flush()
    record_audit(db, action="VOLUNTEER_PROFILE_SAVED", entity_type="volunteer_profile", entity_id=v.id,
                 actor_user_id=p.user.id, actor_type="USER", after=body)  # fmt: skip
    return profile_dict(v, p.user)


def my_profile(db: Session, p: Principal) -> VolunteerProfile:
    v = db.scalars(select(VolunteerProfile).where(VolunteerProfile.user_id == p.user.id)).first()
    if v is None or v.verification_status != "ACTIVE":
        raise AppError("FORBIDDEN", "An active, verified volunteer profile is required.", 403)
    return v


def list_volunteers(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(select(VolunteerProfile, User).join(User, User.id == VolunteerProfile.user_id)
                      .order_by(VolunteerProfile.created_at.desc())).all()  # fmt: skip
    return [profile_dict(v, u) for v, u in rows]


def verify_volunteer(db: Session, admin: Principal, vid: uuid.UUID, decision: str, reason: str) -> dict[str, Any]:
    v = db.scalars(select(VolunteerProfile).where(VolunteerProfile.id == vid).with_for_update()).first()
    if v is None:
        raise _404("Volunteer")
    if v.user_id == admin.user.id:
        raise AppError("CONFLICT_OF_INTEREST", "Admins cannot verify their own volunteer profile.", 403)
    before, v.verification_status = v.verification_status, decision
    record_audit(db, action="VOLUNTEER_VERIFICATION_DECIDED", entity_type="volunteer_profile", entity_id=v.id,
                 actor_user_id=admin.user.id, actor_type="ADMIN", before={"status": before},
                 after={"status": decision}, reason=reason)  # fmt: skip
    _notify(db, {v.user_id}, "VOLUNTEER_VERIFICATION", "volunteer_profile", v.id, f"Volunteer profile {decision.lower()}", reason)
    db.flush()
    return profile_dict(v)


# ---------- tasks ----------


def create_task_for(db: Session, a: Allocation) -> PickupTask:
    """Called inside the acceptance transaction; unique allocation_id prevents duplicates.

    The task carries exactly the allocation's item reservations (read via the allocation), never a category bucket.
    """
    require_verified_provenance(a)
    t = db.scalar(select(PickupTask).where(PickupTask.allocation_id == a.id))
    if t is None:
        t = PickupTask(allocation_id=a.id, donor_organization_id=a.donor_organization_id,
                       recipient_organization_id=a.recipient_organization_id)  # fmt: skip
        db.add(t)
        db.flush()
        _ev(db, t, "CREATED", None, data={"allocation_id": str(a.id)})
        _notify(db, active_admins(db), "TASK_CREATED", "pickup_task", t.id, "New pickup task needs a volunteer",
                "An accepted allocation is ready for volunteer assignment.")  # fmt: skip
    return t


def _items(db: Session, a: Allocation) -> list[tuple[AllocationItemReservation, DonationItem]]:
    """Only the items and quantities reserved by this allocation (empty for unresolved legacy allocations)."""
    return reserved_items(db, a.id)


def _contact(o: Organization) -> dict[str, Any]:
    return {"display_name": o.display_name, "phone": o.phone, "address": ", ".join(
        x for x in (o.address_line1, o.address_line2, o.locality, o.city, o.region, o.postal_code) if x)}  # fmt: skip


def task_dict(db: Session, t: PickupTask) -> dict[str, Any]:
    a = db.get(Allocation, t.allocation_id)
    d = db.get(Donation, a.donation_id)  # type: ignore[union-attr]
    v = db.get(VolunteerProfile, t.volunteer_profile_id) if t.volunteer_profile_id else None
    vu = db.get(User, v.user_id) if v else None
    receipts = {r.donation_item_id: r for r in db.scalars(select(ReceiptItem).where(ReceiptItem.task_id == t.id))}
    pa = d.pickup_address_snapshot  # type: ignore[union-attr]
    return {
        "id": str(t.id), "status": t.status, "allocation_id": str(a.id), "quantity_value": _q(a.quantity_value),  # type: ignore[union-attr]
        "unit_code": a.unit_code, "food_category_code": a.food_category_code,  # type: ignore[union-attr]
        "donation_reference": d.reference, "available_from": _iso(d.available_from), "available_until": _iso(d.available_until),  # type: ignore[union-attr]
        "pickup_address": ", ".join(x for x in (pa.get("line1"), pa.get("line2"), pa.get("locality"), pa.get("city")) if x),
        "pickup_notes": d.donor_notes,  # type: ignore[union-attr]
        "donor": _contact(db.get(Organization, t.donor_organization_id)),  # type: ignore[arg-type]
        "recipient": _contact(db.get(Organization, t.recipient_organization_id)),  # type: ignore[arg-type]
        "volunteer": {"id": str(v.id), "display_name": vu.display_name if vu else None} if v else None,
        "provenance_status": a.provenance_status,  # type: ignore[union-attr]
        "items": [{"donation_item_id": str(i.id), "reservation_id": str(rv.id), "food_description": i.food_description,
                   "quantity_value": _q(rv.quantity_value), "reserved_quantity": _q(rv.quantity_value),
                   "unit_code": i.unit_code, "declared_use_by_at": _iso(i.declared_use_by_at),
                   "receipt": {k: (_q(getattr(r, k)) if getattr(r, k) is not None else None) for k in
                               ("presented_quantity", "accepted_quantity", "rejected_quantity", "unaccounted_quantity")}
                   if (r := receipts.get(i.id)) else None} for rv, i in _items(db, a)],  # type: ignore[arg-type]
        "timeline": [{"event_type": e.event_type, "to_status": e.to_status, "actor_type": e.actor_type, "note": e.note,
                      "created_at": _iso(e.created_at)} for e in db.scalars(select(TaskEvent).where(TaskEvent.task_id == t.id)
                                                                             .order_by(TaskEvent.created_at, TaskEvent.id))],
        "picked_up_at": _iso(t.picked_up_at), "delivered_at": _iso(t.delivered_at), "received_at": _iso(t.received_at),
    }  # fmt: skip


def list_tasks(db: Session, *, org_id: uuid.UUID | None = None, volunteer_id: uuid.UUID | None = None) -> list[dict]:
    q = select(PickupTask).order_by(PickupTask.created_at.desc()).limit(200)
    if org_id:
        q = q.where((PickupTask.recipient_organization_id == org_id) | (PickupTask.donor_organization_id == org_id))
    if volunteer_id:
        q = q.where(PickupTask.volunteer_profile_id == volunteer_id)
    return [task_dict(db, t) for t in db.scalars(q)]


def _lock_task(db: Session, tid: uuid.UUID) -> PickupTask:
    t = db.scalars(select(PickupTask).where(PickupTask.id == tid).with_for_update()).first()
    if t is None:
        raise _404("Task")
    return t


def _verified_allocation(db: Session, t: PickupTask) -> Allocation:
    a = db.get(Allocation, t.allocation_id)
    require_verified_provenance(a)  # type: ignore[arg-type]
    return a  # type: ignore[return-value]


def assign(db: Session, admin: Principal, tid: uuid.UUID, vid: uuid.UUID, reason: str) -> dict[str, Any]:
    t = _lock_task(db, tid)
    if t.status not in ("UNASSIGNED", "ASSIGNED", "ACCEPTED"):
        raise _conflict("INVALID_STATE_TRANSITION", "Volunteers can only be (re)assigned before pickup.")
    mine = {m.organization_id for m in admin.memberships if m.status == "ACTIVE"}
    if mine & {t.donor_organization_id, t.recipient_organization_id}:
        raise AppError("CONFLICT_OF_INTEREST", "Admins cannot assign tasks involving their own organization.", 403)
    _verified_allocation(db, t)
    v = db.scalars(select(VolunteerProfile).where(VolunteerProfile.id == vid).with_for_update()).first()
    if v is None or v.verification_status != "ACTIVE":
        raise _conflict("VOLUNTEER_NOT_ACTIVE", "Only verified, active volunteers can be assigned.")
    if v.availability_status == "UNAVAILABLE":
        raise _conflict("VOLUNTEER_UNAVAILABLE", "This volunteer has marked themselves unavailable.")
    if t.volunteer_profile_id == vid:
        raise _conflict("ALREADY_ASSIGNED", "This volunteer is already assigned to the task.")
    if v.user_id == admin.user.id:
        raise AppError("CONFLICT_OF_INTEREST", "Admins cannot assign tasks to themselves.", 403)
    vol_demo = db.get(User, v.user_id).is_demo  # type: ignore[union-attr]
    if vol_demo != db.get(Organization, t.recipient_organization_id).is_demo:  # type: ignore[union-attr]
        raise _conflict("DEMO_BOUNDARY", "Demo volunteers can only handle demo tasks, and vice versa.")
    previous = t.volunteer_profile_id
    t.volunteer_profile_id = vid
    _ev(db, t, "REASSIGNED" if previous else "ASSIGNED", admin, to="ASSIGNED", note=reason,
        data={"volunteer_profile_id": str(vid), "previous": str(previous) if previous else None}, admin=True)  # fmt: skip
    _notify(db, {v.user_id}, "TASK_ASSIGNED", "pickup_task", t.id, "New pickup task assigned", reason)
    db.flush()
    return task_dict(db, t)


def _volunteer_task(db: Session, p: Principal, tid: uuid.UUID) -> PickupTask:
    v = my_profile(db, p)
    t = _lock_task(db, tid)
    if t.volunteer_profile_id != v.id:
        raise _404("Task")
    return t


def respond(db: Session, p: Principal, tid: uuid.UUID, accept: bool, reason: str | None) -> dict[str, Any]:
    t = _volunteer_task(db, p, tid)
    if t.status != "ASSIGNED":
        raise _conflict("INVALID_STATE_TRANSITION", "Only newly assigned tasks can be accepted or declined.")
    if accept:
        _ev(db, t, "VOLUNTEER_ACCEPTED", p, to="ACCEPTED", note=reason)
    else:
        if not reason:
            raise _invalid("reason", "A reason is required to decline.")
        _ev(db, t, "VOLUNTEER_DECLINED", p, to="UNASSIGNED", note=reason)
        t.volunteer_profile_id = None
        _notify(db, active_admins(db), "TASK_DECLINED", "pickup_task", t.id, "Volunteer declined a task", reason)
    db.flush()
    return task_dict(db, t)


def progress(db: Session, p: Principal, tid: uuid.UUID, to: str, note: str | None) -> dict[str, Any]:
    t = _volunteer_task(db, p, tid)
    if PROGRESS.get(t.status) != to:
        raise _conflict("INVALID_STATE_TRANSITION", f"Cannot move from {t.status} to {to}.")
    _verified_allocation(db, t)
    now = _now()
    if to == "PICKED_UP":
        t.picked_up_at = now
    if to == "DELIVERED":
        t.delivered_at = now
    _ev(db, t, to, p, to=to, note=note)
    _notify(db, org_managers(db, t.recipient_organization_id) | org_managers(db, t.donor_organization_id),
            "TASK_PROGRESS", "pickup_task", t.id, f"Pickup task: {to.replace('_', ' ').lower()}", note or "Status updated.")  # fmt: skip
    db.flush()
    return task_dict(db, t)


# ---------- OTP handover ----------


def _hash(salt: str, code: str) -> str:
    return hashlib.sha256(f"{salt}:{code}".encode()).hexdigest()


def issue_otp(db: Session, p: Principal, org_id: uuid.UUID, tid: uuid.UUID) -> dict[str, Any]:
    t = _lock_task(db, tid)
    if t.recipient_organization_id != org_id:
        raise _404("Task")
    if t.status not in ("ACCEPTED", "PICKED_UP", "IN_TRANSIT", "DELIVERED"):
        raise _conflict("INVALID_STATE_TRANSITION", "A handover code can be issued only for an active delivery.")
    _verified_allocation(db, t)
    now = _now()
    for old in db.scalars(select(HandoverOtp).where(HandoverOtp.task_id == t.id, HandoverOtp.used_at.is_(None),
                                                    HandoverOtp.superseded_at.is_(None))):  # fmt: skip
        old.superseded_at = now
    code, salt = f"{secrets.randbelow(10**6):06d}", secrets.token_hex(16)
    otp = HandoverOtp(task_id=t.id, code_hash=_hash(salt, code), salt=salt, expires_at=now + OTP_TTL, created_by=p.user.id)
    db.add(otp)
    _ev(db, t, "OTP_ISSUED", p, data={"expires_at": _iso(otp.expires_at)})  # never log the code
    db.flush()
    return {"code": code, "expires_at": _iso(otp.expires_at), "max_attempts": 5}


def verify_otp(db: Session, p: Principal, tid: uuid.UUID, code: str, presented: list[dict]) -> dict[str, Any]:
    t = _volunteer_task(db, p, tid)
    if t.status != "DELIVERED":
        raise _conflict("INVALID_STATE_TRANSITION", "Mark the task delivered before verifying the handover code.")
    a = _verified_allocation(db, t)
    otp = db.scalars(select(HandoverOtp).where(HandoverOtp.task_id == t.id, HandoverOtp.used_at.is_(None),
                     HandoverOtp.superseded_at.is_(None)).order_by(HandoverOtp.created_at.desc()).with_for_update()).first()  # fmt: skip
    now = _now()
    if otp is None or otp.expires_at <= now:
        raise _conflict("OTP_EXPIRED", "No valid handover code. Ask the NGO to issue a new one.")
    if otp.attempts >= otp.max_attempts:
        raise _conflict("OTP_LOCKED", "Too many attempts. Ask the NGO to issue a new code.")
    if not hmac.compare_digest(otp.code_hash, _hash(otp.salt, code.strip())):
        otp.attempts += 1
        _ev(db, t, "OTP_FAILED", p, data={"attempts": otp.attempts})
        db.commit()  # persist the attempt count even though the request fails
        raise AppError("OTP_INVALID", f"Incorrect code. {otp.max_attempts - otp.attempts} attempts left.", 422)
    reserved = {i.id: (rv, i) for rv, i in _items(db, a)}
    rows, seen, total = [], set(), ZERO
    for n, row in enumerate(presented):
        iid, qty = uuid.UUID(str(row["donation_item_id"])), Decimal(str(row["presented_quantity"]))
        if iid in seen:
            raise _invalid(f"items.{n}.donation_item_id", "Each item may be listed only once.")
        seen.add(iid)
        if iid not in reserved:
            raise _invalid(f"items.{n}.donation_item_id", "This item is not reserved by this allocation.")
        rv, di = reserved[iid]
        _check_unit(db, di.unit_code, qty, f"items.{n}.presented_quantity")
        if qty > rv.quantity_value:
            raise _invalid(f"items.{n}.presented_quantity",
                           f"Presented {qty} exceeds the reserved {_q(rv.quantity_value)} {di.unit_code} of '{di.food_description}'.")  # fmt: skip
        total += qty
        rows.append(ReceiptItem(task_id=t.id, donation_item_id=iid, reservation_id=rv.id, presented_quantity=qty))
    if total > a.quantity_value:
        raise _invalid("items", "Presented quantity cannot exceed the allocated quantity.")
    db.add_all(rows)
    otp.used_at = now
    _ev(db, t, "HANDOVER_VERIFIED", p, to="HANDOVER_VERIFIED", data={"presented_total": _q(total)})
    _notify(db, org_managers(db, t.recipient_organization_id), "HANDOVER_VERIFIED", "pickup_task", t.id,
            "Handover verified: confirm received quantities", "Record accepted, rejected and unaccounted quantities.")  # fmt: skip
    db.flush()
    return task_dict(db, t)


def confirm_receipt(db: Session, p: Principal, org_id: uuid.UUID, tid: uuid.UUID, rows: list[dict]) -> dict[str, Any]:
    t = _lock_task(db, tid)
    if t.recipient_organization_id != org_id:
        raise _404("Task")
    if t.status != "HANDOVER_VERIFIED":
        raise _conflict("INVALID_STATE_TRANSITION", "Receipt can be confirmed once, after OTP handover verification.")
    a = _verified_allocation(db, t)
    items = {r.donation_item_id: r for r in db.scalars(select(ReceiptItem).where(ReceiptItem.task_id == t.id).with_for_update())}
    given: dict[uuid.UUID, dict] = {}
    for n, row in enumerate(rows):
        iid = uuid.UUID(str(row["donation_item_id"]))
        if iid in given:
            raise _invalid(f"items.{n}.donation_item_id", "Each item may be listed only once.")
        given[iid] = row
    if set(given) != set(items):
        raise _invalid("items", "Confirm every presented item exactly once.")
    reservations = {rv.id: (rv, di) for rv, di in _items(db, a)}
    now, discrepancy = _now(), False
    for iid, r in items.items():
        g = given[iid]
        link = reservations.get(r.reservation_id) if r.reservation_id else None
        if link is None or link[0].donation_item_id != iid or link[0].allocation_id != a.id:
            raise _conflict("PROVENANCE_MISMATCH", "A presented item is not linked to this task's allocation reservation.")
        unit = link[1].unit_code
        acc, rej, una = (Decimal(str(g.get(k) or 0)) for k in ("accepted_quantity", "rejected_quantity", "unaccounted_quantity"))
        for k, v in (("accepted_quantity", acc), ("rejected_quantity", rej), ("unaccounted_quantity", una)):
            _check_unit(db, unit, v, f"items.{k}", allow_zero=True)
        if acc + rej + una != r.presented_quantity:
            raise _invalid("items", "Accepted + rejected + unaccounted must equal the presented quantity.")
        if (rej or una) and not (g.get("discrepancy_reason") or "").strip():
            raise _invalid("discrepancy_reason", "A reason is required for rejected or unaccounted quantity.")
        r.accepted_quantity, r.rejected_quantity, r.unaccounted_quantity = acc, rej, una
        r.discrepancy_reason, r.confirmed_by, r.confirmed_at = g.get("discrepancy_reason"), p.user.id, now
        discrepancy = discrepancy or bool(rej or una)
        if acc > 0:
            di = db.get(DonationItem, iid)
            lot = InventoryLot(organization_id=org_id, receipt_item_id=r.id, food_category_code=di.food_category_code,  # type: ignore[union-attr]
                               food_description=di.food_description, unit_code=di.unit_code,  # type: ignore[union-attr]
                               expires_at=di.declared_use_by_at)  # type: ignore[union-attr]
            db.add(lot)
            db.flush()
            db.add(InventoryMovement(lot_id=lot.id, movement_type="RECEIPT", quantity_delta=acc,
                                     source_key=f"receipt:{r.id}", actor_user_id=p.user.id))  # fmt: skip
    t.received_at = now
    _ev(db, t, "RECEIVED", p, to="RECEIVED")
    if discrepancy:
        db.add(Incident(incident_type="QUANTITY_DISCREPANCY", severity="LOW", organization_id=org_id, task_id=t.id,
                        reported_by=p.user.id, description="Receipt recorded rejected or unaccounted quantity."))  # fmt: skip
    _notify(db, org_managers(db, t.donor_organization_id) | active_admins(db), "RECEIPT_CONFIRMED", "pickup_task", t.id,
            "Food received by NGO", "The NGO confirmed received quantities.")  # fmt: skip
    db.flush()
    reconcile_request_after_receipt(db, p, a.request_id)
    return task_dict(db, t)


# ---------- inventory & distribution ----------


def _balance(db: Session, lot_id: uuid.UUID) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(InventoryMovement.quantity_delta), 0))
                     .where(InventoryMovement.lot_id == lot_id)) or ZERO  # fmt: skip


def _reserved(db: Session, lot_id: uuid.UUID) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(DistributionItem.quantity), 0))
                     .join(Distribution, Distribution.id == DistributionItem.distribution_id)
                     .where(DistributionItem.lot_id == lot_id, Distribution.status == "RESERVED")) or ZERO  # fmt: skip


def lot_dict(db: Session, lot: InventoryLot) -> dict[str, Any]:
    bal, res = _balance(db, lot.id), _reserved(db, lot.id)
    received = db.scalar(select(func.coalesce(func.sum(InventoryMovement.quantity_delta), 0)).where(
        InventoryMovement.lot_id == lot.id, InventoryMovement.movement_type == "RECEIPT")) or ZERO  # fmt: skip
    distributed = -(db.scalar(select(func.coalesce(func.sum(InventoryMovement.quantity_delta), 0)).where(
        InventoryMovement.lot_id == lot.id, InventoryMovement.movement_type == "DISTRIBUTED")) or ZERO)  # fmt: skip
    expired = lot.expires_at is not None and lot.expires_at <= _now()
    return {"id": str(lot.id), "food_category_code": lot.food_category_code, "food_description": lot.food_description,
            "unit_code": lot.unit_code, "expires_at": _iso(lot.expires_at), "status": lot.status, "expired": expired,
            "received_quantity": _q(received), "distributed_quantity": _q(distributed), "balance": _q(bal),
            "reserved": _q(res), "available": _q(max(bal - res, ZERO)),
            "distributable": lot.status == "USABLE" and not expired}  # fmt: skip


def list_lots(db: Session, org_id: uuid.UUID) -> list[dict[str, Any]]:
    lots = db.scalars(select(InventoryLot).where(InventoryLot.organization_id == org_id).order_by(InventoryLot.created_at.desc()))
    return [lot_dict(db, x) for x in lots]


def _lock_lot(db: Session, org_id: uuid.UUID, lot_id: uuid.UUID) -> InventoryLot:
    lot = db.scalars(select(InventoryLot).where(InventoryLot.id == lot_id, InventoryLot.organization_id == org_id)
                     .with_for_update()).first()  # fmt: skip
    if lot is None:
        raise _404("Inventory lot")
    return lot


def dispose(db: Session, p: Principal, org_id: uuid.UUID, lot_id: uuid.UUID, qty: Decimal, reason: str) -> dict:
    lot = _lock_lot(db, org_id, lot_id)
    if qty <= 0 or qty > _balance(db, lot.id) - _reserved(db, lot.id):
        raise _conflict("INSUFFICIENT_STOCK", "Disposal exceeds the unreserved balance.")
    db.add(InventoryMovement(lot_id=lot.id, movement_type="DISPOSED", quantity_delta=-qty, reason=reason,
                             source_key=f"dispose:{uuid.uuid4()}", actor_user_id=p.user.id))  # fmt: skip
    db.flush()
    return lot_dict(db, lot)


def dist_dict(db: Session, d: Distribution) -> dict[str, Any]:
    items = db.execute(select(DistributionItem, InventoryLot).join(InventoryLot, InventoryLot.id == DistributionItem.lot_id)
                       .where(DistributionItem.distribution_id == d.id)).all()  # fmt: skip
    now = _now()
    return {"id": str(d.id), "title": d.title, "status": d.status, "beneficiary_count": d.beneficiary_count,
            "request_id": str(d.request_id) if d.request_id else None, "created_at": _iso(d.created_at),
            "confirmed_at": _iso(d.confirmed_at), "cancel_reason": d.cancel_reason,
            "items": [{"lot_id": str(lot.id), "food_description": lot.food_description, "unit_code": lot.unit_code,
                       "quantity": _q(i.quantity), "lot_status": lot.status, "blocked_reason": lot_block_reason(lot, now)}
                      for i, lot in items]}  # fmt: skip


def create_distribution(db: Session, p: Principal, org_id: uuid.UUID, body: dict) -> dict[str, Any]:
    d = Distribution(organization_id=org_id, title=body["title"], beneficiary_count=body["beneficiary_count"],
                     request_id=body.get("request_id"), created_by=p.user.id)  # fmt: skip
    db.add(d)
    db.flush()
    for row in sorted(body["items"], key=lambda r: str(r["lot_id"])):  # stable lock order
        lot = _lock_lot(db, org_id, uuid.UUID(str(row["lot_id"])))
        qty = Decimal(str(row["quantity"]))
        why = lot_block_reason(lot, _now())
        if why:
            raise AppError("LOT_EXPIRED" if why.startswith("expired") else "LOT_NOT_DISTRIBUTABLE",
                           f"{lot.food_description} is {why}.", 409,
                           [{"field": f"lot:{lot.id}", "reason": f"{lot.food_description}: {why}."}])  # fmt: skip
        _check_unit(db, lot.unit_code, qty, "quantity")
        if qty <= 0 or qty > _balance(db, lot.id) - _reserved(db, lot.id):
            raise _conflict("INSUFFICIENT_STOCK", f"Not enough available {lot.food_description}.")
        db.add(DistributionItem(distribution_id=d.id, lot_id=lot.id, quantity=qty))
    record_audit(db, action="DISTRIBUTION_RESERVED", entity_type="distribution", entity_id=d.id, actor_user_id=p.user.id,
                 actor_type="USER", after={"items": [{k: str(v) for k, v in r.items()} for r in body["items"]]})  # fmt: skip
    db.flush()
    return dist_dict(db, d)


def _lock_dist(db: Session, org_id: uuid.UUID, did: uuid.UUID) -> Distribution:
    d = db.scalars(select(Distribution).where(Distribution.id == did, Distribution.organization_id == org_id)
                   .with_for_update()).first()  # fmt: skip
    if d is None:
        raise _404("Distribution")
    if d.status != "RESERVED":
        raise _conflict("INVALID_STATE_TRANSITION", f"This distribution is already {d.status.lower()}.")
    return d


def _reserved_by_others(db: Session, lot_id: uuid.UUID, did: uuid.UUID) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(DistributionItem.quantity), 0))
                     .join(Distribution, Distribution.id == DistributionItem.distribution_id)
                     .where(DistributionItem.lot_id == lot_id, Distribution.status == "RESERVED",
                            Distribution.id != did)) or ZERO  # fmt: skip


def lot_block_reason(lot: InventoryLot, now) -> str | None:  # type: ignore[no-untyped-def]
    if lot.status == "QUARANTINED":
        return "quarantined"
    if lot.status != "USABLE":
        return "not usable"
    if lot.expires_at is not None and lot.expires_at <= now:
        return f"expired at {_iso(lot.expires_at)}"
    return None


def confirm_distribution(db: Session, p: Principal, org_id: uuid.UUID, did: uuid.UUID) -> dict[str, Any]:
    """Authoritative confirmation: every lot is locked (stable order) and rechecked for state, expiry and stock."""
    d = _lock_dist(db, org_id, did)
    rows = list(db.scalars(select(DistributionItem).where(DistributionItem.distribution_id == d.id)
                           .order_by(DistributionItem.lot_id)))  # fmt: skip
    now, problems, moves = _now(), [], []
    for i in rows:
        lot = _lock_lot(db, org_id, i.lot_id)
        why = lot_block_reason(lot, now)
        if why is None:
            free = _balance(db, lot.id) - _reserved_by_others(db, lot.id, d.id)
            if i.quantity > free:
                why = f"only {_q(max(free, ZERO))} {lot.unit_code} in stock"
        if why:
            problems.append({"field": f"lot:{lot.id}", "reason": f"{lot.food_description}: {why}."})
            continue
        moves.append(InventoryMovement(lot_id=lot.id, movement_type="DISTRIBUTED", quantity_delta=-i.quantity,
                                       source_key=f"distribution:{d.id}", actor_user_id=p.user.id))  # fmt: skip
    if problems:
        code = "LOT_EXPIRED" if all("expired" in x["reason"] for x in problems) else "LOT_NOT_DISTRIBUTABLE"
        raise AppError(code, "This distribution cannot be confirmed: some inventory is expired, quarantined or short.",
                       409, problems)  # fmt: skip
    db.add_all(moves)
    d.status, d.confirmed_at = "CONFIRMED", now
    record_audit(db, action="DISTRIBUTION_CONFIRMED", entity_type="distribution", entity_id=d.id, actor_user_id=p.user.id,
                 actor_type="USER", after={"beneficiary_count": d.beneficiary_count})  # fmt: skip
    db.flush()
    return dist_dict(db, d)


def cancel_distribution(db: Session, p: Principal, org_id: uuid.UUID, did: uuid.UUID, reason: str) -> dict[str, Any]:
    d = _lock_dist(db, org_id, did)
    d.status, d.cancel_reason = "CANCELLED", reason  # releases the reservation; no stock movement
    record_audit(db, action="DISTRIBUTION_CANCELLED", entity_type="distribution", entity_id=d.id, actor_user_id=p.user.id,
                 actor_type="USER", after={"status": "CANCELLED"}, reason=reason)  # fmt: skip
    db.flush()
    return dist_dict(db, d)


def list_distributions(db: Session, org_id: uuid.UUID) -> list[dict[str, Any]]:
    q = select(Distribution).where(Distribution.organization_id == org_id).order_by(Distribution.created_at.desc()).limit(100)
    return [dist_dict(db, d) for d in db.scalars(q)]


# ---------- incidents ----------


def incident_dict(i: Incident) -> dict[str, Any]:
    return {"id": str(i.id), "incident_type": i.incident_type, "severity": i.severity, "status": i.status,
            "description": i.description, "task_id": str(i.task_id) if i.task_id else None,
            "lot_id": str(i.lot_id) if i.lot_id else None, "resolution": i.resolution,
            "created_at": _iso(i.created_at), "resolved_at": _iso(i.resolved_at)}  # fmt: skip


def report_incident(db: Session, p: Principal, org_id: uuid.UUID | None, body: dict) -> dict[str, Any]:
    lot_id, task_id = body.get("lot_id"), body.get("task_id")
    if lot_id and (org_id is None or db.scalar(select(InventoryLot.id).where(InventoryLot.id == lot_id,
                                                                            InventoryLot.organization_id == org_id)) is None):  # fmt: skip
        raise _404("Inventory lot")
    if task_id:
        t = db.get(PickupTask, task_id)
        vol = db.scalar(select(VolunteerProfile.id).where(VolunteerProfile.user_id == p.user.id))
        if t is None or not (org_id in (t.donor_organization_id, t.recipient_organization_id) or t.volunteer_profile_id == vol):
            raise _404("Task")
    quarantine = bool(lot_id) and requires_quarantine(body["incident_type"], body["severity"])
    if quarantine:  # lock the lot before the incident exists so a concurrent release sees it after we commit
        lot = db.scalars(select(InventoryLot).where(InventoryLot.id == lot_id).with_for_update()).one()
    i = Incident(incident_type=body["incident_type"], severity=body["severity"], description=body["description"],
                 organization_id=org_id, task_id=task_id, lot_id=lot_id, reported_by=p.user.id)  # fmt: skip
    db.add(i)
    db.flush()
    if quarantine:
        lot.status = "QUARANTINED"
    record_audit(db, action="INCIDENT_REPORTED", entity_type="incident", entity_id=i.id, actor_user_id=p.user.id,
                 actor_type="USER", after={k: str(v) for k, v in body.items()})  # fmt: skip
    _notify(db, active_admins(db), "INCIDENT_REPORTED", "incident", i.id, f"Incident: {i.incident_type}", i.description[:300])
    return incident_dict(i)


def list_incidents(db: Session, org_id: uuid.UUID | None) -> list[dict[str, Any]]:
    q = select(Incident).order_by(Incident.created_at.desc()).limit(200)
    if org_id:
        q = q.where(Incident.organization_id == org_id)
    return [incident_dict(i) for i in db.scalars(q)]


def update_incident(db: Session, admin: Principal, iid: uuid.UUID, status: str, note: str,
                    release_lot: bool) -> dict[str, Any]:  # fmt: skip
    lot_id = db.scalar(select(Incident.lot_id).where(Incident.id == iid))
    # Lock order: lot, then incident (same as report_incident) so releases and new quarantines serialize per lot.
    lot = db.scalars(select(InventoryLot).where(InventoryLot.id == lot_id).with_for_update()).first() if lot_id else None
    i = db.scalars(select(Incident).where(Incident.id == iid).with_for_update().execution_options(populate_existing=True)).first()
    if i is None:
        raise _404("Incident")
    if i.status == "RESOLVED":
        raise _conflict("INVALID_STATE_TRANSITION", "Resolved incidents are kept as history.")
    if release_lot and status != "RESOLVED":
        raise _invalid("release_lot", "A lot can only be released when resolving an incident.")
    before, i.status = i.status, status
    if status == "RESOLVED":
        i.resolution, i.resolved_by, i.resolved_at = note, admin.user.id, _now()
        if release_lot and lot is not None and lot.status == "QUARANTINED":
            blockers = db.scalars(select(Incident).where(Incident.lot_id == lot.id, Incident.id != i.id,
                                  Incident.status != "RESOLVED", Incident.incident_type.in_(QUARANTINE_TYPES),
                                  Incident.severity == "CRITICAL").order_by(Incident.created_at)).all()  # fmt: skip
            if blockers:
                raise AppError("QUARANTINE_RELEASE_BLOCKED",
                               f"The lot stays quarantined: {len(blockers)} other unresolved incident(s) still require quarantine.",
                               409, [{"field": "incident_id", "reason": f"{b.id} ({b.incident_type}, {b.severity}, {b.status})"}
                                     for b in blockers])  # fmt: skip
            lot.status = "USABLE"
    record_audit(db, action="INCIDENT_UPDATED", entity_type="incident", entity_id=i.id, actor_user_id=admin.user.id,
                 actor_type="ADMIN", before={"status": before}, after={"status": status, "release_lot": release_lot},
                 reason=note)  # fmt: skip
    db.flush()
    return incident_dict(i)


def connection_task(db: Session, c: DonorNgoConnection) -> PickupTask | None:
    return db.scalar(select(PickupTask).where(PickupTask.allocation_id == c.allocation_id))
