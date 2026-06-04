"""Kalshi market-data client with optional signed REST support."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Sequence

import httpx
import yaml

from pm_options.data.kalshi_auth import KalshiAuthSigner
from pm_options.data.range_ladders import structured_family, structured_families
from pm_options.models import HistoricalPricePoint
from pm_options.models import Contract, ContractStatus, MarketFamily

DEFAULT_BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"
_UTC = timezone.utc


def _contracts_config_path() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "config" / "contracts.yaml"
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Unable to locate config/contracts.yaml from engine package")


@lru_cache(maxsize=1)
def _series_category_entries() -> tuple[tuple[str, str], ...]:
    with _contracts_config_path().open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        return ()
    tracked_series = data.get("tracked_series", [])
    entries: list[tuple[str, str]] = []
    if isinstance(tracked_series, list):
        for item in tracked_series:
            if not isinstance(item, dict):
                continue
            series_ticker = item.get("series_ticker")
            category = item.get("category")
            if isinstance(series_ticker, str) and isinstance(category, str) and series_ticker:
                entries.append((series_ticker, category))
    for family in structured_families():
        entries.append((family.series_ticker, family.category))
    return tuple(sorted(entries, key=lambda item: (-len(item[0]), item[0])))


def series_category(series_ticker: str, default: str = "unknown") -> str:
    for configured_prefix, category in _series_category_entries():
        if series_ticker == configured_prefix or series_ticker.startswith(f"{configured_prefix}-"):
            return category
    return default


@dataclass(frozen=True)
class SeriesConstraints:
    min_volume_24h: float
    max_spread: float
    priority: int


@dataclass(frozen=True)
class TrackedSeriesConfig:
    series_ticker: str
    category: str
    min_volume_24h: float
    max_spread: float
    priority: int


@dataclass(frozen=True)
class TrackedMarketConfig:
    key: str
    series_ticker: str
    category: str
    min_volume_24h: float
    max_spread: float
    priority: int
    selection_rule: str


@lru_cache(maxsize=1)
def _series_constraints_map() -> dict[str, SeriesConstraints]:
    with _contracts_config_path().open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        return {}
    tracked_series = data.get("tracked_series", [])
    if not isinstance(tracked_series, list):
        return {}

    constraints: dict[str, SeriesConstraints] = {}
    for item in tracked_series:
        if not isinstance(item, dict):
            continue
        series_ticker = item.get("series_ticker")
        if not isinstance(series_ticker, str) or not series_ticker:
            continue
        try:
            constraints[series_ticker] = SeriesConstraints(
                min_volume_24h=float(item.get("min_volume_24h", 0.0)),
                max_spread=float(item.get("max_spread", 1.0)),
                priority=int(item.get("priority", 0)),
            )
        except (TypeError, ValueError):
            continue
    return constraints


def series_constraints(series_ticker: str) -> SeriesConstraints | None:
    """Return tracked-series liquidity constraints when configured."""
    return _series_constraints_map().get(series_ticker)


@lru_cache(maxsize=1)
def tracked_series_configs() -> tuple[TrackedSeriesConfig, ...]:
    """Return configured tracked series ordered by priority."""
    with _contracts_config_path().open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        return ()
    tracked_series = data.get("tracked_series", [])
    if not isinstance(tracked_series, list):
        return ()

    configs: list[TrackedSeriesConfig] = []
    for item in tracked_series:
        if not isinstance(item, dict):
            continue
        series_ticker = item.get("series_ticker")
        category = item.get("category")
        if not isinstance(series_ticker, str) or not series_ticker:
            continue
        if not isinstance(category, str) or not category:
            continue
        try:
            configs.append(
                TrackedSeriesConfig(
                    series_ticker=series_ticker,
                    category=category,
                    min_volume_24h=float(item.get("min_volume_24h", 0.0)),
                    max_spread=float(item.get("max_spread", 1.0)),
                    priority=int(item.get("priority", 0)),
                )
            )
        except (TypeError, ValueError):
            continue
    return tuple(sorted(configs, key=lambda config: (config.priority, config.series_ticker)))


@lru_cache(maxsize=1)
def tracked_market_configs() -> tuple[TrackedMarketConfig, ...]:
    with _contracts_config_path().open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        return ()
    tracked_markets = data.get("tracked_markets", [])
    if not isinstance(tracked_markets, list):
        return ()

    configs: list[TrackedMarketConfig] = []
    valid_rules = {"nearest_resolving", "next_after_nearest", "highest_open_interest"}
    for item in tracked_markets:
        if not isinstance(item, dict):
            continue
        key = item.get("key")
        series_ticker = item.get("series_ticker")
        category = item.get("category")
        selection_rule = item.get("selection_rule")
        if not isinstance(key, str) or not key:
            continue
        if not isinstance(series_ticker, str) or not series_ticker:
            continue
        if not isinstance(category, str) or not category:
            continue
        if not isinstance(selection_rule, str) or selection_rule not in valid_rules:
            continue
        try:
            configs.append(
                TrackedMarketConfig(
                    key=key,
                    series_ticker=series_ticker,
                    category=category,
                    min_volume_24h=float(item.get("min_volume_24h", 0.0)),
                    max_spread=float(item.get("max_spread", 1.0)),
                    priority=int(item.get("priority", 0)),
                    selection_rule=selection_rule,
                )
            )
        except (TypeError, ValueError):
            continue
    return tuple(sorted(configs, key=lambda config: (config.priority, config.key)))


def polling_interval_seconds(default: float = 15.0) -> float:
    """Return the configured tracked-contract polling interval."""
    with _contracts_config_path().open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        return float(default)
    polling = data.get("polling", {})
    if not isinstance(polling, dict):
        return float(default)
    try:
        return float(polling.get("interval_seconds", default))
    except (TypeError, ValueError):
        return float(default)


def max_contracts_per_series(default: int = 10) -> int:
    """Return the configured max number of markets to scan per tracked series."""
    with _contracts_config_path().open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        return int(default)
    polling = data.get("polling", {})
    if not isinstance(polling, dict):
        return int(default)
    try:
        value = int(polling.get("max_contracts_per_series", default))
    except (TypeError, ValueError):
        return int(default)
    return max(value, 1)


def _parse_datetime(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Expected ISO8601 datetime string")
    normalized = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Datetime must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _parse_timestamp_seconds(value: Any) -> datetime:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=_UTC)
    if isinstance(value, str) and value:
        return datetime.fromtimestamp(float(value), tz=_UTC)
    raise ValueError("Expected unix timestamp")


def _normalize_status(value: Any) -> ContractStatus:
    if not isinstance(value, str):
        raise ValueError("status must be a string")
    normalized = value.strip().lower()
    mapping = {
        "open": ContractStatus.OPEN,
        "active": ContractStatus.OPEN,
        "unopened": ContractStatus.OPEN,
        "initialized": ContractStatus.OPEN,
        "closed": ContractStatus.CLOSED,
        "inactive": ContractStatus.CLOSED,
        "settled": ContractStatus.SETTLED,
        "finalized": ContractStatus.SETTLED,
        "determined": ContractStatus.SETTLED,
        "resolved": ContractStatus.SETTLED,
    }
    if normalized not in mapping:
        raise ValueError(f"Unsupported Kalshi status: {value!r}")
    return mapping[normalized]


def _require_float(raw: Any, field_name: str) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric field {field_name!r}: {raw!r}") from exc


def _first_number(field_name: str, *values: Any, default: float | None = None) -> float:
    for value in values:
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    if default is not None:
        return float(default)
    raise ValueError(f"Unable to derive numeric field {field_name!r}")


def _market_payload(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict) and "market" in raw:
        market = raw["market"]
    else:
        market = raw
    if not isinstance(market, dict):
        raise ValueError("Kalshi market payload must be a mapping")
    return market


def _resolve_current_price(market: dict[str, Any], bid: float, ask: float) -> float:
    if market.get("last_price_dollars") is not None:
        return _require_float(market["last_price_dollars"], "last_price_dollars")
    if market.get("yes_price_dollars") is not None:
        return _require_float(market["yes_price_dollars"], "yes_price_dollars")
    if market.get("yes_mid_dollars") is not None:
        return _require_float(market["yes_mid_dollars"], "yes_mid_dollars")
    if market.get("last_price") is not None:
        return _require_float(market["last_price"], "last_price")
    if market.get("yes_price") is not None:
        return _require_float(market["yes_price"], "yes_price")
    if market.get("yes_bid_dollars") is not None and market.get("yes_ask_dollars") is not None:
        return (bid + ask) / 2.0
    raise ValueError("Unable to derive current_price from market payload")


def normalize_market(market_payload: Any) -> Contract:
    """Normalize a raw Kalshi market payload into the engine Contract model."""
    market = _market_payload(market_payload)

    ticker = market.get("ticker")
    series_ticker = (
        market.get("series_ticker")
        or market.get("mve_collection_ticker")
        or market.get("event_ticker")
    )
    title = market.get("title")
    if not isinstance(ticker, str) or not ticker:
        raise ValueError("Market payload missing non-empty 'ticker'")
    if not isinstance(series_ticker, str) or not series_ticker:
        raise ValueError("Market payload missing non-empty 'series_ticker'")
    if not isinstance(title, str) or not title:
        raise ValueError("Market payload missing non-empty 'title'")

    bid = _first_number("yes_bid_dollars", market.get("yes_bid_dollars"), market.get("yes_bid"))
    ask = _first_number("yes_ask_dollars", market.get("yes_ask_dollars"), market.get("yes_ask"))
    current_price = _resolve_current_price(market, bid, ask)

    volume_raw = _first_number(
        "volume_24h",
        market.get("volume_24h_dollars"),
        market.get("volume_24h_fp"),
        market.get("volume_24h"),
        market.get("volume_fp"),
        market.get("volume"),
        default=0.0,
    )
    open_interest_raw = _first_number(
        "open_interest",
        market.get("open_interest_fp"),
        market.get("open_interest"),
        default=0.0,
    )
    time_raw = (
        market.get("close_time")
        or market.get("expiration_time")
        or market.get("settle_time")
        or market.get("settlement_time")
    )
    if time_raw is None:
        raise ValueError("Market payload missing close_time/expiration_time")

    configured_family = structured_family(series_ticker)
    market_family = (
        configured_family.family_type if configured_family is not None else MarketFamily.BINARY
    )
    family_id = configured_family.family_id if configured_family is not None else None
    category = series_category(
        series_ticker,
        configured_family.category if configured_family is not None else "unknown",
    )

    return Contract(
        ticker=ticker,
        series_ticker=series_ticker,
        title=title,
        current_price=current_price,
        bid=bid,
        ask=ask,
        volume_24h=volume_raw,
        open_interest=open_interest_raw,
        resolution_date=_parse_datetime(time_raw),
        status=_normalize_status(market.get("status")),
        category=category,
        market_family=market_family,
        family_id=family_id,
    )


@dataclass(frozen=True)
class MarketPage:
    markets: tuple[Contract, ...]
    cursor: str | None


@dataclass(frozen=True)
class HistoricalCutoff:
    market_settled_ts: datetime
    trades_created_ts: datetime
    orders_updated_ts: datetime


@dataclass(frozen=True)
class OrderbookLevel:
    price: float
    quantity: float


@dataclass(frozen=True)
class MarketOrderbook:
    ticker: str
    yes_bids: tuple[OrderbookLevel, ...]
    no_bids: tuple[OrderbookLevel, ...]
    best_yes_bid: float | None
    best_yes_ask: float | None
    best_no_bid: float | None
    best_no_ask: float | None
    updated_at: datetime


def _parse_orderbook_levels(raw_levels: Any) -> tuple[OrderbookLevel, ...]:
    if not isinstance(raw_levels, list):
        return ()
    levels: list[OrderbookLevel] = []
    for item in raw_levels:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        price = _first_number("orderbook_price", item[0])
        quantity = _first_number("orderbook_quantity", item[1])
        levels.append(OrderbookLevel(price=price, quantity=quantity))
    levels.sort(key=lambda level: level.price, reverse=True)
    return tuple(levels)


def normalize_orderbook(ticker: str, payload: Any, observed_at: datetime | None = None) -> MarketOrderbook:
    if not isinstance(payload, dict):
        raise ValueError("Kalshi orderbook payload must be a mapping")
    orderbook = payload.get("orderbook_fp", payload.get("orderbook", payload))
    if not isinstance(orderbook, dict):
        raise ValueError("Kalshi orderbook payload missing orderbook data")
    yes_bids = _parse_orderbook_levels(orderbook.get("yes_dollars", orderbook.get("yes", [])))
    no_bids = _parse_orderbook_levels(orderbook.get("no_dollars", orderbook.get("no", [])))
    best_yes_bid = yes_bids[0].price if yes_bids else None
    best_no_bid = no_bids[0].price if no_bids else None
    return MarketOrderbook(
        ticker=ticker,
        yes_bids=yes_bids,
        no_bids=no_bids,
        best_yes_bid=best_yes_bid,
        best_yes_ask=None if best_no_bid is None else round(max(0.0, min(1.0, 1.0 - best_no_bid)), 4),
        best_no_bid=best_no_bid,
        best_no_ask=None if best_yes_bid is None else round(max(0.0, min(1.0, 1.0 - best_yes_bid)), 4),
        updated_at=observed_at or datetime.now(_UTC),
    )


def _candlestick_points(
    contract: Contract,
    payload: Any,
) -> tuple[HistoricalPricePoint, ...]:
    if not isinstance(payload, dict):
        raise ValueError("Kalshi candlesticks payload must be a mapping")
    raw_candles = payload.get("candlesticks", [])
    if not isinstance(raw_candles, list):
        raise ValueError("Kalshi candlesticks response must contain a list")
    points: list[HistoricalPricePoint] = []
    for candle in raw_candles:
        if not isinstance(candle, dict):
            continue
        price_section = candle.get("price", {})
        yes_bid_section = candle.get("yes_bid", {})
        yes_ask_section = candle.get("yes_ask", {})
        if not isinstance(price_section, dict) or not isinstance(yes_bid_section, dict) or not isinstance(yes_ask_section, dict):
            continue
        points.append(
            HistoricalPricePoint(
                ticker=contract.ticker,
                series_ticker=contract.series_ticker,
                timestamp=_parse_timestamp_seconds(candle.get("end_period_ts")),
                mid_price=_first_number(
                    "mid_price",
                    price_section.get("mean_dollars"),
                    price_section.get("close_dollars"),
                ),
                bid=_first_number("bid", yes_bid_section.get("close_dollars")),
                ask=_first_number("ask", yes_ask_section.get("close_dollars")),
                last_price=_first_number(
                    "last_price",
                    price_section.get("close_dollars"),
                    price_section.get("mean_dollars"),
                ),
                volume_24h=_first_number(
                    "volume_24h",
                    candle.get("volume_24h_fp"),
                    candle.get("volume_fp"),
                    default=0.0,
                ),
                open_interest=_first_number(
                    "open_interest",
                    candle.get("open_interest_fp"),
                    default=0.0,
                ),
            )
        )
    return tuple(sorted(points, key=lambda point: point.timestamp))


class KalshiClient:
    """Synchronous client for Kalshi market endpoints."""

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
        api_key_id: str | None = None,
        private_key_path: str | Path | None = None,
        auth_signer: KalshiAuthSigner | None = None,
    ) -> None:
        self._auth_signer = auth_signer
        if self._auth_signer is None and api_key_id and private_key_path:
            self._auth_signer = KalshiAuthSigner(
                api_key_id=api_key_id,
                private_key_path=private_key_path,
            )
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> KalshiClient:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    @property
    def auth_signer(self) -> KalshiAuthSigner | None:
        return self._auth_signer

    @property
    def base_url(self) -> str:
        return str(self._client.base_url)

    def auth_enabled(self) -> bool:
        return self._auth_signer is not None

    def create_websocket_headers(self, path: str = "/trade-api/ws/v2") -> dict[str, str]:
        if self._auth_signer is None:
            return {}
        return self._auth_signer.create_headers(method="GET", path=path).as_http_headers()

    def _request_headers(self, method: str, path: str, params: dict[str, Any] | None = None) -> dict[str, str]:
        if self._auth_signer is None:
            return {}
        request = self._client.build_request(method.upper(), path, params=params)
        return self._auth_signer.create_headers(
            method=method.upper(),
            path=request.url.path,
        ).as_http_headers()

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        response = self._client.get(
            path,
            params=params,
            headers=self._request_headers("GET", path, params),
        )
        response.raise_for_status()
        return response.json()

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
        params: dict[str, Any] = {"limit": limit}
        if series_ticker is not None:
            params["series_ticker"] = series_ticker
        if event_ticker is not None:
            params["event_ticker"] = event_ticker
        if status is not None:
            params["status"] = status
        if cursor is not None:
            params["cursor"] = cursor
        if min_close_ts is not None:
            params["min_close_ts"] = min_close_ts
        if max_close_ts is not None:
            params["max_close_ts"] = max_close_ts
        if tickers:
            params["tickers"] = ",".join(tickers)

        payload = self._get_json("/markets", params=params)
        markets_raw = payload.get("markets", [])
        if not isinstance(markets_raw, list):
            raise ValueError("Kalshi /markets response must contain a markets list")
        markets = tuple(normalize_market(item) for item in markets_raw)
        next_cursor = payload.get("cursor")
        if next_cursor is not None and not isinstance(next_cursor, str):
            raise ValueError("Kalshi /markets cursor must be a string or null")
        return MarketPage(markets=markets, cursor=next_cursor)

    def get_market(self, ticker: str) -> Contract:
        payload = self._get_json(f"/markets/{ticker}")
        return normalize_market(payload)

    def list_series(self, series_ticker: str) -> tuple[Contract, ...]:
        markets: list[Contract] = []
        cursor: str | None = None
        max_markets = max_contracts_per_series()
        while True:
            page = self.list_markets(
                series_ticker=series_ticker,
                status="open",
                limit=min(200, max_markets),
                cursor=cursor,
            )
            markets.extend(page.markets)
            if page.cursor is None or len(markets) >= max_markets:
                break
            cursor = page.cursor
        return tuple(markets[:max_markets])

    def get_market_orderbook(self, ticker: str) -> MarketOrderbook:
        payload = self._get_json(f"/markets/{ticker}/orderbook")
        return normalize_orderbook(ticker, payload)

    def get_historical_cutoff(self) -> HistoricalCutoff:
        payload = self._get_json("/historical/cutoff")
        if not isinstance(payload, dict):
            raise ValueError("Historical cutoff response must be a mapping")
        return HistoricalCutoff(
            market_settled_ts=_parse_datetime(payload["market_settled_ts"]),
            trades_created_ts=_parse_datetime(payload["trades_created_ts"]),
            orders_updated_ts=_parse_datetime(payload["orders_updated_ts"]),
        )

    def get_market_candlesticks(
        self,
        contract: Contract,
        *,
        start_ts: int,
        end_ts: int,
        period_interval: int = 60,
    ) -> tuple[HistoricalPricePoint, ...]:
        cutoff = self.get_historical_cutoff()
        settled_before_cutoff = contract.resolution_date <= cutoff.market_settled_ts
        if settled_before_cutoff:
            path = f"/historical/markets/{contract.ticker}/candlesticks"
        else:
            path = f"/series/{contract.series_ticker}/markets/{contract.ticker}/candlesticks"
        payload = self._get_json(
            path,
            params={
                "start_ts": start_ts,
                "end_ts": end_ts,
                "period_interval": period_interval,
            },
        )
        return _candlestick_points(contract, payload)

    def backfill_recent_history(
        self,
        contract: Contract,
        *,
        now: datetime | None = None,
        lookback: timedelta = timedelta(days=30),
        period_interval: int = 60,
    ) -> tuple[HistoricalPricePoint, ...]:
        current_time = datetime.now(_UTC) if now is None else now.astimezone(_UTC)
        start = max(current_time - lookback, current_time - timedelta(days=365))
        return self.get_market_candlesticks(
            contract,
            start_ts=int(start.timestamp()),
            end_ts=int(current_time.timestamp()),
            period_interval=period_interval,
        )
