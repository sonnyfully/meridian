"""Full option chain models for engine-facing orchestration."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from pm_options.models.contract import Contract
from pm_options.models.pricing_result import PricingResult
from pm_options.models.vol_params import CatalystEvent, VolSurfaceSnapshot


class OptionChain(BaseModel):
    """Typed full option chain for one underlying market."""

    model_config = ConfigDict(frozen=True)

    underlying: Contract
    expiries: list[datetime]
    strikes: list[float]
    calls: list[list[PricingResult]]
    puts: list[list[PricingResult]]
    vol_surface: VolSurfaceSnapshot
    events_in_range: list[CatalystEvent]
    generated_at: datetime

    @field_validator("generated_at")
    @classmethod
    def _validate_timezone_aware_generated_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("generated_at must be timezone-aware")
        return value

    @field_validator("expiries")
    @classmethod
    def _validate_expiries_timezone_aware(cls, values: list[datetime]) -> list[datetime]:
        for value in values:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("All expiries must be timezone-aware")
        return values

    @model_validator(mode="after")
    def _validate_matrix_shapes(self) -> OptionChain:
        expiry_count = len(self.expiries)
        strike_count = len(self.strikes)
        if len(self.calls) != expiry_count:
            raise ValueError("calls row count must equal len(expiries)")
        if len(self.puts) != expiry_count:
            raise ValueError("puts row count must equal len(expiries)")
        if any(len(row) != strike_count for row in self.calls):
            raise ValueError("Each calls row must equal len(strikes)")
        if any(len(row) != strike_count for row in self.puts):
            raise ValueError("Each puts row must equal len(strikes)")
        return self
