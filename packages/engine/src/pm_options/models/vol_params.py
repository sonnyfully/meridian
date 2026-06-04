"""Catalyst and volatility surface snapshot models."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from pm_options.core.vol_surface import VolSurfaceResult
from pm_options.data.event_calendar import CalendarEvent


class CatalystEvent(BaseModel):
    """Serializable catalyst event used by engine and API layers."""

    model_config = ConfigDict(frozen=True)

    name: str
    event_time: datetime
    category: str
    expected_vol_impact: float = Field(ge=0.0)
    kernel_bandwidth: float = Field(gt=0.0)
    status: Literal["upcoming", "fired"] = "upcoming"
    fired_at: datetime | None = None

    @field_validator("name", "category")
    @classmethod
    def _validate_non_empty_str(cls, value: str) -> str:
        if not value:
            raise ValueError("Field must be non-empty")
        return value

    @field_validator("event_time")
    @classmethod
    def _validate_timezone_aware_event_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("event_time must be timezone-aware")
        return value

    @field_validator("fired_at")
    @classmethod
    def _validate_timezone_aware_fired_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return value
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("fired_at must be timezone-aware")
        return value

    @classmethod
    def from_calendar(cls, event: CalendarEvent, category: str) -> CatalystEvent:
        return cls(
            name=event.name,
            event_time=event.event_time,
            category=category,
            expected_vol_impact=event.vol_impact,
            kernel_bandwidth=event.bandwidth_days,
        )


class VolSurfaceSnapshot(BaseModel):
    """Serializable wrapper around the core volatility surface result."""

    model_config = ConfigDict(frozen=True)

    underlying_price: float = Field(ge=0.0, le=1.0)
    strikes: list[float]
    taus: list[float]
    base_sigma_x: float = Field(gt=0.0)
    implied_vols: list[list[float]]
    cumulative_variances: list[list[float]]
    butterfly_ok: bool
    calendar_ok: bool

    @classmethod
    def from_core(cls, surface: VolSurfaceResult) -> VolSurfaceSnapshot:
        return cls(
            underlying_price=surface.underlying_price,
            strikes=surface.strikes.tolist(),
            taus=surface.taus.tolist(),
            base_sigma_x=surface.base_sigma_x,
            implied_vols=surface.implied_vols.tolist(),
            cumulative_variances=surface.cumulative_variances.tolist(),
            butterfly_ok=surface.diagnostics.butterfly_ok,
            calendar_ok=surface.diagnostics.calendar_ok,
        )
