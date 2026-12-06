import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from geoalchemy2.functions import ST_X, ST_Y
from geoalchemy2.elements import WKTElement
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.audit.models import record_audit
from app.modules.auth.service import Principal
from app.modules.donations.eligibility import evaluate
from app.modules.donations.models import (
    Donation,
    DonationEvent,
    DonationItem,
    EligibilityPolicy,
    EligibilityReviewEvent,
    EligibilityRuleResult,
    FoodCategory,
    FoodEligibilityCheck,
    MeasurementUnit,
)
from app.modules.donations.schemas import DonationIn, EligibilityInformationIn, ReviewIn
from app.modules.notifications.models import Notification, active_admins, org_managers
from app.modules.organizations.models import Organization
from app.modules.users.models import User

CANCELLABLE = ("DRAFT", "PENDING_ELIGIBILITY", "UNDER_REVIEW", "AVAILABLE")
EXPIRABLE = ("PENDING_ELIGIBILITY", "UNDER_REVIEW", "AVAILABLE")
ACTIVE = (
    "PENDING_ELIGIBILITY", "UNDER_REVIEW", "AVAILABLE", "PARTIALLY_ALLOCATED", "ALLOCATED",
    "PICKUP_IN_PROGRESS", "PARTIALLY_COLLECTED", "COLLECTED", "DELIVERY_IN_PROGRESS",
    "PARTIALLY_DELIVERED", "EXCEPTION",
)  # fmt: skip
IN_TRANSIT = ("PICKUP_IN_PROGRESS", "PARTIALLY_COLLECTED", "COLLECTED", "DELIVERY_IN_PROGRESS", "PARTIALLY_DELIVERED")
RESULT_STATUS = {"PENDING": "PENDING_ELIGIBILITY", "PASS": "AVAILABLE", "REVIEW_REQUIRED": "UNDER_REVIEW", "FAIL": "REJECTED"}
CLOCK_SKEW = timedelta(minutes=5)


def _now() -> datetime:
    return datetime.now(UTC)


def _invalid(field: str, reason: str) -> AppError:
    return AppError("VALIDATION_ERROR", "The request could not be processed.", 422, [{"field": field, "reason": reason}])


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() if v else None


def _event(db: Session, d: Donation, kind: str, actor: Principal | None, *, to: str | None = None,
           reason: str | None = None, data: dict | None = None, admin: bool = False) -> None:  # fmt: skip
    actor_type = "SYSTEM" if actor is None else ("ADMIN" if admin else "USER")
    actor_id = actor.user.id if actor else None
    db.add(DonationEvent(donation_id=d.id, event_type=kind, from_status=d.status if to else None, to_status=to,
                         actor_user_id=actor_id, actor_type=actor_type, reason=reason, data=data))  # fmt: skip
    record_audit(db, action=f"DONATION_{kind}", entity_type="donation", entity_id=d.id, actor_user_id=actor_id,
                 actor_type=actor_type, before={"status": d.status} if to else None,
                 after={"status": to, **(data or {})} if to else data, reason=reason)  # fmt: skip
    if to:
        d.status = to


def _notify(db: Session, users: set[uuid.UUID], d: Donation, kind: str, title: str, message: str) -> None:
    for uid in users:
        db.add(Notification(recipient_user_id=uid, notification_type=kind, title=title[:160], message=message,
                            resource_type="donation", resource_id=d.id))  # fmt: skip


# ---------- reference data and policy ----------


def active_policy(db: Session) -> EligibilityPolicy | None:
    return db.scalars(select(EligibilityPolicy).where(EligibilityPolicy.status == "PUBLISHED")).first()


def policy_dict(p: EligibilityPolicy, full: bool = True) -> dict[str, Any]:
    out = {"id": str(p.id), "version": p.version, "status": p.status, "published_at": _iso(p.published_at),
           "approved_by_name": p.approved_by_name, "approval_reference": p.approval_reference}  # fmt: skip
    if full:
        out |= {"rules": p.rules, "notes": p.notes, "created_at": _iso(p.created_at), "updated_at": _iso(p.updated_at)}
    else:
        out["declarations"] = [
            {"code": r["code"], "text": r["text"], "category_codes": r.get("category_codes") or []}
            for r in p.rules
            if r["type"] == "DECLARATION"
        ]
        out["required_item_fields"] = [
            {"field": r["field"], "category_codes": r.get("category_codes") or []}
            for r in p.rules
            if r["type"] == "REQUIRED_FIELD"
        ]
    return out


def _validate_items(db: Session, items: list) -> None:
    cats = {c.code for c in db.scalars(select(FoodCategory).where(FoodCategory.is_active))}
    units = {u.code: u for u in db.scalars(select(MeasurementUnit).where(MeasurementUnit.is_active))}
    for i, it in enumerate(items):
        if it.food_category_code not in cats:
            raise _invalid(f"items.{i}.food_category_code", "Unknown or inactive food category.")
        unit = units.get(it.unit_code)
        if unit is None:
            raise _invalid(f"items.{i}.unit_code", "Unknown or inactive measurement unit.")
        if -it.quantity_value.as_tuple().exponent > unit.decimal_places:  # type: ignore[operator]
            raise _invalid(f"items.{i}.quantity_value", f"{unit.display_name} allows {unit.decimal_places} decimal places.")
        for f in ("prepared_at", "declared_use_by_at"):
            v = getattr(it, f)
            if v is not None and v.tzinfo is None:
                raise _invalid(f"items.{i}.{f}", "Times must include a timezone.")


def _address_dict(a: Any) -> dict[str, Any]:
    return a.model_dump(mode="json")


def _apply(db: Session, d: Donation, payload: DonationIn) -> None:
    _validate_items(db, payload.items)
    d.pickup_address_snapshot = _address_dict(payload.pickup_address)
    loc = payload.pickup_location
    d.pickup_location = WKTElement(f"POINT({loc.longitude} {loc.latitude})", srid=4326) if loc else None
    d.available_from, d.available_until = payload.available_from, payload.available_until
    d.donor_notes = payload.donor_notes
    d.declarations = {"codes": sorted(set(payload.declaration_codes))}
    for old in list(d.items):
        db.delete(old)
    db.flush()
    d.items = [
        DonationItem(position=i, **it.model_dump(exclude_none=False)) for i, it in enumerate(payload.items)
    ]


# ---------- donor actions ----------


def _get(db: Session, donation_id: uuid.UUID, org_id: uuid.UUID | None, lock: bool = False) -> Donation:
    q = select(Donation).where(Donation.id == donation_id)
    if org_id is not None:
        q = q.where(Donation.donor_organization_id == org_id)
    d = db.scalars(q.with_for_update() if lock else q).first()
    if d is None:
        raise AppError("RESOURCE_NOT_FOUND", "Donation not found.", 404)
    return d


def create(db: Session, p: Principal, org_id: uuid.UUID, payload: DonationIn) -> dict[str, Any]:
    d = Donation(donor_organization_id=org_id, created_by=p.user.id, status="DRAFT")
    db.add(d)
    _apply(db, d, payload)
    db.flush()
    _event(db, d, "DRAFT_CREATED", p, data={"items": len(payload.items)})
    db.flush()
    return detail(db, d.id)


def update(db: Session, p: Principal, org_id: uuid.UUID, donation_id: uuid.UUID, payload: DonationIn) -> dict:
    d = _get(db, donation_id, org_id, lock=True)
    if d.status != "DRAFT":
        raise AppError("INVALID_STATE_TRANSITION", "Only draft donations can be edited.", 409)
    _apply(db, d, payload)
    _event(db, d, "DRAFT_UPDATED", p)
    db.flush()
    return detail(db, d.id)


def _submission_checks(db: Session, d: Donation, policy: EligibilityPolicy | None) -> None:
    now = _now()
    if d.available_until <= now:
        raise _invalid("available_until", "The availability window has already ended.")
    for i, it in enumerate(d.items):
        if it.prepared_at and it.prepared_at > now + CLOCK_SKEW:
            raise _invalid(f"items.{i}.prepared_at", "Preparation time cannot be in the future.")
        if it.prepared_at and it.prepared_at > d.available_until:
            raise _invalid(f"items.{i}.prepared_at", "Preparation time must be before the availability end.")
        if it.prepared_at and it.declared_use_by_at and it.declared_use_by_at < it.prepared_at:
            raise _invalid(f"items.{i}.declared_use_by_at", "Use-by time cannot be before preparation time.")
    known = {r["code"] for r in policy.rules if r["type"] == "DECLARATION"} if policy else set()
    unknown = set(d.declarations.get("codes", [])) - known
    if unknown:
        raise _invalid("declaration_codes", f"Unknown declarations for the active policy: {', '.join(sorted(unknown))}.")


def _point(db: Session, d: Donation) -> dict[str, float] | None:
    if d.pickup_location is None:
        return None
    lat, lng = db.execute(select(ST_Y(d.pickup_location), ST_X(d.pickup_location))).one()
    return {"latitude": lat, "longitude": lng}


def _facts(db: Session, d: Donation, policy_version: str) -> dict[str, Any]:
    loc = _point(db, d)
    return {
        "policy_version": policy_version,
        "available_from": _iso(d.available_from),
        "available_until": _iso(d.available_until),
        "pickup_address": d.pickup_address_snapshot,
        "pickup_location": loc,
        "declarations": d.declarations.get("codes", []),
        "items": [
            {"index": i, "item_id": str(it.id), "food_category_code": it.food_category_code,
             "food_description": it.food_description, "quantity_value": str(it.quantity_value),
             "unit_code": it.unit_code, "prepared_at": _iso(it.prepared_at),
             "declared_use_by_at": _iso(it.declared_use_by_at), "handling_notes": it.handling_notes}  # fmt: skip
            for i, it in enumerate(d.items)
        ],
    }


def _run_eligibility(db: Session, d: Donation, p: Principal, kind: str) -> FoodEligibilityCheck:
    policy = active_policy(db)
    version = policy.version if policy else "NONE"
    facts = _facts(db, d, version)
    if policy is None:
        overall, rows = "PENDING", []
    else:
        overall, rows = evaluate(policy.rules, facts)
    check = FoodEligibilityCheck(donation_id=d.id, policy_version=version, overall_result=overall,
                                 submitted_facts_snapshot=facts,
                                 review_status="PENDING" if overall == "REVIEW_REQUIRED" else "NOT_REQUIRED")  # fmt: skip
    db.add(check)
    db.flush()
    for r in rows:
        db.add(EligibilityRuleResult(eligibility_check_id=check.id, rule_version=version, **r))
    reason = "No published eligibility policy; awaiting configuration." if policy is None else None
    _event(db, d, kind, p, to=RESULT_STATUS[overall], reason=reason,
           data={"eligibility_check_id": str(check.id), "overall_result": overall, "policy_version": version})  # fmt: skip
    if overall == "REVIEW_REQUIRED":
        _notify(db, active_admins(db), d, "DONATION_ELIGIBILITY_REVIEW", f"Eligibility review needed: {d.reference}",
                f"Donation {d.reference} needs an eligibility review.")  # fmt: skip
    return check


def submit(db: Session, p: Principal, org_id: uuid.UUID, donation_id: uuid.UUID, codes: list[str] | None) -> dict:
    d = _get(db, donation_id, org_id, lock=True)
    policy = active_policy(db)
    if d.status == "PENDING_ELIGIBILITY" and policy is None:
        raise AppError("POLICY_NOT_CONFIGURED", "No eligibility policy is published yet.", 409)
    if d.status not in ("DRAFT", "PENDING_ELIGIBILITY"):
        raise AppError("INVALID_STATE_TRANSITION", f"A {d.status.lower()} donation cannot be submitted.", 409)
    if codes is not None:
        d.declarations = {"codes": sorted(set(codes))}
    _submission_checks(db, d, policy)
    if d.status == "DRAFT":
        d.submitted_at = _now()
    _run_eligibility(db, d, p, "SUBMITTED" if d.submitted_at and d.status == "DRAFT" else "ELIGIBILITY_RERUN")
    db.flush()
    return detail(db, d.id)


def _latest_check(db: Session, donation_id: uuid.UUID, lock: bool = False) -> FoodEligibilityCheck | None:
    q = (select(FoodEligibilityCheck).where(FoodEligibilityCheck.donation_id == donation_id)
         .order_by(FoodEligibilityCheck.created_at.desc(), FoodEligibilityCheck.id.desc()).limit(1))  # fmt: skip
    return db.scalars(q.with_for_update() if lock else q).first()


def _latest_review(db: Session, check_id: uuid.UUID) -> EligibilityReviewEvent | None:
    return db.scalars(
        select(EligibilityReviewEvent)
        .where(EligibilityReviewEvent.eligibility_check_id == check_id)
        .order_by(EligibilityReviewEvent.created_at.desc())
        .limit(1)
    ).first()


def provide_information(
    db: Session, p: Principal, org_id: uuid.UUID, donation_id: uuid.UUID, payload: EligibilityInformationIn
) -> dict:
    d = _get(db, donation_id, org_id, lock=True)
    check = _latest_check(db, d.id, lock=True)
    if d.status != "UNDER_REVIEW" or check is None or check.review_status != "INFO_REQUESTED":
        raise AppError("INVALID_STATE_TRANSITION", "No information request is open for this donation.", 409)
    review = _latest_review(db, check.id)
    asked = (review.requested_information if review else None) or {}
    fields, decl = set(asked.get("item_fields", [])), set(asked.get("declaration_codes", []))
    items = {str(it.id): it for it in d.items}
    before, after = {}, {}
    for n, info in enumerate(payload.items):
        it = items.get(info.item_id)
        if it is None:
            raise _invalid(f"items.{n}.item_id", "Item does not belong to this donation.")
        for f, v in info.model_dump(exclude={"item_id"}, exclude_unset=True).items():
            if f not in fields:
                raise _invalid(f"items.{n}.{f}", "This field was not requested.")
            before[f"{info.item_id}.{f}"] = str(getattr(it, f)) if getattr(it, f) is not None else None
            setattr(it, f, v)
            after[f"{info.item_id}.{f}"] = str(v) if v is not None else None
    extra = set(payload.declaration_codes) - decl
    if extra:
        raise _invalid("declaration_codes", "Only the requested declarations can be confirmed here.")
    if not (payload.items or payload.declaration_codes or payload.response_note):
        raise _invalid("items", "Provide the requested information.")
    if payload.declaration_codes:
        d.declarations = {"codes": sorted(set(d.declarations.get("codes", [])) | set(payload.declaration_codes))}
    db.flush()
    _submission_checks(db, d, active_policy(db))
    _event(db, d, "INFORMATION_PROVIDED", p, reason=payload.response_note,
           data={"before": before, "after": after, "declarations": payload.declaration_codes})  # fmt: skip
    _run_eligibility(db, d, p, "ELIGIBILITY_REEVALUATED")
    db.flush()
    return detail(db, d.id)


def cancel(db: Session, p: Principal, org_id: uuid.UUID | None, donation_id: uuid.UUID, reason: str | None) -> dict:
    d = _get(db, donation_id, org_id, lock=True)
    if d.status not in CANCELLABLE:
        raise AppError("INVALID_STATE_TRANSITION", f"A {d.status.lower()} donation cannot be cancelled.", 409)
    if d.status != "DRAFT" and not (reason or "").strip():
        raise _invalid("reason", "A reason is required to cancel a submitted donation.")
    _event(db, d, "CANCELLED", p, to="CANCELLED", reason=reason, admin=org_id is None)
    db.flush()
    return detail(db, d.id)


# ---------- admin review ----------


def review(db: Session, admin: Principal, donation_id: uuid.UUID, payload: ReviewIn) -> dict:
    d = _get(db, donation_id, None, lock=True)
    if any(m.organization_id == d.donor_organization_id for m in admin.memberships if m.status == "ACTIVE"):
        raise AppError("CONFLICT_OF_INTEREST", "Admins cannot review donations of their own organization.", 403)
    check = _latest_check(db, d.id, lock=True)
    if d.status != "UNDER_REVIEW" or check is None or check.overall_result != "REVIEW_REQUIRED":
        raise AppError("INVALID_STATE_TRANSITION", "This donation has no open eligibility review.", 409)
    if payload.policy_version and payload.policy_version != check.policy_version:
        raise _invalid("policy_version", "Policy version does not match the evaluation under review.")
    if any(r.result == "FAIL" for r in check.rule_results):
        raise AppError("MANDATORY_RULE_FAILED", "A failed mandatory rule cannot be overridden.", 409)
    req = payload.requested_information.model_dump() if payload.requested_information else None
    if payload.decision == "APPROVE":
        policy = active_policy(db)
        if policy is None or policy.version != check.policy_version:
            raise AppError("POLICY_VERSION_CHANGED", "The policy changed; the donation must be re-evaluated.", 409)
        check.review_status, to = "APPROVED", "AVAILABLE"
    elif payload.decision == "REJECT":
        check.review_status, to = "REJECTED", "REJECTED"
    else:
        if not req or not (req["item_fields"] or req["declaration_codes"] or req["question"]):
            raise _invalid("requested_information", "Say which information the donor must provide.")
        check.review_status, to = "INFO_REQUESTED", "UNDER_REVIEW"
    check.reviewed_by, check.review_reason, check.reviewed_at = admin.user.id, payload.reason, _now()
    db.add(EligibilityReviewEvent(eligibility_check_id=check.id, decision=payload.decision, reason=payload.reason,
                                  policy_version=check.policy_version, requested_information=req,
                                  reviewed_by=admin.user.id))  # fmt: skip
    _event(db, d, f"REVIEW_{payload.decision}", admin, to=to if to != d.status else None, reason=payload.reason,
           data={"eligibility_check_id": str(check.id), "requested_information": req}, admin=True)  # fmt: skip
    labels = {"APPROVE": "approved", "REJECT": "rejected", "REQUEST_INFORMATION": "needs more information"}
    _notify(db, org_managers(db, d.donor_organization_id) | {d.created_by}, d, "DONATION_ELIGIBILITY_DECISION",
            f"Donation {d.reference} {labels[payload.decision]}", payload.reason)  # fmt: skip
    db.flush()
    return detail(db, d.id)


def review_queue(db: Session, state: str, page: int, size: int) -> tuple[list[dict], int]:
    latest = (
        select(FoodEligibilityCheck.donation_id, func.max(FoodEligibilityCheck.created_at).label("at"))
        .group_by(FoodEligibilityCheck.donation_id)
        .subquery()
    )
    q = (select(Donation, FoodEligibilityCheck)
         .join(latest, latest.c.donation_id == Donation.id)
         .join(FoodEligibilityCheck, (FoodEligibilityCheck.donation_id == Donation.id)
               & (FoodEligibilityCheck.created_at == latest.c.at))
         .where(FoodEligibilityCheck.overall_result == "REVIEW_REQUIRED"))  # fmt: skip
    if state == "OPEN":
        q = q.where(Donation.status == "UNDER_REVIEW")
    else:
        q = q.where(FoodEligibilityCheck.review_status == state)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.execute(q.order_by(FoodEligibilityCheck.created_at).offset((page - 1) * size).limit(size)).all()
    orgs = _org_names(db, {d.donor_organization_id for d, _ in rows})
    return [
        {**_summary(d, c), "donor_organization_name": orgs.get(d.donor_organization_id),
         "checked_at": _iso(c.created_at)}  # fmt: skip
        for d, c in rows
    ], total


# ---------- read models ----------


def _org_names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return dict(db.execute(select(Organization.id, Organization.display_name).where(Organization.id.in_(ids))).all())


def _quantities(items: list[DonationItem]) -> list[dict[str, str]]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for it in items:
        totals[it.unit_code] += it.quantity_value
    return [{"unit_code": u, "quantity": str(q)} for u, q in sorted(totals.items())]


def next_action(d: Donation, check: FoodEligibilityCheck | None, policy_published: bool) -> str:
    if d.status == "DRAFT":
        return "COMPLETE_AND_SUBMIT"
    if d.status == "PENDING_ELIGIBILITY":
        return "RUN_ELIGIBILITY" if policy_published else "AWAITING_POLICY"
    if d.status == "UNDER_REVIEW":
        return "PROVIDE_INFORMATION" if check and check.review_status == "INFO_REQUESTED" else "AWAITING_ADMIN_REVIEW"
    if d.status == "AVAILABLE":
        return "AWAITING_MATCHING"
    return "NONE"


def _summary(d: Donation, check: FoodEligibilityCheck | None, policy_published: bool = True) -> dict[str, Any]:
    first = d.items[0] if d.items else None
    return {
        "id": str(d.id),
        "reference": d.reference,
        "status": d.status,
        "food_category_code": first.food_category_code if first else None,
        "food_description": first.food_description if first else None,
        "item_count": len(d.items),
        "quantities": _quantities(d.items),
        "available_from": _iso(d.available_from),
        "available_until": _iso(d.available_until),
        "eligibility_result": check.overall_result if check else None,
        "review_status": check.review_status if check else None,
        "policy_version": check.policy_version if check else None,
        "next_action": next_action(d, check, policy_published),
        "created_at": _iso(d.created_at),
        "submitted_at": _iso(d.submitted_at),
    }


def _latest_checks(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, FoodEligibilityCheck]:
    out: dict[uuid.UUID, FoodEligibilityCheck] = {}
    if ids:
        for c in db.scalars(select(FoodEligibilityCheck).where(FoodEligibilityCheck.donation_id.in_(ids))
                            .order_by(FoodEligibilityCheck.created_at)):  # fmt: skip
            out[c.donation_id] = c
    return out


def list_donations(db: Session, org_id: uuid.UUID | None, *, status: list[str] | None, eligibility: str | None,
                   q: str | None, page: int, size: int) -> tuple[list[dict], int]:  # fmt: skip
    query = select(Donation)
    if org_id is not None:
        query = query.where(Donation.donor_organization_id == org_id)
    if status:
        query = query.where(Donation.status.in_(status))
    if q:
        like = f"%{q.strip()}%"
        sub = select(DonationItem.donation_id).where(DonationItem.food_description.ilike(like))
        query = query.where(or_(Donation.reference.ilike(like), Donation.id.in_(sub)))
    if eligibility:
        checks = _latest_check_subquery()
        query = query.join(checks, checks.c.donation_id == Donation.id).where(checks.c.overall_result == eligibility)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = list(db.scalars(query.order_by(Donation.created_at.desc()).offset((page - 1) * size).limit(size)))
    checks_by = _latest_checks(db, [d.id for d in rows])
    published = active_policy(db) is not None
    return [_summary(d, checks_by.get(d.id), published) for d in rows], total


def _latest_check_subquery():  # type: ignore[no-untyped-def]
    ranked = select(
        FoodEligibilityCheck.donation_id,
        FoodEligibilityCheck.overall_result,
        func.row_number()
        .over(partition_by=FoodEligibilityCheck.donation_id, order_by=FoodEligibilityCheck.created_at.desc())
        .label("rn"),
    ).subquery()
    return select(ranked.c.donation_id, ranked.c.overall_result).where(ranked.c.rn == 1).subquery()


def summary(db: Session, org_id: uuid.UUID) -> dict[str, Any]:
    counts = dict(db.execute(select(Donation.status, func.count()).where(Donation.donor_organization_id == org_id)
                             .group_by(Donation.status)).all())  # fmt: skip

    def qty(statuses: tuple[str, ...]) -> list[dict[str, str]]:
        rows = db.execute(
            select(DonationItem.unit_code, func.sum(DonationItem.quantity_value))
            .join(Donation, Donation.id == DonationItem.donation_id)
            .where(Donation.donor_organization_id == org_id, Donation.status.in_(statuses))
            .group_by(DonationItem.unit_code)
            .order_by(DonationItem.unit_code)
        ).all()
        return [{"unit_code": u, "quantity": str(q)} for u, q in rows]

    return {
        "total_donations": sum(counts.values()),
        "status_counts": counts,
        "active_donations": sum(counts.get(s, 0) for s in ACTIVE),
        "under_eligibility_review": counts.get("PENDING_ELIGIBILITY", 0) + counts.get("UNDER_REVIEW", 0),
        # No allocation records exist until the allocation module ships, so available = registered on AVAILABLE.
        "available_quantity": qty(("AVAILABLE",)),
        "allocated_quantity": [],
        "pickups_and_deliveries_in_progress": sum(counts.get(s, 0) for s in IN_TRANSIT),
        "completed_with_verified_receipt": counts.get("DELIVERED", 0) + counts.get("CLOSED", 0),
        "drafts": counts.get("DRAFT", 0),
        "policy_published": active_policy(db) is not None,
    }


def _check_dict(db: Session, c: FoodEligibilityCheck) -> dict[str, Any]:
    reviews = db.scalars(select(EligibilityReviewEvent).where(EligibilityReviewEvent.eligibility_check_id == c.id)
                         .order_by(EligibilityReviewEvent.created_at)).all()  # fmt: skip
    return {
        "id": str(c.id),
        "policy_version": c.policy_version,
        "overall_result": c.overall_result,
        "review_status": c.review_status,
        "review_reason": c.review_reason,
        "reviewed_at": _iso(c.reviewed_at),
        "created_at": _iso(c.created_at),
        "rule_results": [
            {"rule_code": r.rule_code, "result": r.result, "reason_code": r.reason_code,
             "safe_message": r.safe_message, "item_index": (r.evidence_reference or {}).get("item_index")}  # fmt: skip
            for r in sorted(c.rule_results, key=lambda r: (r.rule_code, str(r.evidence_reference)))
        ],
        "reviews": [
            {"decision": e.decision, "reason": e.reason, "requested_information": e.requested_information,
             "created_at": _iso(e.created_at)}  # fmt: skip
            for e in reviews
        ],
    }


def detail(db: Session, donation_id: uuid.UUID) -> dict[str, Any]:
    from app.modules.donations.media import media_list

    d = _get(db, donation_id, None)
    db.refresh(d)
    checks = db.scalars(select(FoodEligibilityCheck).where(FoodEligibilityCheck.donation_id == d.id)
                        .order_by(FoodEligibilityCheck.created_at.desc())).all()  # fmt: skip
    events = db.execute(
        select(DonationEvent, User.display_name)
        .outerjoin(User, User.id == DonationEvent.actor_user_id)
        .where(DonationEvent.donation_id == d.id)
        .order_by(DonationEvent.created_at, DonationEvent.id)
    ).all()
    loc = _point(db, d)
    base = _summary(d, checks[0] if checks else None, active_policy(db) is not None)
    return {
        **base,
        "donor_organization_id": str(d.donor_organization_id),
        "donor_organization_name": _org_names(db, {d.donor_organization_id}).get(d.donor_organization_id),
        "pickup_address": d.pickup_address_snapshot,
        "pickup_location": loc,
        "donor_notes": d.donor_notes,
        "declaration_codes": d.declarations.get("codes", []),
        "items": [
            {"id": str(it.id), "food_category_code": it.food_category_code, "food_description": it.food_description,
             "quantity_value": str(it.quantity_value), "unit_code": it.unit_code,
             "prepared_at": _iso(it.prepared_at), "declared_use_by_at": _iso(it.declared_use_by_at),
             "handling_notes": it.handling_notes}  # fmt: skip
            for it in d.items
        ],
        "eligibility_checks": [_check_dict(db, c) for c in checks],
        "timeline": [
            {"event_type": e.event_type, "from_status": e.from_status, "to_status": e.to_status,
             "actor_type": e.actor_type, "actor_display_name": name, "reason": e.reason,
             "created_at": _iso(e.created_at)}  # fmt: skip
            for e, name in events
        ],
        "media": media_list(db, d.id),
        # Populated by the allocation, pickup/delivery and receipt modules; none exist yet, so nothing is invented.
        "allocations": [],
        "pickup_progress": [],
        "quantity_progress": {"collected": [], "presented": [], "received": []},
        "exceptions": [],
    }


# ---------- background expiry ----------


def expire_due(db: Session, now: datetime | None = None) -> int:
    now = now or _now()
    due = db.scalars(select(Donation).where(Donation.status.in_(EXPIRABLE), Donation.available_until <= now)
                     .with_for_update(skip_locked=True)).all()  # fmt: skip
    for d in due:
        _event(db, d, "EXPIRED", None, to="EXPIRED", reason="Availability window ended.")
    db.flush()
    return len(due)
