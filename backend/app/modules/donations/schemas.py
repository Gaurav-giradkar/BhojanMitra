from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.donations.eligibility import ITEM_FIELDS, RULE_TYPES
from app.modules.organizations.schemas import Address, Location

_STRICT = ConfigDict(extra="forbid", str_strip_whitespace=True)
ItemField = Literal[ITEM_FIELDS]  # type: ignore[valid-type]


class DonationItemIn(BaseModel):
    model_config = _STRICT
    food_category_code: str = Field(min_length=1, max_length=40)
    food_description: str = Field(min_length=1, max_length=500)
    quantity_value: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit_code: str = Field(min_length=1, max_length=24)
    prepared_at: datetime | None = None
    declared_use_by_at: datetime | None = None
    handling_notes: str | None = Field(default=None, max_length=2000)


class DonationIn(BaseModel):
    """API_SPECIFICATION.md §10.1. Status, reference and derived quantities are not accepted."""

    model_config = _STRICT
    pickup_address: Address
    pickup_location: Location | None = None
    available_from: datetime
    available_until: datetime
    items: list[DonationItemIn] = Field(min_length=1, max_length=20)
    donor_notes: str | None = Field(default=None, max_length=2000)
    declaration_codes: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _window(self) -> "DonationIn":
        for v in (self.available_from, self.available_until):
            if v.tzinfo is None:
                raise ValueError("Times must include a timezone.")
        if self.available_until <= self.available_from:
            raise ValueError("available_until must be later than available_from.")
        return self


class SubmitIn(BaseModel):
    model_config = _STRICT
    declaration_codes: list[str] | None = Field(default=None, max_length=50)


class CancelIn(BaseModel):
    model_config = _STRICT
    reason: str | None = Field(default=None, max_length=1000)


class RequestedInformation(BaseModel):
    model_config = _STRICT
    item_fields: list[ItemField] = Field(default_factory=list)
    declaration_codes: list[str] = Field(default_factory=list, max_length=50)
    question: str | None = Field(default=None, max_length=1000)


class ReviewIn(BaseModel):
    model_config = _STRICT
    decision: Literal["APPROVE", "REJECT", "REQUEST_INFORMATION"]
    reason: str = Field(min_length=1, max_length=2000)
    policy_version: str | None = Field(default=None, max_length=40)
    requested_information: RequestedInformation | None = None


class ItemInformation(BaseModel):
    model_config = _STRICT
    item_id: str
    prepared_at: datetime | None = None
    declared_use_by_at: datetime | None = None
    handling_notes: str | None = Field(default=None, max_length=2000)


class EligibilityInformationIn(BaseModel):
    model_config = _STRICT
    items: list[ItemInformation] = Field(default_factory=list, max_length=20)
    declaration_codes: list[str] = Field(default_factory=list, max_length=50)
    response_note: str | None = Field(default=None, max_length=2000)


class PolicyRule(BaseModel):
    model_config = _STRICT
    code: str = Field(pattern=r"^[A-Z0-9_]{2,60}$")
    type: Literal[RULE_TYPES]  # type: ignore[valid-type]
    outcome: Literal["FAIL", "REVIEW_REQUIRED"]
    missing_outcome: Literal["FAIL", "REVIEW_REQUIRED"] | None = None
    safe_message: str = Field(min_length=1, max_length=500)
    category_codes: list[str] = Field(default_factory=list, max_length=50)
    text: str | None = Field(default=None, max_length=1000)
    field: ItemField | None = None
    max_hours: Decimal | None = Field(default=None, gt=0, max_digits=8, decimal_places=2)

    @model_validator(mode="after")
    def _params(self) -> "PolicyRule":
        need = {"DECLARATION": "text", "REQUIRED_FIELD": "field", "MAX_HOURS_PREPARED_TO_AVAILABLE_UNTIL": "max_hours"}
        attr = need.get(self.type)
        if attr and getattr(self, attr) in (None, ""):
            raise ValueError(f"{self.type} rules require '{attr}'.")
        return self


class PolicyIn(BaseModel):
    model_config = _STRICT
    version: str = Field(pattern=r"^[A-Za-z0-9._-]{1,40}$")
    notes: str | None = Field(default=None, max_length=4000)
    rules: list[PolicyRule] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _unique(self) -> "PolicyIn":
        codes = [r.code for r in self.rules]
        if len(codes) != len(set(codes)):
            raise ValueError("Rule codes must be unique.")
        return self


class PolicyUpdate(BaseModel):
    model_config = _STRICT
    notes: str | None = Field(default=None, max_length=4000)
    rules: list[PolicyRule] | None = Field(default=None, max_length=100)


class PublishIn(BaseModel):
    model_config = _STRICT
    approved_by_name: str = Field(min_length=1, max_length=200)
    approval_reference: str = Field(min_length=1, max_length=200)


class CategoryIn(BaseModel):
    model_config = _STRICT
    code: str = Field(pattern=r"^[A-Z0-9_]{2,40}$")
    display_name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)


class CategoryUpdate(BaseModel):
    model_config = _STRICT
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class UnitUpdate(BaseModel):
    model_config = _STRICT
    is_active: bool
