"""Tests for live/demo market source behavior."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
from fastapi.testclient import TestClient

from pm_options.data.kalshi_client import KalshiClient

from pm_options_api.deps import ApiSettings
from pm_options_api.main import create_app
from pm_options_api.market_sources import FallbackKalshiClient, build_demo_client


def _fixed_now() -> datetime:
    return datetime(2026, 4, 4, 16, tzinfo=timezone.utc)


def test_demo_client_exposes_seeded_tracked_series() -> None:
    client = build_demo_client(_fixed_now)
    try:
        markets = client.list_series("KXFEDDECISION")
    finally:
        client.close()

    assert len(markets) == 2
    assert markets[0].series_ticker == "KXFEDDECISION"
    assert markets[0].current_price == 0.57


def test_demo_client_list_markets_accepts_browse_filters() -> None:
    client = build_demo_client(_fixed_now)
    try:
        cpi_contract = client.list_series("KXCPI")[0]
        cpi_ticker = cpi_contract.ticker
        close_ts = int(cpi_contract.resolution_date.timestamp())
        cpi_market = client.list_markets(
            tickers=(cpi_ticker,),
            min_close_ts=close_ts - 3600,
            max_close_ts=close_ts + 3600,
        )
        unsupported_event_page = client.list_markets(event_ticker="KXEVENT")
    finally:
        client.close()

    assert [contract.ticker for contract in cpi_market.markets] == [cpi_ticker]
    assert unsupported_event_page.markets == ()


def test_fallback_client_uses_demo_when_primary_is_rate_limited() -> None:
    def rate_limited(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"message": "rate limited"})

    primary = KalshiClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(rate_limited),
    )
    fallback = build_demo_client(_fixed_now)
    client = FallbackKalshiClient(primary=primary, fallback=fallback)

    try:
        markets = client.list_series("KXCPI")
    finally:
        client.close()

    assert len(markets) == 1
    assert markets[0].series_ticker == "KXCPI"
    assert markets[0].title == "Will CPI print above consensus this release?"


def test_fallback_client_list_markets_passes_browse_filters_to_demo() -> None:
    def rate_limited(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"message": "rate limited"})

    primary = KalshiClient(
        base_url="https://example.test",
        transport=httpx.MockTransport(rate_limited),
    )
    fallback = build_demo_client(_fixed_now)
    client = FallbackKalshiClient(primary=primary, fallback=fallback)

    try:
        contract = fallback.list_series("KXGDP")[0]
        ticker = contract.ticker
        close_ts = int(contract.resolution_date.timestamp())
        page = client.list_markets(
            tickers=(ticker,),
            min_close_ts=close_ts - 3600,
            max_close_ts=close_ts + 3600,
        )
    finally:
        client.close()

    assert [contract.ticker for contract in page.markets] == [ticker]


def test_demo_mode_serves_tracked_contracts_without_live_kalshi(tmp_path) -> None:
    settings = ApiSettings(
        cors_origins=("http://localhost:3000",),
        paper_db_path=tmp_path / "paper.sqlite3",
        history_root=tmp_path / "historical",
        kalshi_base_url="https://example.test",
        kalshi_ws_url="wss://example.test/ws",
        kalshi_api_key_id=None,
        kalshi_private_key_path=None,
        poll_interval_seconds=0.05,
        market_source_mode="demo",
    )

    app = create_app(settings=settings)
    with TestClient(app) as client:
        response = client.get("/contracts")

    assert response.status_code == 200
    payload = response.json()
    assert [contract["series_ticker"] for contract in payload] == [
        "KXFEDDECISION",
        "KXFEDDECISION",
        "KXCPI",
        "KXCPIRANGE",
        "KXCPICORE",
        "KXGDP",
        "KXPAYROLLS",
        "KXPRESPERSON-28",
        "KXPRESNOMR-28",
        "KXPRESNOMD-28",
        "KXLAMAYOR1R-26",
    ]


def test_demo_client_simulation_drift_clamps_and_tracks_catalysts() -> None:
    client = build_demo_client(_fixed_now, random_seed=7)
    try:
        cpi_contract = client.list_series("KXCPI")[0]
        before = client.get_market(cpi_contract.ticker)
        state = client.get_simulation_state(cpi_contract.ticker)
        state.base_sigma_x = 120.0
        assert any(catalyst.status == "pending" for catalyst in state.catalysts)

        changed = client.advance_simulation(_fixed_now())
        after = client.get_market(cpi_contract.ticker)
        assert changed.changed is True
        assert after.current_price != before.current_price
        assert 0.02 <= after.current_price <= 0.98

        result = client.advance_simulation(datetime(2026, 4, 10, 13, tzinfo=timezone.utc))
        assert cpi_contract.ticker in result.catalyst_fired_tickers
        updated_state = client.get_simulation_state(cpi_contract.ticker)
        statuses = {catalyst.event_input.name: catalyst.status for catalyst in updated_state.catalysts}
        assert statuses["March CPI Release"] == "fired"
        events = client.list_catalyst_events(cpi_contract.ticker)
        march_event = next(event for event in events if event.name == "March CPI Release")
        assert march_event.status == "fired"
        assert march_event.fired_at == datetime(2026, 4, 10, 13, tzinfo=timezone.utc)
    finally:
        client.close()
