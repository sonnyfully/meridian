"""Simulation control routes."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict

from pm_options_api.deps import ApiRuntime, get_runtime
from pm_options_api.market_runtime import SimulationState

router = APIRouter()


class SimulationSpeedRequest(BaseModel):
    model_config = ConfigDict(frozen=True)

    speed_multiplier: Literal[1, 2, 5, 10]


def _simulation_state(runtime: ApiRuntime) -> SimulationState:
    return runtime.market_service.get_simulation_state(runtime.settings.market_source_mode)


def _require_simulation_available(runtime: ApiRuntime) -> None:
    if not _simulation_state(runtime).enabled:
        raise HTTPException(status_code=409, detail="Simulation is unavailable for the current market source")


@router.get("/simulation", response_model=SimulationState)
async def get_simulation_state(
    runtime: ApiRuntime = Depends(get_runtime),
) -> SimulationState:
    return _simulation_state(runtime)


@router.post("/simulation/start", response_model=SimulationState)
async def start_simulation(
    runtime: ApiRuntime = Depends(get_runtime),
) -> SimulationState:
    _require_simulation_available(runtime)
    await runtime.market_service.start_simulation()
    return _simulation_state(runtime)


@router.post("/simulation/stop", response_model=SimulationState)
async def stop_simulation(
    runtime: ApiRuntime = Depends(get_runtime),
) -> SimulationState:
    _require_simulation_available(runtime)
    await runtime.market_service.stop_simulation()
    return _simulation_state(runtime)


@router.post("/simulation/speed", response_model=SimulationState)
async def set_simulation_speed(
    request: SimulationSpeedRequest,
    runtime: ApiRuntime = Depends(get_runtime),
) -> SimulationState:
    _require_simulation_available(runtime)
    await runtime.market_service.set_simulation_speed(request.speed_multiplier)
    return _simulation_state(runtime)


@router.post("/simulation/reset", response_model=SimulationState)
async def reset_simulation(
    runtime: ApiRuntime = Depends(get_runtime),
) -> SimulationState:
    _require_simulation_available(runtime)
    await runtime.market_service.reset_simulation()
    return _simulation_state(runtime)
