import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.idempotency import run_idempotent
from app.core.responses import envelope
from app.db.session import get_db
from app.modules.allocations import provenance
from app.modules.allocations import service as svc
from app.modules.allocations.api_deps import connection_scope
from app.modules.allocations.schemas import (
    AllocationIn,
    CoordinationIn,
    IncreaseIn,
    OptionalReasonIn,
    ProvenanceResolutionIn,
    ReasonIn,
    RequestIn,
    WindowIn,
)
from app.modules.auth.dependencies import active_organization, get_current_principal, require_admin
from app.modules.auth.service import Principal
from app.modules.organizations.models import OrganizationMembership

router = APIRouter()
ngo = active_organization("RECIPIENT")


# ---------- NGO ----------


@router.post("/ngo/requests", status_code=201)
def create_request(
    payload: RequestIn,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(ngo),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None),
) -> JSONResponse:
    body = {"org": str(m.organization_id), **payload.model_dump(mode="json")}
    return run_idempotent(db, principal, "ngo.requests.create", idempotency_key, body, 201,
                          lambda: envelope(svc.create_request(db, principal, m.organization_id, payload)))  # fmt: skip


@router.get("/ngo/requests")
def list_requests(m: OrganizationMembership = Depends(ngo), db: Session = Depends(get_db)) -> dict:
    return envelope(svc.list_requests(db, m.organization_id, None))


@router.post("/ngo/requests/{request_id}/cancel")
def cancel_request(
    request_id: uuid.UUID,
    payload: ReasonIn,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(ngo),
    db: Session = Depends(get_db),
) -> dict:
    data = svc.cancel_request(db, principal, m.organization_id, request_id, payload.reason)
    db.commit()
    return envelope(data)


@router.post("/ngo/requests/{request_id}/increase")
def increase_request(
    request_id: uuid.UUID,
    payload: IncreaseIn,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(ngo),
    db: Session = Depends(get_db),
) -> dict:
    data = svc.increase_request(db, principal, m.organization_id, request_id, payload.additional_quantity, payload.reason)
    db.commit()
    return envelope(data)


@router.post("/ngo/capacity-windows", status_code=201)
def create_window(
    payload: WindowIn,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(ngo),
    db: Session = Depends(get_db),
) -> dict:
    data = svc.create_window(db, principal, m.organization_id, payload)
    db.commit()
    return envelope(data)


@router.get("/ngo/capacity-windows")
def list_windows(m: OrganizationMembership = Depends(ngo), db: Session = Depends(get_db)) -> dict:
    return envelope(svc.list_windows(db, m.organization_id))


@router.post("/ngo/capacity-windows/{window_id}/cancel")
def cancel_window(
    window_id: uuid.UUID,
    payload: ReasonIn,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(ngo),
    db: Session = Depends(get_db),
) -> dict:
    data = svc.cancel_window(db, principal, m.organization_id, window_id, payload.reason)
    db.commit()
    return envelope(data)


@router.get("/ngo/offers")
def list_offers(m: OrganizationMembership = Depends(ngo), db: Session = Depends(get_db)) -> dict:
    return envelope(svc.list_allocations(db, recipient=m.organization_id))


@router.post("/ngo/offers/{allocation_id}/accept")
def accept_offer(
    allocation_id: uuid.UUID,
    payload: OptionalReasonIn | None = None,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(ngo),
    db: Session = Depends(get_db),
) -> dict:
    data = svc.accept(db, principal, m.organization_id, allocation_id, payload.reason if payload else None)
    db.commit()
    return envelope(data)


@router.post("/ngo/offers/{allocation_id}/reject")
def reject_offer(
    allocation_id: uuid.UUID,
    payload: ReasonIn,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(ngo),
    db: Session = Depends(get_db),
) -> dict:
    data = svc.reject(db, principal, m.organization_id, allocation_id, payload.reason)
    db.commit()
    return envelope(data)


# ---------- connections (donor, NGO, admin) ----------


@router.get("/connections")
def list_connections(scope: uuid.UUID | None = Depends(connection_scope), db: Session = Depends(get_db)) -> dict:
    return envelope(svc.list_connections(db, scope))


@router.get("/connections/{connection_id}")
def read_connection(
    connection_id: uuid.UUID, scope: uuid.UUID | None = Depends(connection_scope), db: Session = Depends(get_db)
) -> dict:
    return envelope(svc.connection_dict(db, svc.get_connection(db, scope, connection_id)))


@router.post("/connections/{connection_id}/coordination")
def update_coordination(
    connection_id: uuid.UUID,
    payload: CoordinationIn,
    principal: Principal = Depends(get_current_principal),
    scope: uuid.UUID | None = Depends(connection_scope),
    db: Session = Depends(get_db),
) -> dict:
    data = svc.update_coordination(db, principal, scope, connection_id, payload.coordination_status, payload.note)
    db.commit()
    return envelope(data)


# ---------- admin ----------


@router.get("/admin/operations/overview")
def admin_overview(_: Principal = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    return envelope(svc.overview(db))


@router.get("/admin/matching/donations")
def admin_matchable(_: Principal = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    return envelope(svc.matchable_donations(db))


@router.get("/admin/matching/donations/{donation_id}/candidates")
def admin_candidates(
    donation_id: uuid.UUID, _: Principal = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    return envelope(svc.candidates(db, donation_id))


@router.get("/admin/ngo-requests")
def admin_requests(
    _: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
    status: Literal["OPEN", "FULFILLED", "CANCELLED"] | None = None,
) -> dict:
    return envelope(svc.list_requests(db, None, status))


@router.get("/admin/allocations")
def admin_allocations(
    _: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
    status: Literal["OFFERED", "ACCEPTED", "REJECTED", "WITHDRAWN", "EXPIRED"] | None = None,
) -> dict:
    return envelope(svc.list_allocations(db, status=status))


@router.post("/admin/allocations", status_code=201)
def admin_authorize(
    payload: AllocationIn,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None),
) -> JSONResponse:
    body = payload.model_dump(mode="json")
    return run_idempotent(db, admin, "allocations.authorize", idempotency_key, body, 201,
                          lambda: envelope(svc.authorize(db, admin, payload)))  # fmt: skip


@router.get("/admin/allocations/legacy-unresolved")
def admin_legacy_unresolved(
    _: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
) -> dict:
    data = provenance.list_unresolved(db, page, page_size)
    return envelope(data, page=page, page_size=page_size, total=provenance.count_unresolved(db))


class CompatibilityIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    donation_category_code: str = Field(min_length=1, max_length=40)
    request_category_code: str = Field(min_length=1, max_length=40)
    policy_reference: str = Field(min_length=3, max_length=2000)


class CompatibilityStateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool
    reason: str = Field(min_length=1, max_length=2000)


@router.get("/admin/category-compatibility")
def admin_list_compat(_: Principal = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    return envelope(svc.list_compat(db))


@router.post("/admin/category-compatibility", status_code=201)
def admin_create_compat(
    payload: CompatibilityIn, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    data = svc.create_compat(db, admin, payload.donation_category_code, payload.request_category_code,
                             payload.policy_reference)  # fmt: skip
    db.commit()
    return envelope(data)


@router.post("/admin/category-compatibility/{pair_id}/state")
def admin_compat_state(
    pair_id: uuid.UUID, payload: CompatibilityStateIn, admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:  # fmt: skip
    data = svc.set_compat_active(db, admin, pair_id, payload.is_active, payload.reason)
    db.commit()
    return envelope(data)


@router.post("/admin/allocations/{allocation_id}/resolve-provenance")
def admin_resolve_provenance(
    allocation_id: uuid.UUID,
    payload: ProvenanceResolutionIn,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    data = provenance.resolve(db, admin, allocation_id, payload.items, payload.reason)
    db.commit()
    return envelope(data)


@router.post("/admin/allocations/{allocation_id}/withdraw")
def admin_withdraw(
    allocation_id: uuid.UUID, payload: ReasonIn, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    data = svc.withdraw(db, admin, allocation_id, payload.reason)
    db.commit()
    return envelope(data)
