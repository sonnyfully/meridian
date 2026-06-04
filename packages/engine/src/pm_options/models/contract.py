"""Minimal normalized contract models for external market data."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ContractStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    SETTLED = "settled"


class MarketFamily(StrEnum):
    BINARY = "binary"
    RANGE_BUCKET = "range_bucket"
    PARTITION_BUCKET = "partition_bucket"


class Contract(BaseModel):
    """Normalized representation of an underlying prediction market contract."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    series_ticker: str
    title: str
    current_price: float = Field(ge=0.0, le=1.0)
    bid: float = Field(ge=0.0, le=1.0)
    ask: float = Field(ge=0.0, le=1.0)
    volume_24h: float = Field(ge=0.0)
    open_interest: float = Field(ge=0.0)
    resolution_date: datetime
    status: ContractStatus
    category: str
    market_family: MarketFamily = MarketFamily.BINARY
    family_id: str | None = None

    @field_validator("ticker", "series_ticker", "title", "category")
    @classmethod
    def _validate_non_empty_str(cls, value: str) -> str:
        if not value:
            raise ValueError("Field must be non-empty")
        return value

    @field_validator("family_id")
    @classmethod
    def _validate_optional_family_id(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if not value:
            raise ValueError("family_id must be non-empty when provided")
        return value

    @field_validator("resolution_date")
    @classmethod
    def _validate_timezone_aware_resolution_date(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("resolution_date must be timezone-aware")
        return value
