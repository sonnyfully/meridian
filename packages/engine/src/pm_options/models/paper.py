"""Paper trading and risk-layer models."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from pm_options.models.option import Option


def _validate_timezone_aware(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value


class PositionSide(StrEnum):
    LONG = "long"
    SHORT = "short"


class PaperOrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class PaperRollLeg(StrEnum):
    CLOSE = "close"
    OPEN = "open"


class PaperPositionAttribution(BaseModel):
    """Persistent attribution state for one open paper position."""

    model_config = ConfigDict(frozen=True)

    delta_pnl: float = 0.0
    theta_pnl: float = 0.0
    vega_pnl: float = 0.0
    residual_pnl: float = 0.0
    attributed_through: datetime | None = None
    baseline_underlying_mid: float | None = Field(default=None, ge=0.0, le=1.0)
    baseline_mark_price: float | None = Field(default=None, ge=0.0, le=1.0)
    baseline_implied_vol: float | None = Field(default=None, ge=0.0)
    baseline_delta: float | None = None
    baseline_theta: float | None = None
    baseline_vega: float | None = None
    baseline_timestamp: datetime | None = None

    @field_validator("attributed_through", "baseline_timestamp")
    @classmethod
    def _validate_optional_attribution_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _validate_timezone_aware(value, "position attribution datetime")


class PaperPosition(BaseModel):
    """Open in-memory paper position."""

    model_config = ConfigDict(frozen=True)

    option: Option
    quantity: int = Field(gt=0)
    avg_entry_price: float = Field(ge=0.0, le=1.0)
    side: PositionSide
    opened_at: datetime
    mark_price: float | None = Field(default=None, ge=0.0, le=1.0)
    last_marked_at: datetime | None = None
    attribution: PaperPositionAttribution = Field(default_factory=PaperPositionAttribution)

    @field_validator("opened_at")
    @classmethod
    def _validate_opened_at(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "opened_at")

    @field_validator("last_marked_at")
    @classmethod
    def _validate_last_marked_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _validate_timezone_aware(value, "last_marked_at")


class PaperFill(BaseModel):
    """Executed paper fill against the engine quote."""

    model_config = ConfigDict(frozen=True)

    option: Option
    side: PaperOrderSide
    quantity: int = Field(gt=0)
    fill_price: float = Field(ge=0.0, le=1.0)
    filled_at: datetime
    roll_id: str | None = None
    roll_leg: PaperRollLeg | None = None

    @field_validator("filled_at")
    @classmethod
    def _validate_filled_at(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "filled_at")

    @field_validator("roll_id")
    @classmethod
    def _validate_optional_roll_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class PaperPortfolio(BaseModel):
    """In-memory paper portfolio state."""

    model_config = ConfigDict(frozen=True)

    positions: list[PaperPosition] = Field(default_factory=list)
    fills: list[PaperFill] = Field(default_factory=list)
    cash: float = 0.0
    reserved_margin: float = 0.0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    aggregate_delta: float = 0.0
    aggregate_gamma: float = 0.0
    aggregate_vega: float = 0.0
    aggregate_theta: float = 0.0
    concentration_by_contract: dict[str, float] = Field(default_factory=dict)
    concentration_by_category: dict[str, float] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    last_updated: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("last_updated")
    @classmethod
    def _validate_last_updated(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "last_updated")


class PortfolioGreeksSummary(BaseModel):
    """Aggregate portfolio Greeks."""

    model_config = ConfigDict(frozen=True)

    delta: float = 0.0
    gamma: float = 0.0
    vega: float = 0.0
    theta: float = 0.0
    warnings: list[str] = Field(default_factory=list)


class PortfolioExposureSummary(BaseModel):
    """Marked notional and concentration exposure summary."""

    model_config = ConfigDict(frozen=True)

    contract_notionals: dict[str, float] = Field(default_factory=dict)
    category_notionals: dict[str, float] = Field(default_factory=dict)
    total_abs_notional: float = 0.0
    concentration_by_contract: dict[str, float] = Field(default_factory=dict)
    concentration_by_category: dict[str, float] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class RiskIssue(BaseModel):
    """Structured risk limit issue."""

    model_config = ConfigDict(frozen=True)

    check: str
    severity: str
    message: str
    context: dict[str, str | int | float] = Field(default_factory=dict)


class RiskCheckReport(BaseModel):
    """Structured risk-check result."""

    model_config = ConfigDict(frozen=True)

    passed: bool
    issues: list[RiskIssue] = Field(default_factory=list)


class CircuitBreakerState(BaseModel):
    """Operational circuit-breaker output state."""

    model_config = ConfigDict(frozen=True)

    level: str | None = None
    halt_trading: bool = False
    halt_minutes: int = 0
    widen_spreads: bool = False
    halt_quoting: bool = False
    messages: list[str] = Field(default_factory=list)


class PortfolioTransitionResult(BaseModel):
    """Full result of simulating a paper fill through the risk layer."""

    model_config = ConfigDict(frozen=True)

    portfolio: PaperPortfolio
    pre_trade_checks: RiskCheckReport
    post_trade_checks: RiskCheckReport
    circuit_breaker_state: CircuitBreakerState
    fill_applied: bool
    warnings: list[str] = Field(default_factory=list)
