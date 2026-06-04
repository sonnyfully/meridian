"""Logit-normal option pricer using Gauss-Hermite quadrature."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

import numpy as np
from numpy.polynomial.hermite import hermgauss
from numpy.typing import ArrayLike, NDArray

from pm_options.core._config import get_config_value
from pm_options.core.transforms import logit, sigmoid

OptionType = Literal["call", "put"]
_EPS = 1e-15


def _default_risk_free_rate() -> float:
    return float(get_config_value("pricing", "risk_free_rate", 0.05))


def _default_quadrature_nodes() -> int:
    return int(get_config_value("pricing", "quadrature_nodes", 64))


@lru_cache(maxsize=None)
def _quadrature_rule(num_nodes: int) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    nodes, weights = hermgauss(num_nodes)
    return nodes.astype(np.float64), weights.astype(np.float64)


def _discount_factor(tau: ArrayLike, r: float) -> NDArray[np.float64]:
    tau_arr = np.maximum(np.asarray(tau, dtype=np.float64), 0.0)
    return np.exp(-r * tau_arr)


def _call_upper_bound(
    p: NDArray[np.float64], strike: NDArray[np.float64], discount: NDArray[np.float64]
) -> NDArray[np.float64]:
    return np.minimum(p, discount * (1.0 - strike))


def _call_lower_bound(
    p: NDArray[np.float64], strike: NDArray[np.float64], discount: NDArray[np.float64]
) -> NDArray[np.float64]:
    return np.maximum(p - discount * strike, 0.0)


def _put_upper_bound(
    p: NDArray[np.float64], strike: NDArray[np.float64], discount: NDArray[np.float64]
) -> NDArray[np.float64]:
    return np.minimum(1.0 - p, discount * strike)


def _intrinsic_value(
    p: NDArray[np.float64], strike: NDArray[np.float64], option_type: OptionType
) -> NDArray[np.float64]:
    if option_type == "call":
        return np.maximum(p - strike, 0.0)
    return np.maximum(strike - p, 0.0)


def _ensure_scalar(value: NDArray[np.float64] | float) -> float:
    array_value = np.asarray(value, dtype=np.float64)
    return float(array_value.reshape(-1)[0])


def _broadcast_inputs(
    p: float, strike: ArrayLike, tau: ArrayLike, cumulative_variance: ArrayLike
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    p_arr = np.clip(np.asarray(p, dtype=np.float64), _EPS, 1.0 - _EPS)
    strike_arr = np.clip(np.asarray(strike, dtype=np.float64), 0.0, 1.0)
    tau_arr = np.maximum(np.asarray(tau, dtype=np.float64), 0.0)
    variance_arr = np.maximum(np.asarray(cumulative_variance, dtype=np.float64), 0.0)
    return np.broadcast_arrays(p_arr, strike_arr, tau_arr, variance_arr)


def _price_call_array(
    p: float,
    strike: ArrayLike,
    tau: ArrayLike,
    cumulative_variance: ArrayLike,
    r: float | None = None,
) -> NDArray[np.float64]:
    rate = _default_risk_free_rate() if r is None else float(r)
    p_arr, strike_arr, tau_arr, variance_arr = _broadcast_inputs(
        p, strike, tau, cumulative_variance
    )
    discount = _discount_factor(tau_arr, rate)
    intrinsic = _intrinsic_value(p_arr, strike_arr, "call")

    shape = p_arr.shape
    p_flat = np.ravel(p_arr)
    strike_flat = np.ravel(strike_arr)
    tau_flat = np.ravel(tau_arr)
    variance_flat = np.ravel(variance_arr)
    discount_flat = np.ravel(discount)
    result = np.ravel(intrinsic).copy()

    active = (tau_flat > 0.0) & (variance_flat > 0.0)
    if np.any(active):
        nodes, weights = _quadrature_rule(_default_quadrature_nodes())
        x_t = logit(p_flat[active])
        sigma = np.sqrt(variance_flat[active])
        transformed = x_t[:, None] + sigma[:, None] * np.sqrt(2.0) * nodes[None, :]
        terminal_prices = sigmoid(transformed)
        payoff = np.maximum(terminal_prices - strike_flat[active][:, None], 0.0)
        discounted_payoff = discount_flat[active] * np.sum(
            weights[None, :] * payoff, axis=1
        ) / np.sqrt(np.pi)
        result[active] = discounted_payoff

    bounded = result.reshape(shape)
    if np.any(active):
        lower = _call_lower_bound(p_arr, strike_arr, discount)
        bounded = np.where(active.reshape(shape), np.maximum(bounded, lower), bounded)
    upper = _call_upper_bound(p_arr, strike_arr, discount)
    return np.clip(bounded, 0.0, upper)


def _price_put_array(
    p: float,
    strike: ArrayLike,
    tau: ArrayLike,
    cumulative_variance: ArrayLike,
    r: float | None = None,
) -> NDArray[np.float64]:
    rate = _default_risk_free_rate() if r is None else float(r)
    p_arr, strike_arr, tau_arr, variance_arr = _broadcast_inputs(
        p, strike, tau, cumulative_variance
    )
    discount = _discount_factor(tau_arr, rate)
    call_price = _price_call_array(p, strike_arr, tau_arr, variance_arr, rate)
    put_price = call_price - p_arr + discount * strike_arr
    upper = _put_upper_bound(p_arr, strike_arr, discount)
    return np.clip(put_price, 0.0, upper)


def _price_option_array(
    p: float,
    strike: ArrayLike,
    tau: ArrayLike,
    cumulative_variance: ArrayLike,
    option_type: OptionType,
    r: float | None = None,
) -> NDArray[np.float64]:
    if option_type == "call":
        return _price_call_array(p, strike, tau, cumulative_variance, r)
    if option_type == "put":
        return _price_put_array(p, strike, tau, cumulative_variance, r)
    raise ValueError(f"Unsupported option_type={option_type!r}")


def price_call(
    p: float,
    strike: float,
    tau: float,
    cumulative_variance: float,
    r: float | None = None,
) -> float:
    """Price a single European call option."""
    return _ensure_scalar(_price_call_array(p, strike, tau, cumulative_variance, r))


def price_put(
    p: float,
    strike: float,
    tau: float,
    cumulative_variance: float,
    r: float | None = None,
) -> float:
    """Price a single European put option."""
    return _ensure_scalar(_price_put_array(p, strike, tau, cumulative_variance, r))


def price_option(
    p: float,
    strike: float,
    tau: float,
    cumulative_variance: float,
    option_type: OptionType,
    r: float | None = None,
) -> float:
    """Price a single option for the requested side."""
    return _ensure_scalar(
        _price_option_array(p, strike, tau, cumulative_variance, option_type, r)
    )


def price_grid(
    p: float,
    strikes: ArrayLike,
    taus: ArrayLike,
    cumulative_variances: ArrayLike,
    r: float | None = None,
) -> dict[str, NDArray[np.float64]]:
    """Price a full grid of calls and puts across strikes and expiries."""
    strikes_arr = np.clip(np.asarray(strikes, dtype=np.float64), 0.0, 1.0)
    taus_arr = np.maximum(np.asarray(taus, dtype=np.float64), 0.0)
    variance_arr = np.asarray(cumulative_variances, dtype=np.float64)

    grid_shape = (taus_arr.size, strikes_arr.size)
    if variance_arr.ndim == 0:
        variance_grid = np.full(grid_shape, float(variance_arr), dtype=np.float64)
    elif variance_arr.shape == (taus_arr.size,):
        variance_grid = np.broadcast_to(variance_arr[:, None], grid_shape)
    else:
        variance_grid = np.broadcast_to(variance_arr, grid_shape)

    strike_grid = np.broadcast_to(strikes_arr[None, :], grid_shape)
    tau_grid = np.broadcast_to(taus_arr[:, None], grid_shape)

    calls = _price_call_array(p, strike_grid, tau_grid, variance_grid, r)
    puts = _price_put_array(p, strike_grid, tau_grid, variance_grid, r)
    return {"calls": calls, "puts": puts}
