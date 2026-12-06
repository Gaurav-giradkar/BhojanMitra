import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.idempotency import run_idempotent
from app.core.responses import envelope
from app.db.session import get_db
from app.modules.auth.dependencies import get_current_principal, require_admin
from app.modules.auth.service import Principal
from app.modules.organizations import service
from app.modules.organizations.schemas import DecisionIn, OrganizationCreate, OrganizationUpdate

router = APIRouter()
ReviewState = Literal[service.REVIEW_STATES]  # type: ignore[valid-type]


@router.post("/organizations", status_code=201)
def create_organization(
    payload: OrganizationCreate,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None),
) -> JSONResponse:
    return run_idempotent(
        db,
        principal,
        "organizations.create",
        idempotency_key,
        payload.model_dump(mode="json"),
        201,
        lambda: envelope(service.create_organization(db, principal, payload)),
    )


@router.get("/organizations/{organization_id}")
def read_organization(
    organization_id: uuid.UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    role = service.authorize_org(db, principal, organization_id)
    data = service.org_dict(db, organization_id)
    data["my_membership_role"] = role
    data["verification_history"] = service.verification_history(db, organization_id)
    return envelope(data)


@router.patch("/organizations/{organization_id}")
def update_organization(
    organization_id: uuid.UUID,
    payload: OrganizationUpdate,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    data = service.update_organization(db, principal, organization_id, payload)
    db.commit()
    return envelope(data)


@router.get("/organizations/{organization_id}/members")
def list_members(
    organization_id: uuid.UUID,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    service.authorize_org(db, principal, organization_id, manage=True)
    return envelope(service.list_members(db, organization_id))


@router.get("/admin/organizations")
def admin_list_organizations(
    _: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
    review_state: ReviewState | None = None,
    organization_type: Literal["DONOR", "RECIPIENT"] | None = None,
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    sort_order: Literal["asc", "desc"] = "asc",
) -> dict:
    items, total = service.admin_list(
        db,
        review_state=review_state,
        organization_type=organization_type,
        q=q,
        page=page,
        page_size=page_size,
        sort_order=sort_order,
    )
    return envelope(items, page=page, page_size=page_size, total=total)


@router.post("/admin/organizations/{organization_id}/verification-decisions")
def verification_decision(
    organization_id: uuid.UUID,
    payload: DecisionIn,
    admin: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    data = service.decide(db, admin, organization_id, payload)
    db.commit()
    data["verification_history"] = service.verification_history(db, organization_id)
    return envelope(data)
