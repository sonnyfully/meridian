"""Telegram delivery for alert events."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timezone
from typing import Protocol

import httpx

from pm_options_api.paper_store import PaperAlertEvent


class AlertNotifier(Protocol):
    """Generic alert delivery interface."""

    async def notify(self, event: PaperAlertEvent) -> None: ...


@dataclass(frozen=True)
class TelegramDeliveryConfig:
    """Telegram bot destination settings."""

    bot_token: str
    chat_id: str
    base_url: str = "https://api.telegram.org"
    timeout_seconds: float = 5.0


def format_telegram_alert(event: PaperAlertEvent) -> str:
    """Render one alert event into a plain-text Telegram message."""

    severity = event.severity.upper()
    timestamp = event.triggered_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    return f"[{severity}] {event.title}\n{event.message}\nUTC {timestamp}"


class TelegramAlertNotifier:
    """Send alert events to a shared Telegram chat via Bot API."""

    def __init__(
        self,
        config: TelegramDeliveryConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._config = config
        self._transport = transport

    async def notify(self, event: PaperAlertEvent) -> None:
        payload = {
            "chat_id": self._config.chat_id,
            "text": format_telegram_alert(event),
        }
        async with httpx.AsyncClient(
            base_url=self._config.base_url.rstrip("/"),
            timeout=self._config.timeout_seconds,
            transport=self._transport,
        ) as client:
            response = await client.post(f"/bot{self._config.bot_token}/sendMessage", json=payload)
            response.raise_for_status()
            body = response.json()
            if not bool(body.get("ok", False)):
                raise RuntimeError("Telegram Bot API reported an unsuccessful sendMessage response")
