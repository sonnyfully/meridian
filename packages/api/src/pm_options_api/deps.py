"""API dependency wiring and runtime construction."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from fastapi import Header, HTTPException, Request
from starlette.requests import HTTPConnection

from pm_options.data.history import HistoryStore
from pm_options.data.kalshi_client import KalshiClient, polling_interval_seconds
from pm_options.engine import OptionEngine

from pm_options_api.market_runtime import MarketDataService
from pm_options_api.market_sources import (
    FallbackKalshiClient,
    MarketSourceMode,
    build_demo_client,
)
from pm_options_api.order_service import OrderService
from pm_options_api.paper_store import SQLitePaperStore
from pm_options_api.replay_service import ReplayService
from pm_options_api.telegram import AlertNotifier, TelegramAlertNotifier, TelegramDeliveryConfig

logger = logging.getLogger(__name__)

_LOCAL_FRONTEND_ORIGINS = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


def _repo_path(*parts: str) -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "config").exists() and (parent / "packages").exists():
            return parent.joinpath(*parts)
    raise FileNotFoundError(f"Unable to resolve path for {'/'.join(parts)}")


def _default_cors_origins() -> tuple[str, ...]:
    raw = os.getenv(
        "MERIDIAN_API_CORS_ORIGINS",
        ",".join(_LOCAL_FRONTEND_ORIGINS),
    )
    configured = tuple(origin.strip() for origin in raw.split(",") if origin.strip())
    merged: list[str] = []
    for origin in (*configured, *_LOCAL_FRONTEND_ORIGINS):
        if origin not in merged:
            merged.append(origin)
    return tuple(merged)


def _market_source_mode() -> MarketSourceMode:
    raw = os.getenv("MERIDIAN_API_MARKET_SOURCE_MODE", "auto").strip().lower()
    if raw not in {"auto", "live", "demo"}:
        raise ValueError("MERIDIAN_API_MARKET_SOURCE_MODE must be one of auto, live, demo")
    return cast(MarketSourceMode, raw)


def _env_flag(name: str, *, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class ApiSettings:
    cors_origins: tuple[str, ...]
    paper_db_path: Path
    history_root: Path
    kalshi_base_url: str
    kalshi_ws_url: str
    kalshi_api_key_id: str | None
    kalshi_private_key_path: Path | None
    poll_interval_seconds: float
    market_source_mode: MarketSourceMode
    telegram_enabled: bool = False
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None


def load_settings() -> ApiSettings:
    history_root = Path(
        os.getenv(
            "MERIDIAN_API_HISTORY_ROOT",
            str(_repo_path("data", "historical")),
        )
    )
    paper_db_path = Path(
        os.getenv(
            "MERIDIAN_API_DB_PATH",
            str(_repo_path("data", "cache", "paper_trading.sqlite3")),
        )
    )
    kalshi_base_url = os.getenv(
        "MERIDIAN_API_KALSHI_BASE_URL",
        "https://api.elections.kalshi.com/trade-api/v2",
    )
    kalshi_ws_url = os.getenv(
        "MERIDIAN_API_KALSHI_WS_URL",
        "wss://api.elections.kalshi.com/trade-api/ws/v2",
    )
    kalshi_api_key_id = os.getenv("MERIDIAN_API_KALSHI_API_KEY_ID", "").strip() or None
    kalshi_private_key_raw = os.getenv("MERIDIAN_API_KALSHI_PRIVATE_KEY_PATH", "").strip()
    telegram_bot_token = os.getenv("MERIDIAN_TELEGRAM_BOT_TOKEN", "").strip() or None
    telegram_chat_id = os.getenv("MERIDIAN_TELEGRAM_CHAT_ID", "").strip() or None
    poll_interval = float(
        os.getenv(
            "MERIDIAN_API_POLL_INTERVAL_SECONDS",
            str(polling_interval_seconds()),
        )
    )
    return ApiSettings(
        cors_origins=_default_cors_origins(),
        paper_db_path=paper_db_path,
        history_root=history_root,
        kalshi_base_url=kalshi_base_url,
        kalshi_ws_url=kalshi_ws_url,
        kalshi_api_key_id=kalshi_api_key_id,
        kalshi_private_key_path=Path(kalshi_private_key_raw) if kalshi_private_key_raw else None,
        poll_interval_seconds=poll_interval,
        market_source_mode=_market_source_mode(),
        telegram_enabled=_env_flag("MERIDIAN_TELEGRAM_ENABLED", default=False),
        telegram_bot_token=telegram_bot_token,
        telegram_chat_id=telegram_chat_id,
    )


@dataclass
class ApiRuntime:
    settings: ApiSettings
    engine: OptionEngine
    paper_store: SQLitePaperStore
    market_service: MarketDataService
    order_service: OrderService
    replay_service: ReplayService


def _build_alert_notifiers(settings: ApiSettings) -> tuple[AlertNotifier, ...]:
    if not settings.telegram_enabled:
        return ()
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.warning(
            "Telegram alert delivery enabled but MERIDIAN_TELEGRAM_BOT_TOKEN or MERIDIAN_TELEGRAM_CHAT_ID is missing; Telegram notifications disabled."
        )
        return ()
    return (
        TelegramAlertNotifier(
            TelegramDeliveryConfig(
                bot_token=settings.telegram_bot_token,
                chat_id=settings.telegram_chat_id,
            )
        ),
    )


def create_runtime(
    settings: ApiSettings | None = None,
    engine: OptionEngine | None = None,
) -> ApiRuntime:
    resolved_settings = load_settings() if settings is None else settings
    resolved_engine = engine
    if resolved_engine is None:
        live_client = KalshiClient(
            base_url=resolved_settings.kalshi_base_url,
            api_key_id=resolved_settings.kalshi_api_key_id,
            private_key_path=resolved_settings.kalshi_private_key_path,
        )
        demo_client = build_demo_client()
        if resolved_settings.market_source_mode == "live":
            kalshi_client = live_client
            demo_client.close()
        elif resolved_settings.market_source_mode == "demo":
            kalshi_client = demo_client
            live_client.close()
        else:
            kalshi_client = FallbackKalshiClient(primary=live_client, fallback=demo_client)
        resolved_engine = OptionEngine(
            kalshi_client=kalshi_client,
            history_store=HistoryStore(root_dir=resolved_settings.history_root),
        )
    paper_store = SQLitePaperStore(resolved_settings.paper_db_path)
    alert_notifiers = _build_alert_notifiers(resolved_settings)
    market_service = MarketDataService(
        resolved_engine,
        poll_interval_seconds=resolved_settings.poll_interval_seconds,
        kalshi_websocket_url=resolved_settings.kalshi_ws_url,
    )
    order_service = OrderService(
        engine=resolved_engine,
        market_service=market_service,
        paper_store=paper_store,
        alert_notifiers=alert_notifiers,
    )
    replay_service = ReplayService(
        engine=resolved_engine,
        market_service=market_service,
    )
    market_service.set_order_matcher(order_service)
    runtime = ApiRuntime(
        settings=resolved_settings,
        engine=resolved_engine,
        paper_store=paper_store,
        market_service=market_service,
        order_service=order_service,
        replay_service=replay_service,
    )
    return runtime


def get_runtime(connection: HTTPConnection) -> ApiRuntime:
    return connection.app.state.runtime


def require_account_id(
    x_paper_account_id: str | None = Header(default=None),
) -> str:
    if x_paper_account_id is None or not x_paper_account_id.strip():
        raise HTTPException(status_code=400, detail="Missing X-Paper-Account-Id header")
    return x_paper_account_id.strip()
