"""Account-scoped paper order event stream."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, WebSocket
from starlette.websockets import WebSocketDisconnect, WebSocketState

from pm_options_api.deps import ApiRuntime, get_runtime

router = APIRouter()


@router.websocket("/ws/paper-events")
async def paper_events(
    websocket: WebSocket,
    runtime: ApiRuntime = Depends(get_runtime),
) -> None:
    account_id = websocket.query_params.get("account_id")
    await websocket.accept()

    if not account_id or not account_id.strip():
        await websocket.send_json(
            {
                "type": "error",
                "message": "Missing account_id query parameter",
            }
        )
        await websocket.close()
        return

    normalized_account_id = account_id.strip()
    await runtime.order_service.event_hub.register(normalized_account_id, websocket)
    try:
        await websocket.send_json(
            {
                "type": "connected",
                "account_id": normalized_account_id,
            }
        )
        while websocket.application_state == WebSocketState.CONNECTED:
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        pass
    finally:
        await runtime.order_service.event_hub.unregister(normalized_account_id, websocket)
