"""Volatility surface routes."""

from __future__ import annotations

from typing import Literal

import httpx
from fastapi import APIRouter, Depends
from fastapi import HTTPException

from pm_options.models import VolSurfaceSnapshot

from pm_options_api.deps import ApiRuntime, get_runtime

router = APIRouter()


@router.get("/contracts/{ticker}/vol-surface", response_model=VolSurfaceSnapshot)
async def get_vol_surface(
    ticker: str,
    profile: Literal["trading", "dashboard"] = "trading",
    runtime: ApiRuntime = Depends(get_runtime),
) -> VolSurfaceSnapshot:
    try:
        return await runtime.market_service.get_vol_surface(ticker, profile=profile)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Contract not found") from exc
        raise
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
