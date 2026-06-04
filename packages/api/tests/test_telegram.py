"""Telegram alert delivery tests."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
from fastapi.testclient import TestClient

from pm_options.data.history import HistoryStore
from pm_options.data.kalshi_client import KalshiClient
from pm_options.engine import OptionEngine

from pm_options_api.deps import ApiSettings
from pm_options_api.main import create_app
from pm_options_api.paper_store import PaperAlertEvent, PaperAlertSeverity
from pm_options_api.telegram import TelegramAlertNotifier, TelegramDeliveryConfig, format_telegram_alert


def _event() -> PaperAlertEvent:
    return PaperAlertEvent(
        event_id="event-1",
        alert_id="alert-1",
        triggered_at=datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
        title="Risk utilization crossed 80%",
        message="Portfolio delta is now at 85% utilization.",
        severity=PaperAlertSeverity.WARNING,
        read=False,
    )


def test_format_telegram_alert_includes_severity_message_and_utc_timestamp() -> None:
    message = format_telegram_alert(_event())
    assert message == (
        "[WARNING] Risk utilization crossed 80%\n"
        "Portfolio delta is now at 85% utilization.\n"
        "UTC 2026-04-01 16:00:00Z"
    )


def test_telegram_alert_notifier_posts_to_bot_api() -> None:
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = request.read().decode("utf-8")
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    notifier = TelegramAlertNotifier(
        TelegramDeliveryConfig(
            bot_token="bot-token",
            chat_id="12345",
            base_url="https://telegram.test",
        ),
        transport=httpx.MockTransport(handler),
    )

    async def scenario() -> None:
        await notifier.notify(_event())

    import asyncio

    asyncio.run(scenario())

    assert captured["url"] == "https://telegram.test/botbot-token/sendMessage"
    assert '"chat_id":"12345"' in str(captured["body"])
    assert '"text":"[WARNING] Risk utilization crossed 80%\\nPortfolio delta is now at 85% utilization.\\nUTC 2026-04-01 16:00:00Z"' in str(captured["body"])


def test_incomplete_telegram_config_logs_warning_and_disables_notifier(
    tmp_path,
    mock_transport: httpx.MockTransport,
    mutable_clock,
    caplog,
) -> None:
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
        poll_interval_seconds=60.0,
        market_source_mode="live",
        telegram_enabled=True,
        telegram_bot_token=None,
        telegram_chat_id=None,
    )

    with caplog.at_level("WARNING"):
        app = create_app(settings=settings, engine=engine)
        with TestClient(app) as client:
            assert client.app.state.runtime.order_service._alert_notifiers == ()

    assert "Telegram alert delivery enabled" in caplog.text
