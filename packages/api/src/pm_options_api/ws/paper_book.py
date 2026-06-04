"""Selected-option paper book stream."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, WebSocket
from pm_options.models import OptionType
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect, WebSocketState

from pm_options_api.deps import ApiRuntime, get_runtime
from pm_options_api.paper_store import PaperOrderRequest

router = APIRouter()


@router.websocket("/ws/paper-book")
async def paper_book(
    websocket: WebSocket,
    runtime: ApiRuntime = Depends(get_runtime),
) -> None:
    ticker = websocket.query_params.get("ticker")
    expiry = websocket.query_params.get("expiry")
    strike = websocket.query_params.get("strike")
    option_type = websocket.query_params.get("option_type")
    await websocket.accept()

    try:
        if ticker is None or expiry is None or strike is None or option_type is None:
            raise ValueError("Missing ticker, expiry, strike, or option_type query parameter")
        normalized = PaperOrderRequest(
            underlying_ticker=ticker,
            option_type=OptionType(option_type),
            strike=float(strike),
            expiry=expiry,
            side="buy",
            quantity=1,
        )
    except (TypeError, ValueError, ValidationError) as exc:
        await websocket.send_json({"type": "error", "message": str(exc)})
        await websocket.close()
        return

    key = runtime.order_service._book_key_from_parts(  # noqa: SLF001
        ticker=normalized.underlying_ticker,
        expiry=normalized.expiry,
        strike=normalized.strike,
        option_type=normalized.option_type,
    )

    try:
        snapshot = await runtime.order_service.get_book_snapshot(
            ticker=normalized.underlying_ticker,
            expiry=normalized.expiry,
            strike=normalized.strike,
            option_type=normalized.option_type,
        )
    except Exception as exc:
        await websocket.send_json({"type": "error", "message": str(exc)})
        await websocket.close()
        return

    await runtime.order_service.book_hub.register(key, websocket)
    try:
        await websocket.send_json({"type": "snapshot", "book": snapshot.model_dump(mode="json")})
        while websocket.application_state == WebSocketState.CONNECTED:
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        pass
    finally:
        await runtime.order_service.book_hub.unregister(key, websocket)
