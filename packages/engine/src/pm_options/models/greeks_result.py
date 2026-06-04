"""Serializable Greeks result models."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from pm_options.core.greeks import GreeksResult


class GreeksResultModel(BaseModel):
    """Serializable wrapper around the core Greeks result dataclass."""

    model_config = ConfigDict(frozen=True)

    delta: float
    gamma: float
    vega: float
    theta: float
    rho: float
    theta_inverted: bool

    @classmethod
    def from_core(cls, greeks: GreeksResult) -> GreeksResultModel:
        return cls(
            delta=greeks.delta,
            gamma=greeks.gamma,
            vega=greeks.vega,
            theta=greeks.theta,
            rho=greeks.rho,
            theta_inverted=greeks.theta_inverted,
        )
