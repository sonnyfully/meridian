"""Simulation control route tests."""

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


def _demo_client(tmp_path) -> TestClient:
    demo_client = build_demo_client(_fixed_now, random_seed=17)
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
    return TestClient(create_app(settings=settings, engine=engine))


def test_live_mode_reports_simulation_unavailable(client) -> None:
    response = client.get("/simulation")
    assert response.status_code == 200
    payload = response.json()
    assert payload["enabled"] is False
    assert payload["running"] is False

    start_response = client.post("/simulation/start")
    assert start_response.status_code == 409


def test_demo_mode_controls_start_stop_speed_and_reset(tmp_path) -> None:
    with _demo_client(tmp_path) as client:
        initial = client.get("/simulation")
        assert initial.status_code == 200
        payload = initial.json()
        assert payload["enabled"] is True
        assert payload["running"] is True
        assert payload["speed_multiplier"] == 1

        stopped = client.post("/simulation/stop")
        assert stopped.status_code == 200
        assert stopped.json()["running"] is False

        sped_up = client.post("/simulation/speed", json={"speed_multiplier": 5})
        assert sped_up.status_code == 200
        speed_payload = sped_up.json()
        assert speed_payload["speed_multiplier"] == 5
        assert speed_payload["effective_tick_interval_seconds"] == 1.0

        started = client.post("/simulation/start")
        assert started.status_code == 200
        assert started.json()["running"] is True

        ticker = next(contract["ticker"] for contract in client.get("/contracts").json() if contract["series_ticker"] == "KXCPI")
        runtime = client.app.state.runtime
        runtime.market_service.run_coroutine_sync(runtime.market_service.run_simulation_step())
        events = client.get(f"/contracts/{ticker}/events").json()
        assert any(event["status"] == "upcoming" for event in events)

        reset = client.post("/simulation/reset")
        assert reset.status_code == 200
        reset_events = client.get(f"/contracts/{ticker}/events").json()
        assert all(event["status"] == "upcoming" for event in reset_events)
        assert all(event["fired_at"] is None for event in reset_events)


def test_demo_mode_event_route_marks_fired_catalysts(tmp_path) -> None:
    def late_now() -> datetime:
        return datetime(2026, 4, 10, 13, tzinfo=timezone.utc)

    demo_client = build_demo_client(late_now, random_seed=21)
    engine = OptionEngine(
        kalshi_client=demo_client,
        history_store=HistoryStore(root_dir=tmp_path / "historical"),
        now_fn=late_now,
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
        ticker = next(contract["ticker"] for contract in client.get("/contracts").json() if contract["series_ticker"] == "KXCPI")
        runtime = client.app.state.runtime
        runtime.market_service.run_coroutine_sync(runtime.market_service.run_simulation_step())
        events = client.get(f"/contracts/{ticker}/events").json()
        fired = next(event for event in events if event["name"] == "March CPI Release")
        assert fired["status"] == "fired"
        assert fired["fired_at"] == "2026-04-10T12:30:00Z"
