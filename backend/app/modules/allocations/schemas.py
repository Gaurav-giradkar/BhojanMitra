from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

_STRICT = ConfigDict(extra="forbid", str_strip_whitespace=True)
_QTY = Field(gt=0, max_digits=14, decimal_places=3)


def _aware(*vals: datetime) -> None:
    if any(v.tzinfo is None for v in vals):
        raise ValueError("Times must include a timezone.")


class RequestIn(BaseModel):
    model_config = _STRICT
    food_category_code: str = Field(min_length=1, max_length=40)
    quantity_value: Decimal = _QTY
    unit_code: str = Field(min_length=1, max_length=24)
    required_by: datetime
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _tz(self) -> "RequestIn":
        _aware(self.required_by)
        return self


class WindowIn(BaseModel):
    model_config = _STRICT
    starts_at: datetime
    ends_at: datetime
    max_quantity: Decimal = _QTY
    unit_code: str = Field(min_length=1, max_length=24)
    notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _order(self) -> "WindowIn":
        _aware(self.starts_at, self.ends_at)
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be later than starts_at.")
        return self


class ReasonIn(BaseModel):
    model_config = _STRICT
    reason: str = Field(min_length=1, max_length=2000)


class OptionalReasonIn(BaseModel):
    model_config = _STRICT
    reason: str | None = Field(default=None, max_length=2000)


class AllocationItemIn(BaseModel):
    model_config = _STRICT
    donation_item_id: UUID
    quantity_value: Decimal = _QTY


class AllocationIn(BaseModel):
    model_config = _STRICT
    donation_id: UUID
    request_id: UUID
    capacity_window_id: UUID
    quantity_value: Decimal = _QTY
    reason: str = Field(min_length=1, max_length=2000)
    donation_category_code: str | None = Field(default=None, min_length=1, max_length=40)
    expires_in_minutes: int | None = Field(default=None, ge=5, le=2880)
    # Exact donation items reserved; may be omitted only when the bucket holds exactly one item.
    items: list[AllocationItemIn] | None = Field(default=None, min_length=1, max_length=50)


class IncreaseIn(BaseModel):
    model_config = _STRICT
    additional_quantity: Decimal = _QTY
    reason: str = Field(min_length=1, max_length=2000)


class CoordinationIn(BaseModel):
    model_config = _STRICT
    coordination_status: Literal["PICKUP_ARRANGED", "HANDED_OVER"]
    note: str | None = Field(default=None, max_length=2000)


class ProvenanceResolutionIn(BaseModel):
    model_config = _STRICT
    items: list[AllocationItemIn] = Field(min_length=1, max_length=50)
    reason: str = Field(min_length=1, max_length=2000)
