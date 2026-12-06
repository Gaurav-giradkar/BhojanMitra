from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

OrgType = Literal["DONOR", "RECIPIENT"]
Decision = Literal["APPROVE", "REJECT", "REQUEST_INFORMATION", "SUSPEND", "REINSTATE"]
_STRICT = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Address(BaseModel):
    model_config = _STRICT
    line1: str = Field(min_length=1, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    locality: str | None = Field(default=None, max_length=120)
    city: str = Field(min_length=1, max_length=120)
    region: str = Field(min_length=1, max_length=120)
    postal_code: str | None = Field(default=None, max_length=20)
    country_code: str = Field(min_length=2, max_length=2, pattern=r"^[A-Z]{2}$")


class Location(BaseModel):
    model_config = _STRICT
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


_PHONE = r"^\+?[0-9][0-9 \-]{5,30}$"


class OrganizationCreate(BaseModel):
    """API_SPECIFICATION.md §9.1. Status fields are not accepted (extra=forbid)."""

    model_config = _STRICT
    organization_type: OrgType
    legal_name: str = Field(min_length=1, max_length=200)
    display_name: str = Field(min_length=1, max_length=160)
    registration_reference: str | None = Field(default=None, max_length=100)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32, pattern=_PHONE)
    address: Address
    location: Location | None = None


class OrganizationUpdate(BaseModel):
    """Editable fields only; organization_type and statuses cannot change here."""

    model_config = _STRICT
    legal_name: str | None = Field(default=None, min_length=1, max_length=200)
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    registration_reference: str | None = Field(default=None, max_length=100)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32, pattern=_PHONE)
    address: Address | None = None
    location: Location | None = None


class DecisionIn(BaseModel):
    model_config = _STRICT
    decision: Decision
    reason: str | None = Field(default=None, max_length=2000)
    reference_ids: list[str] = Field(default_factory=list, max_length=20)


class VerificationEventOut(BaseModel):
    id: UUID
    decision: str
    reason: str | None
    reference_ids: list[str]
    actor_user_id: UUID
    actor_display_name: str
    created_at: datetime
