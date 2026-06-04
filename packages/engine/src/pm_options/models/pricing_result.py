"""Serializable pricing result models."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from pm_options.models.greeks_result import GreeksResultModel
from pm_options.models.option import Option


class PricingModelUsed(StrEnum):
    LOGIT_NORMAL = "logit_normal"
    JUMP_DIFFUSION = "jump_diffusion"
    TERMINAL_MIXTURE = "terminal_mixture"
    RANGE_BUCKET = "range_bucket"


class PricingResult(BaseModel):
    """Complete pricing output for a single option contract."""

    model_config = ConfigDict(frozen=True)

    option: Option
    price: float = Field(ge=0.0, le=1.0)
    bid: float = Field(ge=0.0, le=1.0)
    ask: float = Field(ge=0.0, le=1.0)
    greeks: GreeksResultModel
    model_used: PricingModelUsed
    reference_price: float | None = Field(default=None, ge=0.0, le=1.0)
    reference_model_used: PricingModelUsed | None = None
    reference_price_std_error: float | None = Field(default=None, ge=0.0)
    cumulative_variance: float = Field(ge=0.0)
    implied_vol: float = Field(ge=0.0)
    pricing_timestamp: datetime
    validation_passed: bool

    @field_validator("pricing_timestamp")
    @classmethod
    def _validate_timezone_aware_pricing_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("pricing_timestamp must be timezone-aware")
        return value
