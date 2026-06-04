"""Catalyst event routes."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends
from fastapi import HTTPException

from pm_options.models import CatalystEvent

from pm_options_api.deps import ApiRuntime, get_runtime

router = APIRouter()


@router.get("/contracts/{ticker}/events", response_model=list[CatalystEvent])
async def get_events(
    ticker: str,
    runtime: ApiRuntime = Depends(get_runtime),
) -> list[CatalystEvent]:
    try:
        return await runtime.market_service.get_events(ticker, timeline=True)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Contract not found") from exc
        raise
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
