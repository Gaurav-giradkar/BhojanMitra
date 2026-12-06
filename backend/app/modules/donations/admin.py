"""Admin-controlled reference data and eligibility policy versions."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.audit.models import record_audit
from app.modules.auth.service import Principal
from app.modules.donations.models import EligibilityPolicy, FoodCategory, MeasurementUnit
from app.modules.donations.schemas import CategoryIn, CategoryUpdate, PolicyIn, PolicyUpdate, PublishIn
from app.modules.donations.service import policy_dict


def _audit(db: Session, admin: Principal, action: str, entity: str, eid: Any, after: dict) -> None:
    import uuid

    eid = eid if isinstance(eid, uuid.UUID) else uuid.uuid5(uuid.NAMESPACE_URL, f"{entity}:{eid}")
    record_audit(db, action=action, entity_type=entity, entity_id=eid, actor_user_id=admin.user.id,
                 actor_type="ADMIN", after=after)  # fmt: skip


def categories(db: Session, include_inactive: bool) -> list[dict[str, Any]]:
    q = select(FoodCategory).order_by(FoodCategory.display_name)
    if not include_inactive:
        q = q.where(FoodCategory.is_active)
    return [{"code": c.code, "display_name": c.display_name, "description": c.description,
             "is_active": c.is_active} for c in db.scalars(q)]  # fmt: skip


def units(db: Session, include_inactive: bool) -> list[dict[str, Any]]:
    q = select(MeasurementUnit).order_by(MeasurementUnit.code)
    if not include_inactive:
        q = q.where(MeasurementUnit.is_active)
    return [{"code": u.code, "display_name": u.display_name, "dimension": u.dimension,
             "decimal_places": u.decimal_places, "is_active": u.is_active} for u in db.scalars(q)]  # fmt: skip


def create_category(db: Session, admin: Principal, payload: CategoryIn) -> dict[str, Any]:
    if db.get(FoodCategory, payload.code):
        raise AppError("STATE_CONFLICT", "A category with this code already exists.", 409)
    db.add(FoodCategory(**payload.model_dump()))
    _audit(db, admin, "FOOD_CATEGORY_CREATED", "food_category", payload.code, payload.model_dump())
    db.flush()
    return next(c for c in categories(db, True) if c["code"] == payload.code)


def update_category(db: Session, admin: Principal, code: str, payload: CategoryUpdate) -> dict[str, Any]:
    c = db.get(FoodCategory, code)
    if c is None:
        raise AppError("RESOURCE_NOT_FOUND", "Category not found.", 404)
    changes = payload.model_dump(exclude_unset=True)
    for k, v in changes.items():
        if v is not None or k == "description":
            setattr(c, k, v)
    _audit(db, admin, "FOOD_CATEGORY_UPDATED", "food_category", code, changes)
    db.flush()
    return next(x for x in categories(db, True) if x["code"] == code)


def update_unit(db: Session, admin: Principal, code: str, is_active: bool) -> dict[str, Any]:
    u = db.get(MeasurementUnit, code)
    if u is None:
        raise AppError("RESOURCE_NOT_FOUND", "Unit not found.", 404)
    u.is_active = is_active
    _audit(db, admin, "MEASUREMENT_UNIT_UPDATED", "measurement_unit", code, {"is_active": is_active})
    db.flush()
    return next(x for x in units(db, True) if x["code"] == code)


def list_policies(db: Session) -> list[dict[str, Any]]:
    rows = db.scalars(select(EligibilityPolicy).order_by(EligibilityPolicy.created_at.desc()))
    return [policy_dict(p) for p in rows]


def _get(db: Session, pid: Any, lock: bool = False) -> EligibilityPolicy:
    p = db.get(EligibilityPolicy, pid, with_for_update=lock)
    if p is None:
        raise AppError("RESOURCE_NOT_FOUND", "Policy not found.", 404)
    return p


def _check_categories(db: Session, rules: list[dict]) -> None:
    known = {c.code for c in db.scalars(select(FoodCategory))}
    for i, r in enumerate(rules):
        bad = set(r.get("category_codes") or []) - known
        if bad:
            raise AppError("VALIDATION_ERROR", "Unknown category codes in rule.", 422,
                           [{"field": f"rules.{i}.category_codes", "reason": ", ".join(sorted(bad))}])  # fmt: skip


def create_policy(db: Session, admin: Principal, payload: PolicyIn) -> dict[str, Any]:
    if db.scalars(select(EligibilityPolicy).where(EligibilityPolicy.version == payload.version)).first():
        raise AppError("STATE_CONFLICT", "This policy version already exists.", 409)
    rules = [r.model_dump(mode="json", exclude_none=True) for r in payload.rules]
    _check_categories(db, rules)
    p = EligibilityPolicy(version=payload.version, notes=payload.notes, rules=rules, created_by=admin.user.id)
    db.add(p)
    db.flush()
    _audit(db, admin, "ELIGIBILITY_POLICY_CREATED", "eligibility_policy", p.id, {"version": p.version})
    return policy_dict(p)


def update_policy(db: Session, admin: Principal, pid: Any, payload: PolicyUpdate) -> dict[str, Any]:
    p = _get(db, pid, lock=True)
    if p.status != "DRAFT":
        raise AppError("INVALID_STATE_TRANSITION", "Published or retired policies cannot be edited.", 409)
    changes = payload.model_dump(exclude_unset=True)
    if "rules" in changes and payload.rules is not None:
        rules = [r.model_dump(mode="json", exclude_none=True) for r in payload.rules]
        codes = [r["code"] for r in rules]
        if len(codes) != len(set(codes)):
            raise AppError("VALIDATION_ERROR", "Rule codes must be unique.", 422)
        _check_categories(db, rules)
        p.rules = rules
    if "notes" in changes:
        p.notes = payload.notes
    db.flush()
    _audit(db, admin, "ELIGIBILITY_POLICY_UPDATED", "eligibility_policy", p.id, {"rules": len(p.rules)})
    return policy_dict(p)


def publish_policy(db: Session, admin: Principal, pid: Any, payload: PublishIn) -> dict[str, Any]:
    p = _get(db, pid, lock=True)
    if p.status != "DRAFT":
        raise AppError("INVALID_STATE_TRANSITION", "Only a draft policy can be published.", 409)
    if not p.rules:
        raise AppError("VALIDATION_ERROR", "A policy needs at least one rule before publishing.", 422)
    current = db.scalars(select(EligibilityPolicy).where(EligibilityPolicy.status == "PUBLISHED").with_for_update()).first()
    if current:
        current.status = "RETIRED"
        db.flush()
    p.status, p.published_by, p.published_at = "PUBLISHED", admin.user.id, datetime.now(UTC)
    p.approved_by_name, p.approval_reference = payload.approved_by_name, payload.approval_reference
    db.flush()
    _audit(db, admin, "ELIGIBILITY_POLICY_PUBLISHED", "eligibility_policy", p.id,
           {"version": p.version, "retired": current.version if current else None, **payload.model_dump()})  # fmt: skip
    return policy_dict(p)
