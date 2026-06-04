"""Market-source adapters for live, demo, and auto-fallback modes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Any, Callable, Literal, Sequence

import httpx
import numpy as np

from pm_options.core._config import get_config_value
from pm_options.core.transforms import logit, sigmoid
from pm_options.core.volatility import EventVolInput, event_instantaneous_variance
from pm_options.data.event_calendar import events_for_series
from pm_options.data.kalshi_client import (
    HistoricalCutoff,
    KalshiClient,
    MarketOrderbook,
    MarketPage,
    OrderbookLevel,
    normalize_market,
)
from pm_options.models import Contract, HistoricalPricePoint

MarketSourceMode = Literal["auto", "live", "demo"]
_UTC = timezone.utc
_SECONDS_PER_YEAR = 365.0 * 24.0 * 60.0 * 60.0


def _market_time(reference_time: datetime, days_from_now: int, hour: int, minute: int) -> datetime:
    base = (reference_time + timedelta(days=days_from_now)).astimezone(_UTC)
    return base.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _market_payload(
    *,
    ticker: str,
    series_ticker: str,
    title: str,
    price: float,
    bid: float,
    ask: float,
    volume: float,
    open_interest: float,
    close_time: datetime,
) -> dict[str, object]:
    return {
        "ticker": ticker,
        "series_ticker": series_ticker,
        "title": title,
        "yes_bid_dollars": f"{bid:.4f}",
        "yes_ask_dollars": f"{ask:.4f}",
        "last_price_dollars": f"{price:.4f}",
        "volume": float(volume),
        "open_interest": float(open_interest),
        "close_time": close_time.isoformat().replace("+00:00", "Z"),
        "status": "open",
    }


def _simulation_config(key: str, default: object) -> object:
    return get_config_value("simulation", key, default)


def _simulation_tick_interval_seconds() -> float:
    return float(_simulation_config("tick_interval_seconds", 5.0))


def _simulation_min_price() -> float:
    return float(_simulation_config("min_price", 0.02))


def _simulation_max_price() -> float:
    return float(_simulation_config("max_price", 0.98))


def _simulation_random_seed() -> int | None:
    raw = _simulation_config("random_seed", None)
    if raw in (None, ""):
        return None
    return int(raw)


def _cold_start_sigma_x() -> float:
    return float(get_config_value("volatility", "cold_start_sigma_x", 0.80))


def _jump_mean() -> float:
    return float(get_config_value("jump_diffusion", "jump_mean", 0.0))


def _jump_std() -> float:
    return float(get_config_value("jump_diffusion", "jump_std", 0.35))


def _current_price_sigma_x(current_time: datetime, catalysts: list["DemoCatalystState"], base_sigma_x: float) -> float:
    instantaneous_event_variance = event_instantaneous_variance(
        current_time,
        (catalyst.event_input for catalyst in catalysts),
    )
    return float(np.sqrt(max(base_sigma_x**2 + instantaneous_event_variance, 0.0)))


@dataclass
class DemoCatalystState:
    event_input: EventVolInput
    category: str
    status: Literal["pending", "fired"]
    fired_at: datetime | None = None
    last_jump: float | None = None


@dataclass(frozen=True)
class DemoSimulationResult:
    changed_tickers: frozenset[str]
    catalyst_fired_tickers: frozenset[str]

    @property
    def changed(self) -> bool:
        return bool(self.changed_tickers or self.catalyst_fired_tickers)


@dataclass
class DemoContractState:
    seed_contract: Contract
    current_contract: Contract
    logit_price: float
    spread_width: float
    base_sigma_x: float
    catalysts: list[DemoCatalystState]


def demo_market_state(reference_time: datetime | None = None) -> dict[str, Any]:
    """Build a deterministic but always-future demo market universe."""
    now = datetime.now(_UTC) if reference_time is None else reference_time.astimezone(_UTC)
    fed_close = _market_time(now, 33, 18, 0)
    fed_next_close = _market_time(now, 75, 18, 0)
    cpi_close = _market_time(now, 12, 13, 30)
    cpi_range_close = _market_time(now, 12, 13, 30)
    cpi_core_close = _market_time(now, 12, 13, 30)
    gdp_close = _market_time(now, 26, 12, 30)
    payrolls_close = _market_time(now, 19, 12, 30)
    pres_close = _market_time(now, 900, 23, 59)
    nominee_close = _market_time(now, 500, 23, 59)
    la_mayor_close = _market_time(now, 160, 23, 59)

    market_specs = [
        {
            "ticker": f"KXFEDDECISION-{fed_close:%y%b%d}".upper(),
            "series_ticker": "KXFEDDECISION",
            "title": "Will the Federal Reserve hold rates at the next meeting?",
            "price": 0.57,
            "bid": 0.55,
            "ask": 0.59,
            "volume": 18450.0,
            "open_interest": 2330.0,
            "close_time": fed_close,
        },
        {
            "ticker": f"KXFEDDECISION-{fed_next_close:%y%b%d}".upper(),
            "series_ticker": "KXFEDDECISION",
            "title": "Will the Federal Reserve hold rates at the following meeting?",
            "price": 0.48,
            "bid": 0.46,
            "ask": 0.50,
            "volume": 12950.0,
            "open_interest": 1810.0,
            "close_time": fed_next_close,
        },
        {
            "ticker": f"KXCPI-{cpi_close:%y%b%d}".upper(),
            "series_ticker": "KXCPI",
            "title": "Will CPI print above consensus this release?",
            "price": 0.41,
            "bid": 0.39,
            "ask": 0.43,
            "volume": 11200.0,
            "open_interest": 1475.0,
            "close_time": cpi_close,
        },
        {
            "ticker": f"KXCPIRANGE-{cpi_range_close:%y%b%d}-COOL".upper(),
            "series_ticker": "KXCPIRANGE",
            "title": "Will headline CPI be below 2.0 this release?",
            "price": 0.18,
            "bid": 0.15,
            "ask": 0.21,
            "volume": 4120.0,
            "open_interest": 980.0,
            "close_time": cpi_range_close,
        },
        {
            "ticker": f"KXCPIRANGE-{cpi_range_close:%y%b%d}-TARGET".upper(),
            "series_ticker": "KXCPIRANGE",
            "title": "Will headline CPI be 2.0 to 3.0 this release?",
            "price": 0.48,
            "bid": 0.45,
            "ask": 0.51,
            "volume": 6900.0,
            "open_interest": 1840.0,
            "close_time": cpi_range_close,
        },
        {
            "ticker": f"KXCPIRANGE-{cpi_range_close:%y%b%d}-HOT".upper(),
            "series_ticker": "KXCPIRANGE",
            "title": "Will headline CPI be above 3.0 this release?",
            "price": 0.34,
            "bid": 0.31,
            "ask": 0.37,
            "volume": 7350.0,
            "open_interest": 2140.0,
            "close_time": cpi_range_close,
        },
        {
            "ticker": f"KXCPICORE-{cpi_core_close:%y%b%d}".upper(),
            "series_ticker": "KXCPICORE",
            "title": "Will core CPI print above consensus this release?",
            "price": 0.46,
            "bid": 0.43,
            "ask": 0.49,
            "volume": 8920.0,
            "open_interest": 1325.0,
            "close_time": cpi_core_close,
        },
        {
            "ticker": f"KXGDP-{gdp_close:%y%b%d}".upper(),
            "series_ticker": "KXGDP",
            "title": "Will GDP beat the current forecast?",
            "price": 0.63,
            "bid": 0.61,
            "ask": 0.65,
            "volume": 9650.0,
            "open_interest": 1210.0,
            "close_time": gdp_close,
        },
        {
            "ticker": f"KXPAYROLLS-{payrolls_close:%y%b%d}".upper(),
            "series_ticker": "KXPAYROLLS",
            "title": "Will nonfarm payrolls beat consensus?",
            "price": 0.52,
            "bid": 0.49,
            "ask": 0.55,
            "volume": 11880.0,
            "open_interest": 1650.0,
            "close_time": payrolls_close,
        },
        {
            "ticker": "KXPRESPERSON-28-FRONT",
            "series_ticker": "KXPRESPERSON-28",
            "title": "Will the leading 2028 presidential candidate win?",
            "price": 0.29,
            "bid": 0.25,
            "ask": 0.33,
            "volume": 22100.0,
            "open_interest": 5400.0,
            "close_time": pres_close,
        },
        {
            "ticker": "KXPRESPERSON-28-CHALLENGER",
            "series_ticker": "KXPRESPERSON-28",
            "title": "Will the challenger win the 2028 presidential election?",
            "price": 0.23,
            "bid": 0.20,
            "ask": 0.26,
            "volume": 15400.0,
            "open_interest": 3800.0,
            "close_time": pres_close,
        },
        {
            "ticker": "KXPRESPERSON-28-FIELD",
            "series_ticker": "KXPRESPERSON-28",
            "title": "Will another candidate win the 2028 presidential election?",
            "price": 0.18,
            "bid": 0.15,
            "ask": 0.21,
            "volume": 11800.0,
            "open_interest": 3100.0,
            "close_time": pres_close,
        },
        {
            "ticker": "KXPRESNOMR-28-FRONT",
            "series_ticker": "KXPRESNOMR-28",
            "title": "Will the Republican frontrunner win the nomination?",
            "price": 0.37,
            "bid": 0.33,
            "ask": 0.41,
            "volume": 16400.0,
            "open_interest": 3900.0,
            "close_time": nominee_close,
        },
        {
            "ticker": "KXPRESNOMR-28-RIVAL",
            "series_ticker": "KXPRESNOMR-28",
            "title": "Will the Republican rival win the nomination?",
            "price": 0.28,
            "bid": 0.24,
            "ask": 0.32,
            "volume": 12350.0,
            "open_interest": 2650.0,
            "close_time": nominee_close,
        },
        {
            "ticker": "KXPRESNOMR-28-FIELD",
            "series_ticker": "KXPRESNOMR-28",
            "title": "Will another Republican candidate win the nomination?",
            "price": 0.19,
            "bid": 0.16,
            "ask": 0.22,
            "volume": 9100.0,
            "open_interest": 2140.0,
            "close_time": nominee_close,
        },
        {
            "ticker": "KXPRESNOMD-28-FRONT",
            "series_ticker": "KXPRESNOMD-28",
            "title": "Will the Democratic frontrunner win the nomination?",
            "price": 0.44,
            "bid": 0.40,
            "ask": 0.48,
            "volume": 15800.0,
            "open_interest": 3625.0,
            "close_time": nominee_close,
        },
        {
            "ticker": "KXPRESNOMD-28-RIVAL",
            "series_ticker": "KXPRESNOMD-28",
            "title": "Will the Democratic rival win the nomination?",
            "price": 0.31,
            "bid": 0.27,
            "ask": 0.35,
            "volume": 11200.0,
            "open_interest": 2400.0,
            "close_time": nominee_close,
        },
        {
            "ticker": "KXPRESNOMD-28-FIELD",
            "series_ticker": "KXPRESNOMD-28",
            "title": "Will another Democratic candidate win the nomination?",
            "price": 0.16,
            "bid": 0.13,
            "ask": 0.19,
            "volume": 8300.0,
            "open_interest": 1980.0,
            "close_time": nominee_close,
        },
        {
            "ticker": "KXLAMAYOR1R-26-YES",
            "series_ticker": "KXLAMAYOR1R-26",
            "title": "Will the LA mayoral race be decided in the first round?",
            "price": 0.58,
            "bid": 0.54,
            "ask": 0.62,
            "volume": 4800.0,
            "open_interest": 1020.0,
            "close_time": la_mayor_close,
        },
        {
            "ticker": "KXLAMAYOR1R-26-RUNOFF",
            "series_ticker": "KXLAMAYOR1R-26",
            "title": "Will the LA mayoral race advance to a runoff?",
            "price": 0.35,
            "bid": 0.31,
            "ask": 0.39,
            "volume": 4300.0,
            "open_interest": 880.0,
            "close_time": la_mayor_close,
        },
    ]

    markets = [_market_payload(**spec) for spec in market_specs]
    series_map: dict[str, list[dict[str, object]]] = {}
    ticker_map: dict[str, dict[str, object]] = {}
    for market in markets:
        series_ticker = str(market["series_ticker"])
        ticker = str(market["ticker"])
        series_map.setdefault(series_ticker, []).append(market)
        ticker_map[ticker] = market
    return {
        "markets_by_series": series_map,
        "markets_by_ticker": ticker_map,
    }


class DemoMarketClient:
    """Stateful demo market client with in-process price simulation support."""

    def __init__(
        self,
        reference_time_fn: Callable[[], datetime] | None = None,
        *,
        random_seed: int | None = None,
    ) -> None:
        self._reference_time_fn = reference_time_fn or (lambda: datetime.now(_UTC))
        self.base_tick_interval_seconds = _simulation_tick_interval_seconds()
        self.min_price = _simulation_min_price()
        self.max_price = _simulation_max_price()
        if not 0.0 < self.min_price < self.max_price < 1.0:
            raise ValueError("simulation min/max price bounds must lie within (0, 1)")

        seed = _simulation_random_seed() if random_seed is None else random_seed
        self._rng = np.random.default_rng(seed)
        self._lock = Lock()
        self._states_by_ticker: dict[str, DemoContractState] = {}
        self._tickers_by_series: dict[str, list[str]] = {}
        self._seed_state()

    def _seed_state(self) -> None:
        now = self._reference_time_fn().astimezone(_UTC)
        raw_state = demo_market_state(now)
        states_by_ticker: dict[str, DemoContractState] = {}
        tickers_by_series: dict[str, list[str]] = {}

        for series_ticker, markets in raw_state["markets_by_series"].items():
            series_tickers: list[str] = []
            for market in markets:
                contract = normalize_market(market)
                catalysts = [
                    DemoCatalystState(
                        event_input=calendar_event.to_event_vol_input(),
                        category=contract.category,
                        status="fired" if calendar_event.event_time <= now else "pending",
                        fired_at=calendar_event.event_time if calendar_event.event_time <= now else None,
                    )
                    for calendar_event in events_for_series(series_ticker)
                ]
                states_by_ticker[contract.ticker] = DemoContractState(
                    seed_contract=contract,
                    current_contract=contract,
                    logit_price=float(logit(contract.current_price).item()),
                    spread_width=float(max(contract.ask - contract.bid, 0.0)),
                    base_sigma_x=_cold_start_sigma_x(),
                    catalysts=catalysts,
                )
                series_tickers.append(contract.ticker)
            tickers_by_series[series_ticker] = sorted(series_tickers)

        self._states_by_ticker = states_by_ticker
        self._tickers_by_series = tickers_by_series

    @property
    def tick_interval_seconds(self) -> float:
        return self.base_tick_interval_seconds

    @property
    def base_url(self) -> str:
        return "demo://local"

    def auth_enabled(self) -> bool:
        return False

    def create_websocket_headers(self, path: str = "/trade-api/ws/v2") -> dict[str, str]:
        del path
        return {}

    def close(self) -> None:
        return None

    def __enter__(self) -> DemoMarketClient:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def owns_ticker(self, ticker: str) -> bool:
        with self._lock:
            return ticker in self._states_by_ticker

    def get_simulation_state(self, ticker: str) -> DemoContractState:
        with self._lock:
            state = self._states_by_ticker.get(ticker)
            if state is None:
                raise ValueError(f"Unknown demo market ticker {ticker!r}")
            return state

    def list_markets(
        self,
        series_ticker: str | None = None,
        status: str | None = "open",
        limit: int = 1000,
        cursor: str | None = None,
        event_ticker: str | None = None,
        min_close_ts: int | None = None,
        max_close_ts: int | None = None,
        tickers: Sequence[str] | None = None,
    ) -> MarketPage:
        del cursor
        normalized_status = None if status is None else status.strip().lower()
        if event_ticker is not None:
            return MarketPage(markets=(), cursor=None)
        requested_tickers = None if not tickers else {ticker for ticker in tickers if ticker}
        with self._lock:
            if series_ticker is None:
                markets = [state.current_contract for state in self._states_by_ticker.values()]
            else:
                tickers = self._tickers_by_series.get(series_ticker, [])
                markets = [self._states_by_ticker[ticker].current_contract for ticker in tickers]

            if normalized_status == "open":
                filtered = markets
            elif normalized_status is None:
                filtered = markets
            else:
                filtered = []

            if requested_tickers is not None:
                filtered = [contract for contract in filtered if contract.ticker in requested_tickers]
            if min_close_ts is not None:
                filtered = [
                    contract for contract in filtered if int(contract.resolution_date.timestamp()) >= min_close_ts
                ]
            if max_close_ts is not None:
                filtered = [
                    contract for contract in filtered if int(contract.resolution_date.timestamp()) <= max_close_ts
                ]

            filtered = sorted(filtered, key=lambda contract: (contract.series_ticker, contract.resolution_date, contract.ticker))
            return MarketPage(markets=tuple(filtered[:limit]), cursor=None)

    def get_market(self, ticker: str) -> Contract:
        with self._lock:
            state = self._states_by_ticker.get(ticker)
            if state is None:
                raise ValueError(f"Unknown demo market ticker {ticker!r}")
            return state.current_contract

    def list_series(self, series_ticker: str) -> tuple[Contract, ...]:
        with self._lock:
            tickers = self._tickers_by_series.get(series_ticker, [])
            return tuple(
                sorted(
                    (self._states_by_ticker[ticker].current_contract for ticker in tickers),
                    key=lambda contract: (contract.resolution_date, contract.ticker),
                )
            )

    def get_market_orderbook(self, ticker: str) -> MarketOrderbook:
        with self._lock:
            state = self._states_by_ticker.get(ticker)
            if state is None:
                raise ValueError(f"Unknown demo market ticker {ticker!r}")
            contract = state.current_contract
            yes_bid = OrderbookLevel(price=contract.bid, quantity=max(contract.volume_24h / 200.0, 1.0))
            no_bid = OrderbookLevel(price=max(0.0, 1.0 - contract.ask), quantity=max(contract.volume_24h / 220.0, 1.0))
            return MarketOrderbook(
                ticker=ticker,
                yes_bids=(yes_bid,),
                no_bids=(no_bid,),
                best_yes_bid=yes_bid.price,
                best_yes_ask=contract.ask,
                best_no_bid=no_bid.price,
                best_no_ask=max(0.0, 1.0 - contract.bid),
                updated_at=self._reference_time_fn().astimezone(_UTC),
            )

    def get_historical_cutoff(self) -> HistoricalCutoff:
        current_time = self._reference_time_fn().astimezone(_UTC)
        cutoff = current_time - timedelta(days=365)
        return HistoricalCutoff(
            market_settled_ts=cutoff,
            trades_created_ts=cutoff,
            orders_updated_ts=cutoff,
        )

    def get_market_candlesticks(
        self,
        contract: Contract,
        *,
        start_ts: int,
        end_ts: int,
        period_interval: int = 60,
    ) -> tuple[HistoricalPricePoint, ...]:
        del period_interval
        with self._lock:
            state = self._states_by_ticker.get(contract.ticker)
            if state is None:
                raise ValueError(f"Unknown demo market ticker {contract.ticker!r}")
            start_time = datetime.fromtimestamp(start_ts, tz=_UTC)
            end_time = datetime.fromtimestamp(end_ts, tz=_UTC)
            midpoint = state.current_contract.current_price
            return (
                HistoricalPricePoint(
                    ticker=contract.ticker,
                    series_ticker=contract.series_ticker,
                    timestamp=start_time,
                    mid_price=midpoint,
                    bid=state.current_contract.bid,
                    ask=state.current_contract.ask,
                    last_price=state.current_contract.current_price,
                    volume_24h=state.current_contract.volume_24h,
                    open_interest=state.current_contract.open_interest,
                ),
                HistoricalPricePoint(
                    ticker=contract.ticker,
                    series_ticker=contract.series_ticker,
                    timestamp=end_time,
                    mid_price=midpoint,
                    bid=state.current_contract.bid,
                    ask=state.current_contract.ask,
                    last_price=state.current_contract.current_price,
                    volume_24h=state.current_contract.volume_24h,
                    open_interest=state.current_contract.open_interest,
                ),
            )

    def backfill_recent_history(
        self,
        contract: Contract,
        *,
        now: datetime | None = None,
    ) -> tuple[HistoricalPricePoint, ...]:
        current_time = self._reference_time_fn().astimezone(_UTC) if now is None else now.astimezone(_UTC)
        start_time = current_time - timedelta(hours=1)
        return self.get_market_candlesticks(
            contract,
            start_ts=int(start_time.timestamp()),
            end_ts=int(current_time.timestamp()),
        )

    def list_catalyst_events(self, ticker: str) -> list["CatalystEvent"]:
        from pm_options.models import CatalystEvent

        with self._lock:
            state = self._states_by_ticker.get(ticker)
            if state is None:
                raise ValueError(f"Unknown demo market ticker {ticker!r}")
            return [
                CatalystEvent(
                    name=catalyst.event_input.name,
                    event_time=catalyst.event_input.event_time,
                    category=catalyst.category,
                    expected_vol_impact=catalyst.event_input.vol_impact,
                    kernel_bandwidth=catalyst.event_input.bandwidth_days,
                    status="fired" if catalyst.status == "fired" else "upcoming",
                    fired_at=catalyst.fired_at,
                )
                for catalyst in state.catalysts
            ]

    def reset_state(self) -> None:
        with self._lock:
            self._seed_state()

    def advance_simulation(
        self,
        current_time: datetime | None = None,
        *,
        elapsed_seconds: float | None = None,
    ) -> DemoSimulationResult:
        current_utc = (
            self._reference_time_fn().astimezone(_UTC)
            if current_time is None
            else current_time.astimezone(_UTC)
        )
        dt_years = float(elapsed_seconds if elapsed_seconds is not None else self.base_tick_interval_seconds) / _SECONDS_PER_YEAR
        changed_tickers: set[str] = set()
        catalyst_fired_tickers: set[str] = set()

        with self._lock:
            for ticker, state in self._states_by_ticker.items():
                next_logit = state.logit_price
                fired_this_step = False
                for catalyst in state.catalysts:
                    if catalyst.status == "pending" and catalyst.event_input.event_time <= current_utc:
                        jump = float(self._rng.normal(loc=_jump_mean(), scale=_jump_std()))
                        next_logit += jump
                        catalyst.status = "fired"
                        catalyst.fired_at = current_utc
                        catalyst.last_jump = jump
                        fired_this_step = True

                if fired_this_step:
                    catalyst_fired_tickers.add(ticker)

                sigma_x = _current_price_sigma_x(
                    current_utc,
                    state.catalysts,
                    state.base_sigma_x,
                )
                diffusion_step = sigma_x * np.sqrt(dt_years) * float(self._rng.normal())
                next_logit += diffusion_step
                next_price = float(np.clip(sigmoid(next_logit).item(), self.min_price, self.max_price))
                next_logit = float(logit(next_price).item())
                half_spread = state.spread_width / 2.0
                next_bid = float(np.clip(next_price - half_spread, 0.0, 1.0))
                next_ask = float(np.clip(next_price + half_spread, 0.0, 1.0))
                updated_contract = state.current_contract.model_copy(
                    update={
                        "current_price": next_price,
                        "bid": next_bid,
                        "ask": next_ask,
                    }
                )

                if updated_contract.current_price != state.current_contract.current_price or fired_this_step:
                    changed_tickers.add(ticker)
                state.current_contract = updated_contract
                state.logit_price = next_logit

        return DemoSimulationResult(
            changed_tickers=frozenset(changed_tickers),
            catalyst_fired_tickers=frozenset(catalyst_fired_tickers),
        )


def build_demo_client(
    reference_time_fn: Callable[[], datetime] | None = None,
    random_seed: int | None = None,
) -> DemoMarketClient:
    return DemoMarketClient(
        reference_time_fn=reference_time_fn,
        random_seed=random_seed,
    )


class FallbackKalshiClient:
    """Primary live client with a transparent demo fallback."""

    def __init__(self, primary: KalshiClient, fallback: KalshiClient | DemoMarketClient) -> None:
        self._primary = primary
        self._fallback = fallback

    @property
    def base_url(self) -> str:
        return self._primary.base_url

    @property
    def simulation_client(self) -> DemoMarketClient | None:
        if isinstance(self._fallback, DemoMarketClient):
            return self._fallback
        return None

    def auth_enabled(self) -> bool:
        return self._primary.auth_enabled()

    def create_websocket_headers(self, path: str = "/trade-api/ws/v2") -> dict[str, str]:
        return self._primary.create_websocket_headers(path)

    def close(self) -> None:
        self._primary.close()
        self._fallback.close()

    def __enter__(self) -> FallbackKalshiClient:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def _page_is_empty(self, page: MarketPage) -> bool:
        return len(page.markets) == 0

    def _contracts_are_empty(self, contracts: tuple[Contract, ...]) -> bool:
        return len(contracts) == 0

    def list_markets(
        self,
        series_ticker: str | None = None,
        status: str | None = "open",
        limit: int = 1000,
        cursor: str | None = None,
        event_ticker: str | None = None,
        min_close_ts: int | None = None,
        max_close_ts: int | None = None,
        tickers: Sequence[str] | None = None,
    ) -> MarketPage:
        try:
            page = self._primary.list_markets(
                series_ticker=series_ticker,
                status=status,
                limit=limit,
                cursor=cursor,
                event_ticker=event_ticker,
                min_close_ts=min_close_ts,
                max_close_ts=max_close_ts,
                tickers=tickers,
            )
            if not self._page_is_empty(page):
                return page
        except (httpx.HTTPError, ValueError):
            pass
        return self._fallback.list_markets(
            series_ticker=series_ticker,
            status=status,
            limit=limit,
            cursor=cursor,
            event_ticker=event_ticker,
            min_close_ts=min_close_ts,
            max_close_ts=max_close_ts,
            tickers=tickers,
        )

    def get_market(self, ticker: str) -> Contract:
        try:
            return self._primary.get_market(ticker)
        except (httpx.HTTPError, ValueError):
            return self._fallback.get_market(ticker)

    def list_series(self, series_ticker: str) -> tuple[Contract, ...]:
        try:
            contracts = self._primary.list_series(series_ticker)
            if not self._contracts_are_empty(contracts):
                return contracts
        except (httpx.HTTPError, ValueError):
            pass
        return self._fallback.list_series(series_ticker)

    def get_market_orderbook(self, ticker: str) -> MarketOrderbook:
        try:
            return self._primary.get_market_orderbook(ticker)
        except (AttributeError, httpx.HTTPError, ValueError):
            return self._fallback.get_market_orderbook(ticker)

    def get_historical_cutoff(self):
        try:
            return self._primary.get_historical_cutoff()
        except (AttributeError, httpx.HTTPError, ValueError):
            return self._fallback.get_historical_cutoff()

    def get_market_candlesticks(self, contract: Contract, *, start_ts: int, end_ts: int, period_interval: int = 60):
        try:
            return self._primary.get_market_candlesticks(
                contract,
                start_ts=start_ts,
                end_ts=end_ts,
                period_interval=period_interval,
            )
        except (AttributeError, httpx.HTTPError, ValueError):
            return self._fallback.get_market_candlesticks(
                contract,
                start_ts=start_ts,
                end_ts=end_ts,
                period_interval=period_interval,
            )

    def backfill_recent_history(self, contract: Contract, *, now: datetime | None = None):
        try:
            return self._primary.backfill_recent_history(contract, now=now)
        except (AttributeError, httpx.HTTPError, ValueError):
            return self._fallback.backfill_recent_history(contract, now=now)
