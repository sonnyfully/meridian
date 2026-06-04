"""Shared API test fixtures."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

API_SRC = Path(__file__).resolve().parent.parent / "src"
ENGINE_SRC = Path(__file__).resolve().parents[2] / "engine" / "src"
for src in (API_SRC, ENGINE_SRC):
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))

from pm_options.data.history import HistoryStore
from pm_options.data.kalshi_client import KalshiClient
from pm_options.engine import OptionEngine

from pm_options_api.deps import ApiSettings
from pm_options_api.main import create_app


class MutableClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def __call__(self) -> datetime:
        return self.current


def _market_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "ticker": "KXFEDDECISION-26MAY06",
        "series_ticker": "KXFEDDECISION",
        "title": "Fed decision in May?",
        "yes_bid_dollars": 0.44,
        "yes_ask_dollars": 0.46,
        "last_price_dollars": 0.45,
        "volume": 12345.0,
        "open_interest": 678.0,
        "close_time": "2026-05-06T18:00:00Z",
        "status": "open",
    }
    payload.update(overrides)
    return payload


def _candlestick_payload(price: float, *, end_period_ts: int, volume: float = 10.0, open_interest: float = 100.0) -> dict[str, object]:
    return {
        "end_period_ts": end_period_ts,
        "yes_bid": {"close_dollars": f"{max(price - 0.01, 0.0):.4f}"},
        "yes_ask": {"close_dollars": f"{min(price + 0.01, 1.0):.4f}"},
        "price": {
            "close_dollars": f"{price:.4f}",
            "mean_dollars": f"{price:.4f}",
        },
        "volume_fp": f"{volume:.2f}",
        "open_interest_fp": f"{open_interest:.2f}",
    }


@pytest.fixture
def mutable_clock() -> MutableClock:
    return MutableClock(datetime(2026, 4, 1, 16, tzinfo=timezone.utc))


@pytest.fixture
def market_state() -> dict[str, Any]:
    fed_may = _market_payload(
        ticker="KXFEDDECISION-26MAY06",
        series_ticker="KXFEDDECISION",
        close_time="2026-05-06T18:00:00Z",
        yes_bid_dollars=0.44,
        yes_ask_dollars=0.46,
        last_price_dollars=0.45,
        open_interest=1200.0,
        volume=15000.0,
    )
    fed_jun = _market_payload(
        ticker="KXFEDDECISION-26JUN17",
        series_ticker="KXFEDDECISION",
        close_time="2026-06-17T18:00:00Z",
        yes_bid_dollars=0.48,
        yes_ask_dollars=0.50,
        last_price_dollars=0.49,
        open_interest=2200.0,
        volume=18000.0,
    )
    cpi = _market_payload(
        ticker="KXCPI-26APR10",
        series_ticker="KXCPI",
        title="CPI in April?",
        close_time="2026-04-10T18:00:00Z",
        yes_bid_dollars=0.39,
        yes_ask_dollars=0.41,
        last_price_dollars=0.40,
        volume=9000.0,
        open_interest=900.0,
    )
    gdp = _market_payload(
        ticker="KXGDP-26APR30",
        series_ticker="KXGDP",
        title="GDP in April?",
        close_time="2026-04-30T18:00:00Z",
        yes_bid_dollars=0.54,
        yes_ask_dollars=0.56,
        last_price_dollars=0.55,
        volume=8500.0,
        open_interest=700.0,
    )
    return {
        "markets_by_series": {
            "KXFEDDECISION": [fed_may, fed_jun],
            "KXCPI": [cpi],
            "KXGDP": [gdp],
        },
        "markets_by_ticker": {
            fed_may["ticker"]: fed_may,
            fed_jun["ticker"]: fed_jun,
            cpi["ticker"]: cpi,
            gdp["ticker"]: gdp,
        },
        "orderbooks_by_ticker": {
            fed_may["ticker"]: {
                "orderbook_fp": {
                    "yes_dollars": [["0.4400", "125.00"], ["0.4300", "95.00"]],
                    "no_dollars": [["0.5400", "130.00"], ["0.5300", "90.00"]],
                }
            },
            fed_jun["ticker"]: {
                "orderbook_fp": {
                    "yes_dollars": [["0.4800", "150.00"]],
                    "no_dollars": [["0.5000", "150.00"]],
                }
            },
            cpi["ticker"]: {
                "orderbook_fp": {
                    "yes_dollars": [["0.3900", "80.00"]],
                    "no_dollars": [["0.5900", "75.00"]],
                }
            },
            gdp["ticker"]: {
                "orderbook_fp": {
                    "yes_dollars": [["0.5400", "70.00"]],
                    "no_dollars": [["0.4400", "70.00"]],
                }
            },
        },
    }


@pytest.fixture
def mock_transport(market_state: dict[str, Any]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/markets":
            series_ticker = request.url.params.get("series_ticker")
            tickers = request.url.params.get("tickers")
            cursor = request.url.params.get("cursor")
            limit_raw = request.url.params.get("limit")
            limit = int(limit_raw) if limit_raw is not None else None
            if tickers:
                allowed = set(item.strip() for item in tickers.split(",") if item.strip())
                markets = [
                    payload
                    for payload in market_state["markets_by_ticker"].values()
                    if payload["ticker"] in allowed
                ]
                return httpx.Response(200, json={"markets": markets, "cursor": None})
            if series_ticker is None:
                markets = [payload for values in market_state["markets_by_series"].values() for payload in values]
                if cursor == "page-2":
                    markets = markets[2:]
                else:
                    markets = markets[:2]
                next_cursor = None if len(markets) < 2 or cursor == "page-2" else "page-2"
            else:
                markets = market_state["markets_by_series"].get(series_ticker, [])
                if limit is not None:
                    markets = markets[:limit]
                next_cursor = None
            return httpx.Response(200, json={"markets": markets, "cursor": next_cursor})
        if request.url.path == "/historical/cutoff":
            return httpx.Response(
                200,
                json={
                    "market_settled_ts": "2023-11-07T05:31:56Z",
                    "trades_created_ts": "2023-11-07T05:31:56Z",
                    "orders_updated_ts": "2023-11-07T05:31:56Z",
                },
            )
        if request.url.path.startswith("/series/") and request.url.path.endswith("/candlesticks"):
            ticker = request.url.path.split("/")[-2]
            base_market = market_state["markets_by_ticker"].get(ticker)
            if base_market is None:
                return httpx.Response(404, json={"message": "Not found"})
            return httpx.Response(
                200,
                json={
                    "candlesticks": [
                        _candlestick_payload(0.41, end_period_ts=1712682000),
                        _candlestick_payload(0.44, end_period_ts=1712685600),
                        _candlestick_payload(float(base_market["last_price_dollars"]), end_period_ts=1712689200),
                    ]
                },
            )
        if request.url.path.startswith("/markets/"):
            if request.url.path.endswith("/orderbook"):
                ticker = request.url.path.split("/")[-2]
                orderbook = market_state["orderbooks_by_ticker"].get(ticker)
                if orderbook is None:
                    return httpx.Response(404, json={"message": "Not found"})
                return httpx.Response(200, json=orderbook)
            ticker = request.url.path.split("/")[-1]
            market = market_state["markets_by_ticker"].get(ticker)
            if market is None:
                return httpx.Response(404, json={"message": "Not found"})
            return httpx.Response(200, json={"market": market})
        return httpx.Response(404, json={"message": "Not found"})

    return httpx.MockTransport(handler)


@pytest.fixture
def app_factory(tmp_path, mock_transport: httpx.MockTransport, mutable_clock: MutableClock):
    def _factory():
        engine = OptionEngine(
            kalshi_client=KalshiClient(
                base_url="https://example.test",
                transport=mock_transport,
            ),
            history_store=HistoryStore(root_dir=tmp_path / "historical"),
            now_fn=mutable_clock,
        )
        settings = ApiSettings(
            cors_origins=("http://localhost:3000",),
            paper_db_path=tmp_path / "paper.sqlite3",
            history_root=tmp_path / "historical",
            kalshi_base_url="https://example.test",
            kalshi_ws_url="wss://example.test/ws",
            kalshi_api_key_id=None,
            kalshi_private_key_path=None,
            poll_interval_seconds=0.05,
            market_source_mode="live",
        )
        return create_app(settings=settings, engine=engine)

    return _factory


@pytest.fixture
def client(app_factory):
    app = app_factory()
    with TestClient(app) as test_client:
        yield test_client
