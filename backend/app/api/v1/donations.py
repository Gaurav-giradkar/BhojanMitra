import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Header, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.idempotency import run_idempotent
from app.core.responses import envelope
from app.db.session import get_db
from app.modules.auth.dependencies import active_organization, get_current_principal, require_admin
from app.modules.auth.service import Principal, resolve_active_membership
from app.modules.donations import admin as admin_svc
from app.modules.donations import media, service
from app.modules.donations.models import DONATION_STATUSES, ELIGIBILITY_RESULTS
from app.modules.donations.schemas import (
    CancelIn,
    CategoryIn,
    CategoryUpdate,
    DonationIn,
    EligibilityInformationIn,
    PolicyIn,
    PolicyUpdate,
    PublishIn,
    ReviewIn,
    SubmitIn,
    UnitUpdate,
)
from app.modules.organizations.models import OrganizationMembership

router = APIRouter()
donor = active_organization("DONOR")


def donor_or_admin(
    principal: Principal = Depends(get_current_principal),
    x_active_organization_id: uuid.UUID | None = Header(default=None),
) -> uuid.UUID | None:
    """Donor scope from the validated active organization; platform Admins without a context see all."""
    if x_active_organization_id is not None:
        m = resolve_active_membership(principal, x_active_organization_id, "DONOR")
        if m is not None:
            return m.organization_id
        if not principal.is_platform_admin:
            raise AppError("FORBIDDEN", "No active membership in a verified donor organization.", 403)
    if principal.is_platform_admin:
        return None
    raise AppError("FORBIDDEN", "A verified donor organization context is required.", 403)


# ---------- reference data ----------


@router.get("/reference/food-categories")
def list_categories(
    _: Principal = Depends(get_current_principal), db: Session = Depends(get_db), include_inactive: bool = False
) -> dict:
    return envelope(admin_svc.categories(db, include_inactive))


@router.get("/reference/measurement-units")
def list_units(
    _: Principal = Depends(get_current_principal), db: Session = Depends(get_db), include_inactive: bool = False
) -> dict:
    return envelope(admin_svc.units(db, include_inactive))


@router.get("/eligibility-policy/active")
def read_active_policy(_: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> dict:
    p = service.active_policy(db)
    return envelope(service.policy_dict(p, full=False) if p else None)


# ---------- donor ----------


@router.get("/donations/summary")
def donation_summary(m: OrganizationMembership = Depends(donor), db: Session = Depends(get_db)) -> dict:
    return envelope(service.summary(db, m.organization_id))


@router.post("/donations", status_code=201)
def create_donation(
    payload: DonationIn,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(donor),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None),
) -> JSONResponse:
    body = {"org": str(m.organization_id), **payload.model_dump(mode="json")}
    return run_idempotent(db, principal, "donations.create", idempotency_key, body, 201,
                          lambda: envelope(service.create(db, principal, m.organization_id, payload)))  # fmt: skip


@router.get("/donations")
def list_donations(
    scope: uuid.UUID | None = Depends(donor_or_admin),
    db: Session = Depends(get_db),
    status: list[Literal[DONATION_STATUSES]] | None = Query(default=None),  # type: ignore[valid-type]
    eligibility_result: Literal[ELIGIBILITY_RESULTS] | None = None,  # type: ignore[valid-type]
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    items, total = service.list_donations(db, scope, status=status, eligibility=eligibility_result, q=q,
                                          page=page, size=page_size)  # fmt: skip
    return envelope(items, page=page, page_size=page_size, total=total)


@router.get("/donations/{donation_id}")
def read_donation(
    donation_id: uuid.UUID, scope: uuid.UUID | None = Depends(donor_or_admin), db: Session = Depends(get_db)
) -> dict:
    service._get(db, donation_id, scope)
    return envelope(service.detail(db, donation_id))


@router.patch("/donations/{donation_id}")
def update_donation(
    donation_id: uuid.UUID,
    payload: DonationIn,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(donor),
    db: Session = Depends(get_db),
) -> dict:
    data = service.update(db, principal, m.organization_id, donation_id, payload)
    db.commit()
    return envelope(data)


@router.post("/donations/{donation_id}/submit")
def submit_donation(
    donation_id: uuid.UUID,
    payload: SubmitIn | None = None,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(donor),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None),
) -> JSONResponse:
    codes = payload.declaration_codes if payload else None
    body = {"donation_id": str(donation_id), "codes": codes}
    return run_idempotent(db, principal, "donations.submit", idempotency_key, body, 200,
                          lambda: envelope(service.submit(db, principal, m.organization_id, donation_id, codes)))  # fmt: skip


@router.get("/donations/{donation_id}/eligibility-checks")
def read_checks(
    donation_id: uuid.UUID, scope: uuid.UUID | None = Depends(donor_or_admin), db: Session = Depends(get_db)
) -> dict:
    service._get(db, donation_id, scope)
    return envelope(service.detail(db, donation_id)["eligibility_checks"])


@router.post("/donations/{donation_id}/eligibility-information")
def eligibility_information(
    donation_id: uuid.UUID,
    payload: EligibilityInformationIn,
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(donor),
    db: Session = Depends(get_db),
) -> dict:
    data = service.provide_information(db, principal, m.organization_id, donation_id, payload)
    db.commit()
    return envelope(data)


@router.post("/donations/{donation_id}/cancel")
def cancel_donation(
    donation_id: uuid.UUID,
    payload: CancelIn,
    principal: Principal = Depends(get_current_principal),
    scope: uuid.UUID | None = Depends(donor_or_admin),
    db: Session = Depends(get_db),
) -> dict:
    data = service.cancel(db, principal, scope, donation_id, payload.reason)
    db.commit()
    return envelope(data)


@router.post("/donations/{donation_id}/media", status_code=201)
async def upload_media(
    donation_id: uuid.UUID,
    file: UploadFile = File(...),
    principal: Principal = Depends(get_current_principal),
    m: OrganizationMembership = Depends(donor),
    db: Session = Depends(get_db),
) -> dict:
    d = service._get(db, donation_id, m.organization_id, lock=True)
    data = await file.read(media.MAX_BYTES + 1)
    out = media.upload(db, principal, d, file.filename, file.content_type or "", data)
    db.commit()
    return envelope(out)


@router.get("/donations/{donation_id}/media/{media_id}/content")
def media_content(
    donation_id: uuid.UUID,
    media_id: uuid.UUID,
    scope: uuid.UUID | None = Depends(donor_or_admin),
    db: Session = Depends(get_db),
) -> Response:
    d = service._get(db, donation_id, scope)
    data, ctype = media.content(db, d, media_id)
    return Response(content=data, media_type=ctype, headers={"Cache-Control": "private, max-age=300"})


@router.delete("/donations/{donation_id}/media/{media_id}")
def delete_media(
    donation_id: uuid.UUID,
    media_id: uuid.UUID,
    m: OrganizationMembership = Depends(donor),
    db: Session = Depends(get_db),
) -> dict:
    d = service._get(db, donation_id, m.organization_id, lock=True)
    media.remove(db, d, media_id)
    db.commit()
    return envelope({"id": str(media_id), "deleted": True})


# ---------- admin ----------


@router.get("/admin/eligibility-reviews")
def admin_review_queue(
    _: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
    state: Literal["OPEN", "PENDING", "INFO_REQUESTED", "APPROVED", "REJECTED"] = "OPEN",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    items, total = service.review_queue(db, state, page, page_size)
    return envelope(items, page=page, page_size=page_size, total=total)


@router.post("/admin/donations/{donation_id}/eligibility-reviews")
def admin_review(
    donation_id: uuid.UUID, payload: ReviewIn, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    data = service.review(db, admin, donation_id, payload)
    db.commit()
    return envelope(data)


@router.get("/admin/eligibility-policies")
def admin_policies(_: Principal = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    return envelope(admin_svc.list_policies(db))


@router.post("/admin/eligibility-policies", status_code=201)
def admin_create_policy(
    payload: PolicyIn, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    data = admin_svc.create_policy(db, admin, payload)
    db.commit()
    return envelope(data)


@router.patch("/admin/eligibility-policies/{policy_id}")
def admin_update_policy(
    policy_id: uuid.UUID, payload: PolicyUpdate, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    data = admin_svc.update_policy(db, admin, policy_id, payload)
    db.commit()
    return envelope(data)


@router.post("/admin/eligibility-policies/{policy_id}/publish")
def admin_publish_policy(
    policy_id: uuid.UUID, payload: PublishIn, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    data = admin_svc.publish_policy(db, admin, policy_id, payload)
    db.commit()
    return envelope(data)


@router.post("/admin/reference/food-categories", status_code=201)
def admin_create_category(
    payload: CategoryIn, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    data = admin_svc.create_category(db, admin, payload)
    db.commit()
    return envelope(data)


@router.patch("/admin/reference/food-categories/{code}")
def admin_update_category(
    code: str, payload: CategoryUpdate, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    data = admin_svc.update_category(db, admin, code, payload)
    db.commit()
    return envelope(data)


@router.patch("/admin/reference/measurement-units/{code}")
def admin_update_unit(
    code: str, payload: UnitUpdate, admin: Principal = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    data = admin_svc.update_unit(db, admin, code, payload.is_active)
    db.commit()
    return envelope(data)
