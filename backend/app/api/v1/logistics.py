import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.responses import envelope
from app.db.session import get_db
from app.modules.allocations.api_deps import connection_scope
from app.modules.auth.dependencies import active_organization, get_current_principal, require_admin
from app.modules.auth.service import Principal
from app.modules.logistics import service as svc
from app.modules.logistics.models import INCIDENT_SEVERITIES, INCIDENT_TYPES
from app.modules.organizations.models import OrganizationMembership

router = APIRouter()
ngo = active_organization("RECIPIENT")
_S = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ProfileIn(BaseModel):
    model_config = _S
    service_area: str = Field(min_length=1, max_length=200)
    vehicle_type: Literal["WALK", "BICYCLE", "TWO_WHEELER", "CAR", "VAN", "OTHER"]
    vehicle_capacity: str | None = Field(default=None, max_length=200)
    availability_status: Literal["AVAILABLE", "UNAVAILABLE"]
    availability_notes: str | None = Field(default=None, max_length=500)
    emergency_contact: str | None = Field(default=None, max_length=32)


class DecisionIn(BaseModel):
    model_config = _S
    decision: Literal["ACTIVE", "REJECTED", "SUSPENDED"]
    reason: str = Field(min_length=1, max_length=1000)


class AssignIn(BaseModel):
    model_config = _S
    volunteer_profile_id: uuid.UUID
    reason: str = Field(min_length=1, max_length=1000)


class RespondIn(BaseModel):
    model_config = _S
    accept: bool
    reason: str | None = Field(default=None, max_length=1000)


class ProgressIn(BaseModel):
    model_config = _S
    status: Literal["PICKED_UP", "IN_TRANSIT", "DELIVERED"]
    note: str | None = Field(default=None, max_length=1000)


class PresentedIn(BaseModel):
    donation_item_id: uuid.UUID
    presented_quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)


class OtpIn(BaseModel):
    model_config = _S
    code: str = Field(pattern=r"^\d{6}$")
    items: list[PresentedIn] = Field(min_length=1)


class ReceiptRowIn(BaseModel):
    donation_item_id: uuid.UUID
    accepted_quantity: Decimal = Field(ge=0, max_digits=14, decimal_places=3)
    rejected_quantity: Decimal = Field(default=Decimal(0), ge=0, max_digits=14, decimal_places=3)
    unaccounted_quantity: Decimal = Field(default=Decimal(0), ge=0, max_digits=14, decimal_places=3)
    discrepancy_reason: str | None = Field(default=None, max_length=1000)


class ReceiptIn(BaseModel):
    model_config = _S
    items: list[ReceiptRowIn] = Field(min_length=1)


class DisposeIn(BaseModel):
    model_config = _S
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    reason: str = Field(min_length=1, max_length=1000)


class DistItemIn(BaseModel):
    lot_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)


class DistributionIn(BaseModel):
    model_config = _S
    title: str = Field(min_length=1, max_length=200)
    beneficiary_count: int = Field(ge=0, le=1_000_000)
    request_id: uuid.UUID | None = None
    items: list[DistItemIn] = Field(min_length=1, max_length=50)


class ReasonIn(BaseModel):
    model_config = _S
    reason: str = Field(min_length=1, max_length=1000)


class IncidentIn(BaseModel):
    model_config = _S
    incident_type: Literal[INCIDENT_TYPES]  # type: ignore[valid-type]
    severity: Literal[INCIDENT_SEVERITIES]  # type: ignore[valid-type]
    description: str = Field(min_length=1, max_length=4000)
    task_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None


class IncidentUpdateIn(BaseModel):
    model_config = _S
    status: Literal["INVESTIGATING", "RESOLVED"]
    note: str = Field(min_length=1, max_length=2000)
    release_lot: bool = False


def _commit(db: Session, data):  # type: ignore[no-untyped-def]
    db.commit()
    return envelope(data)


P = Depends(get_current_principal)
DB = Depends(get_db)
NGO = Depends(ngo)


# ---------- volunteer ----------
@router.get("/volunteer/profile")
def get_profile(p: Principal = P, db: Session = DB) -> dict:
    return envelope(svc.profile_dict(p.volunteer_profile, p.user) if p.volunteer_profile else None)


@router.put("/volunteer/profile")
def put_profile(body: ProfileIn, p: Principal = P, db: Session = DB) -> dict:
    return _commit(db, svc.upsert_profile(db, p, body.model_dump()))


@router.get("/volunteer/tasks")
def my_tasks(p: Principal = P, db: Session = DB) -> dict:
    return envelope(svc.list_tasks(db, volunteer_id=svc.my_profile(db, p).id))


@router.post("/volunteer/tasks/{task_id}/respond")
def respond(task_id: uuid.UUID, body: RespondIn, p: Principal = P, db: Session = DB) -> dict:
    return _commit(db, svc.respond(db, p, task_id, body.accept, body.reason))


@router.post("/volunteer/tasks/{task_id}/progress")
def progress(task_id: uuid.UUID, body: ProgressIn, p: Principal = P, db: Session = DB) -> dict:
    return _commit(db, svc.progress(db, p, task_id, body.status, body.note))


@router.post("/volunteer/tasks/{task_id}/verify-otp")
def verify_otp(task_id: uuid.UUID, body: OtpIn, p: Principal = P, db: Session = DB) -> dict:
    return _commit(db, svc.verify_otp(db, p, task_id, body.code, [i.model_dump() for i in body.items]))


# ---------- NGO ----------
@router.get("/ngo/tasks")
def ngo_tasks(m: OrganizationMembership = NGO, db: Session = DB) -> dict:
    return envelope(svc.list_tasks(db, org_id=m.organization_id))


@router.post("/ngo/tasks/{task_id}/otp")
def issue_otp(task_id: uuid.UUID, p: Principal = P, m: OrganizationMembership = NGO, db: Session = DB) -> dict:
    return _commit(db, svc.issue_otp(db, p, m.organization_id, task_id))


@router.post("/ngo/tasks/{task_id}/receipt")
def receipt(task_id: uuid.UUID, body: ReceiptIn, p: Principal = P, m: OrganizationMembership = NGO,
            db: Session = DB) -> dict:  # fmt: skip
    return _commit(db, svc.confirm_receipt(db, p, m.organization_id, task_id, [i.model_dump() for i in body.items]))


@router.get("/ngo/inventory")
def inventory(m: OrganizationMembership = NGO, db: Session = DB) -> dict:
    return envelope(svc.list_lots(db, m.organization_id))


@router.post("/ngo/inventory/{lot_id}/dispose")
def dispose(lot_id: uuid.UUID, body: DisposeIn, p: Principal = P, m: OrganizationMembership = NGO,
            db: Session = DB) -> dict:  # fmt: skip
    return _commit(db, svc.dispose(db, p, m.organization_id, lot_id, body.quantity, body.reason))


@router.get("/ngo/distributions")
def distributions(m: OrganizationMembership = NGO, db: Session = DB) -> dict:
    return envelope(svc.list_distributions(db, m.organization_id))


@router.post("/ngo/distributions", status_code=201)
def create_distribution(body: DistributionIn, p: Principal = P, m: OrganizationMembership = NGO, db: Session = DB) -> dict:
    return _commit(db, svc.create_distribution(db, p, m.organization_id, body.model_dump()))


@router.post("/ngo/distributions/{dist_id}/confirm")
def confirm_distribution(dist_id: uuid.UUID, p: Principal = P, m: OrganizationMembership = NGO, db: Session = DB) -> dict:
    return _commit(db, svc.confirm_distribution(db, p, m.organization_id, dist_id))


@router.post("/ngo/distributions/{dist_id}/cancel")
def cancel_distribution(dist_id: uuid.UUID, body: ReasonIn, p: Principal = P, m: OrganizationMembership = NGO,
                        db: Session = DB) -> dict:  # fmt: skip
    return _commit(db, svc.cancel_distribution(db, p, m.organization_id, dist_id, body.reason))


# ---------- incidents (any authenticated party; org taken from validated header) ----------
@router.post("/incidents", status_code=201)
def report_incident(body: IncidentIn, p: Principal = P, db: Session = DB,
                    x_active_organization_id: uuid.UUID | None = Header(default=None)) -> dict:  # fmt: skip
    org = x_active_organization_id if any(m.organization_id == x_active_organization_id
                                          for m in p.active_memberships()) else None  # fmt: skip
    return _commit(db, svc.report_incident(db, p, org, body.model_dump()))


@router.get("/incidents")
def incidents(scope: uuid.UUID | None = Depends(connection_scope), db: Session = DB) -> dict:
    return envelope(svc.list_incidents(db, scope))


# ---------- admin ----------
@router.get("/admin/volunteers")
def admin_volunteers(_: Principal = Depends(require_admin), db: Session = DB) -> dict:
    return envelope(svc.list_volunteers(db))


@router.post("/admin/volunteers/{vid}/verification")
def admin_verify(vid: uuid.UUID, body: DecisionIn, admin: Principal = Depends(require_admin), db: Session = DB) -> dict:
    return _commit(db, svc.verify_volunteer(db, admin, vid, body.decision, body.reason))


@router.get("/admin/tasks")
def admin_tasks(_: Principal = Depends(require_admin), db: Session = DB) -> dict:
    return envelope(svc.list_tasks(db))


@router.post("/admin/tasks/{task_id}/assign")
def admin_assign(task_id: uuid.UUID, body: AssignIn, admin: Principal = Depends(require_admin), db: Session = DB) -> dict:
    return _commit(db, svc.assign(db, admin, task_id, body.volunteer_profile_id, body.reason))


@router.post("/admin/incidents/{iid}")
def admin_incident(iid: uuid.UUID, body: IncidentUpdateIn, admin: Principal = Depends(require_admin),
                   db: Session = DB) -> dict:  # fmt: skip
    return _commit(db, svc.update_incident(db, admin, iid, body.status, body.note, body.release_lot))
