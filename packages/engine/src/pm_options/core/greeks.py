"""Finite-difference Greeks built on top of the core pricer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
from numpy.typing import ArrayLike, NDArray

from pm_options.core._config import get_config_value
from pm_options.core.pricer import OptionType, _price_option_array, price_option

_BOUNDARY_LO = 0.001
_BOUNDARY_HI = 0.999

VarianceFn = Callable[[ArrayLike, ArrayLike], NDArray[np.float64]]


def _default_dp_bump() -> float:
    return float(get_config_value("greeks", "dp_bump", 0.005))


def _default_dsigma_bump() -> float:
    return float(get_config_value("greeks", "dsigma_bump", 0.01))


def _default_dt_bump() -> float:
    days = float(get_config_value("greeks", "dt_bump_days", 1.0))
    return days / 365.0


def _default_risk_free_rate() -> float:
    return float(get_config_value("pricing", "risk_free_rate", 0.05))


def _constant_variance_fn(sigma_x: ArrayLike, tau: ArrayLike) -> NDArray[np.float64]:
    sigma_arr = np.asarray(sigma_x, dtype=np.float64)
    tau_arr = np.maximum(np.asarray(tau, dtype=np.float64), 0.0)
    return np.maximum(sigma_arr, 0.0) ** 2 * tau_arr


def _resolve_variance_fn(cumulative_variance_fn: VarianceFn | None) -> VarianceFn:
    return _constant_variance_fn if cumulative_variance_fn is None else cumulative_variance_fn


@dataclass(frozen=True)
class GreeksResult:
    delta: float
    gamma: float
    vega: float
    theta: float
    rho: float
    theta_inverted: bool


def _price_from_sigma(
    *,
    p: float,
    strike: float,
    tau: float,
    sigma_x: float,
    option_type: OptionType,
    r: float,
    cumulative_variance_fn: VarianceFn,
) -> float:
    variance = float(np.asarray(cumulative_variance_fn(sigma_x, tau), dtype=np.float64))
    return price_option(p, strike, tau, variance, option_type, r=r)


def compute_greeks(
    p: float,
    strike: float,
    tau: float,
    sigma_x: float,
    option_type: OptionType,
    r: float | None = None,
    cumulative_variance_fn: VarianceFn | None = None,
    dp: float | None = None,
    dsigma: float | None = None,
    dt: float | None = None,
) -> GreeksResult:
    """Compute finite-difference Greeks for a single option."""
    rate = _default_risk_free_rate() if r is None else float(r)
    price_variance = _resolve_variance_fn(cumulative_variance_fn)
    dp_bump = _default_dp_bump() if dp is None else float(dp)
    dsigma_bump = _default_dsigma_bump() if dsigma is None else float(dsigma)
    dt_bump = _default_dt_bump() if dt is None else float(dt)

    base_price = _price_from_sigma(
        p=p,
        strike=strike,
        tau=tau,
        sigma_x=sigma_x,
        option_type=option_type,
        r=rate,
        cumulative_variance_fn=price_variance,
    )

    if p - dp_bump >= _BOUNDARY_LO and p + dp_bump <= _BOUNDARY_HI:
        price_up = _price_from_sigma(
            p=p + dp_bump,
            strike=strike,
            tau=tau,
            sigma_x=sigma_x,
            option_type=option_type,
            r=rate,
            cumulative_variance_fn=price_variance,
        )
        price_down = _price_from_sigma(
            p=p - dp_bump,
            strike=strike,
            tau=tau,
            sigma_x=sigma_x,
            option_type=option_type,
            r=rate,
            cumulative_variance_fn=price_variance,
        )
        delta = (price_up - price_down) / (2.0 * dp_bump)
        gamma = (price_up - 2.0 * base_price + price_down) / (dp_bump**2)
    elif p - dp_bump < _BOUNDARY_LO:
        price_up = _price_from_sigma(
            p=min(p + dp_bump, _BOUNDARY_HI),
            strike=strike,
            tau=tau,
            sigma_x=sigma_x,
            option_type=option_type,
            r=rate,
            cumulative_variance_fn=price_variance,
        )
        price_up2 = _price_from_sigma(
            p=min(p + 2.0 * dp_bump, _BOUNDARY_HI),
            strike=strike,
            tau=tau,
            sigma_x=sigma_x,
            option_type=option_type,
            r=rate,
            cumulative_variance_fn=price_variance,
        )
        delta = (price_up - base_price) / dp_bump
        gamma = (price_up2 - 2.0 * price_up + base_price) / (dp_bump**2)
    else:
        price_down = _price_from_sigma(
            p=max(p - dp_bump, _BOUNDARY_LO),
            strike=strike,
            tau=tau,
            sigma_x=sigma_x,
            option_type=option_type,
            r=rate,
            cumulative_variance_fn=price_variance,
        )
        price_down2 = _price_from_sigma(
            p=max(p - 2.0 * dp_bump, _BOUNDARY_LO),
            strike=strike,
            tau=tau,
            sigma_x=sigma_x,
            option_type=option_type,
            r=rate,
            cumulative_variance_fn=price_variance,
        )
        delta = (base_price - price_down) / dp_bump
        gamma = (base_price - 2.0 * price_down + price_down2) / (dp_bump**2)

    price_sigma_up = _price_from_sigma(
        p=p,
        strike=strike,
        tau=tau,
        sigma_x=max(sigma_x + dsigma_bump, 0.0),
        option_type=option_type,
        r=rate,
        cumulative_variance_fn=price_variance,
    )
    vega = (price_sigma_up - base_price) / dsigma_bump

    if tau <= 0.0:
        theta = 0.0
    else:
        tau_down = max(tau - dt_bump, 0.0)
        effective_dt = tau - tau_down
        price_tau_down = _price_from_sigma(
            p=p,
            strike=strike,
            tau=tau_down,
            sigma_x=sigma_x,
            option_type=option_type,
            r=rate,
            cumulative_variance_fn=price_variance,
        )
        theta = (price_tau_down - base_price) / effective_dt

    if tau < 90.0 / 365.0:
        rho = 0.0
    else:
        dr = 0.01
        price_r_up = _price_from_sigma(
            p=p,
            strike=strike,
            tau=tau,
            sigma_x=sigma_x,
            option_type=option_type,
            r=rate + dr,
            cumulative_variance_fn=price_variance,
        )
        price_r_down = _price_from_sigma(
            p=p,
            strike=strike,
            tau=tau,
            sigma_x=sigma_x,
            option_type=option_type,
            r=max(rate - dr, 0.0),
            cumulative_variance_fn=price_variance,
        )
        rho = (price_r_up - price_r_down) / (2.0 * dr)

    if option_type == "call":
        delta = np.clip(delta, 0.0, 1.0)
    else:
        delta = np.clip(delta, -1.0, 0.0)
    gamma = max(float(gamma), 0.0)
    vega = max(float(vega), 0.0)

    return GreeksResult(
        delta=float(delta),
        gamma=gamma,
        vega=vega,
        theta=float(theta),
        rho=float(rho),
        theta_inverted=bool(theta > 0.0),
    )


def compute_greeks_grid(
    p: float,
    strikes: ArrayLike,
    taus: ArrayLike,
    sigma_x: ArrayLike,
    option_type: OptionType,
    r: float | None = None,
    cumulative_variance_fn: VarianceFn | None = None,
    dp: float | None = None,
    dsigma: float | None = None,
    dt: float | None = None,
) -> dict[str, NDArray[np.float64] | NDArray[np.bool_]]:
    """Compute vectorized Greeks across a strike/expiry grid."""
    rate = _default_risk_free_rate() if r is None else float(r)
    price_variance = _resolve_variance_fn(cumulative_variance_fn)
    dp_bump = _default_dp_bump() if dp is None else float(dp)
    dsigma_bump = _default_dsigma_bump() if dsigma is None else float(dsigma)
    dt_bump = _default_dt_bump() if dt is None else float(dt)

    strikes_arr = np.asarray(strikes, dtype=np.float64)
    taus_arr = np.maximum(np.asarray(taus, dtype=np.float64), 0.0)
    grid_shape = (taus_arr.size, strikes_arr.size)
    sigma_grid = np.broadcast_to(np.asarray(sigma_x, dtype=np.float64), grid_shape)
    strike_grid = np.broadcast_to(strikes_arr[None, :], grid_shape)
    tau_grid = np.broadcast_to(taus_arr[:, None], grid_shape)
    variance_grid = np.asarray(price_variance(sigma_grid, tau_grid), dtype=np.float64)

    def price_surface(
        p_value: float,
        tau_value: ArrayLike,
        variance_value: ArrayLike,
        r_value: float = rate,
    ) -> NDArray[np.float64]:
        return _price_option_array(
            p_value,
            strike_grid,
            tau_value,
            variance_value,
            option_type,
            r=r_value,
        )

    base = price_surface(p, tau_grid, variance_grid)

    if p - dp_bump >= _BOUNDARY_LO and p + dp_bump <= _BOUNDARY_HI:
        up = price_surface(p + dp_bump, tau_grid, variance_grid)
        down = price_surface(p - dp_bump, tau_grid, variance_grid)
        delta = (up - down) / (2.0 * dp_bump)
        gamma = (up - 2.0 * base + down) / (dp_bump**2)
    elif p - dp_bump < _BOUNDARY_LO:
        up = price_surface(min(p + dp_bump, _BOUNDARY_HI), tau_grid, variance_grid)
        up2 = price_surface(min(p + 2.0 * dp_bump, _BOUNDARY_HI), tau_grid, variance_grid)
        delta = (up - base) / dp_bump
        gamma = (up2 - 2.0 * up + base) / (dp_bump**2)
    else:
        down = price_surface(max(p - dp_bump, _BOUNDARY_LO), tau_grid, variance_grid)
        down2 = price_surface(max(p - 2.0 * dp_bump, _BOUNDARY_LO), tau_grid, variance_grid)
        delta = (base - down) / dp_bump
        gamma = (base - 2.0 * down + down2) / (dp_bump**2)

    variance_sigma_up = np.asarray(
        price_variance(np.maximum(sigma_grid + dsigma_bump, 0.0), tau_grid),
        dtype=np.float64,
    )
    sigma_up = price_surface(p, tau_grid, variance_sigma_up)
    vega = (sigma_up - base) / dsigma_bump

    tau_down = np.maximum(tau_grid - dt_bump, 0.0)
    effective_dt = np.where(tau_grid > 0.0, tau_grid - tau_down, 1.0)
    variance_tau_down = np.asarray(price_variance(sigma_grid, tau_down), dtype=np.float64)
    price_tau_down = price_surface(p, tau_down, variance_tau_down)
    theta = np.where(tau_grid > 0.0, (price_tau_down - base) / effective_dt, 0.0)

    if np.all(tau_grid < 90.0 / 365.0):
        rho = np.zeros(grid_shape, dtype=np.float64)
    else:
        dr = 0.01
        r_up = price_surface(p, tau_grid, variance_grid, r_value=rate + dr)
        r_down = price_surface(p, tau_grid, variance_grid, r_value=max(rate - dr, 0.0))
        rho = np.where(tau_grid < 90.0 / 365.0, 0.0, (r_up - r_down) / (2.0 * dr))

    if option_type == "call":
        delta = np.clip(delta, 0.0, 1.0)
    else:
        delta = np.clip(delta, -1.0, 0.0)
    gamma = np.maximum(gamma, 0.0)
    vega = np.maximum(vega, 0.0)

    return {
        "delta": delta,
        "gamma": gamma,
        "vega": vega,
        "theta": theta,
        "rho": rho,
        "theta_inverted": theta > 0.0,
    }
