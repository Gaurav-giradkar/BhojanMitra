"""Admin resolution of LEGACY_UNRESOLVED allocation provenance. Never guesses item associations."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.allocations.models import Allocation, AllocationEvent, AllocationItemReservation
from app.modules.allocations.schemas import AllocationItemIn
from app.modules.allocations.service import (
    RESERVING,
    ZERO,
    _check_unit,
    _conflict,
    _invalid,
    _q,
    allocation_dict,
    item_availability,
    item_reserved,
    legacy_held,
)
from app.modules.audit.models import record_audit
from app.modules.auth.service import Principal
from app.modules.donations import service as donations
from app.modules.donations.models import DonationItem
from app.modules.logistics.models import PickupTask, ReceiptItem

_RECEIPT_FIELDS = ("presented_quantity", "accepted_quantity", "rejected_quantity", "unaccounted_quantity")


def _receipt_rows(db: Session, aid: uuid.UUID, lock: bool = False) -> list[tuple[ReceiptItem, DonationItem]]:
    q = (select(ReceiptItem, DonationItem).join(PickupTask, PickupTask.id == ReceiptItem.task_id)
         .join(DonationItem, DonationItem.id == ReceiptItem.donation_item_id)
         .where(PickupTask.allocation_id == aid).order_by(ReceiptItem.id))  # fmt: skip
    if lock:
        q = q.with_for_update(of=ReceiptItem)
    return [(r, i) for r, i in db.execute(q).all()]


def _receipt_dict(r: ReceiptItem, i: DonationItem) -> dict[str, Any]:
    return {"receipt_item_id": str(r.id), "donation_item_id": str(i.id), "food_description": i.food_description,
            "food_category_code": i.food_category_code, "unit_code": i.unit_code,
            **{k: (_q(getattr(r, k)) if getattr(r, k) is not None else None) for k in _RECEIPT_FIELDS}}  # fmt: skip


def count_unresolved(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Allocation)
                     .where(Allocation.provenance_status == "LEGACY_UNRESOLVED")) or 0  # fmt: skip


def list_unresolved(db: Session, page: int = 1, page_size: int = 50) -> list[dict[str, Any]]:
    out = []
    rows = db.scalars(select(Allocation).where(Allocation.provenance_status == "LEGACY_UNRESOLVED")
                      .order_by(Allocation.created_at, Allocation.id).offset((page - 1) * page_size).limit(page_size))  # fmt: skip
    for a in rows:
        d = donations._get(db, a.donation_id, None)
        task = db.scalar(select(PickupTask).where(PickupTask.allocation_id == a.id))
        bucket = [x for x in item_availability(db, d)
                  if x["food_category_code"] == a.food_category_code and x["unit_code"] == a.unit_code]  # fmt: skip
        out.append({**allocation_dict(db, a), "task_status": task.status if task else None,
                    "receipt_lines": [_receipt_dict(r, i) for r, i in _receipt_rows(db, a.id)],
                    "bucket_items": bucket})  # fmt: skip
    return out


def _validate_items(db: Session, a: Allocation, body: list[AllocationItemIn]) -> list[tuple[DonationItem, Any]]:
    ids = [x.donation_item_id for x in body]
    if len(set(ids)) != len(ids):
        raise _invalid("items", "Each donation item may be selected only once.")
    found = {it.id: it for it in db.scalars(select(DonationItem).where(DonationItem.donation_id == a.donation_id)
                                            .order_by(DonationItem.id).with_for_update())}  # fmt: skip
    sel, total = [], ZERO
    for n, x in enumerate(body):
        it, f = found.get(x.donation_item_id), f"items.{n}.donation_item_id"
        if it is None:
            raise _invalid(f, "This item does not belong to the allocation's donation.")
        if it.food_category_code != a.food_category_code:
            raise _invalid(f, f"Item category {it.food_category_code} does not match {a.food_category_code}.")
        if it.unit_code != a.unit_code:
            raise _invalid(f, f"Item unit {it.unit_code} does not match the allocation unit {a.unit_code}.")
        _check_unit(db, it.unit_code, x.quantity_value, f"items.{n}.quantity_value")
        if x.quantity_value > it.quantity_value:
            raise _invalid(f"items.{n}.quantity_value", f"Exceeds the item's original {_q(it.quantity_value)} {it.unit_code}.")
        sel.append((it, x.quantity_value))
        total += x.quantity_value
    if total != a.quantity_value:
        raise _invalid("items", f"Item quantities total {_q(total)} but the allocation quantity is {_q(a.quantity_value)}; "
                                "they must match exactly.")  # fmt: skip
    return sel


def _check_availability(db: Session, a: Allocation, d, sel) -> None:  # type: ignore[no-untyped-def]
    """An active legacy hold may only become item reservations that fit beside verified ones and other legacy holds."""
    reserved = item_reserved(db, [it.id for it, _ in sel])
    for it, q in sel:
        free = it.quantity_value - reserved.get(it.id, ZERO)
        if q > free:
            raise _conflict("ITEM_SUPPLY_EXCEEDED", f"Only {_q(max(free, ZERO))} {it.unit_code} of '{it.food_description}' "
                                                    "is free of verified reservations.")  # fmt: skip
    bucket = [it for it in d.items if it.food_category_code == a.food_category_code and it.unit_code == a.unit_code]
    all_reserved = item_reserved(db, [it.id for it in bucket])
    free_after = sum((it.quantity_value - all_reserved.get(it.id, ZERO) for it in bucket), ZERO) - a.quantity_value
    others = legacy_held(db, d).get((a.food_category_code, a.unit_code), ZERO) - a.quantity_value
    if free_after < others:
        raise _conflict("LEGACY_HOLD_CONFLICT", "This breakdown would leave less than the other unresolved historical "
                                                "allocations still hold in this category and unit.")  # fmt: skip


def _check_receipts(rows: list[tuple[ReceiptItem, DonationItem]], sel) -> None:  # type: ignore[no-untyped-def]
    want = {it.id: q for it, q in sel}
    bad = []
    for r, i in rows:
        if r.reservation_id is not None:
            bad.append(f"receipt line {r.id} is already linked to a reservation")
        elif i.id not in want:
            bad.append(f"receipt line {r.id} records '{i.food_description}', which is not in the proposed breakdown")
        elif r.presented_quantity > want[i.id]:
            bad.append(f"receipt line {r.id} presented {_q(r.presented_quantity)} {i.unit_code} of "
                       f"'{i.food_description}', more than the proposed {_q(want[i.id])}")  # fmt: skip
    if bad:
        raise AppError("RECEIPT_PROVENANCE_CONFLICT",
                       "Existing receipt records do not fit this breakdown. The allocation stays unresolved and "
                       "requires manual investigation.", 409, [{"field": "items", "reason": b} for b in bad])  # fmt: skip


def resolve(db: Session, admin: Principal, aid: uuid.UUID, items: list[AllocationItemIn], reason: str) -> dict[str, Any]:
    # Lock order allocation → donation → items matches withdraw/expiry; authorize never locks legacy allocations.
    a = db.scalars(select(Allocation).where(Allocation.id == aid).with_for_update()).first()
    if a is None:
        raise AppError("RESOURCE_NOT_FOUND", "Allocation not found.", 404)
    mine = {m.organization_id for m in admin.memberships if m.status == "ACTIVE"}
    if mine & {a.donor_organization_id, a.recipient_organization_id}:
        raise AppError("CONFLICT_OF_INTEREST", "Admins cannot act on allocations involving their own organization.", 403)
    if a.provenance_status != "LEGACY_UNRESOLVED":
        raise _conflict("PROVENANCE_ALREADY_VERIFIED", "This allocation already has verified item-level reservations.")
    d = donations._get(db, a.donation_id, None, lock=True)
    sel = _validate_items(db, a, items)
    if a.status in RESERVING:
        _check_availability(db, a, d, sel)
    receipts = _receipt_rows(db, a.id, lock=True)
    _check_receipts(receipts, sel)
    # All validations passed: persist reservations, link receipt lines, then flip provenance.
    rows = [AllocationItemReservation(allocation_id=a.id, donation_id=a.donation_id, donation_item_id=it.id, quantity_value=q)
            for it, q in sel]  # fmt: skip
    db.add_all(rows)
    db.flush()
    by_item = {r.donation_item_id: r for r in rows}
    links = []
    for r, i in receipts:
        r.reservation_id = by_item[i.id].id
        links.append({"receipt_item_id": str(r.id), "reservation_id": str(r.reservation_id)})
    a.provenance_status = "VERIFIED"
    db.flush()
    before = {"provenance_status": "LEGACY_UNRESOLVED", "allocation_status": a.status, "reserved_items": [],
              "receipt_lines": [{"receipt_item_id": str(r.id), "reservation_id": None} for r, _ in receipts]}
    after = {"provenance_status": "VERIFIED", "allocation_status": a.status, "quantity": _q(a.quantity_value),
             "items": [{"donation_item_id": str(it.id), "reservation_id": str(by_item[it.id].id), "quantity": _q(q)}
                       for it, q in sel],
             "receipt_links": links}  # fmt: skip
    db.add(AllocationEvent(allocation_id=a.id, event_type="PROVENANCE_RESOLVED", actor_user_id=admin.user.id,
                           actor_type="ADMIN", reason=reason, data={"before": before, "after": after}))  # fmt: skip
    record_audit(db, action="ALLOCATION_PROVENANCE_RESOLVED", entity_type="allocation", entity_id=a.id,
                 actor_user_id=admin.user.id, actor_type="ADMIN", before=before, after=after, reason=reason)
    return allocation_dict(db, a)
