"""Authenticated outbound Kalshi WebSocket bridge."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

import websockets

from pm_options.data.kalshi_client import KalshiClient

_UTC = timezone.utc


class KalshiRealtimeBridge:
    """Maintain one authenticated Kalshi WebSocket session for market updates."""

    def __init__(
        self,
        *,
        client: KalshiClient,
        websocket_url: str,
        on_ticker: Callable[[str], Awaitable[None]],
        on_orderbook: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self._client = client
        self._websocket_url = websocket_url
        self._on_ticker = on_ticker
        self._on_orderbook = on_orderbook
        self._desired_tickers: set[str] = set()
        self._desired_orderbook_tickers: set[str] = set()
        self._sent_tickers: set[str] = set()
        self._sent_orderbook_tickers: set[str] = set()
        self._message_id = 1
        self._ws: Any | None = None
        self.connected = False
        self.last_message_at: datetime | None = None
        self.last_error: str | None = None

    @property
    def websocket_url(self) -> str:
        return self._websocket_url

    def enabled(self) -> bool:
        return bool(self._websocket_url and self._client.auth_enabled())

    def status(self) -> dict[str, object]:
        return {
            "enabled": self.enabled(),
            "auth_configured": self._client.auth_enabled(),
            "rest_base_url": self._client.base_url,
            "websocket_url": self._websocket_url,
            "websocket_connected": self.connected,
            "subscribed_tickers": sorted(self._desired_tickers),
            "subscribed_orderbook_tickers": sorted(self._desired_orderbook_tickers),
            "last_message_at": self.last_message_at,
            "last_error": self.last_error,
        }

    async def set_tracked_tickers(self, tickers: set[str]) -> None:
        self._desired_tickers = set(tickers)
        await self._sync_subscriptions()

    async def ensure_ticker(self, ticker: str) -> None:
        if ticker:
            self._desired_tickers.add(ticker)
            await self._sync_subscriptions()

    async def ensure_orderbook_ticker(self, ticker: str) -> None:
        if ticker:
            self._desired_tickers.add(ticker)
            self._desired_orderbook_tickers.add(ticker)
            await self._sync_subscriptions()

    async def run_forever(self) -> None:
        if not self.enabled():
            return
        backoff_seconds = 1.0
        while True:
            try:
                async with websockets.connect(
                    self._websocket_url,
                    additional_headers=self._client.create_websocket_headers(),
                ) as websocket:
                    self._ws = websocket
                    self.connected = True
                    self.last_error = None
                    self._sent_tickers.clear()
                    self._sent_orderbook_tickers.clear()
                    await self._sync_subscriptions()
                    backoff_seconds = 1.0
                    async for raw_message in websocket:
                        self.last_message_at = datetime.now(_UTC)
                        await self._handle_message(raw_message)
            except asyncio.CancelledError:
                self.connected = False
                self._ws = None
                raise
            except Exception as exc:  # pragma: no cover - reconnect path
                self.connected = False
                self._ws = None
                self.last_error = str(exc)
                await asyncio.sleep(backoff_seconds)
                backoff_seconds = min(backoff_seconds * 2.0, 12.0)

    async def _sync_subscriptions(self) -> None:
        if self._ws is None or not self.connected:
            return
        new_tickers = sorted(self._desired_tickers - self._sent_tickers)
        if new_tickers:
            await self._send_subscribe(["ticker"], new_tickers)
            self._sent_tickers.update(new_tickers)
        new_orderbook_tickers = sorted(self._desired_orderbook_tickers - self._sent_orderbook_tickers)
        if new_orderbook_tickers:
            await self._send_subscribe(["orderbook_delta"], new_orderbook_tickers)
            self._sent_orderbook_tickers.update(new_orderbook_tickers)

    async def _send_subscribe(self, channels: list[str], market_tickers: list[str]) -> None:
        if self._ws is None:
            return
        payload: dict[str, object] = {
            "id": self._message_id,
            "cmd": "subscribe",
            "params": {
                "channels": channels,
            },
        }
        if market_tickers:
            payload["params"]["market_tickers"] = market_tickers
        self._message_id += 1
        await self._ws.send(json.dumps(payload))

    async def _handle_message(self, raw_message: str) -> None:
        payload = json.loads(raw_message)
        if not isinstance(payload, dict):
            return
        message_type = payload.get("type")
        msg = payload.get("msg", {})
        if not isinstance(msg, dict):
            msg = {}
        ticker = msg.get("market_ticker") or payload.get("market_ticker")
        if not isinstance(ticker, str) or not ticker:
            return
        if message_type == "ticker":
            await self._on_ticker(ticker)
            return
        if message_type in {"orderbook_delta", "orderbook_snapshot"} and self._on_orderbook is not None:
            await self._on_orderbook(ticker)
