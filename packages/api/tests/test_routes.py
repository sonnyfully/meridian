"""REST route tests for the API backend."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pm_options.models import MarketAnalyticsHistoryPoint


def _install_range_bucket_markets(market_state) -> None:
    markets = [
        {
            "ticker": "KXCPIRANGE-26APR10-COOL",
            "series_ticker": "KXCPIRANGE",
            "title": "Will CPI land below 2.0 in April?",
            "yes_bid_dollars": 0.20,
            "yes_ask_dollars": 0.24,
            "last_price_dollars": 0.22,
            "volume": 4200.0,
            "open_interest": 640.0,
            "close_time": "2026-04-10T18:00:00Z",
            "status": "open",
        },
        {
            "ticker": "KXCPIRANGE-26APR10-TARGET",
            "series_ticker": "KXCPIRANGE",
            "title": "Will CPI land 2.0 to 3.0 in April?",
            "yes_bid_dollars": 0.49,
            "yes_ask_dollars": 0.53,
            "last_price_dollars": 0.51,
            "volume": 5600.0,
            "open_interest": 870.0,
            "close_time": "2026-04-10T18:00:00Z",
            "status": "open",
        },
        {
            "ticker": "KXCPIRANGE-26APR10-HOT",
            "series_ticker": "KXCPIRANGE",
            "title": "Will CPI land above 3.0 in April?",
            "yes_bid_dollars": 0.25,
            "yes_ask_dollars": 0.29,
            "last_price_dollars": 0.27,
            "volume": 4100.0,
            "open_interest": 530.0,
            "close_time": "2026-04-10T18:00:00Z",
            "status": "open",
        },
    ]
    market_state["markets_by_series"]["KXCPIRANGE"] = markets
    for market in markets:
        market_state["markets_by_ticker"][market["ticker"]] = market


def _install_partition_bucket_markets(market_state) -> None:
    markets = [
        {
            "ticker": "KXPRESNOMD-28-NEWSOM",
            "series_ticker": "KXPRESNOMD-28",
            "title": "Will Gavin Newsom win the 2028 Democratic nomination?",
            "yes_bid_dollars": 0.40,
            "yes_ask_dollars": 0.44,
            "last_price_dollars": 0.42,
            "volume": 18000.0,
            "open_interest": 3400.0,
            "close_time": "2028-08-20T18:00:00Z",
            "status": "open",
        },
        {
            "ticker": "KXPRESNOMD-28-AOC",
            "series_ticker": "KXPRESNOMD-28",
            "title": "Will Alexandria Ocasio-Cortez win the 2028 Democratic nomination?",
            "yes_bid_dollars": 0.31,
            "yes_ask_dollars": 0.35,
            "last_price_dollars": 0.33,
            "volume": 16000.0,
            "open_interest": 2900.0,
            "close_time": "2028-08-20T18:00:00Z",
            "status": "open",
        },
        {
            "ticker": "KXPRESNOMD-28-OSSOFF",
            "series_ticker": "KXPRESNOMD-28",
            "title": "Will Jon Ossoff win the 2028 Democratic nomination?",
            "yes_bid_dollars": 0.23,
            "yes_ask_dollars": 0.27,
            "last_price_dollars": 0.25,
            "volume": 12000.0,
            "open_interest": 2100.0,
            "close_time": "2028-08-20T18:00:00Z",
            "status": "open",
        },
    ]
    market_state["markets_by_series"]["KXPRESNOMD-28"] = markets
    for market in markets:
        market_state["markets_by_ticker"][market["ticker"]] = market


def test_health_and_ready(client) -> None:
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200


def test_get_contracts_returns_tracked_priority_order(client) -> None:
    response = client.get("/contracts")
    assert response.status_code == 200
    payload = response.json()
    assert [contract["ticker"] for contract in payload] == [
        "KXFEDDECISION-26MAY06",
        "KXFEDDECISION-26JUN17",
        "KXCPI-26APR10",
        "KXGDP-26APR30",
    ]
    assert all(contract["terminal_supported"] is True for contract in payload)
    assert all(contract["terminal_reason"] is None for contract in payload)


def test_get_contracts_by_series_returns_all_open_contracts(client) -> None:
    response = client.get("/contracts", params={"series_ticker": "KXFEDDECISION"})
    assert response.status_code == 200
    payload = response.json()
    assert [contract["ticker"] for contract in payload] == [
        "KXFEDDECISION-26MAY06",
        "KXFEDDECISION-26JUN17",
    ]


def test_browse_contracts_hides_terminal_unsupported_markets_by_default(client, market_state) -> None:
    market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]["yes_bid_dollars"] = 0.0
    market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]["yes_ask_dollars"] = 0.0
    market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]["last_price_dollars"] = 0.0

    response = client.get("/contracts/browse", params={"limit": 2})
    assert response.status_code == 200
    payload = response.json()
    assert [contract["ticker"] for contract in payload["markets"]] == ["KXFEDDECISION-26JUN17"]
    assert payload["cursor"] == "page-2"
    assert all("terminal_supported" in contract for contract in payload["markets"])
    assert all("terminal_reason" in contract for contract in payload["markets"])
    assert all(contract["terminal_supported"] is True for contract in payload["markets"])


def test_browse_contracts_can_include_terminal_unsupported_markets(client, market_state) -> None:
    market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]["yes_bid_dollars"] = 0.0
    market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]["yes_ask_dollars"] = 0.0
    market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]["last_price_dollars"] = 0.0

    response = client.get("/contracts/browse", params={"limit": 2, "include_unsupported": "true"})
    assert response.status_code == 200
    payload = response.json()
    assert [contract["ticker"] for contract in payload["markets"]] == [
        "KXFEDDECISION-26MAY06",
        "KXFEDDECISION-26JUN17",
    ]
    assert payload["markets"][0]["terminal_supported"] is False
    assert payload["markets"][0]["terminal_reason"] == "No valid midpoint yet"
    assert payload["cursor"] == "page-2"


def test_get_contract_orderbook_returns_normalized_snapshot(client) -> None:
    response = client.get("/contracts/KXFEDDECISION-26MAY06/orderbook")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ticker"] == "KXFEDDECISION-26MAY06"
    assert payload["yes_bids"][0]["price"] == 0.44
    assert payload["best_yes_ask"] == 0.46


def test_get_kalshi_status_reports_rest_configuration(client) -> None:
    response = client.get("/contracts/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["enabled"] is False
    assert payload["rest_base_url"] == "https://example.test"


def test_get_contract_options_vol_surface_and_events(client) -> None:
    contract = client.get("/contracts/KXFEDDECISION-26MAY06")
    assert contract.status_code == 200
    assert contract.json()["ticker"] == "KXFEDDECISION-26MAY06"
    assert contract.json()["terminal_supported"] is True
    assert contract.json()["terminal_reason"] is None

    options = client.get("/contracts/KXFEDDECISION-26MAY06/options")
    assert options.status_code == 200
    option_chain = options.json()
    assert option_chain["underlying"]["ticker"] == "KXFEDDECISION-26MAY06"
    assert option_chain["calls"]

    surface = client.get("/contracts/KXFEDDECISION-26MAY06/vol-surface")
    assert surface.status_code == 200
    assert surface.json()["underlying_price"] == option_chain["underlying"]["current_price"]

    events = client.get("/contracts/KXFEDDECISION-26MAY06/events")
    assert events.status_code == 200
    assert isinstance(events.json(), list)


def test_configured_range_bucket_contract_exposes_family_and_chain(client, market_state) -> None:
    _install_range_bucket_markets(market_state)

    contract = client.get("/contracts/KXCPIRANGE-26APR10-TARGET")
    assert contract.status_code == 200
    payload = contract.json()
    assert payload["market_family"] == "range_bucket"
    assert payload["family_id"] == "cpi_release_range"
    assert payload["terminal_supported"] is True

    options = client.get("/contracts/KXCPIRANGE-26APR10-TARGET/options")
    assert options.status_code == 200
    chain = options.json()
    assert chain["underlying"]["market_family"] == "range_bucket"
    assert chain["underlying"]["family_id"] == "cpi_release_range"
    assert chain["calls"][0][0]["model_used"] == "range_bucket"


def test_configured_partition_bucket_contract_exposes_family_and_chain(client, market_state) -> None:
    _install_partition_bucket_markets(market_state)

    contract = client.get("/contracts/KXPRESNOMD-28-NEWSOM")
    assert contract.status_code == 200
    payload = contract.json()
    assert payload["market_family"] == "partition_bucket"
    assert payload["family_id"] == "democratic_nominee_2028"
    assert payload["terminal_supported"] is True

    options = client.get("/contracts/KXPRESNOMD-28-NEWSOM/options")
    assert options.status_code == 200
    chain = options.json()
    assert chain["underlying"]["market_family"] == "partition_bucket"
    assert chain["underlying"]["family_id"] == "democratic_nominee_2028"
    assert chain["calls"][0][0]["model_used"] == "range_bucket"


def test_range_bucket_contract_with_invalid_bucket_mapping_is_terminal_unsupported(client, market_state) -> None:
    _install_range_bucket_markets(market_state)
    market_state["markets_by_ticker"]["KXCPIRANGE-26APR10-HOT"]["title"] = "Will CPI land in the red zone in April?"
    market_state["markets_by_series"]["KXCPIRANGE"][2] = market_state["markets_by_ticker"]["KXCPIRANGE-26APR10-HOT"]

    response = client.get("/contracts/KXCPIRANGE-26APR10-TARGET")
    assert response.status_code == 200
    payload = response.json()
    assert payload["terminal_supported"] is False
    assert "Unable to match ladder bucket" in payload["terminal_reason"]


def test_live_market_requests_seed_local_history_before_pricing(client) -> None:
    runtime = client.app.state.runtime
    history_before = runtime.engine.history_store.load_price_history("KXFEDDECISION-26MAY06")
    assert history_before == ()

    response = client.get("/contracts/KXFEDDECISION-26MAY06/options")
    assert response.status_code == 200

    history_after = runtime.engine.history_store.load_price_history("KXFEDDECISION-26MAY06")
    assert len(history_after) >= 3


def test_contract_history_route_returns_underlying_atm_iv_and_markers(client) -> None:
    options = client.get("/contracts/KXFEDDECISION-26MAY06/options")
    assert options.status_code == 200

    response = client.get("/contracts/KXFEDDECISION-26MAY06/history", params={"range": "1d"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["ticker"] == "KXFEDDECISION-26MAY06"
    assert payload["range"] == "1d"
    assert payload["underlying"]
    assert payload["atm_iv"]
    assert isinstance(payload["catalysts"], list)


def test_contract_history_route_returns_selected_option_series_for_requested_contract(client) -> None:
    options = client.get("/contracts/KXFEDDECISION-26MAY06/options")
    assert options.status_code == 200
    first_call = options.json()["calls"][0][0]["option"]

    response = client.get(
        "/contracts/KXFEDDECISION-26MAY06/history",
        params={
            "range": "1d",
            "expiry": first_call["expiry"],
            "strike": first_call["strike"],
            "option_type": first_call["option_type"],
        },
    )
    assert response.status_code == 200
    payload = response.json()

    selected = payload["selected_option"]
    assert selected is not None
    assert selected["option"]["expiry"] == first_call["expiry"]
    assert selected["option"]["strike"] == first_call["strike"]
    assert selected["option"]["option_type"] == first_call["option_type"]
    assert selected["mark"]
    assert selected["bid"]
    assert selected["ask"]
    assert selected["implied_vol"]
    assert selected["delta"]
    assert selected["theta"]
    assert selected["vega"]
    assert [point["timestamp"] for point in selected["mark"]] == [point["timestamp"] for point in selected["mid"]]


def test_contract_history_appends_only_on_recompute(client, market_state) -> None:
    runtime = client.app.state.runtime
    history_before = runtime.engine.history_store.load_market_analytics_history("KXFEDDECISION-26MAY06")
    assert history_before == ()

    first = client.get("/contracts/KXFEDDECISION-26MAY06/options")
    assert first.status_code == 200
    after_first = runtime.engine.history_store.load_market_analytics_history("KXFEDDECISION-26MAY06")
    assert len(after_first) == 1

    second = client.get("/contracts/KXFEDDECISION-26MAY06/options")
    assert second.status_code == 200
    after_second = runtime.engine.history_store.load_market_analytics_history("KXFEDDECISION-26MAY06")
    assert len(after_second) == 1

    market = market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]
    market["last_price_dollars"] = 0.57
    market["yes_bid_dollars"] = 0.56
    market["yes_ask_dollars"] = 0.58
    market_state["markets_by_series"]["KXFEDDECISION"][0] = market

    third = client.get("/contracts/KXFEDDECISION-26MAY06/options")
    assert third.status_code == 200
    after_third = runtime.engine.history_store.load_market_analytics_history("KXFEDDECISION-26MAY06")
    assert len(after_third) == 2


def test_contract_history_range_filters_analytics_points(client, mutable_clock) -> None:
    reference_time = mutable_clock.current
    runtime = client.app.state.runtime
    runtime.engine.history_store.append_market_analytics_point(
        MarketAnalyticsHistoryPoint(
            ticker="KXFEDDECISION-26MAY06",
            timestamp=reference_time - timedelta(days=2),
            underlying_mid=0.45,
            atm_iv=0.61,
            event_signature=[],
        )
    )
    client.get("/contracts/KXFEDDECISION-26MAY06/options")

    response = client.get("/contracts/KXFEDDECISION-26MAY06/history", params={"range": "1h"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["atm_iv"]
    assert all(
        datetime.fromisoformat(point["timestamp"].replace("Z", "+00:00"))
        >= reference_time - timedelta(hours=1, minutes=1)
        for point in payload["atm_iv"]
    )


def test_zero_midpoint_contract_is_marked_terminal_unsupported(client, market_state) -> None:
    market_state["markets_by_ticker"]["KXZERO-26APR02"] = {
        "ticker": "KXZERO-26APR02",
        "series_ticker": "KXZERO",
        "title": "Zero midpoint market",
        "yes_bid_dollars": 0.0,
        "yes_ask_dollars": 0.0,
        "last_price_dollars": 0.0,
        "volume": 0.0,
        "open_interest": 0.0,
        "close_time": "2026-04-20T18:00:00Z",
        "status": "open",
    }

    response = client.get("/contracts/KXZERO-26APR02")
    assert response.status_code == 200
    payload = response.json()
    assert payload["terminal_supported"] is False
    assert payload["terminal_reason"] == "No valid midpoint yet"


def test_contract_inside_safety_buffer_is_marked_terminal_unsupported(client, market_state) -> None:
    market_state["markets_by_ticker"]["KXSOON-26APR02"] = {
        "ticker": "KXSOON-26APR02",
        "series_ticker": "KXSOON",
        "title": "Resolves too soon",
        "yes_bid_dollars": 0.44,
        "yes_ask_dollars": 0.46,
        "last_price_dollars": 0.45,
        "volume": 1200.0,
        "open_interest": 320.0,
        "close_time": "2026-04-02T12:00:00Z",
        "status": "open",
    }

    response = client.get("/contracts/KXSOON-26APR02")
    assert response.status_code == 200
    payload = response.json()
    assert payload["terminal_supported"] is False
    assert payload["terminal_reason"] == "Resolves too soon for options"
