from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.auth.service import Principal


class MeUser(BaseModel):
    id: UUID
    email: str | None
    display_name: str
    phone: str | None
    status: str
    last_login_at: datetime | None
    created_at: datetime


class MeMembership(BaseModel):
    id: UUID
    organization_id: UUID
    organization_type: str
    organization_display_name: str
    verification_status: str
    operational_status: str
    review_state: str | None = None
    membership_role: str
    status: str


class MeVolunteer(BaseModel):
    id: UUID
    verification_status: str
    availability_status: str


class MeResponse(BaseModel):
    user: MeUser
    memberships: list[MeMembership]
    volunteer_profile: MeVolunteer | None
    is_platform_admin: bool
    capabilities: dict[str, bool]

    @classmethod
    def from_principal(cls, p: Principal, states: dict | None = None) -> "MeResponse":
        u = p.user
        return cls(
            user=MeUser.model_validate(u, from_attributes=True),
            memberships=[
                MeMembership(
                    id=m.id,
                    organization_id=m.organization_id,
                    organization_type=m.organization.organization_type,
                    organization_display_name=m.organization.display_name,
                    verification_status=m.organization.verification_status,
                    operational_status=m.organization.operational_status,
                    review_state=(states or {}).get(m.organization_id),
                    membership_role=m.membership_role,
                    status=m.status,
                )
                for m in p.memberships
            ],
            volunteer_profile=MeVolunteer.model_validate(p.volunteer_profile, from_attributes=True)
            if p.volunteer_profile
            else None,
            is_platform_admin=p.is_platform_admin,
            capabilities=p.capabilities(),
        )


class MeUpdate(BaseModel):
    """PATCH /me may change only editable profile fields (API_SPECIFICATION.md §8)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=32, pattern=r"^\+?[0-9][0-9 \-]{5,30}$")
