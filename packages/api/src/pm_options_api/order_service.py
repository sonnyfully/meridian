"""Paper order lifecycle, shared matching, book snapshots, and account events."""

from __future__ import annotations

import asyncio
import logging
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, DefaultDict, Protocol, cast
from uuid import uuid4

from fastapi import WebSocket
from pm_options.core.transforms import logit, sigmoid
from pm_options.models import (
    CircuitBreakerState,
    OptionChain,
    OptionType,
    PaperFill,
    PaperOrderSide,
    PaperPortfolio,
    PaperRollLeg,
    PortfolioTransitionResult,
    RiskCheckReport,
)
from pm_options.risk import simulate_fill
from pm_options.risk._config import get_risk_config_value
from starlette.websockets import WebSocketDisconnect

from pm_options_api.paper_store import (
    ConcentrationSlice,
    CreatePaperPushSubscriptionRequest,
    CreatePaperAlertRequest,
    CreatePaperReplaySessionRequest,
    ModifyPaperOrderRequest,
    PaperAccountState,
    PaperAlertConfig,
    PaperAlertEvent,
    PaperAlertEventsResponse,
    PaperAlertsResponse,
    PaperAlertSeverity,
    PaperAlertType,
    PaperBookLevel,
    PaperBookSnapshot,
    PaperEventMessage,
    PaperLiquidityRole,
    PaperMatchingMode,
    PaperOrder,
    PaperOrderRequest,
    PaperOrderResult,
    PaperOrderStatus,
    PaperOrderType,
    PaperOrdersResponse,
    PaperPortfolioResponse,
    PaperPushSubscription,
    PaperPushSubscriptionsResponse,
    PaperReplayOrderRequest,
    PaperReplayOrderResult,
    PaperReplaySession,
    PaperReplaySeekRequest,
    PaperRollContractLeg,
    PaperRollExecutionLeg,
    PaperRollMode,
    PaperRollRequest,
    PaperRollResult,
    PaperSimpleRollRequest,
    PaperRollStatus,
    PaperRiskResponse,
    PaperRiskWhatIfRequest,
    PaperRiskWhatIfResponse,
    PaperStrategyRollRequest,
    PaperTimeInForce,
    RiskLimitUsage,
    RiskDeltaSummary,
    RiskScenarioResult,
    SQLitePaperStore,
    StoredPaperAlertConfig,
    UpdatePaperAlertRequest,
)
from pm_options_api.portfolio_runtime import portfolio_equity_from_state, refresh_portfolio
from pm_options_api.telegram import AlertNotifier

logger = logging.getLogger(__name__)

_ACTIVE_ORDER_STATUSES = (
    PaperOrderStatus.WORKING,
    PaperOrderStatus.PARTIALLY_FILLED,
)
_RECENT_ORDER_LIMIT = 25
_MAX_BOOK_LEVELS = 8


class _MarketService(Protocol):
    async def get_chain(self, ticker: str, profile: str = "trading") -> OptionChain: ...


class _Engine(Protocol):
    def now_fn(self) -> datetime: ...

    def generate_option_chain(
        self,
        ticker: str,
        identifier_type: str = "market",
        profile: str = "trading",
    ) -> OptionChain: ...

    def generate_option_chain_for_contract(
        self,
        contract,
        *,
        profile: str = "trading",
        current_time: datetime | None = None,
        store_history: bool = True,
    ) -> OptionChain: ...

    def get_events(self, ticker: str): ...


@dataclass(frozen=True)
class PaperBookKey:
    underlying_ticker: str
    expiry: datetime
    strike: float
    option_type: OptionType


def _empty_report() -> RiskCheckReport:
    return RiskCheckReport(passed=True, issues=[])


def _current_time(engine: _Engine) -> datetime:
    return engine.now_fn().astimezone(timezone.utc)


def _matching_default_mode() -> PaperMatchingMode:
    raw = str(get_risk_config_value("matching", "default_mode", default="continuous")).strip().lower()
    if raw == PaperMatchingMode.BATCH:
        return PaperMatchingMode.BATCH
    return PaperMatchingMode.CONTINUOUS


def _batch_underlyings() -> frozenset[str]:
    raw = get_risk_config_value("matching", "batch_underlyings", default=[])
    if not isinstance(raw, list):
        return frozenset()
    return frozenset(str(value).strip() for value in raw if str(value).strip())


def _batch_series() -> frozenset[str]:
    raw = get_risk_config_value("matching", "batch_series", default=[])
    if not isinstance(raw, list):
        return frozenset()
    return frozenset(str(value).strip() for value in raw if str(value).strip())


def _batch_interval_minutes() -> int:
    return int(get_risk_config_value("matching", "batch_auction_interval_minutes", default=15))


def _batch_catalyst_interval_minutes() -> int:
    return int(get_risk_config_value("matching", "batch_auction_catalyst_interval_minutes", default=5))


def _max_portfolio_delta_limit() -> float:
    return float(get_risk_config_value("portfolio_limits", "max_portfolio_delta", default=25000.0))


def _max_portfolio_gamma_per_cent_limit() -> float:
    return float(get_risk_config_value("portfolio_limits", "max_portfolio_gamma_per_cent", default=5000.0))


def _max_portfolio_vega_per_pct_limit() -> float:
    return float(get_risk_config_value("portfolio_limits", "max_portfolio_vega_per_pct", default=10000.0))


def _max_single_contract_concentration_limit() -> float:
    return float(get_risk_config_value("portfolio_limits", "max_single_contract_concentration", default=0.30))


def _max_single_category_concentration_limit() -> float:
    return float(get_risk_config_value("portfolio_limits", "max_single_category_concentration", default=0.50))


def _find_option_pricing(chain: OptionChain, order: PaperOrderRequest | PaperOrder | PaperBookKey):
    option_type = order.option_type
    strike = order.strike
    expiry = order.expiry
    for row in chain.calls + chain.puts:
        for pricing in row:
            if (
                pricing.option.option_type == option_type
                and pricing.option.strike == strike
                and pricing.option.expiry == expiry
            ):
                return pricing
    return None


def order_cash_hold(order: PaperOrder) -> float:
    if order.status not in _ACTIVE_ORDER_STATUSES or order.side != PaperOrderSide.BUY:
        return 0.0
    if order.limit_price is None:
        return 0.0
    return float(order.limit_price * order.remaining_quantity)


def order_margin_hold(order: PaperOrder) -> float:
    if order.status not in _ACTIVE_ORDER_STATUSES or order.side != PaperOrderSide.SELL:
        return 0.0
    if order.option_type == "call":
        return float((1.0 - order.strike) * order.remaining_quantity)
    return float(order.strike * order.remaining_quantity)


@dataclass(frozen=True)
class OrderHoldSummary:
    reserved_order_cash: float
    reserved_order_margin: float
    available_to_trade: float


class OrderLifecycleError(Exception):
    """Typed service exception used by routes for status-code mapping."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        *,
        result: PaperOrderResult | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.result = result


class PaperEventHub:
    """In-memory account-scoped paper event registry."""

    def __init__(self) -> None:
        self._subscriptions: DefaultDict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def register(self, account_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._subscriptions[account_id].add(websocket)

    async def unregister(self, account_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            sockets = self._subscriptions.get(account_id)
            if sockets is None:
                return
            sockets.discard(websocket)
            if not sockets:
                self._subscriptions.pop(account_id, None)

    async def broadcast(self, message: PaperEventMessage) -> None:
        async with self._lock:
            sockets = list(self._subscriptions.get(message.account_id, set()))
        for websocket in sockets:
            try:
                await websocket.send_json(message.model_dump(mode="json"))
            except WebSocketDisconnect:
                await self.unregister(message.account_id, websocket)


class PaperBookHub:
    """Realtime book snapshot registry keyed by selected option."""

    def __init__(self) -> None:
        self._subscriptions: DefaultDict[PaperBookKey, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def register(self, key: PaperBookKey, websocket: WebSocket) -> None:
        async with self._lock:
            self._subscriptions[key].add(websocket)

    async def unregister(self, key: PaperBookKey, websocket: WebSocket) -> None:
        async with self._lock:
            sockets = self._subscriptions.get(key)
            if sockets is None:
                return
            sockets.discard(websocket)
            if not sockets:
                self._subscriptions.pop(key, None)

    async def active_keys(self) -> tuple[PaperBookKey, ...]:
        async with self._lock:
            return tuple(self._subscriptions.keys())

    async def active_keys_for_ticker(self, ticker: str) -> tuple[PaperBookKey, ...]:
        async with self._lock:
            return tuple(key for key in self._subscriptions.keys() if key.underlying_ticker == ticker)

    async def broadcast_snapshot(self, key: PaperBookKey, snapshot: PaperBookSnapshot) -> None:
        payload = {
            "type": "snapshot",
            "book": snapshot.model_dump(mode="json"),
        }
        async with self._lock:
            sockets = list(self._subscriptions.get(key, set()))
        for websocket in sockets:
            try:
                await websocket.send_json(payload)
            except WebSocketDisconnect:
                await self.unregister(key, websocket)

    async def broadcast_error(self, key: PaperBookKey, message: str) -> None:
        payload = {"type": "error", "message": message}
        async with self._lock:
            sockets = list(self._subscriptions.get(key, set()))
        for websocket in sockets:
            try:
                await websocket.send_json(payload)
                await websocket.close()
            except WebSocketDisconnect:
                pass
            finally:
                await self.unregister(key, websocket)


class AlertEventHub:
    """In-memory account-scoped alert event registry."""

    def __init__(self) -> None:
        self._subscriptions: DefaultDict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def register(self, account_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._subscriptions[account_id].add(websocket)

    async def unregister(self, account_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            sockets = self._subscriptions.get(account_id)
            if sockets is None:
                return
            sockets.discard(websocket)
            if not sockets:
                self._subscriptions.pop(account_id, None)

    async def broadcast(self, account_id: str, event: PaperAlertEvent) -> None:
        payload = {
            "type": "event",
            "event": event.model_dump(mode="json"),
        }
        async with self._lock:
            sockets = list(self._subscriptions.get(account_id, set()))
        for websocket in sockets:
            try:
                await websocket.send_json(payload)
            except WebSocketDisconnect:
                await self.unregister(account_id, websocket)


class OrderService:
    """Application service for persistent paper order lifecycle and shared book matching."""

    def __init__(
        self,
        *,
        engine: _Engine,
        market_service: _MarketService,
        paper_store: SQLitePaperStore,
        alert_notifiers: tuple[AlertNotifier, ...] = (),
    ) -> None:
        self.engine = engine
        self.market_service = market_service
        self.paper_store = paper_store
        self._alert_notifiers = alert_notifiers
        self.event_hub = PaperEventHub()
        self.alert_hub = AlertEventHub()
        self.book_hub = PaperBookHub()
        self._account_locks: dict[str, asyncio.Lock] = {}
        self._book_locks: dict[PaperBookKey, asyncio.Lock] = {}
        self._book_index: DefaultDict[PaperBookKey, set[str]] = defaultdict(set)
        self._last_processed_batch_close: dict[PaperBookKey, datetime] = {}
        self._rebuild_book_index()

    def _rebuild_book_index(self) -> None:
        self._book_index.clear()
        for order in self.paper_store.list_orders(statuses=_ACTIVE_ORDER_STATUSES):
            self._book_index[self._book_key_for_order(order)].add(order.order_id)

    def _account_lock(self, account_id: str) -> asyncio.Lock:
        lock = self._account_locks.get(account_id)
        if lock is None:
            lock = asyncio.Lock()
            self._account_locks[account_id] = lock
        return lock

    def _book_lock(self, key: PaperBookKey) -> asyncio.Lock:
        lock = self._book_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._book_locks[key] = lock
        return lock

    async def _acquire_account_locks(self, account_ids: tuple[str, ...]) -> list[asyncio.Lock]:
        locks = [self._account_lock(account_id) for account_id in sorted(set(account_ids))]
        for lock in locks:
            await lock.acquire()
        return locks

    def _release_account_locks(self, locks: list[asyncio.Lock]) -> None:
        for lock in reversed(locks):
            lock.release()

    def _book_key_for_order(self, order: PaperOrderRequest | PaperOrder) -> PaperBookKey:
        return PaperBookKey(
            underlying_ticker=order.underlying_ticker,
            expiry=order.expiry,
            strike=order.strike,
            option_type=OptionType(order.option_type),
        )

    def _book_key_from_parts(
        self,
        *,
        ticker: str,
        expiry: datetime,
        strike: float,
        option_type: OptionType,
    ) -> PaperBookKey:
        return PaperBookKey(
            underlying_ticker=ticker.strip(),
            expiry=expiry.astimezone(timezone.utc),
            strike=float(strike),
            option_type=option_type,
        )

    def _track_order(self, order: PaperOrder) -> None:
        key = self._book_key_for_order(order)
        if order.status in _ACTIVE_ORDER_STATUSES and order.remaining_quantity > 0:
            self._book_index[key].add(order.order_id)
            return
        order_ids = self._book_index.get(key)
        if order_ids is None:
            return
        order_ids.discard(order.order_id)
        if not order_ids:
            self._book_index.pop(key, None)

    def _persist_account_and_orders(
        self,
        *,
        states: list[PaperAccountState],
        orders: list[PaperOrder],
    ) -> None:
        with self.paper_store.connect() as connection:
            for state in states:
                self.paper_store.save_account_with_connection(connection, state)
            for order in orders:
                self.paper_store.save_order_with_connection(connection, order)
            connection.commit()
        for order in orders:
            self._track_order(order)

    def _active_orders_for_book(
        self,
        key: PaperBookKey,
        *,
        side: PaperOrderSide | None = None,
        exclude_order_id: str | None = None,
        exclude_account_id: str | None = None,
    ) -> list[PaperOrder]:
        order_ids = tuple(self._book_index.get(key, set()))
        if not order_ids:
            return []
        orders: list[PaperOrder] = []
        for order_id in order_ids:
            if exclude_order_id is not None and order_id == exclude_order_id:
                continue
            order = self.paper_store.load_order(order_id)
            if order is None or order.status not in _ACTIVE_ORDER_STATUSES or order.remaining_quantity <= 0:
                continue
            if exclude_account_id is not None and order.account_id == exclude_account_id:
                continue
            if side is not None and order.side != side:
                continue
            orders.append(order)
        return orders

    def _sorted_book_side(self, orders: list[PaperOrder]) -> list[PaperOrder]:
        if not orders:
            return []
        if orders[0].side == PaperOrderSide.BUY:
            return sorted(orders, key=lambda order: (-float(order.limit_price or 0.0), order.created_at, order.order_id))
        return sorted(orders, key=lambda order: (float(order.limit_price or 1.0), order.created_at, order.order_id))

    def _hold_summary(
        self,
        portfolio: PaperPortfolio,
        working_orders: list[PaperOrder],
    ) -> OrderHoldSummary:
        reserved_order_cash = float(sum(order_cash_hold(order) for order in working_orders))
        reserved_order_margin = float(sum(order_margin_hold(order) for order in working_orders))
        available_to_trade = float(
            portfolio.cash - portfolio.reserved_margin - reserved_order_cash - reserved_order_margin
        )
        return OrderHoldSummary(
            reserved_order_cash=reserved_order_cash,
            reserved_order_margin=reserved_order_margin,
            available_to_trade=available_to_trade,
        )

    async def _refresh_account_state(
        self,
        state: PaperAccountState,
        *,
        preferred_chains: dict[str, OptionChain] | None = None,
    ) -> tuple[PaperAccountState, float]:
        portfolio = state.portfolio
        if portfolio.positions:
            chains_by_ticker = dict(preferred_chains or {})
            tickers = sorted({position.option.underlying.ticker for position in portfolio.positions})
            chains: list[OptionChain] = []
            for ticker in tickers:
                chain = chains_by_ticker.get(ticker)
                if chain is None:
                    chain = await self.market_service.get_chain(ticker, profile="dashboard")
                chains.append(chain)
            portfolio = refresh_portfolio(portfolio, chains)

        current_equity = portfolio_equity_from_state(portfolio)
        now = _current_time(self.engine)
        day_start_equity = state.day_start_equity
        day_start_date = state.day_start_date
        if day_start_date != now.date():
            day_start_equity = current_equity
            day_start_date = now.date()

        refreshed_state = state.model_copy(
            update={
                "portfolio": portfolio,
                "day_start_equity": float(day_start_equity),
                "day_start_date": day_start_date,
                "updated_at": now,
            }
        )
        return refreshed_state, current_equity

    async def refresh_account(
        self,
        account_id: str,
        *,
        preferred_chains: dict[str, OptionChain] | None = None,
    ) -> tuple[PaperAccountState, float]:
        state = self.paper_store.load_account(account_id, now=_current_time(self.engine))
        refreshed_state, current_equity = await self._refresh_account_state(
            state,
            preferred_chains=preferred_chains,
        )
        self.paper_store.save_account(refreshed_state)
        return refreshed_state, current_equity

    async def _transition_fill_for_account(
        self,
        *,
        state: PaperAccountState,
        fill: PaperFill,
        chain: OptionChain,
    ) -> tuple[PaperAccountState, PortfolioTransitionResult]:
        transition = simulate_fill(
            state.portfolio,
            fill,
            chain,
            day_start_value=state.day_start_equity,
        )
        if not transition.fill_applied:
            return state, transition

        updated_portfolio = transition.portfolio
        if updated_portfolio.positions:
            tickers = sorted({position.option.underlying.ticker for position in updated_portfolio.positions})
            chains = [
                chain if ticker == chain.underlying.ticker else await self.market_service.get_chain(ticker, profile="dashboard")
                for ticker in tickers
            ]
            updated_portfolio = refresh_portfolio(updated_portfolio, chains)

        updated_state = state.model_copy(
            update={
                "portfolio": updated_portfolio,
                "updated_at": _current_time(self.engine),
            }
        )
        return updated_state, transition.model_copy(update={"portfolio": updated_portfolio})

    def _result_from_transition(
        self,
        *,
        order: PaperOrder,
        transition: PortfolioTransitionResult,
        portfolio: PaperPortfolio | None = None,
    ) -> PaperOrderResult:
        payload = transition.model_dump(mode="python")
        payload["order"] = order
        if portfolio is not None:
            payload["portfolio"] = portfolio
        return PaperOrderResult.model_validate(payload)

    def _idle_result(
        self,
        *,
        order: PaperOrder,
        portfolio: PaperPortfolio,
        warnings: list[str] | None = None,
        fill_applied: bool = False,
    ) -> PaperOrderResult:
        return PaperOrderResult(
            order=order,
            portfolio=portfolio,
            pre_trade_checks=_empty_report(),
            post_trade_checks=_empty_report(),
            circuit_breaker_state=CircuitBreakerState(),
            fill_applied=fill_applied,
            warnings=list(warnings or []),
        )

    def _build_portfolio_response(
        self,
        *,
        account_id: str,
        state: PaperAccountState,
        current_equity: float,
        working_orders: list[PaperOrder],
    ) -> PaperPortfolioResponse:
        holds = self._hold_summary(state.portfolio, working_orders)
        return PaperPortfolioResponse(
            account_id=account_id,
            portfolio=state.portfolio,
            day_start_equity=state.day_start_equity,
            daily_pnl=float(current_equity - state.day_start_equity),
            reserved_order_cash=holds.reserved_order_cash,
            reserved_order_margin=holds.reserved_order_margin,
            available_to_trade=holds.available_to_trade,
        )

    def _limit_usage(self, portfolio: PaperPortfolio) -> list[RiskLimitUsage]:
        max_contract_concentration = max(portfolio.concentration_by_contract.values(), default=0.0)
        max_category_concentration = max(portfolio.concentration_by_category.values(), default=0.0)
        return [
            RiskLimitUsage(
                key="portfolio_delta",
                label="Portfolio Delta",
                current=abs(float(portfolio.aggregate_delta)),
                limit=_max_portfolio_delta_limit(),
                utilization=abs(float(portfolio.aggregate_delta)) / _max_portfolio_delta_limit()
                if _max_portfolio_delta_limit() > 0.0
                else 0.0,
                breached=abs(float(portfolio.aggregate_delta)) > _max_portfolio_delta_limit(),
            ),
            RiskLimitUsage(
                key="portfolio_gamma_per_cent",
                label="Gamma / 1c Move",
                current=abs(float(portfolio.aggregate_gamma) * 0.01),
                limit=_max_portfolio_gamma_per_cent_limit(),
                utilization=abs(float(portfolio.aggregate_gamma) * 0.01) / _max_portfolio_gamma_per_cent_limit()
                if _max_portfolio_gamma_per_cent_limit() > 0.0
                else 0.0,
                breached=abs(float(portfolio.aggregate_gamma) * 0.01) > _max_portfolio_gamma_per_cent_limit(),
            ),
            RiskLimitUsage(
                key="portfolio_vega_per_pct",
                label="Vega / 1% Vol",
                current=abs(float(portfolio.aggregate_vega) * 0.01),
                limit=_max_portfolio_vega_per_pct_limit(),
                utilization=abs(float(portfolio.aggregate_vega) * 0.01) / _max_portfolio_vega_per_pct_limit()
                if _max_portfolio_vega_per_pct_limit() > 0.0
                else 0.0,
                breached=abs(float(portfolio.aggregate_vega) * 0.01) > _max_portfolio_vega_per_pct_limit(),
            ),
            RiskLimitUsage(
                key="single_contract_concentration",
                label="Max Contract Concentration",
                current=max_contract_concentration,
                limit=_max_single_contract_concentration_limit(),
                utilization=max_contract_concentration / _max_single_contract_concentration_limit()
                if _max_single_contract_concentration_limit() > 0.0
                else 0.0,
                breached=max_contract_concentration > _max_single_contract_concentration_limit(),
            ),
            RiskLimitUsage(
                key="single_category_concentration",
                label="Max Category Concentration",
                current=max_category_concentration,
                limit=_max_single_category_concentration_limit(),
                utilization=max_category_concentration / _max_single_category_concentration_limit()
                if _max_single_category_concentration_limit() > 0.0
                else 0.0,
                breached=max_category_concentration > _max_single_category_concentration_limit(),
            ),
        ]

    def _concentration_slices(
        self,
        values: dict[str, float],
        *,
        limit: float,
    ) -> list[ConcentrationSlice]:
        return [
            ConcentrationSlice(
                label=label,
                value=float(value),
                limit=limit,
                breached=float(value) > limit,
            )
            for label, value in sorted(values.items(), key=lambda item: item[1], reverse=True)
        ]

    def _shocked_contract(self, contract, next_price: float):
        half_spread = max(float(contract.ask - contract.bid) / 2.0, 0.0)
        return contract.model_copy(
            update={
                "current_price": next_price,
                "bid": max(0.0, min(1.0, next_price - half_spread)),
                "ask": max(0.0, min(1.0, next_price + half_spread)),
            }
        )

    async def _scenario_result(
        self,
        *,
        portfolio: PaperPortfolio,
        current_equity: float,
        base_chains_by_ticker: dict[str, OptionChain],
        key: str,
        label: str,
        description: str,
        shock_price: Callable[[OptionChain], float],
    ) -> RiskScenarioResult:
        if not portfolio.positions:
            return RiskScenarioResult(
                key=key,
                label=label,
                description=description,
                pnl=0.0,
                equity=float(current_equity),
            )

        shocked_chains: list[OptionChain] = []
        for ticker, base_chain in base_chains_by_ticker.items():
            next_price = float(shock_price(base_chain))
            shocked_contract = self._shocked_contract(base_chain.underlying, next_price)
            shocked_chain = await asyncio.to_thread(
                self.engine.generate_option_chain_for_contract,
                shocked_contract,
                profile="dashboard",
                current_time=base_chain.generated_at,
                store_history=False,
            )
            shocked_chains.append(shocked_chain)

        shocked_portfolio = refresh_portfolio(portfolio, shocked_chains)
        shocked_equity = portfolio_equity_from_state(shocked_portfolio)
        return RiskScenarioResult(
            key=key,
            label=label,
            description=description,
            pnl=float(shocked_equity - current_equity),
            equity=float(shocked_equity),
        )

    async def _build_risk_response(
        self,
        *,
        account_id: str,
        state: PaperAccountState,
        current_equity: float,
        working_orders: list[PaperOrder],
        chains_by_ticker: dict[str, OptionChain],
        include_scenarios: bool = True,
    ) -> PaperRiskResponse:
        holds = self._hold_summary(state.portfolio, working_orders)
        capital_committed = float(
            state.portfolio.reserved_margin + holds.reserved_order_cash + holds.reserved_order_margin
        )
        capital_utilization = float(capital_committed / current_equity) if current_equity > 0.0 else 0.0

        scenarios: list[RiskScenarioResult] = []
        if include_scenarios:
            scenarios = [
                await self._scenario_result(
                    portfolio=state.portfolio,
                    current_equity=current_equity,
                    base_chains_by_ticker=chains_by_ticker,
                    key="up_ten_cents",
                    label="Up 10c",
                    description="Move each held underlying 10 cents toward 1.0.",
                    shock_price=lambda chain: min(chain.underlying.current_price + 0.10, 0.98),
                ),
                await self._scenario_result(
                    portfolio=state.portfolio,
                    current_equity=current_equity,
                    base_chains_by_ticker=chains_by_ticker,
                    key="down_ten_cents",
                    label="Down 10c",
                    description="Move each held underlying 10 cents toward 0.0.",
                    shock_price=lambda chain: max(chain.underlying.current_price - 0.10, 0.02),
                ),
                await self._scenario_result(
                    portfolio=state.portfolio,
                    current_equity=current_equity,
                    base_chains_by_ticker=chains_by_ticker,
                    key="plus_two_sigma_logit",
                    label="+2σ Logit Shock",
                    description="Apply a +2σ_x shock in logit space to each held underlying.",
                    shock_price=lambda chain: max(
                        0.02,
                        min(
                            0.98,
                            float(
                                sigmoid(
                                    logit(chain.underlying.current_price).item()
                                    + (2.0 * float(chain.vol_surface.base_sigma_x))
                                ).item()
                            ),
                        ),
                    ),
                ),
            ]

        return PaperRiskResponse(
            account_id=account_id,
            equity=float(current_equity),
            cash=float(state.portfolio.cash),
            reserved_margin=float(state.portfolio.reserved_margin),
            reserved_order_cash=holds.reserved_order_cash,
            reserved_order_margin=holds.reserved_order_margin,
            available_to_trade=holds.available_to_trade,
            capital_committed=capital_committed,
            capital_utilization=capital_utilization,
            aggregate_delta=float(state.portfolio.aggregate_delta),
            aggregate_gamma=float(state.portfolio.aggregate_gamma),
            aggregate_vega=float(state.portfolio.aggregate_vega),
            aggregate_theta=float(state.portfolio.aggregate_theta),
            limit_usage=self._limit_usage(state.portfolio),
            concentration_by_contract=self._concentration_slices(
                state.portfolio.concentration_by_contract,
                limit=_max_single_contract_concentration_limit(),
            ),
            concentration_by_category=self._concentration_slices(
                state.portfolio.concentration_by_category,
                limit=_max_single_category_concentration_limit(),
            ),
            scenarios=scenarios,
            warnings=list(state.portfolio.warnings),
            updated_at=state.portfolio.last_updated,
        )

    def _breached_limit_keys(self, response: PaperRiskResponse) -> list[str]:
        return [usage.key for usage in response.limit_usage if usage.breached]

    def _accepted_order(
        self,
        *,
        account_id: str,
        request: PaperOrderRequest,
        roll_id: str | None = None,
        roll_leg: PaperRollLeg | None = None,
    ) -> PaperOrder:
        now = _current_time(self.engine)
        return PaperOrder(
            order_id=str(uuid4()),
            account_id=account_id,
            underlying_ticker=request.underlying_ticker,
            option_type=request.option_type,
            strike=request.strike,
            expiry=request.expiry,
            side=request.side,
            order_type=request.order_type,
            time_in_force=request.time_in_force,
            limit_price=request.limit_price,
            expires_at=request.expires_at,
            quantity=request.quantity,
            filled_quantity=0,
            status=PaperOrderStatus.ACCEPTED,
            roll_id=roll_id,
            roll_leg=roll_leg,
            created_at=now,
            updated_at=now,
        )

    def _modified_order(
        self,
        *,
        existing: PaperOrder,
        request: ModifyPaperOrderRequest,
    ) -> PaperOrder:
        time_in_force = request.time_in_force or existing.time_in_force
        expires_at = existing.expires_at
        if request.time_in_force == PaperTimeInForce.GTC:
            expires_at = None
        if request.time_in_force == PaperTimeInForce.GTD:
            expires_at = request.expires_at if request.expires_at is not None else existing.expires_at
        elif request.expires_at is not None:
            expires_at = request.expires_at

        updated = existing.model_copy(
            update={
                "limit_price": request.limit_price if request.limit_price is not None else existing.limit_price,
                "quantity": request.quantity if request.quantity is not None else existing.quantity,
                "time_in_force": time_in_force,
                "expires_at": expires_at,
                "updated_at": _current_time(self.engine),
            }
        )
        return PaperOrder.model_validate(updated.model_dump(mode="python"))

    def _validate_hold_capacity(
        self,
        *,
        portfolio: PaperPortfolio,
        working_orders: list[PaperOrder],
    ) -> OrderHoldSummary:
        holds = self._hold_summary(portfolio, working_orders)
        if holds.available_to_trade < -1e-9:
            raise OrderLifecycleError(409, "Insufficient available capital for working order hold")
        return holds

    def _matching_mode_for_chain(self, chain: OptionChain) -> PaperMatchingMode:
        if chain.underlying.ticker in _batch_underlyings():
            return PaperMatchingMode.BATCH
        if chain.underlying.series_ticker in _batch_series():
            return PaperMatchingMode.BATCH
        return _matching_default_mode()

    def _auction_interval_minutes(self, ticker: str) -> int:
        now = _current_time(self.engine)
        events = list(self.engine.get_events(ticker))
        base_minutes = _batch_interval_minutes()
        for event in events:
            if event.event_time <= now:
                continue
            if event.event_time <= now + timedelta(minutes=base_minutes):
                return _batch_catalyst_interval_minutes()
        return base_minutes

    def _next_auction_at(self, ticker: str) -> datetime:
        now = _current_time(self.engine)
        interval_seconds = max(self._auction_interval_minutes(ticker) * 60, 60)
        boundary = (math.floor(now.timestamp() / interval_seconds) + 1) * interval_seconds
        return datetime.fromtimestamp(boundary, tz=timezone.utc)

    def _latest_auction_close(self, ticker: str) -> datetime:
        now = _current_time(self.engine)
        interval_seconds = max(self._auction_interval_minutes(ticker) * 60, 60)
        boundary = math.floor(now.timestamp() / interval_seconds) * interval_seconds
        return datetime.fromtimestamp(boundary, tz=timezone.utc)

    def _is_model_marketable(self, order: PaperOrderRequest | PaperOrder, chain: OptionChain) -> bool:
        pricing = _find_option_pricing(chain, order)
        if pricing is None:
            return False
        if order.side == PaperOrderSide.BUY:
            return pricing.ask <= float(order.limit_price or 0.0)
        return pricing.bid >= float(order.limit_price or 0.0)

    def _crosses_resting_order(self, incoming: PaperOrderRequest | PaperOrder, resting: PaperOrder) -> bool:
        if incoming.order_type == PaperOrderType.MARKET:
            return True
        if incoming.side == PaperOrderSide.BUY:
            return float(resting.limit_price or 1.0) <= float(incoming.limit_price or 0.0)
        return float(resting.limit_price or 0.0) >= float(incoming.limit_price or 1.0)

    def _updated_order_status(self, order: PaperOrder) -> PaperOrderStatus:
        if order.remaining_quantity <= 0:
            return PaperOrderStatus.FILLED
        if order.filled_quantity > 0:
            return PaperOrderStatus.PARTIALLY_FILLED
        return PaperOrderStatus.WORKING

    def _apply_fill_to_order(self, order: PaperOrder, quantity: int, *, status_reason: str | None = None) -> PaperOrder:
        updated = order.model_copy(
            update={
                "filled_quantity": order.filled_quantity + quantity,
                "status": self._updated_order_status(
                    order.model_copy(update={"filled_quantity": order.filled_quantity + quantity})
                ),
                "status_reason": status_reason,
                "updated_at": _current_time(self.engine),
            }
        )
        return PaperOrder.model_validate(updated.model_dump(mode="python"))

    def _aggregate_levels(self, orders: list[PaperOrder], *, descending: bool) -> list[PaperBookLevel]:
        by_price: dict[float, tuple[int, int]] = {}
        for order in orders:
            price = round(float(order.limit_price or 0.0), 6)
            quantity, count = by_price.get(price, (0, 0))
            by_price[price] = (quantity + order.remaining_quantity, count + 1)
        items = sorted(by_price.items(), key=lambda item: item[0], reverse=descending)[:_MAX_BOOK_LEVELS]
        return [
            PaperBookLevel(price=price, quantity=quantity, order_count=count)
            for price, (quantity, count) in items
        ]

    def _indicative_clearing(self, key: PaperBookKey) -> tuple[float | None, int | None]:
        bids = self._active_orders_for_book(key, side=PaperOrderSide.BUY)
        asks = self._active_orders_for_book(key, side=PaperOrderSide.SELL)
        candidate_prices = sorted(
            {
                round(float(order.limit_price or 0.0), 6)
                for order in [*bids, *asks]
                if order.limit_price is not None
            }
        )
        best_price: float | None = None
        best_match = 0
        best_imbalance: int | None = None
        for price in candidate_prices:
            bid_volume = sum(order.remaining_quantity for order in bids if float(order.limit_price or 0.0) >= price)
            ask_volume = sum(order.remaining_quantity for order in asks if float(order.limit_price or 1.0) <= price)
            matched = min(bid_volume, ask_volume)
            if matched <= 0:
                continue
            imbalance = abs(bid_volume - ask_volume)
            if matched > best_match or (
                matched == best_match and (best_imbalance is None or imbalance < best_imbalance)
            ) or (
                matched == best_match and imbalance == best_imbalance and (best_price is None or price > best_price)
            ):
                best_price = price
                best_match = matched
                best_imbalance = imbalance
        if best_price is None:
            return None, None
        return best_price, best_match

    def _snapshot_chain(self, ticker: str) -> OptionChain:
        return self.engine.generate_option_chain(ticker, identifier_type="market", profile="trading")

    def _build_book_snapshot(
        self,
        key: PaperBookKey,
        *,
        chain: OptionChain,
    ) -> PaperBookSnapshot:
        pricing = _find_option_pricing(chain, key)
        if pricing is None:
            raise OrderLifecycleError(404, "Requested option was not found in current chain")

        bids = self._aggregate_levels(
            self._sorted_book_side(self._active_orders_for_book(key, side=PaperOrderSide.BUY)),
            descending=True,
        )
        asks = self._aggregate_levels(
            self._sorted_book_side(self._active_orders_for_book(key, side=PaperOrderSide.SELL)),
            descending=False,
        )
        mode = self._matching_mode_for_chain(chain)
        indicative_price, indicative_quantity = self._indicative_clearing(key) if mode == PaperMatchingMode.BATCH else (None, None)
        return PaperBookSnapshot(
            underlying_ticker=key.underlying_ticker,
            expiry=key.expiry,
            strike=key.strike,
            option_type=key.option_type,
            mode=mode,
            bids=bids,
            asks=asks,
            model_bid=pricing.bid,
            model_ask=pricing.ask,
            model_price=pricing.price,
            updated_at=_current_time(self.engine),
            next_auction_at=self._next_auction_at(key.underlying_ticker) if mode == PaperMatchingMode.BATCH else None,
            indicative_clearing_price=indicative_price,
            indicative_matched_quantity=indicative_quantity,
        )

    async def get_book_snapshot(
        self,
        *,
        ticker: str,
        expiry: datetime,
        strike: float,
        option_type: OptionType,
    ) -> PaperBookSnapshot:
        key = self._book_key_from_parts(
            ticker=ticker,
            expiry=expiry,
            strike=strike,
            option_type=option_type,
        )
        chain = await self.market_service.get_chain(ticker, profile="trading")
        return self._build_book_snapshot(key, chain=chain)

    async def _broadcast_book_snapshot(self, key: PaperBookKey, *, chain: OptionChain | None = None) -> None:
        try:
            resolved_chain = chain if chain is not None else self._snapshot_chain(key.underlying_ticker)
            snapshot = self._build_book_snapshot(key, chain=resolved_chain)
            await self.book_hub.broadcast_snapshot(key, snapshot)
        except Exception as exc:
            await self.book_hub.broadcast_error(key, str(exc))

    async def _broadcast_books_for_ticker(self, ticker: str, *, chain: OptionChain | None = None) -> None:
        keys = await self.book_hub.active_keys_for_ticker(ticker)
        for key in keys:
            await self._broadcast_book_snapshot(key, chain=chain)

    async def get_portfolio(self, account_id: str) -> PaperPortfolioResponse:
        state, current_equity = await self.refresh_account(account_id)
        working_orders = self.paper_store.list_orders(account_id=account_id, statuses=_ACTIVE_ORDER_STATUSES)
        return self._build_portfolio_response(
            account_id=account_id,
            state=state,
            current_equity=current_equity,
            working_orders=working_orders,
        )

    async def list_orders(self, account_id: str) -> PaperOrdersResponse:
        state, _ = await self.refresh_account(account_id)
        working_orders = self.paper_store.list_orders(account_id=account_id, statuses=_ACTIVE_ORDER_STATUSES)
        recent_orders = [
            order
            for order in self.paper_store.list_orders(account_id=account_id)
            if order.status not in _ACTIVE_ORDER_STATUSES
        ][: _RECENT_ORDER_LIMIT]
        holds = self._hold_summary(state.portfolio, working_orders)
        return PaperOrdersResponse(
            working_orders=working_orders,
            recent_orders=recent_orders,
            reserved_order_cash=holds.reserved_order_cash,
            reserved_order_margin=holds.reserved_order_margin,
            available_to_trade=holds.available_to_trade,
        )

    async def get_risk(self, account_id: str) -> PaperRiskResponse:
        base_state = self.paper_store.load_account(account_id, now=_current_time(self.engine))
        tickers = sorted({position.option.underlying.ticker for position in base_state.portfolio.positions})
        current_chains = {
            ticker: await self.market_service.get_chain(ticker, profile="dashboard")
            for ticker in tickers
        }
        state, current_equity = await self.refresh_account(account_id, preferred_chains=current_chains)
        working_orders = self.paper_store.list_orders(account_id=account_id, statuses=_ACTIVE_ORDER_STATUSES)
        return await self._build_risk_response(
            account_id=account_id,
            state=state,
            current_equity=current_equity,
            working_orders=working_orders,
            chains_by_ticker=current_chains,
        )

    async def get_risk_what_if(
        self,
        account_id: str,
        request: PaperRiskWhatIfRequest,
    ) -> PaperRiskWhatIfResponse:
        base_state = self.paper_store.load_account(account_id, now=_current_time(self.engine))
        tickers = sorted({position.option.underlying.ticker for position in base_state.portfolio.positions})
        current_chains = {
            ticker: await self.market_service.get_chain(ticker, profile="dashboard")
            for ticker in tickers
        }
        if request.ticker not in current_chains:
            raise OrderLifecycleError(404, "Ticker is not held in the current portfolio")

        baseline_state, current_equity = await self._refresh_account_state(
            base_state,
            preferred_chains=current_chains,
        )
        working_orders = self.paper_store.list_orders(account_id=account_id, statuses=_ACTIVE_ORDER_STATUSES)
        baseline = await self._build_risk_response(
            account_id=account_id,
            state=baseline_state,
            current_equity=current_equity,
            working_orders=working_orders,
            chains_by_ticker=current_chains,
        )

        base_chain = current_chains[request.ticker]
        shocked_contract = self._shocked_contract(base_chain.underlying, float(request.shocked_mid))
        shocked_chain = await asyncio.to_thread(
            self.engine.generate_option_chain_for_contract,
            shocked_contract,
            profile="dashboard",
            current_time=base_chain.generated_at,
            store_history=False,
        )
        projected_chains = dict(current_chains)
        projected_chains[request.ticker] = shocked_chain

        projected_portfolio = (
            refresh_portfolio(baseline_state.portfolio, projected_chains.values())
            if baseline_state.portfolio.positions
            else baseline_state.portfolio
        )
        projected_state = baseline_state.model_copy(
            update={
                "portfolio": projected_portfolio,
                "updated_at": _current_time(self.engine),
            }
        )
        projected_equity = portfolio_equity_from_state(projected_portfolio)
        projected = await self._build_risk_response(
            account_id=account_id,
            state=projected_state,
            current_equity=projected_equity,
            working_orders=working_orders,
            chains_by_ticker=projected_chains,
        )

        return PaperRiskWhatIfResponse(
            baseline=baseline,
            projected=projected,
            changes=RiskDeltaSummary(
                equity=float(projected.equity - baseline.equity),
                unrealized_pnl=float(projected_state.portfolio.unrealized_pnl - baseline_state.portfolio.unrealized_pnl),
                aggregate_delta=float(projected.aggregate_delta - baseline.aggregate_delta),
                aggregate_gamma=float(projected.aggregate_gamma - baseline.aggregate_gamma),
                aggregate_vega=float(projected.aggregate_vega - baseline.aggregate_vega),
                aggregate_theta=float(projected.aggregate_theta - baseline.aggregate_theta),
                capital_utilization=float(projected.capital_utilization - baseline.capital_utilization),
                breached_limit_keys=self._breached_limit_keys(projected),
            ),
        )

    def _created_alert(self, account_id: str, request: CreatePaperAlertRequest) -> StoredPaperAlertConfig:
        now = _current_time(self.engine)
        return StoredPaperAlertConfig(
            id=str(uuid4()),
            account_id=account_id,
            enabled=request.enabled,
            type=request.type,
            ticker=request.ticker,
            settings=request.settings,
            cooldown_seconds=request.cooldown_seconds,
            created_at=now,
            updated_at=now,
            last_triggered_at=None,
            last_signal=None,
        )

    def _updated_alert(
        self,
        existing: StoredPaperAlertConfig,
        request: UpdatePaperAlertRequest,
    ) -> StoredPaperAlertConfig:
        alert_type = request.type or existing.type
        ticker = request.ticker if request.ticker is not None else existing.ticker
        settings = request.settings if request.settings is not None else existing.settings
        normalized_settings = cast(dict[str, object], settings)
        return StoredPaperAlertConfig(
            id=existing.id,
            account_id=existing.account_id,
            enabled=existing.enabled if request.enabled is None else request.enabled,
            type=alert_type,
            ticker=ticker,
            settings=normalized_settings,
            cooldown_seconds=existing.cooldown_seconds if request.cooldown_seconds is None else request.cooldown_seconds,
            created_at=existing.created_at,
            updated_at=_current_time(self.engine),
            last_triggered_at=existing.last_triggered_at,
            last_signal=existing.last_signal,
        )

    async def list_alerts(self, account_id: str) -> PaperAlertsResponse:
        alerts = self.paper_store.list_alerts(account_id=account_id)
        return PaperAlertsResponse(alerts=[alert.public() for alert in alerts])

    async def create_alert(self, account_id: str, request: CreatePaperAlertRequest) -> PaperAlertConfig:
        created = self._created_alert(account_id, request)
        self.paper_store.save_alert(created)
        return created.public()

    async def update_alert(
        self,
        account_id: str,
        alert_id: str,
        request: UpdatePaperAlertRequest,
    ) -> PaperAlertConfig:
        existing = self.paper_store.load_alert(account_id, alert_id)
        if existing is None:
            raise OrderLifecycleError(404, "Alert not found")
        updated = self._updated_alert(existing, request)
        self.paper_store.save_alert(updated)
        return updated.public()

    async def delete_alert(self, account_id: str, alert_id: str) -> PaperAlertConfig:
        existing = self.paper_store.load_alert(account_id, alert_id)
        if existing is None:
            raise OrderLifecycleError(404, "Alert not found")
        self.paper_store.delete_alert(account_id, alert_id)
        return existing.public()

    async def list_alert_events(self, account_id: str) -> PaperAlertEventsResponse:
        return PaperAlertEventsResponse(events=self.paper_store.list_alert_events(account_id=account_id))

    def _created_push_subscription(
        self,
        account_id: str,
        request: CreatePaperPushSubscriptionRequest,
    ) -> PaperPushSubscription:
        now = _current_time(self.engine)
        return PaperPushSubscription(
            subscription_id=str(uuid4()),
            account_id=account_id,
            endpoint=request.endpoint,
            key_p256dh=request.key_p256dh,
            key_auth=request.key_auth,
            enabled=request.enabled,
            created_at=now,
            updated_at=now,
            last_error=None,
        )

    async def list_push_subscriptions(self, account_id: str) -> PaperPushSubscriptionsResponse:
        return PaperPushSubscriptionsResponse(
            subscriptions=self.paper_store.list_push_subscriptions(account_id)
        )

    async def create_push_subscription(
        self,
        account_id: str,
        request: CreatePaperPushSubscriptionRequest,
    ) -> PaperPushSubscription:
        created = self._created_push_subscription(account_id, request)
        self.paper_store.save_push_subscription(created)
        return created

    async def delete_push_subscription(self, account_id: str, subscription_id: str) -> PaperPushSubscription:
        existing = self.paper_store.load_push_subscription(account_id, subscription_id)
        if existing is None:
            raise OrderLifecycleError(404, "Push subscription not found")
        self.paper_store.delete_push_subscription(account_id, subscription_id)
        return existing

    def _cooldown_active(self, alert: StoredPaperAlertConfig, now: datetime) -> bool:
        if alert.cooldown_seconds <= 0 or alert.last_triggered_at is None:
            return False
        return (now - alert.last_triggered_at).total_seconds() < alert.cooldown_seconds

    def _prune_invalid_push_subscription(self, subscription: PaperPushSubscription) -> None:
        self.paper_store.delete_push_subscription(subscription.account_id, subscription.subscription_id)

    async def _fan_out_push_notifications(self, account_id: str, event: PaperAlertEvent) -> None:
        subscriptions = self.paper_store.list_push_subscriptions(account_id, enabled=True)
        for subscription in subscriptions:
            if not subscription.endpoint or subscription.endpoint.startswith("expired:"):
                self._prune_invalid_push_subscription(subscription)
                continue
            # Actual web-push delivery is handled by the registered service worker in the web app.
            # The backend persists subscriptions here so the alert pipeline can own lifecycle and pruning.
            _ = event

    async def _fan_out_alert_notifiers(self, event: PaperAlertEvent) -> None:
        for notifier in self._alert_notifiers:
            try:
                await notifier.notify(event)
            except Exception:
                logger.exception(
                    "Alert notifier delivery failed for event %s (%s)",
                    event.event_id,
                    event.title,
                )

    async def _emit_alert(
        self,
        *,
        account_id: str,
        alert: StoredPaperAlertConfig,
        title: str,
        message: str,
        severity: PaperAlertSeverity,
        signal: str,
        now: datetime,
    ) -> StoredPaperAlertConfig:
        event = PaperAlertEvent(
            event_id=str(uuid4()),
            alert_id=alert.id,
            triggered_at=now,
            title=title,
            message=message,
            severity=severity,
            read=False,
        )
        self.paper_store.save_alert_event(account_id, event)
        updated = alert.model_copy(
            update={
                "updated_at": now,
                "last_triggered_at": now,
                "last_signal": signal,
            }
        )
        self.paper_store.save_alert(updated)
        await self.alert_hub.broadcast(account_id, event)
        await self._fan_out_push_notifications(account_id, event)
        await self._fan_out_alert_notifiers(event)
        return updated

    async def _evaluate_price_cross_alert(
        self,
        alert: StoredPaperAlertConfig,
        chain: OptionChain,
        now: datetime,
    ) -> StoredPaperAlertConfig:
        if alert.ticker != chain.underlying.ticker:
            return alert
        direction = str(alert.settings["direction"])
        target_price = float(alert.settings["target_price"])
        price = float(chain.underlying.current_price)
        signal = "above" if price >= target_price else "below"
        if signal == alert.last_signal:
            return alert
        if signal == direction and not self._cooldown_active(alert, now):
            severity = PaperAlertSeverity.INFO
            return await self._emit_alert(
                account_id=alert.account_id,
                alert=alert,
                title=f"{chain.underlying.ticker} crossed {direction}",
                message=f"{chain.underlying.title} moved to {price:.2f} with alert level {target_price:.2f}.",
                severity=severity,
                signal=signal,
                now=now,
            )
        updated = alert.model_copy(update={"updated_at": now, "last_signal": signal})
        self.paper_store.save_alert(updated)
        return updated

    async def _evaluate_catalyst_alert(
        self,
        alert: StoredPaperAlertConfig,
        chain: OptionChain,
        now: datetime,
    ) -> StoredPaperAlertConfig:
        if alert.ticker != chain.underlying.ticker:
            return alert
        lead_minutes = int(alert.settings["lead_minutes"])
        in_window = [
            event
            for event in chain.events_in_range
            if event.status == "upcoming" and timedelta(0) <= (event.event_time - now) <= timedelta(minutes=lead_minutes)
        ]
        if not in_window:
            if alert.last_signal in {None, ""}:
                return alert
            updated = alert.model_copy(update={"updated_at": now, "last_signal": ""})
            self.paper_store.save_alert(updated)
            return updated
        event = min(in_window, key=lambda item: item.event_time)
        signal = f"{event.name}|{event.event_time.isoformat()}"
        if signal == alert.last_signal:
            return alert
        if self._cooldown_active(alert, now):
            updated = alert.model_copy(update={"updated_at": now, "last_signal": signal})
            self.paper_store.save_alert(updated)
            return updated
        minutes_remaining = max(int((event.event_time - now).total_seconds() // 60), 0)
        return await self._emit_alert(
            account_id=alert.account_id,
            alert=alert,
            title=f"{event.name} approaching",
            message=f"{chain.underlying.title} catalyst is {minutes_remaining} minute(s) away.",
            severity=PaperAlertSeverity.WARNING,
            signal=signal,
            now=now,
        )

    async def _evaluate_risk_alert(
        self,
        alert: StoredPaperAlertConfig,
        chain: OptionChain,
        now: datetime,
        cache: dict[str, PaperRiskResponse],
    ) -> StoredPaperAlertConfig:
        snapshot = cache.get(alert.account_id)
        if snapshot is None:
            loaded = self.paper_store.load_account(alert.account_id, now=now)
            refreshed_state, current_equity = await self._refresh_account_state(
                loaded,
                preferred_chains={chain.underlying.ticker: chain},
            )
            working_orders = self.paper_store.list_orders(account_id=alert.account_id, statuses=_ACTIVE_ORDER_STATUSES)
            snapshot = await self._build_risk_response(
                account_id=alert.account_id,
                state=refreshed_state,
                current_equity=current_equity,
                working_orders=working_orders,
                chains_by_ticker={candidate.underlying.ticker: candidate for candidate in [chain]},
                include_scenarios=False,
            )
            cache[alert.account_id] = snapshot
        limit_key = str(alert.settings["limit_key"])
        threshold = float(alert.settings["threshold"])
        usage = next((candidate for candidate in snapshot.limit_usage if candidate.key == limit_key), None)
        if usage is None:
            return alert
        signal = "above" if float(usage.utilization) >= threshold else "below"
        if signal == alert.last_signal:
            return alert
        if signal == "above" and not self._cooldown_active(alert, now):
            severity = PaperAlertSeverity.CRITICAL if usage.breached else PaperAlertSeverity.WARNING
            return await self._emit_alert(
                account_id=alert.account_id,
                alert=alert,
                title=f"{usage.label} utilization crossed {threshold:.0%}",
                message=f"{usage.label} is now at {usage.utilization:.0%} utilization.",
                severity=severity,
                signal=signal,
                now=now,
            )
        updated = alert.model_copy(update={"updated_at": now, "last_signal": signal})
        self.paper_store.save_alert(updated)
        return updated

    async def _evaluate_alerts_for_chain(self, chain: OptionChain) -> None:
        alerts = self.paper_store.list_alerts(enabled=True, ticker=chain.underlying.ticker)
        if not alerts:
            return
        risk_cache: dict[str, PaperRiskResponse] = {}
        now = _current_time(self.engine)
        for alert in alerts:
            if alert.type == PaperAlertType.PRICE_CROSS:
                await self._evaluate_price_cross_alert(alert, chain, now)
            elif alert.type == PaperAlertType.CATALYST_APPROACHING:
                await self._evaluate_catalyst_alert(alert, chain, now)
            elif alert.type == PaperAlertType.RISK_UTILIZATION:
                await self._evaluate_risk_alert(alert, chain, now, risk_cache)

    async def _publish(
        self,
        event_type: str,
        order: PaperOrder,
        *,
        fill: PaperFill | None = None,
        message: str | None = None,
        liquidity_role: PaperLiquidityRole | None = None,
    ) -> None:
        await self.event_hub.broadcast(
            PaperEventMessage(
                type=event_type,
                account_id=order.account_id,
                order=order,
                fill=fill,
                message=message,
                liquidity_role=liquidity_role,
            )
        )

    async def _load_refreshed_account_state(
        self,
        account_id: str,
        *,
        preferred_chains: dict[str, OptionChain] | None = None,
    ) -> PaperAccountState:
        loaded = self.paper_store.load_account(account_id, now=_current_time(self.engine))
        refreshed_state, _ = await self._refresh_account_state(
            loaded,
            preferred_chains=preferred_chains,
        )
        return refreshed_state

    async def _persist_resting_order(
        self,
        *,
        order: PaperOrder,
        preferred_chains: dict[str, OptionChain] | None = None,
    ) -> tuple[PaperOrder, PaperAccountState]:
        locks = await self._acquire_account_locks((order.account_id,))
        try:
            state = await self._load_refreshed_account_state(
                order.account_id,
                preferred_chains=preferred_chains,
            )
            existing_orders = self.paper_store.list_orders(
                account_id=order.account_id,
                statuses=_ACTIVE_ORDER_STATUSES,
            )
            other_orders = [candidate for candidate in existing_orders if candidate.order_id != order.order_id]
            self._validate_hold_capacity(portfolio=state.portfolio, working_orders=[order, *other_orders])
            self._persist_account_and_orders(states=[state], orders=[order])
            return order, state
        finally:
            self._release_account_locks(locks)

    async def _apply_participant_match(
        self,
        *,
        taker_order: PaperOrder,
        maker_order: PaperOrder,
        chain: OptionChain,
        quantity: int,
        fill_price: float,
    ) -> tuple[PaperOrder, PaperAccountState, PaperOrder, PaperAccountState, PortfolioTransitionResult]:
        locks = await self._acquire_account_locks((taker_order.account_id, maker_order.account_id))
        try:
            latest_maker = self.paper_store.load_order(maker_order.order_id)
            if latest_maker is None or latest_maker.status not in _ACTIVE_ORDER_STATUSES or latest_maker.remaining_quantity < quantity:
                raise OrderLifecycleError(409, "Maker order is no longer available")

            taker_state = await self._load_refreshed_account_state(
                taker_order.account_id,
                preferred_chains={chain.underlying.ticker: chain},
            )
            refreshed_maker_state = await self._load_refreshed_account_state(
                maker_order.account_id,
                preferred_chains={chain.underlying.ticker: chain},
            )

            taker_pricing = _find_option_pricing(chain, taker_order)
            maker_pricing = _find_option_pricing(chain, latest_maker)
            if taker_pricing is None or maker_pricing is None:
                raise OrderLifecycleError(404, "Requested option was not found in current chain")

            taker_fill = PaperFill(
                option=taker_pricing.option,
                side=taker_order.side,
                quantity=quantity,
                fill_price=fill_price,
                filled_at=chain.generated_at,
                roll_id=taker_order.roll_id,
                roll_leg=taker_order.roll_leg,
            )
            maker_fill = PaperFill(
                option=maker_pricing.option,
                side=latest_maker.side,
                quantity=quantity,
                fill_price=fill_price,
                filled_at=chain.generated_at,
                roll_id=latest_maker.roll_id,
                roll_leg=latest_maker.roll_leg,
            )

            taker_state_after, taker_transition = await self._transition_fill_for_account(
                state=taker_state,
                fill=taker_fill,
                chain=chain,
            )
            if not taker_transition.fill_applied:
                raise OrderLifecycleError(409, "Fill failed risk or limit validation")

            maker_state_after, maker_transition = await self._transition_fill_for_account(
                state=refreshed_maker_state,
                fill=maker_fill,
                chain=chain,
            )
            if not maker_transition.fill_applied:
                rejected_maker = latest_maker.model_copy(
                    update={
                        "status": PaperOrderStatus.REJECTED,
                        "status_reason": "Fill failed risk or limit validation",
                        "updated_at": _current_time(self.engine),
                    }
                )
                self.paper_store.save_order(rejected_maker)
                self._track_order(rejected_maker)
                await self._publish("order_rejected", rejected_maker, fill=maker_fill, message=rejected_maker.status_reason)
                raise OrderLifecycleError(409, "Counterparty order was rejected at fill time")

            updated_taker_order = self._apply_fill_to_order(taker_order, quantity)
            updated_maker_order = self._apply_fill_to_order(latest_maker, quantity)
            self._persist_account_and_orders(
                states=[taker_state_after, maker_state_after],
                orders=[updated_taker_order, updated_maker_order],
            )
            await self._publish(
                "order_filled",
                updated_taker_order,
                fill=taker_fill,
                liquidity_role=PaperLiquidityRole.TAKER,
                message="Order partially filled." if updated_taker_order.status == PaperOrderStatus.PARTIALLY_FILLED else None,
            )
            await self._publish(
                "order_filled",
                updated_maker_order,
                fill=maker_fill,
                liquidity_role=PaperLiquidityRole.MAKER,
                message="Order partially filled." if updated_maker_order.status == PaperOrderStatus.PARTIALLY_FILLED else None,
            )
            return updated_taker_order, taker_state_after, updated_maker_order, maker_state_after, taker_transition
        finally:
            self._release_account_locks(locks)

    async def _apply_backstop_fill(
        self,
        *,
        order: PaperOrder,
        chain: OptionChain,
    ) -> tuple[PaperOrder, PaperAccountState, PortfolioTransitionResult]:
        locks = await self._acquire_account_locks((order.account_id,))
        try:
            state = await self._load_refreshed_account_state(
                order.account_id,
                preferred_chains={chain.underlying.ticker: chain},
            )
            pricing = _find_option_pricing(chain, order)
            if pricing is None:
                raise OrderLifecycleError(404, "Requested option was not found in current chain")

            if order.order_type == PaperOrderType.MARKET:
                fill_price = pricing.ask if order.side == PaperOrderSide.BUY else pricing.bid
            else:
                fill_price = float(order.limit_price)

            fill = PaperFill(
                option=pricing.option,
                side=order.side,
                quantity=order.remaining_quantity,
                fill_price=fill_price,
                filled_at=chain.generated_at,
                roll_id=order.roll_id,
                roll_leg=order.roll_leg,
            )
            updated_state, transition = await self._transition_fill_for_account(
                state=state,
                fill=fill,
                chain=chain,
            )
            if not transition.fill_applied:
                raise OrderLifecycleError(409, "Fill failed risk or limit validation")

            updated_order = self._apply_fill_to_order(order, order.remaining_quantity)
            self._persist_account_and_orders(states=[updated_state], orders=[updated_order])
            await self._publish(
                "order_filled",
                updated_order,
                fill=fill,
                liquidity_role=PaperLiquidityRole.BACKSTOP,
                message="Order partially filled." if updated_order.status == PaperOrderStatus.PARTIALLY_FILLED else None,
            )
            return updated_order, updated_state, transition
        finally:
            self._release_account_locks(locks)

    async def _execute_continuous_order(
        self,
        *,
        order: PaperOrder,
        chain: OptionChain,
    ) -> tuple[PaperOrder, PaperAccountState, PortfolioTransitionResult | None]:
        taker_order = order
        taker_state = self.paper_store.load_account(order.account_id, now=_current_time(self.engine))
        taker_transition: PortfolioTransitionResult | None = None
        resting_side = PaperOrderSide.SELL if order.side == PaperOrderSide.BUY else PaperOrderSide.BUY
        participant_orders = self._sorted_book_side(
            self._active_orders_for_book(
                self._book_key_for_order(order),
                side=resting_side,
                exclude_account_id=order.account_id,
            )
        )

        for maker_order in participant_orders:
            if taker_order.remaining_quantity <= 0:
                break
            if not self._crosses_resting_order(taker_order, maker_order):
                break
            trade_quantity = min(taker_order.remaining_quantity, maker_order.remaining_quantity)
            trade_price = float(maker_order.limit_price)
            try:
                taker_order, taker_state, _, _, taker_transition = await self._apply_participant_match(
                    taker_order=taker_order,
                    maker_order=maker_order,
                    chain=chain,
                    quantity=trade_quantity,
                    fill_price=trade_price,
                )
            except OrderLifecycleError:
                continue

        if taker_order.remaining_quantity > 0:
            model_crosses = taker_order.order_type == PaperOrderType.MARKET or self._is_model_marketable(taker_order, chain)
            if model_crosses:
                try:
                    taker_order, taker_state, taker_transition = await self._apply_backstop_fill(
                        order=taker_order,
                        chain=chain,
                    )
                except OrderLifecycleError:
                    if taker_transition is None:
                        raise
                    persisted_order = self.paper_store.load_order(taker_order.order_id)
                    taker_order = persisted_order if persisted_order is not None else taker_order
                    taker_state = await self._load_refreshed_account_state(
                        taker_order.account_id,
                        preferred_chains={chain.underlying.ticker: chain},
                    )
            else:
                resting_status = (
                    PaperOrderStatus.PARTIALLY_FILLED
                    if taker_order.filled_quantity > 0
                    else PaperOrderStatus.WORKING
                )
                resting_order = taker_order.model_copy(
                    update={
                        "status": resting_status,
                        "updated_at": _current_time(self.engine),
                    }
                )
                taker_order, taker_state = await self._persist_resting_order(
                    order=resting_order,
                    preferred_chains={chain.underlying.ticker: chain},
                )
        return taker_order, taker_state, taker_transition

    def _find_position_for_roll(
        self,
        portfolio: PaperPortfolio,
        *,
        underlying_ticker: str,
        option_type: OptionType,
        strike: float,
        expiry: datetime,
    ):
        for position in portfolio.positions:
            option = position.option
            if (
                option.underlying.ticker == underlying_ticker
                and option.option_type == option_type
                and option.strike == strike
                and option.expiry == expiry
            ):
                return position
        return None

    def _open_side_for_position(self, position_side: str) -> PaperOrderSide:
        return PaperOrderSide.BUY if position_side == "long" else PaperOrderSide.SELL

    def _close_side_for_position(self, position_side: str) -> PaperOrderSide:
        return PaperOrderSide.SELL if position_side == "long" else PaperOrderSide.BUY

    def _order_request_from_roll_leg(
        self,
        *,
        underlying_ticker: str,
        profile: str,
        side: PaperOrderSide,
        leg: PaperRollContractLeg,
    ) -> PaperOrderRequest:
        return PaperOrderRequest(
            underlying_ticker=underlying_ticker,
            option_type=leg.option_type,
            strike=leg.strike,
            expiry=leg.expiry,
            side=side,
            quantity=leg.quantity,
            profile=profile,
            order_type=PaperOrderType.MARKET,
            limit_price=None,
            time_in_force=PaperTimeInForce.GTC,
            expires_at=None,
        )

    def _roll_execution_leg(
        self,
        *,
        phase: PaperRollLeg,
        leg: PaperRollContractLeg,
        result: PaperOrderResult | None = None,
        message: str | None = None,
    ) -> PaperRollExecutionLeg:
        return PaperRollExecutionLeg(
            phase=phase,
            option_type=leg.option_type,
            strike=leg.strike,
            expiry=leg.expiry,
            quantity=leg.quantity,
            result=result,
            message=message,
        )

    async def _validate_strategy_roll(
        self,
        account_id: str,
        request: PaperStrategyRollRequest,
    ) -> tuple[OptionChain, list[PaperOrderRequest], list[PaperOrderRequest]]:
        current_state = await self._load_refreshed_account_state(account_id)
        chain = await self.market_service.get_chain(request.underlying_ticker, profile=request.profile)

        close_requests: list[PaperOrderRequest] = []
        open_requests: list[PaperOrderRequest] = []
        source_positions = []
        for leg in request.close_legs:
            position = self._find_position_for_roll(
                current_state.portfolio,
                underlying_ticker=request.underlying_ticker,
                option_type=leg.option_type,
                strike=leg.strike,
                expiry=leg.expiry,
            )
            if position is None:
                raise OrderLifecycleError(409, "One or more close legs are not present in the current portfolio")
            if leg.quantity > position.quantity:
                raise OrderLifecycleError(409, "Strategy roll quantity exceeds an open position size")
            source_positions.append(position)
            close_requests.append(
                self._order_request_from_roll_leg(
                    underlying_ticker=request.underlying_ticker,
                    profile=request.profile,
                    side=self._close_side_for_position(position.side.value),
                    leg=leg,
                )
            )

        source_sides = {position.side.value for position in source_positions}
        if len(source_sides) != 1:
            raise OrderLifecycleError(409, "Strategy rolls currently require all close legs to share the same position side")

        if sum(leg.quantity for leg in request.close_legs) != sum(leg.quantity for leg in request.open_legs):
            raise OrderLifecycleError(409, "Strategy roll open quantities must net to the closed quantity")

        open_side = self._open_side_for_position(next(iter(source_sides)))
        for leg in request.open_legs:
            open_request = self._order_request_from_roll_leg(
                underlying_ticker=request.underlying_ticker,
                profile=request.profile,
                side=open_side,
                leg=leg,
            )
            if _find_option_pricing(chain, open_request) is None:
                raise OrderLifecycleError(409, "One or more target legs are unavailable in the current option chain")
            open_requests.append(open_request)

        simulated_state = current_state
        for candidate in [*close_requests, *open_requests]:
            pricing = _find_option_pricing(chain, candidate)
            if pricing is None:
                raise OrderLifecycleError(409, "One or more strategy legs are unavailable in the current option chain")
            fill = PaperFill(
                option=pricing.option,
                side=candidate.side,
                quantity=candidate.quantity,
                fill_price=pricing.ask if candidate.side == PaperOrderSide.BUY else pricing.bid,
                filled_at=chain.generated_at,
            )
            simulated_state, transition = await self._transition_fill_for_account(
                state=simulated_state,
                fill=fill,
                chain=chain,
            )
            if not transition.fill_applied:
                raise OrderLifecycleError(409, "Strategy roll failed replay validation against current risk checks")

        return chain, close_requests, open_requests

    async def _submit_order_internal(
        self,
        account_id: str,
        request: PaperOrderRequest,
        *,
        roll_id: str | None = None,
        roll_leg: PaperRollLeg | None = None,
    ) -> PaperOrderResult:
        chain = await self.market_service.get_chain(request.underlying_ticker, profile=request.profile)
        pricing = _find_option_pricing(chain, request)
        if pricing is None:
            raise OrderLifecycleError(404, "Requested option was not found in current chain")

        book_key = self._book_key_for_order(request)
        async with self._book_lock(book_key):
            accepted_order = self._accepted_order(
                account_id=account_id,
                request=request,
                roll_id=roll_id,
                roll_leg=roll_leg,
            )
            await self._publish("order_accepted", accepted_order)

            if self._matching_mode_for_chain(chain) == PaperMatchingMode.BATCH:
                if request.order_type == PaperOrderType.MARKET:
                    rejected = accepted_order.model_copy(
                        update={
                            "status": PaperOrderStatus.REJECTED,
                            "status_reason": "Market orders are unavailable in batch mode",
                            "updated_at": _current_time(self.engine),
                        }
                    )
                    self.paper_store.save_order(rejected)
                    self._track_order(rejected)
                    state = await self._load_refreshed_account_state(
                        account_id,
                        preferred_chains={chain.underlying.ticker: chain},
                    )
                    result = self._idle_result(order=rejected, portfolio=state.portfolio)
                    await self._publish("order_rejected", rejected, message=rejected.status_reason)
                    raise OrderLifecycleError(409, rejected.status_reason or "Order rejected", result=result)

                working_order = accepted_order.model_copy(
                    update={"status": PaperOrderStatus.WORKING, "updated_at": _current_time(self.engine)}
                )
                working_order, state = await self._persist_resting_order(
                    order=working_order,
                    preferred_chains={chain.underlying.ticker: chain},
                )
                await self._publish("order_working", working_order)
                await self._broadcast_book_snapshot(book_key, chain=chain)
                return self._idle_result(order=working_order, portfolio=state.portfolio)

            try:
                taker_order, taker_state, taker_transition = await self._execute_continuous_order(
                    order=accepted_order,
                    chain=chain,
                )
            except OrderLifecycleError as exc:
                rejected_order = accepted_order.model_copy(
                    update={
                        "status": PaperOrderStatus.REJECTED,
                        "status_reason": exc.detail,
                        "updated_at": _current_time(self.engine),
                    }
                )
                self.paper_store.save_order(rejected_order)
                self._track_order(rejected_order)
                state = await self._load_refreshed_account_state(
                    account_id,
                    preferred_chains={chain.underlying.ticker: chain},
                )
                result = self._idle_result(order=rejected_order, portfolio=state.portfolio)
                await self._publish("order_rejected", rejected_order, message=rejected_order.status_reason)
                raise OrderLifecycleError(409, rejected_order.status_reason or "Order rejected", result=result)

            if taker_order.status in _ACTIVE_ORDER_STATUSES:
                await self._publish("order_working", taker_order)

            await self._broadcast_book_snapshot(book_key, chain=chain)
            if taker_transition is None:
                return self._idle_result(order=taker_order, portfolio=taker_state.portfolio)
            return self._result_from_transition(
                order=taker_order,
                transition=taker_transition,
                portfolio=taker_state.portfolio,
            )

    async def submit_order(self, account_id: str, request: PaperOrderRequest) -> PaperOrderResult:
        return await self._submit_order_internal(account_id, request)

    async def submit_roll(self, account_id: str, request: PaperRollRequest) -> PaperRollResult:
        if isinstance(request, PaperSimpleRollRequest):
            current_state = await self._load_refreshed_account_state(account_id)
            position = self._find_position_for_roll(
                current_state.portfolio,
                underlying_ticker=request.underlying_ticker,
                option_type=request.option_type,
                strike=request.strike,
                expiry=request.expiry,
            )
            if position is None:
                return PaperRollResult(
                    roll_id=str(uuid4()),
                    status=PaperRollStatus.REJECTED,
                    message="Position not found in the current portfolio.",
                )
            if request.quantity > position.quantity:
                return PaperRollResult(
                    roll_id=str(uuid4()),
                    status=PaperRollStatus.REJECTED,
                    message="Roll quantity exceeds the open position size.",
                )

            target_request = PaperOrderRequest(
                underlying_ticker=request.underlying_ticker,
                option_type=request.option_type,
                strike=request.strike,
                expiry=request.target_expiry,
                side=self._open_side_for_position(position.side.value),
                quantity=request.quantity,
                profile=request.profile,
                order_type=request.order_type,
                limit_price=None,
                time_in_force=PaperTimeInForce.GTC,
                expires_at=None,
            )
            target_chain = await self.market_service.get_chain(request.underlying_ticker, profile=request.profile)
            if _find_option_pricing(target_chain, target_request) is None:
                return PaperRollResult(
                    roll_id=str(uuid4()),
                    status=PaperRollStatus.REJECTED,
                    message="Target expiry is unavailable in the current option chain.",
                )

            roll_id = str(uuid4())
            close_leg = PaperRollContractLeg(
                option_type=request.option_type,
                strike=request.strike,
                expiry=request.expiry,
                quantity=request.quantity,
            )
            open_leg = PaperRollContractLeg(
                option_type=request.option_type,
                strike=request.strike,
                expiry=request.target_expiry,
                quantity=request.quantity,
            )
            close_request = self._order_request_from_roll_leg(
                underlying_ticker=request.underlying_ticker,
                profile=request.profile,
                side=self._close_side_for_position(position.side.value),
                leg=close_leg,
            )

            try:
                close_result = await self._submit_order_internal(
                    account_id,
                    close_request,
                    roll_id=roll_id,
                    roll_leg=PaperRollLeg.CLOSE,
                )
            except OrderLifecycleError as exc:
                return PaperRollResult(
                    roll_id=roll_id,
                    status=PaperRollStatus.REJECTED,
                    close_result=exc.result,
                    leg_results=[self._roll_execution_leg(phase=PaperRollLeg.CLOSE, leg=close_leg, result=exc.result, message=exc.detail)],
                    message=exc.detail,
                )

            try:
                open_result = await self._submit_order_internal(
                    account_id,
                    target_request,
                    roll_id=roll_id,
                    roll_leg=PaperRollLeg.OPEN,
                )
            except OrderLifecycleError as exc:
                return PaperRollResult(
                    roll_id=roll_id,
                    status=PaperRollStatus.PARTIAL,
                    close_result=close_result,
                    open_result=exc.result,
                    leg_results=[
                        self._roll_execution_leg(phase=PaperRollLeg.CLOSE, leg=close_leg, result=close_result),
                        self._roll_execution_leg(phase=PaperRollLeg.OPEN, leg=open_leg, result=exc.result, message=exc.detail),
                    ],
                    message=f"Close filled, but the reopen leg failed: {exc.detail}",
                )

            return PaperRollResult(
                roll_id=roll_id,
                status=PaperRollStatus.COMPLETED,
                close_result=close_result,
                open_result=open_result,
                leg_results=[
                    self._roll_execution_leg(phase=PaperRollLeg.CLOSE, leg=close_leg, result=close_result),
                    self._roll_execution_leg(phase=PaperRollLeg.OPEN, leg=open_leg, result=open_result),
                ],
                message="Roll completed.",
            )

        roll_id = str(uuid4())
        try:
            _, close_requests, open_requests = await self._validate_strategy_roll(account_id, request)
        except OrderLifecycleError as exc:
            return PaperRollResult(
                roll_id=roll_id,
                status=PaperRollStatus.REJECTED,
                message=exc.detail,
            )

        leg_results: list[PaperRollExecutionLeg] = []
        first_close_result: PaperOrderResult | None = None
        first_open_result: PaperOrderResult | None = None
        successful_legs = 0

        for leg, candidate in zip(request.close_legs, close_requests):
            try:
                result = await self._submit_order_internal(
                    account_id,
                    candidate,
                    roll_id=roll_id,
                    roll_leg=PaperRollLeg.CLOSE,
                )
                if first_close_result is None:
                    first_close_result = result
                successful_legs += 1
                leg_results.append(self._roll_execution_leg(phase=PaperRollLeg.CLOSE, leg=leg, result=result))
            except OrderLifecycleError as exc:
                leg_results.append(self._roll_execution_leg(phase=PaperRollLeg.CLOSE, leg=leg, result=exc.result, message=exc.detail))
                return PaperRollResult(
                    roll_id=roll_id,
                    status=PaperRollStatus.PARTIAL if successful_legs else PaperRollStatus.REJECTED,
                    close_result=first_close_result if successful_legs else exc.result,
                    leg_results=leg_results,
                    message="Strategy roll stopped during the close sequence." if successful_legs else exc.detail,
                )

        for leg, candidate in zip(request.open_legs, open_requests):
            try:
                result = await self._submit_order_internal(
                    account_id,
                    candidate,
                    roll_id=roll_id,
                    roll_leg=PaperRollLeg.OPEN,
                )
                if first_open_result is None:
                    first_open_result = result
                successful_legs += 1
                leg_results.append(self._roll_execution_leg(phase=PaperRollLeg.OPEN, leg=leg, result=result))
            except OrderLifecycleError as exc:
                leg_results.append(self._roll_execution_leg(phase=PaperRollLeg.OPEN, leg=leg, result=exc.result, message=exc.detail))
                return PaperRollResult(
                    roll_id=roll_id,
                    status=PaperRollStatus.PARTIAL,
                    close_result=first_close_result,
                    open_result=first_open_result if first_open_result is not None else exc.result,
                    leg_results=leg_results,
                    message=f"Strategy roll preserved completed legs, but a reopen leg failed: {exc.detail}",
                )

        return PaperRollResult(
            roll_id=roll_id,
            status=PaperRollStatus.COMPLETED,
            close_result=first_close_result,
            open_result=first_open_result,
            leg_results=leg_results,
            message="Strategy roll completed.",
        )

    async def modify_order(
        self,
        account_id: str,
        order_id: str,
        request: ModifyPaperOrderRequest,
    ) -> PaperOrderResult:
        existing = self.paper_store.load_order(order_id)
        if existing is None or existing.account_id != account_id:
            raise OrderLifecycleError(404, "Order not found")
        if existing.status not in _ACTIVE_ORDER_STATUSES:
            raise OrderLifecycleError(409, "Only working orders can be modified")

        book_key = self._book_key_for_order(existing)
        async with self._book_lock(book_key):
            updated_order = self._modified_order(existing=existing, request=request)
            chain = await self.market_service.get_chain(existing.underlying_ticker, profile="trading")
            if _find_option_pricing(chain, updated_order) is None:
                raise OrderLifecycleError(404, "Requested option was not found in current chain")

            if self._matching_mode_for_chain(chain) == PaperMatchingMode.BATCH:
                batch_order = updated_order.model_copy(
                    update={"status": PaperOrderStatus.PARTIALLY_FILLED if updated_order.filled_quantity else PaperOrderStatus.WORKING}
                )
                batch_order, state = await self._persist_resting_order(
                    order=batch_order,
                    preferred_chains={chain.underlying.ticker: chain},
                )
                await self._publish("order_modified", batch_order)
                await self._broadcast_book_snapshot(book_key, chain=chain)
                return self._idle_result(order=batch_order, portfolio=state.portfolio)

            try:
                updated_order, updated_state, transition = await self._execute_continuous_order(
                    order=updated_order,
                    chain=chain,
                )
            except OrderLifecycleError as exc:
                raise OrderLifecycleError(exc.status_code, exc.detail) from exc

            if updated_order.status in _ACTIVE_ORDER_STATUSES:
                await self._publish("order_modified", updated_order)
            await self._broadcast_book_snapshot(book_key, chain=chain)
            if transition is None:
                return self._idle_result(order=updated_order, portfolio=updated_state.portfolio)
            return self._result_from_transition(order=updated_order, transition=transition, portfolio=updated_state.portfolio)

    async def cancel_order(self, account_id: str, order_id: str) -> PaperOrderResult:
        existing = self.paper_store.load_order(order_id)
        if existing is None or existing.account_id != account_id:
            raise OrderLifecycleError(404, "Order not found")
        if existing.status not in _ACTIVE_ORDER_STATUSES:
            raise OrderLifecycleError(409, "Only working orders can be canceled")

        book_key = self._book_key_for_order(existing)
        async with self._book_lock(book_key):
            locks = await self._acquire_account_locks((account_id,))
            try:
                state = await self._load_refreshed_account_state(account_id)
                canceled_order = existing.model_copy(
                    update={
                        "status": PaperOrderStatus.CANCELED,
                        "status_reason": "Canceled by user",
                        "updated_at": _current_time(self.engine),
                    }
                )
                self._persist_account_and_orders(states=[state], orders=[canceled_order])
            finally:
                self._release_account_locks(locks)
            await self._publish("order_canceled", canceled_order, message=canceled_order.status_reason)
            await self._broadcast_book_snapshot(book_key)
            return self._idle_result(order=canceled_order, portfolio=state.portfolio)

    async def _expire_order(self, order: PaperOrder) -> PaperOrder:
        locks = await self._acquire_account_locks((order.account_id,))
        try:
            expired_order = order.model_copy(
                update={
                    "status": PaperOrderStatus.EXPIRED,
                    "status_reason": "Order expired",
                    "updated_at": _current_time(self.engine),
                }
            )
            self._persist_account_and_orders(states=[], orders=[expired_order])
        finally:
            self._release_account_locks(locks)
        await self._publish("order_expired", expired_order, message=expired_order.status_reason)
        return expired_order

    async def _handle_continuous_book_for_chain(self, chain: OptionChain, key: PaperBookKey) -> None:
        active_orders = self._active_orders_for_book(key)
        if not active_orders:
            return
        for order in self._sorted_book_side(active_orders):
            latest = self.paper_store.load_order(order.order_id)
            if latest is None or latest.status not in _ACTIVE_ORDER_STATUSES:
                continue
            if latest.time_in_force == PaperTimeInForce.GTD and latest.expires_at is not None and latest.expires_at <= _current_time(self.engine):
                await self._expire_order(latest)
                continue
            if latest.order_type == PaperOrderType.MARKET:
                continue
            if latest.side == PaperOrderSide.BUY and not self._is_model_marketable(latest, chain):
                continue
            if latest.side == PaperOrderSide.SELL and not self._is_model_marketable(latest, chain):
                continue
            refreshed_order = self.paper_store.load_order(latest.order_id)
            if refreshed_order is None or refreshed_order.status not in _ACTIVE_ORDER_STATUSES:
                continue
            try:
                await self._apply_backstop_fill(
                    order=refreshed_order,
                    chain=chain,
                )
            except OrderLifecycleError:
                rejected_order = refreshed_order.model_copy(
                    update={
                        "status": PaperOrderStatus.REJECTED,
                        "status_reason": "Fill failed risk or limit validation",
                        "updated_at": _current_time(self.engine),
                    }
                )
                self.paper_store.save_order(rejected_order)
                self._track_order(rejected_order)
                await self._publish("order_rejected", rejected_order, message=rejected_order.status_reason)

    async def _run_batch_auction_for_key(self, key: PaperBookKey, chain: OptionChain) -> None:
        close_at = self._latest_auction_close(key.underlying_ticker)
        if self._last_processed_batch_close.get(key) == close_at:
            return
        if close_at <= datetime.fromtimestamp(0, tz=timezone.utc):
            return

        for active in self._active_orders_for_book(key):
            latest = self.paper_store.load_order(active.order_id)
            if latest is None or latest.status not in _ACTIVE_ORDER_STATUSES:
                continue
            if latest.time_in_force == PaperTimeInForce.GTD and latest.expires_at is not None and latest.expires_at <= _current_time(self.engine):
                await self._expire_order(latest)

        bids = self._sorted_book_side(self._active_orders_for_book(key, side=PaperOrderSide.BUY))
        asks = self._sorted_book_side(self._active_orders_for_book(key, side=PaperOrderSide.SELL))
        clearing_price, matched_quantity = self._indicative_clearing(key)
        if clearing_price is None or matched_quantity is None or matched_quantity <= 0:
            self._last_processed_batch_close[key] = close_at
            return

        for bid in bids:
            if bid.limit_price is None or float(bid.limit_price) < clearing_price:
                continue
            while bid.remaining_quantity > 0:
                next_ask = next(
                    (
                        ask
                        for ask in asks
                        if ask.remaining_quantity > 0
                        and ask.limit_price is not None
                        and float(ask.limit_price) <= clearing_price
                        and ask.account_id != bid.account_id
                    ),
                    None,
                )
                if next_ask is None:
                    break
                trade_quantity = min(bid.remaining_quantity, next_ask.remaining_quantity)
                updated_bid, _, updated_ask, _, _ = await self._apply_participant_match(
                    taker_order=bid,
                    maker_order=next_ask,
                    chain=chain,
                    quantity=trade_quantity,
                    fill_price=clearing_price,
                )
                bid = updated_bid
                asks = [updated_ask if candidate.order_id == updated_ask.order_id else candidate for candidate in asks]
                if bid.remaining_quantity <= 0:
                    break
        self._last_processed_batch_close[key] = close_at

    async def process_scheduled_matching(self) -> None:
        keys = tuple(self._book_index.keys())
        for key in keys:
            chain = self._snapshot_chain(key.underlying_ticker)
            if self._matching_mode_for_chain(chain) != PaperMatchingMode.BATCH:
                continue
            async with self._book_lock(key):
                await self._run_batch_auction_for_key(key, chain)
                await self._broadcast_books_for_ticker(key.underlying_ticker, chain=chain)

    async def handle_refreshed_chain(self, chain: OptionChain) -> None:
        keys = tuple(key for key in self._book_index.keys() if key.underlying_ticker == chain.underlying.ticker)
        for key in keys:
            async with self._book_lock(key):
                if self._matching_mode_for_chain(chain) == PaperMatchingMode.BATCH:
                    await self._run_batch_auction_for_key(key, chain)
                else:
                    await self._handle_continuous_book_for_chain(chain, key)
        await self._broadcast_books_for_ticker(chain.underlying.ticker, chain=chain)
        await self._evaluate_alerts_for_chain(chain)
