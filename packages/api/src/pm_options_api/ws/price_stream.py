"""Full option-chain WebSocket stream."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, WebSocket
from starlette.websockets import WebSocketDisconnect, WebSocketState

from pm_options_api.deps import ApiRuntime, get_runtime

router = APIRouter()


@router.websocket("/ws/price-stream")
async def price_stream(
    websocket: WebSocket,
    runtime: ApiRuntime = Depends(get_runtime),
) -> None:
    ticker = websocket.query_params.get("ticker")
    profile = websocket.query_params.get("profile", "trading")
    await websocket.accept()

    if not ticker or profile not in {"trading", "dashboard"}:
        await websocket.send_json(
            {
                "type": "error",
                "ticker": ticker,
                "profile": profile,
                "message": "Invalid ticker or profile",
            }
        )
        await websocket.close()
        return

    key = (ticker, profile)
    try:
        chain = await runtime.market_service.get_chain(ticker, profile=profile)
    except Exception as exc:
        await websocket.send_json(
            {
                "type": "error",
                "ticker": ticker,
                "profile": profile,
                "message": str(exc),
            }
        )
        await websocket.close()
        return

    await runtime.market_service.stream_hub.register(key, websocket)
    try:
        await websocket.send_json(
            {
                "type": "snapshot",
                "ticker": ticker,
                "profile": profile,
                "chain": chain.model_dump(mode="json"),
            }
        )
        while websocket.application_state == WebSocketState.CONNECTED:
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        pass
    finally:
        await runtime.market_service.stream_hub.unregister(key, websocket)
