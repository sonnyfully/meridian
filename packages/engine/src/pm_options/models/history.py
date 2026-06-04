"""Historical market snapshot models."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from pm_options.models.contract import Contract
from pm_options.models.option import OptionType
from pm_options.models.option_chain import OptionChain
from pm_options.models.pricing_result import PricingResult


class HistoricalPricePoint(BaseModel):
    """Append-only market snapshot used by the local history store."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    series_ticker: str
    timestamp: datetime
    mid_price: float = Field(ge=0.0, le=1.0)
    bid: float = Field(ge=0.0, le=1.0)
    ask: float = Field(ge=0.0, le=1.0)
    last_price: float = Field(ge=0.0, le=1.0)
    volume_24h: float = Field(ge=0.0)
    open_interest: float = Field(ge=0.0)

    @field_validator("ticker", "series_ticker")
    @classmethod
    def _validate_non_empty_str(cls, value: str) -> str:
        if not value:
            raise ValueError("Field must be non-empty")
        return value

    @field_validator("timestamp")
    @classmethod
    def _validate_timezone_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return value

    @classmethod
    def from_contract(
        cls,
        contract: Contract,
        timestamp: datetime,
    ) -> HistoricalPricePoint:
        """Create a history point from a normalized Contract snapshot."""
        return cls(
            ticker=contract.ticker,
            series_ticker=contract.series_ticker,
            timestamp=timestamp,
            mid_price=(contract.bid + contract.ask) / 2.0,
            bid=contract.bid,
            ask=contract.ask,
            last_price=contract.current_price,
            volume_24h=contract.volume_24h,
            open_interest=contract.open_interest,
        )


class MarketAnalyticsHistoryPoint(BaseModel):
    """Append-only analytics snapshot for one recomputed option chain."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    timestamp: datetime
    underlying_mid: float = Field(ge=0.0, le=1.0)
    atm_iv: float = Field(ge=0.0)
    event_signature: list[str]

    @field_validator("ticker")
    @classmethod
    def _validate_ticker(cls, value: str) -> str:
        if not value:
            raise ValueError("ticker must be non-empty")
        return value

    @field_validator("timestamp")
    @classmethod
    def _validate_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        return value

    @classmethod
    def from_chain(cls, chain: OptionChain) -> "MarketAnalyticsHistoryPoint":
        closest_index = min(
            range(len(chain.strikes)),
            key=lambda index: abs(chain.strikes[index] - chain.underlying.current_price),
        )
        atm_iv = float(chain.vol_surface.implied_vols[0][closest_index])
        signature = sorted(
            [
                "|".join(
                    [
                        event.name,
                        event.event_time.isoformat(),
                        event.category,
                        f"{float(event.expected_vol_impact):.6f}",
                        f"{float(event.kernel_bandwidth):.6f}",
                    ]
                )
                for event in chain.events_in_range
            ]
        )
        return cls(
            ticker=chain.underlying.ticker,
            timestamp=chain.generated_at,
            underlying_mid=float((chain.underlying.bid + chain.underlying.ask) / 2.0),
            atm_iv=atm_iv,
            event_signature=signature,
        )


class OptionHistoryPoint(BaseModel):
    """Append-only snapshot for one priced option contract."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    timestamp: datetime
    expiry: datetime
    strike: float = Field(gt=0.0, lt=1.0)
    option_type: OptionType
    mark_price: float = Field(ge=0.0, le=1.0)
    bid: float = Field(ge=0.0, le=1.0)
    ask: float = Field(ge=0.0, le=1.0)
    mid_price: float = Field(ge=0.0, le=1.0)
    implied_vol: float = Field(ge=0.0)
    delta: float
    gamma: float
    vega: float
    theta: float

    @field_validator("ticker")
    @classmethod
    def _validate_option_history_ticker(cls, value: str) -> str:
        if not value:
            raise ValueError("ticker must be non-empty")
        return value

    @field_validator("timestamp", "expiry")
    @classmethod
    def _validate_option_history_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("option history datetime must be timezone-aware")
        return value

    @classmethod
    def from_pricing(cls, pricing: PricingResult) -> "OptionHistoryPoint":
        return cls(
            ticker=pricing.option.underlying.ticker,
            timestamp=pricing.pricing_timestamp,
            expiry=pricing.option.expiry,
            strike=float(pricing.option.strike),
            option_type=pricing.option.option_type,
            mark_price=float(pricing.price),
            bid=float(pricing.bid),
            ask=float(pricing.ask),
            mid_price=float((pricing.bid + pricing.ask) / 2.0),
            implied_vol=float(pricing.implied_vol),
            delta=float(pricing.greeks.delta),
            gamma=float(pricing.greeks.gamma),
            vega=float(pricing.greeks.vega),
            theta=float(pricing.greeks.theta),
        )
