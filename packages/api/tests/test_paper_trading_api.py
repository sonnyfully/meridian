"""Paper-trading API tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from pm_options.data.history import HistoryStore
from pm_options.engine import OptionEngine
from pm_options.models import CatalystEvent

from pm_options_api.deps import ApiSettings
from pm_options_api.main import create_app
from pm_options_api.market_sources import build_demo_client

INITIAL_CASH = 10000.0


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


def _account_headers(account_id: str = "acct-1") -> dict[str, str]:
    return {"X-Paper-Account-Id": account_id}


def _first_call_order(client, ticker: str = "KXFEDDECISION-26MAY06") -> dict[str, object]:
    chain = client.get(f"/contracts/{ticker}/options").json()
    first = chain["calls"][0][0]
    return {
        "underlying_ticker": ticker,
        "option_type": first["option"]["option_type"],
        "strike": first["option"]["strike"],
        "expiry": first["option"]["expiry"],
        "side": "buy",
        "quantity": 2,
        "profile": "trading",
    }


def _first_call_quote(client, ticker: str = "KXFEDDECISION-26MAY06") -> dict[str, object]:
    return client.get(f"/contracts/{ticker}/options").json()["calls"][0][0]


def _first_call_limit_order(
    client,
    *,
    ticker: str = "KXFEDDECISION-26MAY06",
    price_offset: float = -0.01,
    quantity: int = 2,
    time_in_force: str = "gtc",
    expires_at: str | None = None,
) -> dict[str, object]:
    chain = client.get(f"/contracts/{ticker}/options").json()
    first = chain["calls"][0][0]
    return {
        "underlying_ticker": ticker,
        "option_type": first["option"]["option_type"],
        "strike": first["option"]["strike"],
        "expiry": first["option"]["expiry"],
        "side": "buy",
        "quantity": quantity,
        "profile": "trading",
        "order_type": "limit",
        "limit_price": round(max(0.01, min(1.0, first["ask"] + price_offset)), 3),
        "time_in_force": time_in_force,
        "expires_at": expires_at,
    }


def _first_call_limit_sell_order(
    client,
    *,
    ticker: str = "KXFEDDECISION-26MAY06",
    price_offset: float = 0.05,
    quantity: int = 2,
) -> dict[str, object]:
    first = _first_call_quote(client, ticker)
    return {
        "underlying_ticker": ticker,
        "option_type": first["option"]["option_type"],
        "strike": first["option"]["strike"],
        "expiry": first["option"]["expiry"],
        "side": "sell",
        "quantity": quantity,
        "profile": "trading",
        "order_type": "limit",
        "limit_price": round(max(0.01, min(1.0, first["ask"] + price_offset)), 3),
        "time_in_force": "gtc",
        "expires_at": None,
    }


def _book_path(order: dict[str, object]) -> str:
    return "/paper/book/{ticker}/{expiry}/{strike}/{option_type}".format(
        ticker=order["underlying_ticker"],
        expiry=quote(str(order["expiry"]), safe=""),
        strike=order["strike"],
        option_type=order["option_type"],
    )


def _force_chain_refresh(client, ticker: str, profile: str = "trading"):
    runtime = client.app.state.runtime
    runtime.market_service._forced_refresh_keys.add((ticker, profile))
    return runtime.market_service.run_coroutine_sync(runtime.market_service.get_chain(ticker, profile=profile))


class _RecordingAlertNotifier:
    def __init__(self) -> None:
        self.events = []

    async def notify(self, event) -> None:
        self.events.append(event)


def test_missing_account_header_rejects(client) -> None:
    response = client.get("/paper/portfolio")
    assert response.status_code == 400


def test_get_portfolio_auto_provisions_empty_account(client) -> None:
    response = client.get("/paper/portfolio", headers=_account_headers())
    assert response.status_code == 200
    payload = response.json()
    assert payload["account_id"] == "acct-1"
    assert payload["portfolio"]["positions"] == []
    assert payload["portfolio"]["cash"] == INITIAL_CASH
    assert payload["day_start_equity"] == INITIAL_CASH
    assert payload["daily_pnl"] == 0.0
    assert payload["available_to_trade"] == INITIAL_CASH


def test_get_paper_risk_empty_account_returns_zeroed_snapshot(client) -> None:
    response = client.get("/paper/risk", headers=_account_headers())
    assert response.status_code == 200
    payload = response.json()
    assert payload["account_id"] == "acct-1"
    assert payload["equity"] == INITIAL_CASH
    assert payload["capital_committed"] == 0.0
    assert payload["concentration_by_contract"] == []
    assert payload["concentration_by_category"] == []
    assert len(payload["scenarios"]) == 3
    assert all(scenario["pnl"] == 0.0 for scenario in payload["scenarios"])


def test_post_order_buy_path_fills_at_ask_and_persists(client) -> None:
    order = _first_call_order(client)
    chain = client.get(f"/contracts/{order['underlying_ticker']}/options").json()
    expected_ask = chain["calls"][0][0]["ask"]

    response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert response.status_code == 200
    payload = response.json()
    assert payload["fill_applied"] is True
    assert payload["order"]["status"] == "filled"
    assert payload["portfolio"]["positions"][0]["quantity"] == 2
    assert payload["portfolio"]["cash"] == INITIAL_CASH - (expected_ask * 2)

    persisted = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert persisted["portfolio"]["positions"][0]["quantity"] == 2


def test_range_bucket_order_buy_path_fills_and_persists(client, market_state) -> None:
    _install_range_bucket_markets(market_state)
    order = _first_call_order(client, ticker="KXCPIRANGE-26APR10-TARGET")
    chain = client.get("/contracts/KXCPIRANGE-26APR10-TARGET/options").json()
    expected_ask = chain["calls"][0][0]["ask"]

    response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert response.status_code == 200
    payload = response.json()
    assert payload["fill_applied"] is True
    assert payload["order"]["status"] == "filled"
    assert payload["portfolio"]["positions"][0]["option"]["underlying"]["market_family"] == "range_bucket"
    assert payload["portfolio"]["positions"][0]["quantity"] == 2
    assert payload["portfolio"]["cash"] == INITIAL_CASH - (expected_ask * 2)


def test_partition_bucket_order_buy_path_fills_and_persists(client, market_state) -> None:
    _install_partition_bucket_markets(market_state)
    order = _first_call_order(client, ticker="KXPRESNOMD-28-NEWSOM")
    chain = client.get("/contracts/KXPRESNOMD-28-NEWSOM/options").json()
    expected_ask = chain["calls"][0][0]["ask"]

    response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert response.status_code == 200
    payload = response.json()
    assert payload["fill_applied"] is True
    assert payload["order"]["status"] == "filled"
    assert payload["portfolio"]["positions"][0]["option"]["underlying"]["market_family"] == "partition_bucket"
    assert payload["portfolio"]["positions"][0]["quantity"] == 2
    assert payload["portfolio"]["cash"] == INITIAL_CASH - (expected_ask * 2)


def test_post_order_sell_updates_realized_pnl_and_persists(client) -> None:
    order = _first_call_order(client)
    buy_response = client.post("/paper/orders", json=order, headers=_account_headers())
    bought = buy_response.json()
    option = bought["portfolio"]["positions"][0]["option"]
    chain = client.get(f"/contracts/{order['underlying_ticker']}/options").json()
    matched = chain["calls"][0][0]

    sell_order = {
        "underlying_ticker": order["underlying_ticker"],
        "option_type": option["option_type"],
        "strike": option["strike"],
        "expiry": option["expiry"],
        "side": "sell",
        "quantity": 1,
        "profile": "trading",
    }
    sell_response = client.post("/paper/orders", json=sell_order, headers=_account_headers())
    assert sell_response.status_code == 200
    payload = sell_response.json()
    assert payload["portfolio"]["realized_pnl"] == (matched["bid"] - matched["ask"]) * 1


def test_full_close_order_removes_position_via_existing_order_endpoint(client) -> None:
    order = _first_call_order(client)
    buy_response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert buy_response.status_code == 200

    option = buy_response.json()["portfolio"]["positions"][0]["option"]
    close_order = {
        "underlying_ticker": order["underlying_ticker"],
        "option_type": option["option_type"],
        "strike": option["strike"],
        "expiry": option["expiry"],
        "side": "sell",
        "quantity": order["quantity"],
        "profile": "trading",
        "order_type": "market",
        "limit_price": None,
        "time_in_force": "gtc",
        "expires_at": None,
    }
    close_response = client.post("/paper/orders", json=close_order, headers=_account_headers())
    assert close_response.status_code == 200
    payload = close_response.json()
    assert payload["fill_applied"] is True
    assert payload["order"]["status"] == "filled"
    assert payload["portfolio"]["positions"] == []

    persisted = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert persisted["portfolio"]["positions"] == []


def test_post_roll_reopens_same_contract_family_in_new_expiry(client) -> None:
    order = _first_call_order(client)
    buy_response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert buy_response.status_code == 200

    chain = client.get(f"/contracts/{order['underlying_ticker']}/options").json()
    target_expiry = next(expiry for expiry in chain["expiries"] if expiry != order["expiry"])
    response = client.post(
        "/paper/rolls",
        json={
            "underlying_ticker": order["underlying_ticker"],
            "option_type": order["option_type"],
            "strike": order["strike"],
            "expiry": order["expiry"],
            "target_expiry": target_expiry,
            "quantity": order["quantity"],
            "profile": "trading",
            "order_type": "market",
        },
        headers=_account_headers(),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "completed"
    assert payload["close_result"]["order"]["roll_id"] == payload["roll_id"]
    assert payload["close_result"]["order"]["roll_leg"] == "close"
    assert payload["open_result"]["order"]["roll_id"] == payload["roll_id"]
    assert payload["open_result"]["order"]["roll_leg"] == "open"
    assert payload["open_result"]["order"]["expiry"] == target_expiry

    persisted = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert len(persisted["portfolio"]["positions"]) == 1
    assert persisted["portfolio"]["positions"][0]["option"]["expiry"] == target_expiry


def test_post_roll_returns_partial_when_reopen_leg_fails_after_close(client, monkeypatch) -> None:
    base_order = _first_call_order(client)
    buy_response = client.post("/paper/orders", json=base_order, headers=_account_headers())
    assert buy_response.status_code == 200

    chain = client.get(f"/contracts/{base_order['underlying_ticker']}/options").json()
    target_expiry = next(expiry for expiry in chain["expiries"] if expiry != base_order["expiry"])
    runtime = client.app.state.runtime
    original_submit = runtime.order_service._submit_order_internal

    from pm_options_api.order_service import OrderLifecycleError

    async def injected_submit(account_id, request, *, roll_id=None, roll_leg=None):
        if roll_leg == "open":
            raise OrderLifecycleError(409, "Synthetic reopen failure")
        return await original_submit(account_id, request, roll_id=roll_id, roll_leg=roll_leg)

    monkeypatch.setattr(runtime.order_service, "_submit_order_internal", injected_submit)

    response = client.post(
        "/paper/rolls",
        json={
            "underlying_ticker": base_order["underlying_ticker"],
            "option_type": base_order["option_type"],
            "strike": base_order["strike"],
            "expiry": base_order["expiry"],
            "target_expiry": target_expiry,
            "quantity": base_order["quantity"],
            "profile": "trading",
            "order_type": "market",
        },
        headers=_account_headers(),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "partial"
    assert payload["close_result"]["order"]["status"] == "filled"
    assert payload["open_result"] is None

    persisted = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert persisted["portfolio"]["positions"] == []


def test_post_roll_rejects_unavailable_target_expiry_before_any_fill(client) -> None:
    order = _first_call_order(client)
    buy_response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert buy_response.status_code == 200

    response = client.post(
        "/paper/rolls",
        json={
            "underlying_ticker": order["underlying_ticker"],
            "option_type": order["option_type"],
            "strike": order["strike"],
            "expiry": order["expiry"],
            "target_expiry": "2027-01-01T20:00:00Z",
            "quantity": order["quantity"],
            "profile": "trading",
            "order_type": "market",
        },
        headers=_account_headers(),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "rejected"
    assert payload["close_result"] is None

    persisted = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert persisted["portfolio"]["positions"][0]["quantity"] == order["quantity"]


def test_post_strategy_roll_reopens_with_explicit_close_and_open_legs(client) -> None:
    order = _first_call_order(client)
    buy_response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert buy_response.status_code == 200

    chain = client.get(f"/contracts/{order['underlying_ticker']}/options").json()
    target_expiry = next(expiry for expiry in chain["expiries"] if expiry != order["expiry"])
    target_strike = next(strike for strike in chain["strikes"] if strike != order["strike"])

    response = client.post(
        "/paper/rolls",
        json={
            "mode": "strategy",
            "underlying_ticker": order["underlying_ticker"],
            "profile": "trading",
            "order_type": "market",
            "close_legs": [
                {
                    "option_type": order["option_type"],
                    "strike": order["strike"],
                    "expiry": order["expiry"],
                    "quantity": order["quantity"],
                }
            ],
            "open_legs": [
                {
                    "option_type": order["option_type"],
                    "strike": target_strike,
                    "expiry": target_expiry,
                    "quantity": order["quantity"],
                }
            ],
        },
        headers=_account_headers(),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "completed"
    assert len(payload["leg_results"]) == 2
    assert payload["leg_results"][0]["phase"] == "close"
    assert payload["leg_results"][1]["phase"] == "open"
    assert payload["open_result"]["order"]["strike"] == target_strike
    assert payload["open_result"]["order"]["expiry"] == target_expiry

    persisted = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert len(persisted["portfolio"]["positions"]) == 1
    assert persisted["portfolio"]["positions"][0]["option"]["strike"] == target_strike
    assert persisted["portfolio"]["positions"][0]["option"]["expiry"] == target_expiry


def test_rejected_order_returns_409_and_does_not_persist(client) -> None:
    order = _first_call_order(client)
    order["quantity"] = 600
    response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert response.status_code == 409
    payload = response.json()
    assert payload["fill_applied"] is False
    persisted = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert persisted["portfolio"]["positions"] == []


def test_day_rollover_updates_day_start_and_persists(client, mutable_clock) -> None:
    order = _first_call_order(client)
    client.post("/paper/orders", json=order, headers=_account_headers())

    mutable_clock.current = mutable_clock.current + timedelta(days=1)
    response = client.get("/paper/portfolio", headers=_account_headers())
    assert response.status_code == 200
    payload = response.json()
    assert payload["day_start_equity"] == payload["portfolio"]["cash"] + payload["portfolio"]["unrealized_pnl"]
    assert payload["daily_pnl"] == 0.0


def test_persistence_survives_app_restart(app_factory) -> None:
    with TestClient(app_factory()) as first_client:
        order = _first_call_order(first_client)
        first_client.post("/paper/orders", json=order, headers=_account_headers("acct-persist"))

    with TestClient(app_factory()) as second_client:
        response = second_client.get("/paper/portfolio", headers=_account_headers("acct-persist"))
        assert response.status_code == 200
        assert response.json()["portfolio"]["positions"]


def test_limit_order_resting_path_reserves_cash_and_lists_working_order(client) -> None:
    order = _first_call_limit_order(client, price_offset=-0.02, quantity=4)
    response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert response.status_code == 200
    payload = response.json()
    assert payload["fill_applied"] is False
    assert payload["order"]["status"] == "working"
    assert payload["portfolio"]["cash"] == INITIAL_CASH

    orders = client.get("/paper/orders", headers=_account_headers()).json()
    assert len(orders["working_orders"]) == 1
    assert orders["working_orders"][0]["order_id"] == payload["order"]["order_id"]
    assert orders["reserved_order_cash"] == order["limit_price"] * order["quantity"]
    assert orders["available_to_trade"] == INITIAL_CASH - (order["limit_price"] * order["quantity"])

    portfolio = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert portfolio["reserved_order_cash"] == orders["reserved_order_cash"]
    assert portfolio["available_to_trade"] == orders["available_to_trade"]


def test_marketable_limit_order_fills_immediately_at_limit_price(client) -> None:
    base = _first_call_order(client)
    chain = client.get(f"/contracts/{base['underlying_ticker']}/options").json()
    first = chain["calls"][0][0]
    order = {
        **base,
        "order_type": "limit",
        "limit_price": round(first["ask"] + 0.02, 3),
        "time_in_force": "gtc",
        "expires_at": None,
    }

    response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert response.status_code == 200
    payload = response.json()
    assert payload["fill_applied"] is True
    assert payload["order"]["status"] == "filled"
    assert payload["portfolio"]["cash"] == INITIAL_CASH - (order["limit_price"] * order["quantity"])


def test_modify_and_cancel_working_order_updates_state_and_releases_hold(client) -> None:
    order = _first_call_limit_order(client, price_offset=-0.02, quantity=3)
    created = client.post("/paper/orders", json=order, headers=_account_headers()).json()
    order_id = created["order"]["order_id"]

    patch = {
        "limit_price": round(order["limit_price"] - 0.01, 3),
        "quantity": 2,
        "time_in_force": "gtd",
        "expires_at": "2026-04-02T16:00:00Z",
    }
    patch_response = client.patch(f"/paper/orders/{order_id}", json=patch, headers=_account_headers())
    assert patch_response.status_code == 200
    patched = patch_response.json()
    assert patched["order"]["status"] == "working"
    assert patched["order"]["limit_price"] == patch["limit_price"]
    assert patched["order"]["quantity"] == patch["quantity"]
    assert patched["order"]["time_in_force"] == "gtd"
    assert patched["order"]["expires_at"] == patch["expires_at"]

    cancel_response = client.delete(f"/paper/orders/{order_id}", headers=_account_headers())
    assert cancel_response.status_code == 200
    canceled = cancel_response.json()
    assert canceled["order"]["status"] == "canceled"

    orders = client.get("/paper/orders", headers=_account_headers()).json()
    assert orders["working_orders"] == []
    assert orders["available_to_trade"] == INITIAL_CASH
    assert orders["recent_orders"][0]["status"] == "canceled"


def test_second_working_order_rejected_when_holds_exceed_available_capital(client) -> None:
    first = _first_call_limit_order(client, price_offset=-0.02, quantity=20000)
    first_response = client.post("/paper/orders", json=first, headers=_account_headers())
    assert first_response.status_code == 200
    assert first_response.json()["order"]["status"] == "working"

    second = _first_call_limit_order(client, price_offset=-0.02, quantity=30000)
    second_response = client.post("/paper/orders", json=second, headers=_account_headers())
    assert second_response.status_code == 409
    payload = second_response.json()
    assert payload["order"]["status"] == "rejected"
    assert payload["order"]["status_reason"] == "Insufficient available capital for working order hold"


def test_gtd_order_expires_after_time_passes(client, mutable_clock) -> None:
    order = _first_call_limit_order(
        client,
        price_offset=-0.02,
        quantity=2,
        time_in_force="gtd",
        expires_at="2026-04-01T17:00:00Z",
    )
    created = client.post("/paper/orders", json=order, headers=_account_headers()).json()
    order_id = created["order"]["order_id"]
    mutable_clock.current = datetime(2026, 4, 1, 18, tzinfo=timezone.utc)

    runtime = client.app.state.runtime
    chain = runtime.market_service.run_coroutine_sync(
        runtime.market_service.get_chain(order["underlying_ticker"], profile="trading")
    )
    runtime.market_service.run_coroutine_sync(runtime.order_service.handle_refreshed_chain(chain))

    orders = client.get("/paper/orders", headers=_account_headers()).json()
    assert orders["working_orders"] == []
    matching = [candidate for candidate in orders["recent_orders"] if candidate["order_id"] == order_id]
    assert matching[0]["status"] == "expired"


def test_working_limit_buy_fills_when_refreshed_chain_crosses_limit(client, market_state) -> None:
    order = _first_call_limit_order(client, price_offset=-0.01, quantity=2)
    created = client.post("/paper/orders", json=order, headers=_account_headers()).json()
    assert created["order"]["status"] == "working"

    market = market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]
    market["last_price_dollars"] = 0.40
    market["yes_bid_dollars"] = 0.39
    market["yes_ask_dollars"] = 0.41
    market_state["markets_by_series"]["KXFEDDECISION"][0] = market

    runtime = client.app.state.runtime
    runtime.market_service.run_coroutine_sync(
        runtime.market_service.get_chain(order["underlying_ticker"], profile="trading")
    )

    orders = client.get("/paper/orders", headers=_account_headers()).json()
    assert orders["working_orders"] == []
    assert orders["recent_orders"][0]["status"] == "filled"

    portfolio = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert portfolio["portfolio"]["positions"][0]["quantity"] == 2


def test_crossing_limit_order_matches_resting_participant_liquidity(client) -> None:
    maker_order = _first_call_limit_sell_order(client, quantity=2)
    maker_response = client.post("/paper/orders", json=maker_order, headers=_account_headers("maker"))
    assert maker_response.status_code == 200
    assert maker_response.json()["order"]["status"] == "working"

    taker_order = {
        **maker_order,
        "side": "buy",
    }
    taker_response = client.post("/paper/orders", json=taker_order, headers=_account_headers("taker"))
    assert taker_response.status_code == 200
    taker_payload = taker_response.json()
    assert taker_payload["order"]["status"] == "filled"
    assert taker_payload["portfolio"]["cash"] == INITIAL_CASH - (maker_order["limit_price"] * maker_order["quantity"])

    maker_orders = client.get("/paper/orders", headers=_account_headers("maker")).json()
    assert maker_orders["working_orders"] == []
    assert maker_orders["recent_orders"][0]["status"] == "filled"

    maker_portfolio = client.get("/paper/portfolio", headers=_account_headers("maker")).json()
    assert maker_portfolio["portfolio"]["cash"] == INITIAL_CASH + (maker_order["limit_price"] * maker_order["quantity"])


def test_market_order_consumes_resting_participant_before_model_backstop(client) -> None:
    maker_order = _first_call_limit_sell_order(client, quantity=1)
    maker_response = client.post("/paper/orders", json=maker_order, headers=_account_headers("maker"))
    assert maker_response.status_code == 200

    first = _first_call_quote(client)
    taker_order = {
        "underlying_ticker": maker_order["underlying_ticker"],
        "option_type": maker_order["option_type"],
        "strike": maker_order["strike"],
        "expiry": maker_order["expiry"],
        "side": "buy",
        "quantity": 2,
        "profile": "trading",
        "order_type": "market",
        "time_in_force": "gtc",
        "expires_at": None,
    }
    taker_response = client.post("/paper/orders", json=taker_order, headers=_account_headers("taker"))
    assert taker_response.status_code == 200
    taker_payload = taker_response.json()
    assert taker_payload["order"]["status"] == "filled"
    expected_cash = INITIAL_CASH - maker_order["limit_price"] - first["ask"]
    assert taker_payload["portfolio"]["cash"] == expected_cash

    maker_portfolio = client.get("/paper/portfolio", headers=_account_headers("maker")).json()
    assert maker_portfolio["portfolio"]["cash"] == INITIAL_CASH + maker_order["limit_price"]


def test_book_endpoint_returns_aggregated_depth(client) -> None:
    order_one = _first_call_limit_order(client, price_offset=-0.02, quantity=2)
    order_two = {**order_one, "quantity": 3}
    ask_order = _first_call_limit_sell_order(client, quantity=1)

    assert client.post("/paper/orders", json=order_one, headers=_account_headers("acct-a")).status_code == 200
    assert client.post("/paper/orders", json=order_two, headers=_account_headers("acct-b")).status_code == 200
    assert client.post("/paper/orders", json=ask_order, headers=_account_headers("acct-c")).status_code == 200

    response = client.get(_book_path(order_one))
    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "continuous"
    assert payload["bids"][0]["price"] == order_one["limit_price"]
    assert payload["bids"][0]["quantity"] == order_one["quantity"] + order_two["quantity"]
    assert payload["bids"][0]["order_count"] == 2
    assert payload["asks"][0]["price"] == ask_order["limit_price"]
    assert payload["asks"][0]["quantity"] == ask_order["quantity"]


def test_batch_mode_orders_rest_then_clear_in_auction(client, monkeypatch) -> None:
    from pm_options_api import order_service as order_service_module

    def fake_get_risk_config_value(*keys: str, default):
        if keys == ("matching", "default_mode"):
            return "batch"
        if keys == ("matching", "batch_underlyings"):
            return []
        if keys == ("matching", "batch_series"):
            return []
        if keys == ("matching", "batch_auction_interval_minutes"):
            return 15
        if keys == ("matching", "batch_auction_catalyst_interval_minutes"):
            return 5
        return default

    monkeypatch.setattr(order_service_module, "get_risk_config_value", fake_get_risk_config_value)

    maker_order = _first_call_limit_sell_order(client, quantity=2)
    taker_order = {**maker_order, "side": "buy"}
    maker_response = client.post("/paper/orders", json=maker_order, headers=_account_headers("batch-maker"))
    taker_response = client.post("/paper/orders", json=taker_order, headers=_account_headers("batch-taker"))
    assert maker_response.status_code == 200
    assert taker_response.status_code == 200
    assert maker_response.json()["order"]["status"] == "working"
    assert taker_response.json()["order"]["status"] == "working"

    before_clear = client.get(_book_path(maker_order)).json()
    assert before_clear["mode"] == "batch"
    assert before_clear["indicative_clearing_price"] == maker_order["limit_price"]
    assert before_clear["indicative_matched_quantity"] == maker_order["quantity"]

    runtime = client.app.state.runtime
    runtime.market_service.run_coroutine_sync(runtime.order_service.process_scheduled_matching())

    maker_orders = client.get("/paper/orders", headers=_account_headers("batch-maker")).json()
    taker_orders = client.get("/paper/orders", headers=_account_headers("batch-taker")).json()
    assert maker_orders["working_orders"] == []
    assert taker_orders["working_orders"] == []
    assert maker_orders["recent_orders"][0]["status"] == "filled"
    assert taker_orders["recent_orders"][0]["status"] == "filled"


def test_demo_simulation_reprices_portfolio_marks(tmp_path) -> None:
    def fixed_now() -> datetime:
        return datetime(2026, 4, 4, 16, tzinfo=timezone.utc)

    demo_client = build_demo_client(fixed_now, random_seed=19)
    engine = OptionEngine(
        kalshi_client=demo_client,
        history_store=HistoryStore(root_dir=tmp_path / "historical"),
        now_fn=fixed_now,
    )
    settings = ApiSettings(
        cors_origins=("http://localhost:3000",),
        paper_db_path=tmp_path / "paper.sqlite3",
        history_root=tmp_path / "historical",
        kalshi_base_url="https://example.test",
        kalshi_ws_url="wss://example.test/ws",
        kalshi_api_key_id=None,
        kalshi_private_key_path=None,
        poll_interval_seconds=60.0,
        market_source_mode="demo",
    )
    app = create_app(settings=settings, engine=engine)

    with TestClient(app) as client:
        ticker = client.get("/contracts").json()[0]["ticker"]
        order = _first_call_order(client, ticker=ticker)
        response = client.post("/paper/orders", json=order, headers=_account_headers())
        assert response.status_code == 200

        before = client.get("/paper/portfolio", headers=_account_headers()).json()
        demo_client.get_simulation_state(ticker).base_sigma_x = 60.0
        runtime = client.app.state.runtime
        after = before
        for _ in range(12):
            runtime.market_service.run_coroutine_sync(runtime.market_service.run_simulation_step())
            after = client.get("/paper/portfolio", headers=_account_headers()).json()
            if after["portfolio"]["unrealized_pnl"] != before["portfolio"]["unrealized_pnl"]:
                break

        assert after["portfolio"]["positions"][0]["mark_price"] != before["portfolio"]["positions"][0]["mark_price"]
        assert after["portfolio"]["unrealized_pnl"] != before["portfolio"]["unrealized_pnl"]


def test_portfolio_position_attribution_tracks_mark_to_market_changes(client, market_state) -> None:
    order = _first_call_order(client)
    response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert response.status_code == 200

    before = client.get("/paper/portfolio", headers=_account_headers()).json()
    ticker = str(order["underlying_ticker"])
    market = market_state["markets_by_ticker"][ticker]
    market["last_price_dollars"] = 0.55
    market["yes_bid_dollars"] = 0.54
    market["yes_ask_dollars"] = 0.56
    market_state["markets_by_series"]["KXFEDDECISION"][0] = market

    _force_chain_refresh(client, ticker, profile="dashboard")

    after = client.get("/paper/portfolio", headers=_account_headers()).json()
    position = after["portfolio"]["positions"][0]
    attribution = position["attribution"]
    total_attribution = (
        attribution["delta_pnl"]
        + attribution["theta_pnl"]
        + attribution["vega_pnl"]
        + attribution["residual_pnl"]
    )

    assert attribution["attributed_through"] is not None
    assert total_attribution == pytest.approx(after["portfolio"]["unrealized_pnl"], abs=1e-6)
    assert total_attribution != pytest.approx(before["portfolio"]["unrealized_pnl"])


def test_get_paper_risk_reports_limit_usage_concentration_and_stable_scenarios(client) -> None:
    order = _first_call_order(client)
    buy_response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert buy_response.status_code == 200

    portfolio = client.get("/paper/portfolio", headers=_account_headers()).json()
    first_risk = client.get("/paper/risk", headers=_account_headers())
    second_risk = client.get("/paper/risk", headers=_account_headers())
    assert first_risk.status_code == 200
    assert second_risk.status_code == 200

    first_payload = first_risk.json()
    second_payload = second_risk.json()

    assert first_payload["aggregate_delta"] == portfolio["portfolio"]["aggregate_delta"]
    assert first_payload["aggregate_gamma"] == portfolio["portfolio"]["aggregate_gamma"]
    assert first_payload["aggregate_vega"] == portfolio["portfolio"]["aggregate_vega"]
    assert first_payload["aggregate_theta"] == portfolio["portfolio"]["aggregate_theta"]
    assert first_payload["concentration_by_contract"][0]["value"] == 1.0
    assert first_payload["concentration_by_category"][0]["value"] == 1.0

    limit_usage = {entry["key"]: entry for entry in first_payload["limit_usage"]}
    assert limit_usage["portfolio_delta"]["current"] == abs(portfolio["portfolio"]["aggregate_delta"])
    assert limit_usage["single_contract_concentration"]["current"] == 1.0
    assert limit_usage["single_category_concentration"]["current"] == 1.0

    assert [scenario["key"] for scenario in first_payload["scenarios"]] == [
        "up_ten_cents",
        "down_ten_cents",
        "plus_two_sigma_logit",
    ]
    assert first_payload["scenarios"] == second_payload["scenarios"]


def test_post_paper_risk_what_if_matches_baseline_for_live_mid_and_does_not_mutate_history(client) -> None:
    order = _first_call_order(client)
    buy_response = client.post("/paper/orders", json=order, headers=_account_headers())
    assert buy_response.status_code == 200

    ticker = str(order["underlying_ticker"])
    client.get(f"/contracts/{ticker}/options", params={"profile": "dashboard"})
    runtime = client.app.state.runtime
    history_before = runtime.engine.history_store.load_market_analytics_history(ticker)

    live_mid = client.get(f"/contracts/{ticker}").json()["current_price"]
    response = client.post(
        "/paper/risk/what-if",
        json={"ticker": ticker, "shocked_mid": live_mid},
        headers=_account_headers(),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["baseline"]["equity"] == payload["projected"]["equity"]
    assert payload["changes"]["equity"] == 0.0
    assert payload["changes"]["aggregate_delta"] == 0.0
    assert payload["changes"]["breached_limit_keys"] == [
        entry["key"] for entry in payload["baseline"]["limit_usage"] if entry["breached"]
    ]

    history_after = runtime.engine.history_store.load_market_analytics_history(ticker)
    assert len(history_after) == len(history_before)

    portfolio = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert portfolio["portfolio"]["positions"][0]["quantity"] == order["quantity"]


def test_post_paper_risk_what_if_projects_underlying_shock_without_mutating_portfolio(client) -> None:
    order = _first_call_order(client, "KXFEDDECISION-26MAY06")
    assert client.post("/paper/orders", json=order, headers=_account_headers()).status_code == 200

    persisted_before = client.get("/paper/portfolio", headers=_account_headers()).json()
    response = client.post(
        "/paper/risk/what-if",
        json={"ticker": "KXFEDDECISION-26MAY06", "shocked_mid": 0.85},
        headers=_account_headers(),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["projected"]["equity"] != payload["baseline"]["equity"]
    assert payload["changes"]["unrealized_pnl"] != 0.0

    persisted_after = client.get("/paper/portfolio", headers=_account_headers()).json()
    assert persisted_after["portfolio"]["positions"] == persisted_before["portfolio"]["positions"]


def test_alert_crud_round_trip(client) -> None:
    create_response = client.post(
        "/paper/alerts",
        json={
            "enabled": True,
            "type": "price_cross",
            "ticker": "KXFEDDECISION-26MAY06",
            "settings": {"direction": "above", "target_price": 0.52},
            "cooldown_seconds": 120,
        },
        headers=_account_headers(),
    )
    assert create_response.status_code == 200
    created = create_response.json()
    assert created["type"] == "price_cross"

    listed = client.get("/paper/alerts", headers=_account_headers()).json()
    assert len(listed["alerts"]) == 1
    assert listed["alerts"][0]["id"] == created["id"]

    patch_response = client.patch(
        f"/paper/alerts/{created['id']}",
        json={"enabled": False, "cooldown_seconds": 300},
        headers=_account_headers(),
    )
    assert patch_response.status_code == 200
    patched = patch_response.json()
    assert patched["enabled"] is False
    assert patched["cooldown_seconds"] == 300

    delete_response = client.delete(f"/paper/alerts/{created['id']}", headers=_account_headers())
    assert delete_response.status_code == 200
    deleted = delete_response.json()
    assert deleted["id"] == created["id"]
    assert client.get("/paper/alerts", headers=_account_headers()).json()["alerts"] == []


def test_push_subscription_crud_round_trip(client) -> None:
    create_response = client.post(
        "/paper/alerts/push-subscriptions",
        json={
            "endpoint": "local://meridian-alert-worker/test-subscription",
            "key_p256dh": "p256dh-test",
            "key_auth": "auth-test",
            "enabled": True,
        },
        headers=_account_headers(),
    )
    assert create_response.status_code == 200
    created = create_response.json()
    assert created["endpoint"] == "local://meridian-alert-worker/test-subscription"

    listed = client.get("/paper/alerts/push-subscriptions", headers=_account_headers()).json()
    assert len(listed["subscriptions"]) == 1
    assert listed["subscriptions"][0]["subscription_id"] == created["subscription_id"]

    delete_response = client.delete(
        f"/paper/alerts/push-subscriptions/{created['subscription_id']}",
        headers=_account_headers(),
    )
    assert delete_response.status_code == 200
    assert delete_response.json()["subscription_id"] == created["subscription_id"]
    assert client.get("/paper/alerts/push-subscriptions", headers=_account_headers()).json()["subscriptions"] == []


def test_price_cross_alert_fires_once_per_crossing_and_lists_recent_events(client, market_state) -> None:
    notifier = _RecordingAlertNotifier()
    client.app.state.runtime.order_service._alert_notifiers = (notifier,)
    create_response = client.post(
        "/paper/alerts",
        json={
            "enabled": True,
            "type": "price_cross",
            "ticker": "KXFEDDECISION-26MAY06",
            "settings": {"direction": "above", "target_price": 0.46},
            "cooldown_seconds": 300,
        },
        headers=_account_headers(),
    )
    assert create_response.status_code == 200

    market = market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]
    market["last_price_dollars"] = 0.47
    market["yes_bid_dollars"] = 0.46
    market["yes_ask_dollars"] = 0.48
    market_state["markets_by_series"]["KXFEDDECISION"][0] = market

    _force_chain_refresh(client, "KXFEDDECISION-26MAY06")

    events = client.get("/paper/alerts/events", headers=_account_headers()).json()["events"]
    assert len(events) == 1
    assert events[0]["title"] == "KXFEDDECISION-26MAY06 crossed above"
    assert len(notifier.events) == 1
    assert notifier.events[0].title == "KXFEDDECISION-26MAY06 crossed above"


def test_risk_and_catalyst_alerts_trigger_from_runtime_refresh(client, mutable_clock, market_state) -> None:
    notifier = _RecordingAlertNotifier()
    client.app.state.runtime.order_service._alert_notifiers = (notifier,)
    order = _first_call_order(client)
    assert client.post("/paper/orders", json=order, headers=_account_headers()).status_code == 200

    risk_response = client.get("/paper/risk", headers=_account_headers()).json()
    risk_delta_utilization = next(
        entry["utilization"] for entry in risk_response["limit_usage"] if entry["key"] == "portfolio_delta"
    )
    assert client.post(
        "/paper/alerts",
        json={
            "enabled": True,
            "type": "risk_utilization",
            "settings": {"limit_key": "portfolio_delta", "threshold": max(risk_delta_utilization - 0.01, 0.0)},
            "cooldown_seconds": 300,
        },
        headers=_account_headers(),
    ).status_code == 200

    runtime = client.app.state.runtime
    synthetic_event_time = mutable_clock.current + timedelta(minutes=5)
    runtime.engine.get_events_for_contract = lambda contract, current_time=None: [
        CatalystEvent(
            name="Synthetic CPI Window",
            event_time=synthetic_event_time,
            category=contract.category,
            expected_vol_impact=0.2,
            kernel_bandwidth=1.0,
            status="upcoming",
            fired_at=None,
        )
    ]
    assert client.post(
        "/paper/alerts",
        json={
            "enabled": True,
            "type": "catalyst_approaching",
            "ticker": "KXFEDDECISION-26MAY06",
            "settings": {"lead_minutes": 10},
            "cooldown_seconds": 300,
        },
        headers=_account_headers(),
    ).status_code == 200

    market = market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]
    market["last_price_dollars"] = 0.48
    market["yes_bid_dollars"] = 0.47
    market["yes_ask_dollars"] = 0.49
    market_state["markets_by_series"]["KXFEDDECISION"][0] = market

    chain = _force_chain_refresh(client, "KXFEDDECISION-26MAY06")
    chain_with_event = chain.model_copy(
        update={
            "events_in_range": [
                CatalystEvent(
                    name="Synthetic CPI Window",
                    event_time=synthetic_event_time,
                    category=chain.underlying.category,
                    expected_vol_impact=0.2,
                    kernel_bandwidth=1.0,
                    status="upcoming",
                    fired_at=None,
                )
            ]
        }
    )
    runtime.market_service.run_coroutine_sync(runtime.order_service._evaluate_alerts_for_chain(chain_with_event))

    alert_events = client.get("/paper/alerts/events", headers=_account_headers()).json()["events"]
    titles = [event["title"] for event in alert_events]
    assert any("utilization crossed" in title for title in titles)
    assert any("approaching" in title for title in titles)
    notifier_titles = [event.title for event in notifier.events]
    assert any("utilization crossed" in title for title in notifier_titles)
    assert any("approaching" in title for title in notifier_titles)


def test_replay_session_orders_fill_from_stored_history_without_mutating_live_account(
    client,
    market_state,
    mutable_clock,
) -> None:
    ticker = "KXFEDDECISION-26MAY06"
    first_chain = client.get(f"/contracts/{ticker}/options").json()

    market = market_state["markets_by_ticker"][ticker]
    market["last_price_dollars"] = 0.62
    market["yes_bid_dollars"] = 0.61
    market["yes_ask_dollars"] = 0.63
    market_state["markets_by_series"]["KXFEDDECISION"][0] = market
    mutable_clock.current = mutable_clock.current + timedelta(minutes=30)

    second_chain = client.get(f"/contracts/{ticker}/options").json()
    first_quotes = {
        (quote["option"]["expiry"], quote["option"]["strike"], quote["option"]["option_type"]): quote
        for row in first_chain["calls"] + first_chain["puts"]
        for quote in row
    }
    second_quotes = {
        (quote["option"]["expiry"], quote["option"]["strike"], quote["option"]["option_type"]): quote
        for row in second_chain["calls"] + second_chain["puts"]
        for quote in row
    }
    shared_key = next(
        key
        for key, quote in first_quotes.items()
        if key in second_quotes and second_quotes[key]["bid"] > quote["bid"]
    )
    first_quote = first_quotes[shared_key]
    second_quote = second_quotes[shared_key]

    create_response = client.post("/paper/replay/sessions", json={"ticker": ticker, "range": "1d"})
    assert create_response.status_code == 200
    session = create_response.json()
    assert session["portfolio"]["positions"] == []

    limit_price = round((first_quote["bid"] + second_quote["bid"]) / 2, 3)
    order_response = client.post(
        f"/paper/replay/sessions/{session['session_id']}/orders",
        json={
            "ticker": ticker,
            "option_type": first_quote["option"]["option_type"],
            "strike": first_quote["option"]["strike"],
            "expiry": first_quote["option"]["expiry"],
            "side": "sell",
            "quantity": 1,
            "order_type": "limit",
            "limit_price": limit_price,
        },
    )
    assert order_response.status_code == 200
    order_payload = order_response.json()
    assert order_payload["order"]["status"] == "working"
    assert order_payload["fill"] is None
    assert client.get("/paper/portfolio", headers=_account_headers()).json()["portfolio"]["positions"] == []

    seek_response = client.post(
        f"/paper/replay/sessions/{session['session_id']}/seek",
        json={"cursor_time": session["window_end"]},
    )
    assert seek_response.status_code == 200
    updated = seek_response.json()
    assert updated["working_orders"] == []
    assert updated["recent_orders"][0]["status"] == "filled"
    assert updated["portfolio"]["positions"]
    assert client.get("/paper/portfolio", headers=_account_headers()).json()["portfolio"]["positions"] == []

    delete_response = client.delete(f"/paper/replay/sessions/{session['session_id']}")
    assert delete_response.status_code == 200
    missing_response = client.get(f"/paper/replay/sessions/{session['session_id']}")
    assert missing_response.status_code == 404
