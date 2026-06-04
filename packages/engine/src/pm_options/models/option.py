"""Option definition models for engine-facing orchestration."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from pm_options.models.contract import Contract


class OptionType(StrEnum):
    CALL = "call"
    PUT = "put"


class LifecyclePhase(StrEnum):
    EARLY = "early"
    CATALYST = "catalyst"
    TERMINAL = "terminal"


def lifecycle_phase_for_expiry(expiry: datetime, resolution_date: datetime) -> LifecyclePhase:
    """Determine lifecycle phase from time between option expiry and resolution."""
    if expiry.tzinfo is None or expiry.utcoffset() is None:
        raise ValueError("expiry must be timezone-aware")
    remaining_days = (resolution_date - expiry).total_seconds() / (24.0 * 60.0 * 60.0)
    if remaining_days < 7.0:
        return LifecyclePhase.TERMINAL
    if remaining_days < 90.0:
        return LifecyclePhase.CATALYST
    return LifecyclePhase.EARLY


class Option(BaseModel):
    """Typed option contract definition."""

    model_config = ConfigDict(frozen=True)

    underlying: Contract
    option_type: OptionType
    strike: float = Field(gt=0.0, lt=1.0)
    expiry: datetime
    lifecycle_phase: LifecyclePhase

    @field_validator("expiry")
    @classmethod
    def _validate_timezone_aware_expiry(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expiry must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_expiry_before_resolution(self) -> Option:
        if self.expiry >= self.underlying.resolution_date:
            raise ValueError("expiry must be before underlying.resolution_date")
        return self

    @classmethod
    def from_underlying(
        cls,
        underlying: Contract,
        option_type: OptionType,
        strike: float,
        expiry: datetime,
    ) -> Option:
        """Construct an Option and derive lifecycle phase centrally."""
        return cls(
            underlying=underlying,
            option_type=option_type,
            strike=strike,
            expiry=expiry,
            lifecycle_phase=lifecycle_phase_for_expiry(expiry, underlying.resolution_date),
        )
