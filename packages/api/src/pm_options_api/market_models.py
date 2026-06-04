"""API response models for live market browsing and status."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from pm_options.models import Contract, Option


class ContractSummary(Contract):
    model_config = ConfigDict(frozen=True)

    terminal_supported: bool
    terminal_reason: str | None

    @classmethod
    def from_contract(
        cls,
        contract: Contract,
        *,
        terminal_supported: bool,
        terminal_reason: str | None,
    ) -> "ContractSummary":
        return cls(
            **contract.model_dump(),
            terminal_supported=terminal_supported,
            terminal_reason=terminal_reason,
        )


class BrowseContractsResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    markets: list[ContractSummary]
    cursor: str | None


class UnderlyingOrderbookLevel(BaseModel):
    model_config = ConfigDict(frozen=True)

    price: float
    quantity: float


class UnderlyingOrderbookSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    yes_bids: list[UnderlyingOrderbookLevel]
    no_bids: list[UnderlyingOrderbookLevel]
    best_yes_bid: float | None
    best_yes_ask: float | None
    best_no_bid: float | None
    best_no_ask: float | None
    updated_at: datetime
    source: str


class KalshiConnectionStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    enabled: bool
    auth_configured: bool
    rest_base_url: str
    websocket_url: str | None
    websocket_connected: bool
    subscribed_tickers: list[str]
    subscribed_orderbook_tickers: list[str]
    last_message_at: datetime | None
    last_error: str | None


class HistoryPoint(BaseModel):
    model_config = ConfigDict(frozen=True)

    timestamp: datetime
    value: float


class CatalystMarker(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    event_time: datetime
    status: str


class SelectedOptionHistory(BaseModel):
    model_config = ConfigDict(frozen=True)

    option: Option
    mark: list[HistoryPoint]
    bid: list[HistoryPoint]
    ask: list[HistoryPoint]
    mid: list[HistoryPoint]
    implied_vol: list[HistoryPoint]
    delta: list[HistoryPoint]
    gamma: list[HistoryPoint]
    vega: list[HistoryPoint]
    theta: list[HistoryPoint]


class ContractHistoryResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    range: str
    underlying: list[HistoryPoint]
    atm_iv: list[HistoryPoint]
    catalysts: list[CatalystMarker]
    selected_option: SelectedOptionHistory | None = None
