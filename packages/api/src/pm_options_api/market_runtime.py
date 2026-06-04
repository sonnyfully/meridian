"""Runtime market cache, polling service, and WebSocket subscription hub."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, DefaultDict, Literal, Protocol, cast

from fastapi import WebSocket
from pydantic import BaseModel, ConfigDict
from starlette.websockets import WebSocketDisconnect

from pm_options.data.kalshi_client import MarketPage
from pm_options.engine import OptionEngine, generate_expiry_schedule
from pm_options_api.kalshi_stream import KalshiRealtimeBridge
from pm_options_api.market_models import (
    CatalystMarker,
    ContractHistoryResponse,
    HistoryPoint,
    KalshiConnectionStatus,
    SelectedOptionHistory,
    UnderlyingOrderbookLevel,
    UnderlyingOrderbookSnapshot,
)
from pm_options.models import CatalystEvent, Contract, MarketAnalyticsHistoryPoint, Option, OptionChain, OptionType, VolSurfaceSnapshot
from pm_options_api.market_sources import DemoSimulationResult


@dataclass(frozen=True)
class _ChainCacheEntry:
    chain: OptionChain


class _SimulationClient(Protocol):
    base_tick_interval_seconds: float

    def advance_simulation(
        self,
        current_time: datetime | None = None,
        *,
        elapsed_seconds: float | None = None,
    ) -> DemoSimulationResult: ...

    def owns_ticker(self, ticker: str) -> bool: ...

    def list_catalyst_events(self, ticker: str) -> list[CatalystEvent]: ...

    def reset_state(self) -> None: ...


class _OrderMatcher(Protocol):
    async def process_scheduled_matching(self) -> None: ...

    async def handle_refreshed_chain(self, chain: OptionChain) -> None: ...


class SimulationState(BaseModel):
    model_config = ConfigDict(frozen=True)

    enabled: bool
    running: bool
    speed_multiplier: Literal[1, 2, 5, 10]
    base_tick_interval_seconds: float
    effective_tick_interval_seconds: float
    market_source_mode: Literal["auto", "live", "demo"]


class StreamHub:
    """In-memory subscription registry for full option-chain streams."""

    def __init__(self) -> None:
        self._subscriptions: DefaultDict[tuple[str, str], set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def register(self, key: tuple[str, str], websocket: WebSocket) -> None:
        async with self._lock:
            self._subscriptions[key].add(websocket)

    async def unregister(self, key: tuple[str, str], websocket: WebSocket) -> None:
        async with self._lock:
            websockets = self._subscriptions.get(key)
            if websockets is None:
                return
            websockets.discard(websocket)
            if not websockets:
                self._subscriptions.pop(key, None)

    async def active_keys(self) -> tuple[tuple[str, str], ...]:
        async with self._lock:
            return tuple(self._subscriptions.keys())

    async def broadcast_snapshot(self, key: tuple[str, str], chain: OptionChain) -> None:
        payload = {
            "type": "snapshot",
            "ticker": key[0],
            "profile": key[1],
            "chain": chain.model_dump(mode="json"),
        }
        await self._broadcast_json(key, payload, close=False)

    async def broadcast_error(self, key: tuple[str, str], message: str) -> None:
        payload = {
            "type": "error",
            "ticker": key[0],
            "profile": key[1],
            "message": message,
        }
        await self._broadcast_json(key, payload, close=True)

    async def _broadcast_json(
        self,
        key: tuple[str, str],
        payload: dict[str, object],
        close: bool,
    ) -> None:
        async with self._lock:
            sockets = list(self._subscriptions.get(key, set()))
        for websocket in sockets:
            try:
                await websocket.send_json(payload)
                if close:
                    await websocket.close()
            except WebSocketDisconnect:
                pass
            finally:
                if close:
                    await self.unregister(key, websocket)


class MarketDataService:
    """Read-through contract/chain cache with background polling for active streams."""

    def __init__(
        self,
        engine: OptionEngine,
        poll_interval_seconds: float,
        *,
        kalshi_websocket_url: str | None = None,
    ) -> None:
        self.engine = engine
        self.poll_interval_seconds = float(poll_interval_seconds)
        self.stream_hub = StreamHub()
        self.ready = False
        self._tracked_contracts_by_ticker: dict[str, Contract] = {}
        self._chain_cache: dict[tuple[str, str], _ChainCacheEntry] = {}
        self._refresh_lock = asyncio.Lock()
        self._poll_task: asyncio.Task[None] | None = None
        self._simulation_task: asyncio.Task[None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._simulation_client = self._resolve_simulation_client()
        self._simulation_running = False
        self._simulation_speed_multiplier: Literal[1, 2, 5, 10] = 1
        self._forced_refresh_keys: set[tuple[str, str]] = set()
        self._order_matcher: _OrderMatcher | None = None
        self._orderbook_cache: dict[str, UnderlyingOrderbookSnapshot] = {}
        self._realtime_bridge = self._build_realtime_bridge(kalshi_websocket_url)
        self._realtime_task: asyncio.Task[None] | None = None

    def set_order_matcher(self, matcher: _OrderMatcher) -> None:
        self._order_matcher = matcher

    def _build_realtime_bridge(self, websocket_url: str | None) -> KalshiRealtimeBridge | None:
        client = getattr(self.engine, "kalshi_client", None)
        if client is None or websocket_url is None:
            return None
        create_headers = getattr(client, "create_websocket_headers", None)
        if not callable(create_headers):
            return None
        return KalshiRealtimeBridge(
            client=client,
            websocket_url=websocket_url,
            on_ticker=self._handle_live_ticker_update,
            on_orderbook=self._handle_live_orderbook_update,
        )

    def _resolve_simulation_client(self) -> _SimulationClient | None:
        client = getattr(self.engine, "kalshi_client", None)
        if client is not None and callable(getattr(client, "advance_simulation", None)):
            return cast(_SimulationClient, client)
        nested_client = getattr(client, "simulation_client", None)
        if nested_client is not None and callable(getattr(nested_client, "advance_simulation", None)):
            return cast(_SimulationClient, nested_client)
        return None

    def _current_time(self) -> datetime:
        now_fn = getattr(self.engine, "now_fn", None)
        if callable(now_fn):
            return now_fn().astimezone(timezone.utc)
        return datetime.now(timezone.utc)

    def _should_enable_simulation(self) -> bool:
        if self._simulation_client is None:
            return False
        return any(
            self._simulation_client.owns_ticker(contract.ticker)
            for contract in self._tracked_contracts_by_ticker.values()
        )

    def _base_tick_interval_seconds(self) -> float:
        if self._simulation_client is None:
            return 0.0
        return float(self._simulation_client.base_tick_interval_seconds)

    def _effective_tick_interval_seconds(self) -> float:
        base_interval = self._base_tick_interval_seconds()
        if base_interval <= 0.0:
            return 0.0
        return base_interval / float(self._simulation_speed_multiplier)

    def _mark_forced_refresh(self, tickers: set[str] | frozenset[str]) -> None:
        for ticker in tickers:
            self._forced_refresh_keys.add((ticker, "trading"))
            self._forced_refresh_keys.add((ticker, "dashboard"))

    def _append_chain_analytics(self, chain: OptionChain) -> None:
        self.engine.history_store.append_market_analytics_point(MarketAnalyticsHistoryPoint.from_chain(chain))
        self.engine.history_store.append_option_chain_points(chain)

    def _ensure_simulation_task(self) -> None:
        if self._loop is None or self._simulation_task is not None:
            return
        if not self._should_enable_simulation():
            return
        self._simulation_running = True
        self._simulation_task = asyncio.create_task(self._simulation_loop())

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        await self.refresh_tracked_contracts()
        self._ensure_simulation_task()
        if self._realtime_bridge is not None and self._realtime_bridge.enabled():
            self._realtime_task = asyncio.create_task(self._realtime_bridge.run_forever())
        self.ready = True
        self._poll_task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        if self._poll_task is not None:
            self._poll_task.cancel()
            try:
                await self._poll_task
            except asyncio.CancelledError:
                pass
        if self._simulation_task is not None:
            self._simulation_task.cancel()
            try:
                await self._simulation_task
            except asyncio.CancelledError:
                pass
        if self._realtime_task is not None:
            self._realtime_task.cancel()
            try:
                await self._realtime_task
            except asyncio.CancelledError:
                pass
        self.engine.close()

    def run_coroutine_sync(self, coroutine: object) -> object:
        if self._loop is None:
            raise RuntimeError("MarketDataService event loop is not initialized")
        future = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        return future.result(timeout=5.0)

    async def get_tracked_contracts(self) -> tuple[Contract, ...]:
        if not self.ready or not self._tracked_contracts_by_ticker:
            await self.refresh_tracked_contracts()
        return tuple(self._tracked_contracts_by_ticker.values())

    async def refresh_tracked_contracts(self) -> tuple[Contract, ...]:
        async with self._refresh_lock:
            contracts = self.engine.list_contracts()
            self._tracked_contracts_by_ticker = {
                contract.ticker: contract for contract in contracts
            }
            if self._realtime_bridge is not None:
                await self._realtime_bridge.set_tracked_tickers({contract.ticker for contract in contracts})
            self._ensure_simulation_task()
            return tuple(contracts)

    async def get_contract(self, ticker: str) -> Contract:
        if self._realtime_bridge is not None:
            await self._realtime_bridge.ensure_ticker(ticker)
        return self.engine.get_contract(ticker, identifier_type="market")

    def get_terminal_support(self, contract: Contract) -> tuple[bool, str | None]:
        current_time = self._current_time()
        try:
            pricing_contract = self.engine.prepare_contract_for_pricing(contract, current_time=current_time)
        except ValueError as exc:
            return False, str(exc)
        if pricing_contract.current_price <= 0.0 or pricing_contract.current_price >= 1.0:
            return False, "No valid midpoint yet"
        if pricing_contract.resolution_date <= current_time:
            return False, "Contract already resolved"
        try:
            generate_expiry_schedule(current_time, pricing_contract.resolution_date)
        except ValueError:
            return False, "Resolves too soon for options"
        return True, None

    async def browse_contracts(
        self,
        *,
        cursor: str | None = None,
        limit: int = 50,
        status: str | None = "open",
        series_ticker: str | None = None,
        event_ticker: str | None = None,
        min_close_ts: int | None = None,
        max_close_ts: int | None = None,
        tickers: tuple[str, ...] | None = None,
        include_unsupported: bool = False,
    ) -> MarketPage:
        page = self.engine.kalshi_client.list_markets(
            cursor=cursor,
            limit=limit,
            status=status,
            series_ticker=series_ticker,
            event_ticker=event_ticker,
            min_close_ts=min_close_ts,
            max_close_ts=max_close_ts,
            tickers=tickers,
        )
        if include_unsupported:
            return page
        return MarketPage(
            markets=tuple(
                contract
                for contract in page.markets
                if self.get_terminal_support(contract)[0]
            ),
            cursor=page.cursor,
        )

    async def get_orderbook(self, ticker: str) -> UnderlyingOrderbookSnapshot:
        if self._realtime_bridge is not None:
            await self._realtime_bridge.ensure_orderbook_ticker(ticker)
        orderbook = self.engine.kalshi_client.get_market_orderbook(ticker)
        snapshot = UnderlyingOrderbookSnapshot(
            ticker=orderbook.ticker,
            yes_bids=[
                UnderlyingOrderbookLevel(price=level.price, quantity=level.quantity)
                for level in orderbook.yes_bids
            ],
            no_bids=[
                UnderlyingOrderbookLevel(price=level.price, quantity=level.quantity)
                for level in orderbook.no_bids
            ],
            best_yes_bid=orderbook.best_yes_bid,
            best_yes_ask=orderbook.best_yes_ask,
            best_no_bid=orderbook.best_no_bid,
            best_no_ask=orderbook.best_no_ask,
            updated_at=orderbook.updated_at,
            source="kalshi",
        )
        self._orderbook_cache[ticker] = snapshot
        return snapshot

    async def get_kalshi_status(self) -> KalshiConnectionStatus:
        if self._realtime_bridge is None:
            base_url = getattr(self.engine.kalshi_client, "base_url", "")
            return KalshiConnectionStatus(
                enabled=False,
                auth_configured=False,
                rest_base_url=base_url,
                websocket_url=None,
                websocket_connected=False,
                subscribed_tickers=[],
                subscribed_orderbook_tickers=[],
                last_message_at=None,
                last_error=None,
            )
        return KalshiConnectionStatus.model_validate(self._realtime_bridge.status())

    async def get_events(self, ticker: str, *, timeline: bool = False) -> list[CatalystEvent]:
        if timeline and self._simulation_client is not None and self._simulation_client.owns_ticker(ticker):
            return self._simulation_client.list_catalyst_events(ticker)
        contract = await self.get_contract(ticker)
        return self.engine.get_events_for_contract(contract, self._current_time())

    def _option_from_selection(
        self,
        chain: OptionChain,
        *,
        expiry: datetime,
        strike: float,
        option_type: OptionType,
    ) -> Option | None:
        for row in chain.calls + chain.puts:
            for pricing in row:
                if (
                    pricing.option.expiry == expiry
                    and pricing.option.strike == strike
                    and pricing.option.option_type == option_type
                ):
                    return pricing.option
        return None

    async def get_history(
        self,
        ticker: str,
        range_key: str,
        *,
        expiry: datetime | None = None,
        strike: float | None = None,
        option_type: OptionType | None = None,
    ) -> ContractHistoryResponse:
        ranges = {
            "1h": timedelta(hours=1),
            "4h": timedelta(hours=4),
            "1d": timedelta(days=1),
            "1w": timedelta(weeks=1),
        }
        if range_key not in ranges:
            raise ValueError("range must be one of 1h, 4h, 1d, 1w")
        current_time = self._current_time()
        start_time = current_time - ranges[range_key]
        underlying_history = [
            HistoryPoint(timestamp=point.timestamp, value=point.mid_price)
            for point in self.engine.history_store.load_price_history(ticker)
            if start_time <= point.timestamp <= current_time
        ]
        analytics_history = [
            HistoryPoint(timestamp=point.timestamp, value=point.atm_iv)
            for point in self.engine.history_store.load_market_analytics_history(ticker)
            if start_time <= point.timestamp <= current_time
        ]
        events = await self.get_events(ticker, timeline=True)
        markers = [
            CatalystMarker(name=event.name, event_time=event.event_time, status=event.status)
            for event in events
            if start_time <= event.event_time <= current_time
        ]
        selected_option: SelectedOptionHistory | None = None
        if expiry is not None and strike is not None and option_type is not None:
            option_points = [
                point
                for point in self.engine.history_store.load_option_history(
                    ticker,
                    expiry=expiry,
                    strike=strike,
                    option_type=option_type.value,
                )
                if start_time <= point.timestamp <= current_time
            ]
            if option_points:
                chain = await self.get_chain(ticker, profile="trading")
                option = self._option_from_selection(
                    chain,
                    expiry=expiry,
                    strike=strike,
                    option_type=option_type,
                )
                if option is not None:
                    selected_option = SelectedOptionHistory(
                        option=option,
                        mark=[HistoryPoint(timestamp=point.timestamp, value=point.mark_price) for point in option_points],
                        bid=[HistoryPoint(timestamp=point.timestamp, value=point.bid) for point in option_points],
                        ask=[HistoryPoint(timestamp=point.timestamp, value=point.ask) for point in option_points],
                        mid=[HistoryPoint(timestamp=point.timestamp, value=point.mid_price) for point in option_points],
                        implied_vol=[HistoryPoint(timestamp=point.timestamp, value=point.implied_vol) for point in option_points],
                        delta=[HistoryPoint(timestamp=point.timestamp, value=point.delta) for point in option_points],
                        gamma=[HistoryPoint(timestamp=point.timestamp, value=point.gamma) for point in option_points],
                        vega=[HistoryPoint(timestamp=point.timestamp, value=point.vega) for point in option_points],
                        theta=[HistoryPoint(timestamp=point.timestamp, value=point.theta) for point in option_points],
                    )
        return ContractHistoryResponse(
            ticker=ticker,
            range=range_key,
            underlying=underlying_history,
            atm_iv=analytics_history,
            catalysts=markers,
            selected_option=selected_option,
        )

    async def get_chain(self, ticker: str, profile: str = "trading") -> OptionChain:
        key = (ticker, profile)
        if self._realtime_bridge is not None:
            await self._realtime_bridge.ensure_ticker(ticker)
        current_time = self._current_time()
        current_contract = await self.get_contract(ticker)
        current_events = self.engine.get_events_for_contract(current_contract, current_time)
        cached = self._chain_cache.get(key)
        force_refresh = key in self._forced_refresh_keys
        if cached is not None and not force_refresh and not self.engine.should_recompute(
            cached.chain,
            cached.chain.underlying,
            current_contract,
            current_time,
            current_events,
        ):
            return cached.chain

        chain = self.engine.generate_option_chain_for_contract(
            current_contract,
            profile=profile,
            current_time=current_time,
        )
        self._append_chain_analytics(chain)
        self._chain_cache[key] = _ChainCacheEntry(chain=chain)
        self._tracked_contracts_by_ticker[chain.underlying.ticker] = chain.underlying
        self._forced_refresh_keys.discard(key)
        await self._handle_refreshed_chain(chain)
        return chain

    async def get_vol_surface(self, ticker: str, profile: str = "trading") -> VolSurfaceSnapshot:
        chain = await self.get_chain(ticker, profile=profile)
        return chain.vol_surface

    async def run_simulation_step(self) -> bool:
        if self._simulation_client is None or not self._simulation_running:
            return False
        result = await asyncio.to_thread(
            self._simulation_client.advance_simulation,
            self._current_time(),
            elapsed_seconds=self._base_tick_interval_seconds(),
        )
        if not result.changed:
            return False
        self._mark_forced_refresh(result.catalyst_fired_tickers)
        await self.refresh_tracked_contracts()
        await self.refresh_active_subscriptions()
        return True

    async def refresh_active_subscriptions(self) -> None:
        keys = await self.stream_hub.active_keys()
        for key in keys:
            ticker, profile = key
            try:
                current_time = self._current_time()
                current_contract = await self.get_contract(ticker)
                current_events = self.engine.get_events_for_contract(current_contract, current_time)
                cached = self._chain_cache.get(key)
                force_refresh = key in self._forced_refresh_keys
                if cached is None or force_refresh or self.engine.should_recompute(
                    cached.chain,
                    cached.chain.underlying if cached is not None else current_contract,
                    current_contract,
                    current_time,
                    current_events,
                ):
                    chain = self.engine.generate_option_chain_for_contract(
                        current_contract,
                        profile=profile,
                        current_time=current_time,
                    )
                    self._append_chain_analytics(chain)
                    self._chain_cache[key] = _ChainCacheEntry(chain=chain)
                    self._tracked_contracts_by_ticker[chain.underlying.ticker] = chain.underlying
                    self._forced_refresh_keys.discard(key)
                    await self._handle_refreshed_chain(chain)
                    await self.stream_hub.broadcast_snapshot(key, chain)
            except Exception as exc:  # pragma: no cover - exercised by websocket tests
                await self.stream_hub.broadcast_error(key, str(exc))

    async def _handle_live_ticker_update(self, ticker: str) -> None:
        self._mark_forced_refresh({ticker})
        try:
            await self.get_contract(ticker)
        except Exception:
            return
        await self.refresh_active_subscriptions()

    async def _handle_live_orderbook_update(self, ticker: str) -> None:
        self._orderbook_cache.pop(ticker, None)

    async def _handle_refreshed_chain(self, chain: OptionChain) -> None:
        if self._order_matcher is None:
            return
        await self._order_matcher.handle_refreshed_chain(chain)

    def get_simulation_state(
        self,
        market_source_mode: Literal["auto", "live", "demo"],
    ) -> SimulationState:
        enabled = self._should_enable_simulation()
        return SimulationState(
            enabled=enabled,
            running=self._simulation_running if enabled else False,
            speed_multiplier=self._simulation_speed_multiplier,
            base_tick_interval_seconds=self._base_tick_interval_seconds(),
            effective_tick_interval_seconds=self._effective_tick_interval_seconds(),
            market_source_mode=market_source_mode,
        )

    async def start_simulation(self) -> None:
        if not self._should_enable_simulation():
            raise RuntimeError("Simulation is unavailable for the current market source")
        self._simulation_running = True
        self._ensure_simulation_task()

    async def stop_simulation(self) -> None:
        if not self._should_enable_simulation():
            raise RuntimeError("Simulation is unavailable for the current market source")
        self._simulation_running = False

    async def set_simulation_speed(self, speed_multiplier: Literal[1, 2, 5, 10]) -> None:
        if not self._should_enable_simulation():
            raise RuntimeError("Simulation is unavailable for the current market source")
        self._simulation_speed_multiplier = speed_multiplier

    async def reset_simulation(self) -> None:
        if self._simulation_client is None or not self._should_enable_simulation():
            raise RuntimeError("Simulation is unavailable for the current market source")
        await asyncio.to_thread(self._simulation_client.reset_state)
        self._forced_refresh_keys.clear()
        await self.refresh_tracked_contracts()
        self._mark_forced_refresh({contract.ticker for contract in self._tracked_contracts_by_ticker.values()})
        await self.refresh_active_subscriptions()

    async def _simulation_loop(self) -> None:
        assert self._simulation_client is not None
        while True:
            try:
                await self.run_simulation_step()
                await asyncio.sleep(self._effective_tick_interval_seconds())
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(self._effective_tick_interval_seconds())

    async def _poll_loop(self) -> None:
        while True:
            try:
                await self.refresh_tracked_contracts()
                await self.refresh_active_subscriptions()
                if self._order_matcher is not None:
                    await self._order_matcher.process_scheduled_matching()
                await asyncio.sleep(self.poll_interval_seconds)
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(self.poll_interval_seconds)
