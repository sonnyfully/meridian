"""WebSocket stream tests."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from pm_options.data.history import HistoryStore
from pm_options.engine import OptionEngine

from pm_options_api.deps import ApiSettings
from pm_options_api.main import create_app
from pm_options_api.market_sources import build_demo_client


def _fixed_now() -> datetime:
    return datetime(2026, 4, 4, 16, tzinfo=timezone.utc)


class _FailingAlertNotifier:
    async def notify(self, event) -> None:
        del event
        raise RuntimeError("telegram offline")


def _first_call_limit_order(client, ticker: str = "KXFEDDECISION-26MAY06") -> dict[str, object]:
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
        "order_type": "limit",
        "limit_price": round(first["ask"] - 0.02, 3),
        "time_in_force": "gtc",
        "expires_at": None,
    }


def _first_call_limit_sell_order(client, ticker: str = "KXFEDDECISION-26MAY06") -> dict[str, object]:
    chain = client.get(f"/contracts/{ticker}/options").json()
    first = chain["calls"][0][0]
    return {
        "underlying_ticker": ticker,
        "option_type": first["option"]["option_type"],
        "strike": first["option"]["strike"],
        "expiry": first["option"]["expiry"],
        "side": "sell",
        "quantity": 2,
        "profile": "trading",
        "order_type": "limit",
        "limit_price": round(first["ask"] + 0.05, 3),
        "time_in_force": "gtc",
        "expires_at": None,
    }


def test_websocket_initial_connection_receives_snapshot(client) -> None:
    with client.websocket_connect("/ws/price-stream?ticker=KXFEDDECISION-26MAY06&profile=trading") as websocket:
        message = websocket.receive_json()
        assert message["type"] == "snapshot"
        assert message["ticker"] == "KXFEDDECISION-26MAY06"
        assert message["chain"]["underlying"]["ticker"] == "KXFEDDECISION-26MAY06"


def test_websocket_receives_updated_snapshot_after_refresh(client, market_state) -> None:
    runtime = client.app.state.runtime
    with client.websocket_connect("/ws/price-stream?ticker=KXFEDDECISION-26MAY06&profile=trading") as websocket:
        first = websocket.receive_json()
        assert first["chain"]["underlying"]["current_price"] == 0.45

        market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]["last_price_dollars"] = 0.47
        market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]["yes_bid_dollars"] = 0.46
        market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]["yes_ask_dollars"] = 0.48
        market_state["markets_by_series"]["KXFEDDECISION"][0] = market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]

        updated_chain = runtime.market_service.run_coroutine_sync(
            runtime.market_service.get_chain("KXFEDDECISION-26MAY06", profile="trading")
        )
        assert updated_chain.underlying.current_price == 0.47
        runtime.market_service.run_coroutine_sync(
            runtime.market_service.stream_hub.broadcast_snapshot(
                ("KXFEDDECISION-26MAY06", "trading"),
                updated_chain,
            )
        )
        second = websocket.receive_json()
        assert second["type"] == "snapshot"
        assert second["chain"]["underlying"]["current_price"] == 0.47


def test_invalid_websocket_request_returns_error_and_closes(client) -> None:
    with client.websocket_connect("/ws/price-stream?ticker=&profile=bad") as websocket:
        message = websocket.receive_json()
        assert message["type"] == "error"


def test_websocket_receives_snapshot_from_demo_simulation_step(tmp_path) -> None:
    demo_client = build_demo_client(_fixed_now, random_seed=13)
    engine = OptionEngine(
        kalshi_client=demo_client,
        history_store=HistoryStore(root_dir=tmp_path / "historical"),
        now_fn=_fixed_now,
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
        runtime = client.app.state.runtime
        demo_client.get_simulation_state(ticker).base_sigma_x = 60.0

        with client.websocket_connect(f"/ws/price-stream?ticker={ticker}&profile=trading") as websocket:
            first = websocket.receive_json()
            runtime.market_service.run_coroutine_sync(runtime.market_service.run_simulation_step())
            second = websocket.receive_json()

        assert first["type"] == "snapshot"
        assert second["type"] == "snapshot"
        assert second["chain"]["underlying"]["current_price"] != first["chain"]["underlying"]["current_price"]


def test_paper_events_websocket_receives_order_lifecycle_updates(client) -> None:
    order = _first_call_limit_order(client)
    with client.websocket_connect("/ws/paper-events?account_id=acct-1") as websocket:
        connected = websocket.receive_json()
        assert connected["type"] == "connected"
        response = client.post("/paper/orders", json=order, headers={"X-Paper-Account-Id": "acct-1"})
        assert response.status_code == 200

        accepted = websocket.receive_json()
        working = websocket.receive_json()
        assert accepted["type"] == "order_accepted"
        assert working["type"] == "order_working"

        order_id = response.json()["order"]["order_id"]
        cancel_response = client.delete(f"/paper/orders/{order_id}", headers={"X-Paper-Account-Id": "acct-1"})
        assert cancel_response.status_code == 200

        canceled = websocket.receive_json()
        assert canceled["type"] == "order_canceled"


def test_paper_events_websocket_emits_maker_and_taker_fill_roles(client) -> None:
    maker_order = _first_call_limit_sell_order(client)
    taker_order = {**maker_order, "side": "buy"}

    with client.websocket_connect("/ws/paper-events?account_id=maker") as maker_ws:
        assert maker_ws.receive_json()["type"] == "connected"
        maker_response = client.post("/paper/orders", json=maker_order, headers={"X-Paper-Account-Id": "maker"})
        assert maker_response.status_code == 200
        assert maker_ws.receive_json()["type"] == "order_accepted"
        assert maker_ws.receive_json()["type"] == "order_working"

        with client.websocket_connect("/ws/paper-events?account_id=taker") as taker_ws:
            assert taker_ws.receive_json()["type"] == "connected"
            taker_response = client.post("/paper/orders", json=taker_order, headers={"X-Paper-Account-Id": "taker"})
            assert taker_response.status_code == 200

            assert taker_ws.receive_json()["type"] == "order_accepted"
            taker_fill = taker_ws.receive_json()
            maker_fill = maker_ws.receive_json()

    assert taker_fill["type"] == "order_filled"
    assert taker_fill["liquidity_role"] == "taker"
    assert maker_fill["type"] == "order_filled"
    assert maker_fill["liquidity_role"] == "maker"


def test_alert_websocket_receives_triggered_alert_event(client, market_state) -> None:
    create_response = client.post(
        "/paper/alerts",
        json={
            "enabled": True,
            "type": "price_cross",
            "ticker": "KXFEDDECISION-26MAY06",
            "settings": {"direction": "above", "target_price": 0.46},
            "cooldown_seconds": 300,
        },
        headers={"X-Paper-Account-Id": "acct-1"},
    )
    assert create_response.status_code == 200

    with client.websocket_connect("/ws/alerts?account_id=acct-1") as websocket:
        connected = websocket.receive_json()
        assert connected["type"] == "connected"

        market = market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]
        market["last_price_dollars"] = 0.47
        market["yes_bid_dollars"] = 0.46
        market["yes_ask_dollars"] = 0.48
        market_state["markets_by_series"]["KXFEDDECISION"][0] = market

        runtime = client.app.state.runtime
        runtime.market_service._forced_refresh_keys.add(("KXFEDDECISION-26MAY06", "trading"))
        runtime.market_service.run_coroutine_sync(runtime.market_service.get_chain("KXFEDDECISION-26MAY06", profile="trading"))

        event_message = websocket.receive_json()
        assert event_message["type"] == "event"
        assert event_message["event"]["title"] == "KXFEDDECISION-26MAY06 crossed above"


def test_alert_websocket_still_receives_event_when_telegram_delivery_fails(client, market_state, caplog) -> None:
    client.app.state.runtime.order_service._alert_notifiers = (_FailingAlertNotifier(),)
    create_response = client.post(
        "/paper/alerts",
        json={
            "enabled": True,
            "type": "price_cross",
            "ticker": "KXFEDDECISION-26MAY06",
            "settings": {"direction": "above", "target_price": 0.46},
            "cooldown_seconds": 300,
        },
        headers={"X-Paper-Account-Id": "acct-1"},
    )
    assert create_response.status_code == 200

    with caplog.at_level("ERROR"):
        with client.websocket_connect("/ws/alerts?account_id=acct-1") as websocket:
            connected = websocket.receive_json()
            assert connected["type"] == "connected"

            market = market_state["markets_by_ticker"]["KXFEDDECISION-26MAY06"]
            market["last_price_dollars"] = 0.47
            market["yes_bid_dollars"] = 0.46
            market["yes_ask_dollars"] = 0.48
            market_state["markets_by_series"]["KXFEDDECISION"][0] = market

            runtime = client.app.state.runtime
            runtime.market_service._forced_refresh_keys.add(("KXFEDDECISION-26MAY06", "trading"))
            runtime.market_service.run_coroutine_sync(
                runtime.market_service.get_chain("KXFEDDECISION-26MAY06", profile="trading")
            )

            event_message = websocket.receive_json()
            assert event_message["type"] == "event"
            assert event_message["event"]["title"] == "KXFEDDECISION-26MAY06 crossed above"

    events = client.get("/paper/alerts/events", headers={"X-Paper-Account-Id": "acct-1"}).json()["events"]
    assert len(events) == 1
    assert "Alert notifier delivery failed" in caplog.text


def test_paper_book_websocket_receives_depth_updates(client) -> None:
    order = _first_call_limit_order(client)
    path = (
        "/ws/paper-book"
        f"?ticker={order['underlying_ticker']}"
        f"&expiry={order['expiry']}"
        f"&strike={order['strike']}"
        f"&option_type={order['option_type']}"
    )
    with client.websocket_connect(path) as websocket:
        initial = websocket.receive_json()
        assert initial["type"] == "snapshot"
        assert initial["book"]["bids"] == []

        response = client.post("/paper/orders", json=order, headers={"X-Paper-Account-Id": "acct-1"})
        assert response.status_code == 200

        updated = websocket.receive_json()
        assert updated["type"] == "snapshot"
        assert updated["book"]["bids"][0]["price"] == order["limit_price"]
        assert updated["book"]["bids"][0]["quantity"] == order["quantity"]
