"""Terminal-regime pricing for options near underlying resolution."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
from numpy.typing import ArrayLike, NDArray

from pm_options.core._config import get_config_value
from pm_options.core.greeks import GreeksResult
from pm_options.core.pricer import OptionType

_DAYS_PER_YEAR = 365.0


def _default_risk_free_rate() -> float:
    return float(get_config_value("pricing", "risk_free_rate", 0.05))


def _default_terminal_regime_days() -> float:
    return float(get_config_value("option_chain", "terminal_regime_days", 7.0))


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Datetime inputs must be timezone-aware")
    return value.astimezone(timezone.utc)


def bimodality_coefficient(skewness: float, excess_kurtosis: float) -> float:
    """Return the textbook bimodality coefficient heuristic."""
    return (float(skewness) ** 2 + 1.0) / (float(excess_kurtosis) + 3.0)


def is_terminal_regime(
    expiry_time: datetime,
    resolution_time: datetime,
    threshold_days: float | None = None,
) -> bool:
    """Return whether the option expires within the configured terminal window."""
    threshold = (
        _default_terminal_regime_days()
        if threshold_days is None
        else float(threshold_days)
    )
    if threshold < 0.0:
        raise ValueError("threshold_days must be non-negative")
    expiry_utc = _as_utc(expiry_time)
    resolution_utc = _as_utc(resolution_time)
    remaining_days = (resolution_utc - expiry_utc).total_seconds() / (24.0 * 60.0 * 60.0)
    return remaining_days < threshold


def _discount_factor(tau: ArrayLike, r: float) -> NDArray[np.float64]:
    tau_arr = np.maximum(np.asarray(tau, dtype=np.float64), 0.0)
    return np.exp(-r * tau_arr)


def terminal_price_grid(
    p: float,
    strikes: ArrayLike,
    taus: ArrayLike,
    option_type: OptionType,
    r: float | None = None,
) -> NDArray[np.float64]:
    """Price a strike/expiry grid under the terminal point-mass approximation."""
    rate = _default_risk_free_rate() if r is None else float(r)
    strikes_arr = np.clip(np.asarray(strikes, dtype=np.float64), 0.0, 1.0)
    taus_arr = np.maximum(np.asarray(taus, dtype=np.float64), 0.0)
    strike_grid, tau_grid = np.broadcast_arrays(strikes_arr, taus_arr)
    discount = _discount_factor(tau_grid, rate)
    prob = float(np.clip(p, 0.0, 1.0))
    if option_type == "call":
        values = discount * prob * (1.0 - strike_grid)
    elif option_type == "put":
        values = discount * (1.0 - prob) * strike_grid
    else:
        raise ValueError(f"Unsupported option_type={option_type!r}")
    return np.clip(values, 0.0, 1.0)


def terminal_price_option(
    p: float,
    strike: float,
    tau: float,
    option_type: OptionType,
    r: float | None = None,
) -> float:
    """Price a single terminal-regime option."""
    return float(
        terminal_price_grid(
            p,
            strike,
            tau,
            option_type,
            r=r,
        ).reshape(-1)[0]
    )


def terminal_greeks(
    p: float,
    strike: float,
    tau: float,
    option_type: OptionType,
    r: float | None = None,
) -> GreeksResult:
    """Compute direct Greeks for the terminal approximation."""
    rate = _default_risk_free_rate() if r is None else float(r)
    prob = float(np.clip(p, 0.0, 1.0))
    strike_clamped = float(np.clip(strike, 0.0, 1.0))
    tau_clamped = max(float(tau), 0.0)
    discount = float(np.exp(-rate * tau_clamped))
    price = terminal_price_option(prob, strike_clamped, tau_clamped, option_type, r=rate)

    if option_type == "call":
        delta = discount * (1.0 - strike_clamped)
    elif option_type == "put":
        delta = -discount * strike_clamped
    else:
        raise ValueError(f"Unsupported option_type={option_type!r}")

    theta = rate * price if tau_clamped > 0.0 else 0.0
    rho = -tau_clamped * price if tau_clamped > 0.0 else 0.0
    return GreeksResult(
        delta=float(delta),
        gamma=0.0,
        vega=0.0,
        theta=float(theta),
        rho=float(rho),
        theta_inverted=bool(theta > 0.0),
    )
