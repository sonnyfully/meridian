"""Durable SQLite-backed paper-trading storage and request/response models."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Iterable, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from pm_options.models import (
    OptionType,
    PaperFill,
    PaperOrderSide,
    PaperPortfolio,
    PaperRollLeg,
    PortfolioTransitionResult,
)
from pm_options.risk._config import get_risk_config_value


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _validate_timezone_aware(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _initial_paper_cash() -> float:
    return float(get_risk_config_value("paper_trading", "initial_cash", default=10000.0))


class PaperOrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"


class PaperTimeInForce(StrEnum):
    GTC = "gtc"
    GTD = "gtd"


class PaperOrderStatus(StrEnum):
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    WORKING = "working"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELED = "canceled"
    REJECTED = "rejected"
    EXPIRED = "expired"


class PaperRollStatus(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    REJECTED = "rejected"


class PaperRollMode(StrEnum):
    SIMPLE = "simple"
    STRATEGY = "strategy"


class PaperMatchingMode(StrEnum):
    CONTINUOUS = "continuous"
    BATCH = "batch"


class PaperLiquidityRole(StrEnum):
    MAKER = "maker"
    TAKER = "taker"
    BACKSTOP = "backstop"


class PaperAlertType(StrEnum):
    PRICE_CROSS = "price_cross"
    RISK_UTILIZATION = "risk_utilization"
    CATALYST_APPROACHING = "catalyst_approaching"


class PaperAlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class PaperReplayOrderStatus(StrEnum):
    WORKING = "working"
    FILLED = "filled"
    CANCELED = "canceled"
    REJECTED = "rejected"


class PaperAccountState(BaseModel):
    """Durable paper account state stored by the API backend."""

    model_config = ConfigDict(frozen=True)

    account_id: str
    portfolio: PaperPortfolio
    day_start_equity: float
    day_start_date: date
    created_at: datetime
    updated_at: datetime

    @field_validator("account_id")
    @classmethod
    def _validate_account_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("account_id must be non-empty")
        return value.strip()

    @field_validator("created_at", "updated_at")
    @classmethod
    def _validate_datetimes(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper account datetime")


class PaperOrder(BaseModel):
    """Durable paper order record."""

    model_config = ConfigDict(frozen=True)

    order_id: str
    account_id: str
    underlying_ticker: str
    option_type: OptionType
    strike: float = Field(gt=0.0, lt=1.0)
    expiry: datetime
    side: PaperOrderSide
    order_type: PaperOrderType
    time_in_force: PaperTimeInForce = PaperTimeInForce.GTC
    limit_price: float | None = Field(default=None, ge=0.0, le=1.0)
    expires_at: datetime | None = None
    quantity: int = Field(gt=0)
    filled_quantity: int = Field(ge=0)
    status: PaperOrderStatus
    status_reason: str | None = None
    roll_id: str | None = None
    roll_leg: PaperRollLeg | None = None
    created_at: datetime
    updated_at: datetime

    @field_validator("order_id", "account_id", "underlying_ticker")
    @classmethod
    def _validate_non_empty_str(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must be non-empty")
        return value.strip()

    @field_validator("roll_id")
    @classmethod
    def _validate_optional_roll_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("expiry", "created_at", "updated_at")
    @classmethod
    def _validate_datetime_fields(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper order datetime")

    @field_validator("expires_at")
    @classmethod
    def _validate_optional_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _validate_timezone_aware(value, "expires_at")

    @field_validator("filled_quantity")
    @classmethod
    def _validate_filled_quantity(cls, value: int, info) -> int:
        quantity = info.data.get("quantity")
        if quantity is not None and value > quantity:
            raise ValueError("filled_quantity cannot exceed quantity")
        return value

    @computed_field
    @property
    def remaining_quantity(self) -> int:
        return max(self.quantity - self.filled_quantity, 0)

    @model_validator(mode="after")
    def _validate_order_configuration(self) -> PaperOrder:
        if self.order_type == PaperOrderType.LIMIT and self.limit_price is None:
            raise ValueError("limit_price is required for limit orders")
        if self.time_in_force == PaperTimeInForce.GTD and self.expires_at is None:
            raise ValueError("expires_at is required for GTD orders")
        return self


class PaperPortfolioResponse(BaseModel):
    """UI-facing portfolio response payload."""

    model_config = ConfigDict(frozen=True)

    account_id: str
    portfolio: PaperPortfolio
    day_start_equity: float
    daily_pnl: float
    reserved_order_cash: float = 0.0
    reserved_order_margin: float = 0.0
    available_to_trade: float = 0.0


class PaperOrderRequest(BaseModel):
    """Paper order submission request."""

    model_config = ConfigDict(frozen=True)

    underlying_ticker: str
    option_type: OptionType
    strike: float = Field(gt=0.0, lt=1.0)
    expiry: datetime
    side: PaperOrderSide
    quantity: int = Field(gt=0)
    profile: str = "trading"
    order_type: PaperOrderType = PaperOrderType.MARKET
    limit_price: float | None = Field(default=None, ge=0.0, le=1.0)
    time_in_force: PaperTimeInForce = PaperTimeInForce.GTC
    expires_at: datetime | None = None

    @field_validator("underlying_ticker", "profile")
    @classmethod
    def _validate_non_empty_request_str(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must be non-empty")
        return value.strip()

    @field_validator("expiry")
    @classmethod
    def _validate_expiry(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "expiry")

    @field_validator("expires_at")
    @classmethod
    def _validate_request_expires_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _validate_timezone_aware(value, "expires_at")

    @model_validator(mode="after")
    def _validate_request_configuration(self) -> PaperOrderRequest:
        if self.order_type == PaperOrderType.LIMIT and self.limit_price is None:
            raise ValueError("limit_price is required for limit orders")
        if self.time_in_force == PaperTimeInForce.GTD and self.expires_at is None:
            raise ValueError("expires_at is required for GTD orders")
        return self


class ModifyPaperOrderRequest(BaseModel):
    """Allowed edits for a working order."""

    model_config = ConfigDict(frozen=True)

    limit_price: float | None = Field(default=None, ge=0.0, le=1.0)
    quantity: int | None = Field(default=None, gt=0)
    time_in_force: PaperTimeInForce | None = None
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def _validate_modify_expires_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _validate_timezone_aware(value, "expires_at")


class PaperOrderResult(PortfolioTransitionResult):
    """Order result payload including the affected order."""

    order: PaperOrder


class PaperRollContractLeg(BaseModel):
    """One contract leg in a strategy roll."""

    model_config = ConfigDict(frozen=True)

    option_type: OptionType
    strike: float = Field(gt=0.0, lt=1.0)
    expiry: datetime
    quantity: int = Field(gt=0)

    @field_validator("expiry")
    @classmethod
    def _validate_leg_expiry(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper roll leg datetime")


class PaperSimpleRollRequest(BaseModel):
    """Roll one existing position into a different option expiry."""

    model_config = ConfigDict(frozen=True)

    mode: Literal[PaperRollMode.SIMPLE] = PaperRollMode.SIMPLE
    underlying_ticker: str
    option_type: OptionType
    strike: float = Field(gt=0.0, lt=1.0)
    expiry: datetime
    target_expiry: datetime
    quantity: int = Field(gt=0)
    profile: str = "trading"
    order_type: PaperOrderType = PaperOrderType.MARKET

    @field_validator("underlying_ticker", "profile")
    @classmethod
    def _validate_roll_request_str(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must be non-empty")
        return value.strip()

    @field_validator("expiry", "target_expiry")
    @classmethod
    def _validate_roll_datetime(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper roll datetime")

    @model_validator(mode="after")
    def _validate_roll_request(self) -> "PaperSimpleRollRequest":
        if self.order_type != PaperOrderType.MARKET:
            raise ValueError("rolls currently support market execution only")
        if self.target_expiry == self.expiry:
            raise ValueError("target_expiry must differ from current expiry")
        return self


class PaperStrategyRollRequest(BaseModel):
    """Roll with explicit close and open legs."""

    model_config = ConfigDict(frozen=True)

    mode: Literal[PaperRollMode.STRATEGY]
    underlying_ticker: str
    profile: str = "trading"
    order_type: PaperOrderType = PaperOrderType.MARKET
    close_legs: list[PaperRollContractLeg]
    open_legs: list[PaperRollContractLeg]

    @field_validator("underlying_ticker", "profile")
    @classmethod
    def _validate_strategy_roll_request_str(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must be non-empty")
        return value.strip()

    @model_validator(mode="after")
    def _validate_strategy_roll_request(self) -> "PaperStrategyRollRequest":
        if self.order_type != PaperOrderType.MARKET:
            raise ValueError("strategy rolls currently support market execution only")
        if not self.close_legs:
            raise ValueError("strategy rolls require at least one close leg")
        if not self.open_legs:
            raise ValueError("strategy rolls require at least one open leg")
        return self


PaperRollRequest = PaperSimpleRollRequest | PaperStrategyRollRequest


class PaperRollExecutionLeg(BaseModel):
    """One leg outcome for a roll."""

    model_config = ConfigDict(frozen=True)

    phase: PaperRollLeg
    option_type: OptionType
    strike: float = Field(gt=0.0, lt=1.0)
    expiry: datetime
    quantity: int = Field(gt=0)
    result: PaperOrderResult | None = None
    message: str | None = None

    @field_validator("expiry")
    @classmethod
    def _validate_execution_expiry(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper roll execution datetime")


class PaperRollResult(BaseModel):
    """Result payload for one sequential-safe roll attempt."""

    model_config = ConfigDict(frozen=True)

    roll_id: str
    status: PaperRollStatus
    close_result: PaperOrderResult | None = None
    open_result: PaperOrderResult | None = None
    leg_results: list[PaperRollExecutionLeg] = Field(default_factory=list)
    message: str | None = None


class CreatePaperReplaySessionRequest(BaseModel):
    """Start a replay session for one underlying and time range."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    range: Literal["1h", "4h", "1d", "1w"] = "1d"
    initial_cash: float | None = Field(default=None, ge=0.0)

    @field_validator("ticker")
    @classmethod
    def _validate_replay_ticker(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("ticker must be non-empty")
        return value.strip()


class PaperReplayOrder(BaseModel):
    """One hypothetical replay order."""

    model_config = ConfigDict(frozen=True)

    order_id: str
    session_id: str
    ticker: str
    option_type: OptionType
    strike: float = Field(gt=0.0, lt=1.0)
    expiry: datetime
    side: PaperOrderSide
    quantity: int = Field(gt=0)
    filled_quantity: int = Field(ge=0)
    order_type: PaperOrderType
    limit_price: float | None = Field(default=None, ge=0.0, le=1.0)
    status: PaperReplayOrderStatus
    created_at: datetime
    updated_at: datetime
    status_reason: str | None = None

    @field_validator("order_id", "session_id", "ticker")
    @classmethod
    def _validate_replay_order_str(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must be non-empty")
        return value.strip()

    @field_validator("expiry", "created_at", "updated_at")
    @classmethod
    def _validate_replay_order_datetime(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper replay order datetime")

    @computed_field
    @property
    def remaining_quantity(self) -> int:
        return max(self.quantity - self.filled_quantity, 0)


class PaperReplayOrderRequest(BaseModel):
    """Submit a hypothetical order against the replay cursor."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    option_type: OptionType
    strike: float = Field(gt=0.0, lt=1.0)
    expiry: datetime
    side: PaperOrderSide
    quantity: int = Field(gt=0)
    order_type: PaperOrderType = PaperOrderType.MARKET
    limit_price: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("ticker")
    @classmethod
    def _validate_replay_order_request_ticker(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("ticker must be non-empty")
        return value.strip()

    @field_validator("expiry")
    @classmethod
    def _validate_replay_order_request_expiry(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper replay order expiry")

    @model_validator(mode="after")
    def _validate_replay_order_request(self) -> "PaperReplayOrderRequest":
        if self.order_type == PaperOrderType.LIMIT and self.limit_price is None:
            raise ValueError("limit_price is required for limit replay orders")
        return self


class PaperReplaySeekRequest(BaseModel):
    """Move a replay session to a new historical cursor."""

    model_config = ConfigDict(frozen=True)

    cursor_time: datetime

    @field_validator("cursor_time")
    @classmethod
    def _validate_replay_seek_time(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper replay cursor")


class PaperReplaySession(BaseModel):
    """Backend-owned hypothetical replay state."""

    model_config = ConfigDict(frozen=True)

    session_id: str
    ticker: str
    range: Literal["1h", "4h", "1d", "1w"]
    window_start: datetime
    window_end: datetime
    cursor_time: datetime
    portfolio: PaperPortfolio
    working_orders: list[PaperReplayOrder] = Field(default_factory=list)
    recent_orders: list[PaperReplayOrder] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    @field_validator("session_id", "ticker")
    @classmethod
    def _validate_replay_session_str(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must be non-empty")
        return value.strip()

    @field_validator("window_start", "window_end", "cursor_time", "created_at", "updated_at")
    @classmethod
    def _validate_replay_session_datetime(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper replay session datetime")


class PaperReplayOrderResult(BaseModel):
    """Replay-order response including the updated session."""

    model_config = ConfigDict(frozen=True)

    session: PaperReplaySession
    order: PaperReplayOrder
    fill: PaperFill | None = None
    message: str | None = None


class PaperOrdersResponse(BaseModel):
    """Working and recent order snapshot for one account."""

    model_config = ConfigDict(frozen=True)

    working_orders: list[PaperOrder]
    recent_orders: list[PaperOrder]
    reserved_order_cash: float
    reserved_order_margin: float
    available_to_trade: float


class RiskLimitUsage(BaseModel):
    """One configured limit with current utilization."""

    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    current: float
    limit: float
    utilization: float
    breached: bool


class ConcentrationSlice(BaseModel):
    """Concentration contribution for one contract or category."""

    model_config = ConfigDict(frozen=True)

    label: str
    value: float
    limit: float
    breached: bool


class RiskScenarioResult(BaseModel):
    """Deterministic stress scenario result."""

    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    description: str
    pnl: float
    equity: float


class PaperRiskResponse(BaseModel):
    """Backend-computed risk snapshot for one paper account."""

    model_config = ConfigDict(frozen=True)

    account_id: str
    equity: float
    cash: float
    reserved_margin: float
    reserved_order_cash: float
    reserved_order_margin: float
    available_to_trade: float
    capital_committed: float
    capital_utilization: float
    aggregate_delta: float
    aggregate_gamma: float
    aggregate_vega: float
    aggregate_theta: float
    limit_usage: list[RiskLimitUsage]
    concentration_by_contract: list[ConcentrationSlice]
    concentration_by_category: list[ConcentrationSlice]
    scenarios: list[RiskScenarioResult]
    warnings: list[str]
    updated_at: datetime


class PaperRiskWhatIfRequest(BaseModel):
    """Single-underlying shock request."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    shocked_mid: float = Field(gt=0.0, lt=1.0)

    @field_validator("ticker")
    @classmethod
    def _validate_ticker(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("ticker must be non-empty")
        return value.strip()


class RiskDeltaSummary(BaseModel):
    """Compact change summary between baseline and projected risk."""

    model_config = ConfigDict(frozen=True)

    equity: float
    unrealized_pnl: float
    aggregate_delta: float
    aggregate_gamma: float
    aggregate_vega: float
    aggregate_theta: float
    capital_utilization: float
    breached_limit_keys: list[str]


class PaperRiskWhatIfResponse(BaseModel):
    """Baseline and projected risk snapshots for one manual shock."""

    model_config = ConfigDict(frozen=True)

    baseline: PaperRiskResponse
    projected: PaperRiskResponse
    changes: RiskDeltaSummary


AlertDirection = Literal["above", "below"]


def _validate_alert_settings(alert_type: PaperAlertType, settings: dict[str, object], *, ticker: str | None) -> dict[str, object]:
    if alert_type == PaperAlertType.PRICE_CROSS:
        direction = str(settings.get("direction", "")).strip().lower()
        target_price = settings.get("target_price")
        if direction not in {"above", "below"}:
            raise ValueError("price_cross alerts require direction 'above' or 'below'")
        if ticker is None or not ticker.strip():
            raise ValueError("price_cross alerts require ticker")
        if not isinstance(target_price, (int, float)) or not 0.0 < float(target_price) < 1.0:
            raise ValueError("price_cross alerts require target_price in (0, 1)")
        return {
            "direction": cast(AlertDirection, direction),
            "target_price": float(target_price),
        }

    if alert_type == PaperAlertType.RISK_UTILIZATION:
        limit_key = str(settings.get("limit_key", "")).strip()
        threshold = settings.get("threshold")
        if not limit_key:
            raise ValueError("risk_utilization alerts require limit_key")
        if not isinstance(threshold, (int, float)) or float(threshold) < 0.0:
            raise ValueError("risk_utilization alerts require threshold >= 0")
        return {
            "limit_key": limit_key,
            "threshold": float(threshold),
        }

    if alert_type == PaperAlertType.CATALYST_APPROACHING:
        lead_minutes = settings.get("lead_minutes")
        if ticker is None or not ticker.strip():
            raise ValueError("catalyst_approaching alerts require ticker")
        if not isinstance(lead_minutes, int) or int(lead_minutes) <= 0:
            raise ValueError("catalyst_approaching alerts require positive lead_minutes")
        return {"lead_minutes": int(lead_minutes)}

    raise ValueError("Unsupported alert type")


class PaperAlertConfig(BaseModel):
    """Public alert configuration scoped to one account."""

    model_config = ConfigDict(frozen=True)

    id: str
    enabled: bool
    type: PaperAlertType
    ticker: str | None = None
    settings: dict[str, object]
    cooldown_seconds: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime

    @field_validator("id")
    @classmethod
    def _validate_alert_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("id must be non-empty")
        return value.strip()

    @field_validator("ticker")
    @classmethod
    def _validate_optional_ticker(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("created_at", "updated_at")
    @classmethod
    def _validate_alert_datetimes(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper alert datetime")

    @model_validator(mode="after")
    def _validate_settings(self) -> "PaperAlertConfig":
        normalized_settings = _validate_alert_settings(self.type, self.settings, ticker=self.ticker)
        object.__setattr__(self, "settings", normalized_settings)
        return self


class CreatePaperAlertRequest(BaseModel):
    """Create a new alert config."""

    model_config = ConfigDict(frozen=True)

    enabled: bool = True
    type: PaperAlertType
    ticker: str | None = None
    settings: dict[str, object]
    cooldown_seconds: int = Field(default=0, ge=0)

    @field_validator("ticker")
    @classmethod
    def _validate_create_ticker(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def _validate_create_settings(self) -> "CreatePaperAlertRequest":
        normalized_settings = _validate_alert_settings(self.type, self.settings, ticker=self.ticker)
        object.__setattr__(self, "settings", normalized_settings)
        return self


class UpdatePaperAlertRequest(BaseModel):
    """Patch an existing alert config."""

    model_config = ConfigDict(frozen=True)

    enabled: bool | None = None
    type: PaperAlertType | None = None
    ticker: str | None = None
    settings: dict[str, object] | None = None
    cooldown_seconds: int | None = Field(default=None, ge=0)

    @field_validator("ticker")
    @classmethod
    def _validate_update_ticker(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class PaperAlertsResponse(BaseModel):
    """Alert config list response."""

    model_config = ConfigDict(frozen=True)

    alerts: list[PaperAlertConfig]


class PaperAlertEvent(BaseModel):
    """Append-only triggered alert event."""

    model_config = ConfigDict(frozen=True)

    event_id: str
    alert_id: str
    triggered_at: datetime
    title: str
    message: str
    severity: PaperAlertSeverity
    read: bool = False

    @field_validator("event_id", "alert_id", "title", "message")
    @classmethod
    def _validate_non_empty_fields(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must be non-empty")
        return value.strip()

    @field_validator("triggered_at")
    @classmethod
    def _validate_triggered_at(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "triggered_at")


class PaperAlertEventsResponse(BaseModel):
    """Recent alert events for one account."""

    model_config = ConfigDict(frozen=True)

    events: list[PaperAlertEvent]


class PaperPushSubscription(BaseModel):
    """Stored service-worker subscription for alert delivery."""

    model_config = ConfigDict(frozen=True)

    subscription_id: str
    account_id: str
    endpoint: str
    key_p256dh: str
    key_auth: str
    enabled: bool = True
    created_at: datetime
    updated_at: datetime
    last_error: str | None = None

    @field_validator("subscription_id", "account_id", "endpoint", "key_p256dh", "key_auth")
    @classmethod
    def _validate_push_subscription_str(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must be non-empty")
        return value.strip()

    @field_validator("created_at", "updated_at")
    @classmethod
    def _validate_push_subscription_datetime(cls, value: datetime) -> datetime:
        return _validate_timezone_aware(value, "paper push subscription datetime")


class CreatePaperPushSubscriptionRequest(BaseModel):
    """Register a service-worker subscription for alert delivery."""

    model_config = ConfigDict(frozen=True)

    endpoint: str
    key_p256dh: str
    key_auth: str
    enabled: bool = True

    @field_validator("endpoint", "key_p256dh", "key_auth")
    @classmethod
    def _validate_create_push_subscription_str(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must be non-empty")
        return value.strip()


class PaperPushSubscriptionsResponse(BaseModel):
    """List response for push subscriptions."""

    model_config = ConfigDict(frozen=True)

    subscriptions: list[PaperPushSubscription]


class StoredPaperAlertConfig(PaperAlertConfig):
    """Internal alert config with evaluation state."""

    account_id: str
    last_triggered_at: datetime | None = None
    last_signal: str | None = None

    @field_validator("account_id")
    @classmethod
    def _validate_account_id_value(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("account_id must be non-empty")
        return value.strip()

    @field_validator("last_triggered_at")
    @classmethod
    def _validate_last_triggered_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _validate_timezone_aware(value, "last_triggered_at")

    def public(self) -> PaperAlertConfig:
        return PaperAlertConfig.model_validate(self.model_dump(mode="python", exclude={"account_id", "last_triggered_at", "last_signal"}))


class PaperEventMessage(BaseModel):
    """Account-scoped realtime paper event."""

    model_config = ConfigDict(frozen=True)

    type: str
    account_id: str
    order: PaperOrder
    fill: PaperFill | None = None
    message: str | None = None
    liquidity_role: PaperLiquidityRole | None = None


class PaperBookLevel(BaseModel):
    """Aggregated participant depth at one price level."""

    model_config = ConfigDict(frozen=True)

    price: float = Field(ge=0.0, le=1.0)
    quantity: int = Field(ge=0)
    order_count: int = Field(ge=0)


class PaperBookSnapshot(BaseModel):
    """Realtime/REST snapshot for one option book."""

    model_config = ConfigDict(frozen=True)

    underlying_ticker: str
    expiry: datetime
    strike: float = Field(gt=0.0, lt=1.0)
    option_type: OptionType
    mode: PaperMatchingMode
    bids: list[PaperBookLevel]
    asks: list[PaperBookLevel]
    model_bid: float = Field(ge=0.0, le=1.0)
    model_ask: float = Field(ge=0.0, le=1.0)
    model_price: float = Field(ge=0.0, le=1.0)
    updated_at: datetime
    next_auction_at: datetime | None = None
    indicative_clearing_price: float | None = Field(default=None, ge=0.0, le=1.0)
    indicative_matched_quantity: int | None = Field(default=None, ge=0)

    @field_validator("underlying_ticker")
    @classmethod
    def _validate_book_ticker(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("underlying_ticker must be non-empty")
        return value.strip()

    @field_validator("expiry", "updated_at", "next_auction_at")
    @classmethod
    def _validate_book_datetimes(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _validate_timezone_aware(value, "paper book datetime")


class SQLitePaperStore:
    """SQLite repository for durable paper-trading state."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def connect(self) -> sqlite3.Connection:
        return self._connect()

    def _ensure_schema(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS paper_accounts (
                    account_id TEXT PRIMARY KEY,
                    portfolio_json TEXT NOT NULL,
                    day_start_equity REAL NOT NULL,
                    day_start_date TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    underlying_ticker TEXT NOT NULL,
                    option_type TEXT NOT NULL,
                    strike REAL NOT NULL,
                    expiry TEXT NOT NULL,
                    side TEXT NOT NULL,
                    order_type TEXT NOT NULL,
                    time_in_force TEXT NOT NULL,
                    limit_price REAL,
                    expires_at TEXT,
                    quantity INTEGER NOT NULL,
                    filled_quantity INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    status_reason TEXT,
                    roll_id TEXT,
                    roll_leg TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_orders_account_status ON orders(account_id, status, updated_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_orders_ticker_status ON orders(underlying_ticker, status, updated_at)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS paper_alerts (
                    alert_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    enabled INTEGER NOT NULL,
                    alert_type TEXT NOT NULL,
                    ticker TEXT,
                    settings_json TEXT NOT NULL,
                    cooldown_seconds INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_triggered_at TEXT,
                    last_signal TEXT
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS paper_alert_events (
                    event_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    alert_id TEXT NOT NULL,
                    triggered_at TEXT NOT NULL,
                    title TEXT NOT NULL,
                    message TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    read INTEGER NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS paper_push_subscriptions (
                    subscription_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    key_p256dh TEXT NOT NULL,
                    key_auth TEXT NOT NULL,
                    enabled INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_error TEXT
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_alerts_account_enabled ON paper_alerts(account_id, enabled, updated_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_alert_events_account_time ON paper_alert_events(account_id, triggered_at DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_push_subscriptions_account_enabled ON paper_push_subscriptions(account_id, enabled, updated_at)"
            )
            existing_order_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(orders)").fetchall()
            }
            if "roll_id" not in existing_order_columns:
                connection.execute("ALTER TABLE orders ADD COLUMN roll_id TEXT")
            if "roll_leg" not in existing_order_columns:
                connection.execute("ALTER TABLE orders ADD COLUMN roll_leg TEXT")
            connection.commit()

    def load_account(
        self,
        account_id: str,
        now: datetime | None = None,
    ) -> PaperAccountState:
        current_time = _utc_now() if now is None else _validate_timezone_aware(now, "now")
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT account_id, portfolio_json, day_start_equity, day_start_date, created_at, updated_at
                FROM paper_accounts
                WHERE account_id = ?
                """,
                (account_id,),
            ).fetchone()

        if row is None:
            initial_cash = _initial_paper_cash()
            state = PaperAccountState(
                account_id=account_id,
                portfolio=PaperPortfolio(cash=initial_cash, last_updated=current_time),
                day_start_equity=initial_cash,
                day_start_date=current_time.date(),
                created_at=current_time,
                updated_at=current_time,
            )
            self.save_account(state)
            return state

        return PaperAccountState(
            account_id=row["account_id"],
            portfolio=PaperPortfolio.model_validate_json(row["portfolio_json"]),
            day_start_equity=float(row["day_start_equity"]),
            day_start_date=date.fromisoformat(row["day_start_date"]),
            created_at=datetime.fromisoformat(row["created_at"]).astimezone(timezone.utc),
            updated_at=datetime.fromisoformat(row["updated_at"]).astimezone(timezone.utc),
        )

    def save_account(self, state: PaperAccountState) -> None:
        with self._connect() as connection:
            self.save_account_with_connection(connection, state)
            connection.commit()

    def save_account_with_connection(self, connection: sqlite3.Connection, state: PaperAccountState) -> None:
        connection.execute(
            """
            INSERT INTO paper_accounts (
                account_id,
                portfolio_json,
                day_start_equity,
                day_start_date,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(account_id) DO UPDATE SET
                portfolio_json = excluded.portfolio_json,
                day_start_equity = excluded.day_start_equity,
                day_start_date = excluded.day_start_date,
                created_at = excluded.created_at,
                updated_at = excluded.updated_at
            """,
            (
                state.account_id,
                state.portfolio.model_dump_json(),
                float(state.day_start_equity),
                state.day_start_date.isoformat(),
                state.created_at.isoformat(),
                state.updated_at.isoformat(),
            ),
        )

    def _order_from_row(self, row: sqlite3.Row) -> PaperOrder:
        return PaperOrder(
            order_id=row["order_id"],
            account_id=row["account_id"],
            underlying_ticker=row["underlying_ticker"],
            option_type=row["option_type"],
            strike=float(row["strike"]),
            expiry=datetime.fromisoformat(row["expiry"]).astimezone(timezone.utc),
            side=row["side"],
            order_type=row["order_type"],
            time_in_force=row["time_in_force"],
            limit_price=None if row["limit_price"] is None else float(row["limit_price"]),
            expires_at=None if row["expires_at"] is None else datetime.fromisoformat(row["expires_at"]).astimezone(timezone.utc),
            quantity=int(row["quantity"]),
            filled_quantity=int(row["filled_quantity"]),
            status=row["status"],
            status_reason=row["status_reason"],
            roll_id=row["roll_id"],
            roll_leg=row["roll_leg"],
            created_at=datetime.fromisoformat(row["created_at"]).astimezone(timezone.utc),
            updated_at=datetime.fromisoformat(row["updated_at"]).astimezone(timezone.utc),
        )

    def save_order(self, order: PaperOrder) -> None:
        with self._connect() as connection:
            self.save_order_with_connection(connection, order)
            connection.commit()

    def save_order_with_connection(self, connection: sqlite3.Connection, order: PaperOrder) -> None:
        connection.execute(
            """
            INSERT INTO orders (
                order_id,
                account_id,
                underlying_ticker,
                option_type,
                strike,
                expiry,
                side,
                order_type,
                time_in_force,
                limit_price,
                expires_at,
                quantity,
                filled_quantity,
                status,
                status_reason,
                roll_id,
                roll_leg,
                created_at,
                updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(order_id) DO UPDATE SET
                account_id = excluded.account_id,
                underlying_ticker = excluded.underlying_ticker,
                option_type = excluded.option_type,
                strike = excluded.strike,
                expiry = excluded.expiry,
                side = excluded.side,
                order_type = excluded.order_type,
                time_in_force = excluded.time_in_force,
                limit_price = excluded.limit_price,
                expires_at = excluded.expires_at,
                quantity = excluded.quantity,
                filled_quantity = excluded.filled_quantity,
                status = excluded.status,
                status_reason = excluded.status_reason,
                roll_id = excluded.roll_id,
                roll_leg = excluded.roll_leg,
                created_at = excluded.created_at,
                updated_at = excluded.updated_at
            """,
            (
                order.order_id,
                order.account_id,
                order.underlying_ticker,
                order.option_type.value,
                float(order.strike),
                order.expiry.isoformat(),
                order.side.value,
                order.order_type.value,
                order.time_in_force.value,
                order.limit_price,
                None if order.expires_at is None else order.expires_at.isoformat(),
                int(order.quantity),
                int(order.filled_quantity),
                order.status.value,
                order.status_reason,
                order.roll_id,
                None if order.roll_leg is None else order.roll_leg.value,
                order.created_at.isoformat(),
                order.updated_at.isoformat(),
            ),
        )

    def load_order(self, order_id: str) -> PaperOrder | None:
        with self._connect() as connection:
            row = self.load_order_with_connection(connection, order_id)
        if row is None:
            return None
        return row

    def load_order_with_connection(
        self,
        connection: sqlite3.Connection,
        order_id: str,
    ) -> PaperOrder | None:
        row = connection.execute(
            "SELECT * FROM orders WHERE order_id = ?",
            (order_id,),
        ).fetchone()
        if row is None:
            return None
        return self._order_from_row(row)

    def list_orders(
        self,
        *,
        account_id: str | None = None,
        underlying_ticker: str | None = None,
        statuses: Iterable[PaperOrderStatus] | None = None,
        limit: int | None = None,
    ) -> list[PaperOrder]:
        with self._connect() as connection:
            return self.list_orders_with_connection(
                connection,
                account_id=account_id,
                underlying_ticker=underlying_ticker,
                statuses=statuses,
                limit=limit,
            )

    def list_orders_with_connection(
        self,
        connection: sqlite3.Connection,
        *,
        account_id: str | None = None,
        underlying_ticker: str | None = None,
        statuses: Iterable[PaperOrderStatus] | None = None,
        limit: int | None = None,
    ) -> list[PaperOrder]:
        clauses: list[str] = []
        values: list[object] = []
        if account_id is not None:
            clauses.append("account_id = ?")
            values.append(account_id)
        if underlying_ticker is not None:
            clauses.append("underlying_ticker = ?")
            values.append(underlying_ticker)
        if statuses is not None:
            statuses_tuple = tuple(status.value for status in statuses)
            if statuses_tuple:
                placeholders = ", ".join("?" for _ in statuses_tuple)
                clauses.append(f"status IN ({placeholders})")
                values.extend(statuses_tuple)

        where_clause = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        limit_clause = f"LIMIT {int(limit)}" if limit is not None else ""
        query = f"""
            SELECT *
            FROM orders
            {where_clause}
            ORDER BY updated_at DESC, created_at DESC
            {limit_clause}
        """
        rows = connection.execute(query, tuple(values)).fetchall()
        return [self._order_from_row(row) for row in rows]

    def _stored_alert_from_row(self, row: sqlite3.Row) -> StoredPaperAlertConfig:
        created_at = datetime.fromisoformat(row["created_at"]).astimezone(timezone.utc)
        updated_at = datetime.fromisoformat(row["updated_at"]).astimezone(timezone.utc)
        normalized_settings = _validate_alert_settings(
            PaperAlertType(row["alert_type"]),
            json.loads(row["settings_json"]),
            ticker=row["ticker"],
        )
        return StoredPaperAlertConfig(
            id=row["alert_id"],
            account_id=row["account_id"],
            enabled=bool(row["enabled"]),
            type=row["alert_type"],
            ticker=row["ticker"],
            settings=normalized_settings,
            cooldown_seconds=int(row["cooldown_seconds"]),
            created_at=created_at,
            updated_at=updated_at,
            last_triggered_at=(
                None
                if row["last_triggered_at"] is None
                else datetime.fromisoformat(row["last_triggered_at"]).astimezone(timezone.utc)
            ),
            last_signal=row["last_signal"],
        )

    def save_alert(self, alert: StoredPaperAlertConfig) -> None:
        with self._connect() as connection:
            self.save_alert_with_connection(connection, alert)
            connection.commit()

    def save_alert_with_connection(self, connection: sqlite3.Connection, alert: StoredPaperAlertConfig) -> None:
        connection.execute(
            """
            INSERT INTO paper_alerts (
                alert_id,
                account_id,
                enabled,
                alert_type,
                ticker,
                settings_json,
                cooldown_seconds,
                created_at,
                updated_at,
                last_triggered_at,
                last_signal
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(alert_id) DO UPDATE SET
                account_id = excluded.account_id,
                enabled = excluded.enabled,
                alert_type = excluded.alert_type,
                ticker = excluded.ticker,
                settings_json = excluded.settings_json,
                cooldown_seconds = excluded.cooldown_seconds,
                created_at = excluded.created_at,
                updated_at = excluded.updated_at,
                last_triggered_at = excluded.last_triggered_at,
                last_signal = excluded.last_signal
            """,
            (
                alert.id,
                alert.account_id,
                1 if alert.enabled else 0,
                alert.type.value,
                alert.ticker,
                json.dumps(alert.settings),
                int(alert.cooldown_seconds),
                alert.created_at.isoformat(),
                alert.updated_at.isoformat(),
                None if alert.last_triggered_at is None else alert.last_triggered_at.isoformat(),
                alert.last_signal,
            ),
        )

    def load_alert(self, account_id: str, alert_id: str) -> StoredPaperAlertConfig | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM paper_alerts WHERE account_id = ? AND alert_id = ?",
                (account_id, alert_id),
            ).fetchone()
        if row is None:
            return None
        return self._stored_alert_from_row(row)

    def list_alerts(
        self,
        *,
        account_id: str | None = None,
        enabled: bool | None = None,
        ticker: str | None = None,
    ) -> list[StoredPaperAlertConfig]:
        clauses: list[str] = []
        values: list[object] = []
        if account_id is not None:
            clauses.append("account_id = ?")
            values.append(account_id)
        if enabled is not None:
            clauses.append("enabled = ?")
            values.append(1 if enabled else 0)
        if ticker is not None:
            clauses.append("(ticker = ? OR ticker IS NULL)")
            values.append(ticker)
        where_clause = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"""
            SELECT *
            FROM paper_alerts
            {where_clause}
            ORDER BY updated_at DESC, created_at DESC
        """
        with self._connect() as connection:
            rows = connection.execute(query, tuple(values)).fetchall()
        return [self._stored_alert_from_row(row) for row in rows]

    def delete_alert(self, account_id: str, alert_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM paper_alerts WHERE account_id = ? AND alert_id = ?",
                (account_id, alert_id),
            )
            connection.commit()
        return cursor.rowcount > 0

    def _alert_event_from_row(self, row: sqlite3.Row) -> PaperAlertEvent:
        return PaperAlertEvent(
            event_id=row["event_id"],
            alert_id=row["alert_id"],
            triggered_at=datetime.fromisoformat(row["triggered_at"]).astimezone(timezone.utc),
            title=row["title"],
            message=row["message"],
            severity=row["severity"],
            read=bool(row["read"]),
        )

    def save_alert_event(self, account_id: str, event: PaperAlertEvent) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO paper_alert_events (
                    event_id,
                    account_id,
                    alert_id,
                    triggered_at,
                    title,
                    message,
                    severity,
                    read
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    account_id,
                    event.alert_id,
                    event.triggered_at.isoformat(),
                    event.title,
                    event.message,
                    event.severity.value,
                    1 if event.read else 0,
                ),
            )
            connection.commit()

    def list_alert_events(
        self,
        *,
        account_id: str,
        limit: int = 50,
    ) -> list[PaperAlertEvent]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT *
                FROM paper_alert_events
                WHERE account_id = ?
                ORDER BY triggered_at DESC
                LIMIT ?
                """,
                (account_id, int(limit)),
            ).fetchall()
        return [self._alert_event_from_row(row) for row in rows]

    def _push_subscription_from_row(self, row: sqlite3.Row) -> PaperPushSubscription:
        return PaperPushSubscription(
            subscription_id=row["subscription_id"],
            account_id=row["account_id"],
            endpoint=row["endpoint"],
            key_p256dh=row["key_p256dh"],
            key_auth=row["key_auth"],
            enabled=bool(row["enabled"]),
            created_at=datetime.fromisoformat(row["created_at"]).astimezone(timezone.utc),
            updated_at=datetime.fromisoformat(row["updated_at"]).astimezone(timezone.utc),
            last_error=row["last_error"],
        )

    def save_push_subscription(self, subscription: PaperPushSubscription) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO paper_push_subscriptions (
                    subscription_id,
                    account_id,
                    endpoint,
                    key_p256dh,
                    key_auth,
                    enabled,
                    created_at,
                    updated_at,
                    last_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(subscription_id) DO UPDATE SET
                    account_id = excluded.account_id,
                    endpoint = excluded.endpoint,
                    key_p256dh = excluded.key_p256dh,
                    key_auth = excluded.key_auth,
                    enabled = excluded.enabled,
                    created_at = excluded.created_at,
                    updated_at = excluded.updated_at,
                    last_error = excluded.last_error
                """,
                (
                    subscription.subscription_id,
                    subscription.account_id,
                    subscription.endpoint,
                    subscription.key_p256dh,
                    subscription.key_auth,
                    1 if subscription.enabled else 0,
                    subscription.created_at.isoformat(),
                    subscription.updated_at.isoformat(),
                    subscription.last_error,
                ),
            )
            connection.commit()

    def list_push_subscriptions(self, account_id: str, *, enabled: bool | None = None) -> list[PaperPushSubscription]:
        clauses = ["account_id = ?"]
        values: list[object] = [account_id]
        if enabled is not None:
            clauses.append("enabled = ?")
            values.append(1 if enabled else 0)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT *
                FROM paper_push_subscriptions
                WHERE {' AND '.join(clauses)}
                ORDER BY updated_at DESC, created_at DESC
                """,
                tuple(values),
            ).fetchall()
        return [self._push_subscription_from_row(row) for row in rows]

    def load_push_subscription(self, account_id: str, subscription_id: str) -> PaperPushSubscription | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT *
                FROM paper_push_subscriptions
                WHERE account_id = ? AND subscription_id = ?
                """,
                (account_id, subscription_id),
            ).fetchone()
        if row is None:
            return None
        return self._push_subscription_from_row(row)

    def delete_push_subscription(self, account_id: str, subscription_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM paper_push_subscriptions
                WHERE account_id = ? AND subscription_id = ?
                """,
                (account_id, subscription_id),
            )
            connection.commit()
        return cursor.rowcount > 0
