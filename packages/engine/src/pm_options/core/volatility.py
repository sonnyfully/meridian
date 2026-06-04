"""Pure logit-space volatility estimation and variance integration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

import numpy as np
from numpy.typing import ArrayLike, NDArray

from pm_options.core._config import get_config_value
from pm_options.core.transforms import logit

_DAYS_PER_YEAR = 365.0
_SECONDS_PER_DAY = 24.0 * 60.0 * 60.0


def _default_half_life_days() -> float:
    return float(get_config_value("volatility", "ewma_halflife_days", 5.0))


def _default_min_history_days() -> int:
    return int(get_config_value("volatility", "min_history_days", 30))


def _default_event_bandwidth_days() -> float:
    return float(get_config_value("volatility", "event_kernel_bandwidth_days", 1.5))


def _default_terminal_regime_days() -> float:
    return float(get_config_value("option_chain", "terminal_regime_days", 7.0))


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Datetime inputs must be timezone-aware")
    return dt.astimezone(timezone.utc)


def _timedelta_days(delta: timedelta) -> float:
    return delta.total_seconds() / _SECONDS_PER_DAY


def _datetime_days(dt: datetime) -> float:
    return _as_utc(dt).timestamp() / _SECONDS_PER_DAY


def _event_arrays(
    events: Iterable[EventVolInput],
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    event_list = tuple(events)
    if not event_list:
        empty = np.array([], dtype=np.float64)
        return empty, empty, empty

    event_times = np.array(
        [_datetime_days(event.event_time) for event in event_list],
        dtype=np.float64,
    )
    impacts = np.array([event.vol_impact for event in event_list], dtype=np.float64)
    bandwidths = np.array([event.bandwidth_days for event in event_list], dtype=np.float64)
    return event_times, impacts, bandwidths


def _event_variance_curve(
    sample_times_days: ArrayLike,
    event_times_days: NDArray[np.float64],
    impacts: NDArray[np.float64],
    bandwidths: NDArray[np.float64],
) -> NDArray[np.float64]:
    sample_arr = np.asarray(sample_times_days, dtype=np.float64)
    if event_times_days.size == 0:
        return np.zeros_like(sample_arr, dtype=np.float64)

    offsets = event_times_days[None, :] - sample_arr[..., None]
    kernels = np.exp(-(offsets**2) / (2.0 * bandwidths[None, :] ** 2))
    return np.sum((impacts[None, :] ** 2) * kernels, axis=-1)


@dataclass(frozen=True)
class EventVolInput:
    name: str
    event_time: datetime
    vol_impact: float
    bandwidth_days: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "event_time", _as_utc(self.event_time))
        if self.bandwidth_days <= 0.0:
            raise ValueError("bandwidth_days must be positive")
        if self.vol_impact < 0.0:
            raise ValueError("vol_impact must be non-negative")


@dataclass(frozen=True)
class BaseVolEstimate:
    sigma_x: float
    variance_x: float
    observations_used: int
    meets_min_history: bool


@dataclass(frozen=True)
class CumulativeVarianceResult:
    total_variance: float
    base_variance: float
    event_variance: float
    terminal_regime: bool


def logit_returns(prices: ArrayLike) -> NDArray[np.float64]:
    """Convert bounded prices into logit-return increments."""
    price_arr = np.asarray(prices, dtype=np.float64)
    if price_arr.ndim != 1:
        price_arr = np.ravel(price_arr)
    if price_arr.size < 2:
        raise ValueError("At least two prices are required to compute logit returns")
    return np.diff(logit(price_arr))


def ewma_decay(half_life_days: float | None = None) -> float:
    """Return the EWMA decay factor for the configured half-life."""
    half_life = _default_half_life_days() if half_life_days is None else float(half_life_days)
    if half_life <= 0.0:
        raise ValueError("half_life_days must be positive")
    return float(np.exp(-np.log(2.0) / half_life))


def ewma_variance_series(
    logit_returns: ArrayLike,
    half_life_days: float | None = None,
    observation_interval_days: float = 1.0,
    annualization_days: float = _DAYS_PER_YEAR,
) -> NDArray[np.float64]:
    """Compute annualized EWMA variance from a logit-return series."""
    returns_arr = np.asarray(logit_returns, dtype=np.float64)
    if returns_arr.ndim != 1:
        returns_arr = np.ravel(returns_arr)
    if returns_arr.size == 0:
        raise ValueError("At least one logit return is required")
    if observation_interval_days <= 0.0:
        raise ValueError("observation_interval_days must be positive")
    if annualization_days <= 0.0:
        raise ValueError("annualization_days must be positive")

    lam = ewma_decay(half_life_days)
    squared_returns = returns_arr**2
    variance = np.empty_like(squared_returns)
    variance[0] = squared_returns[0]
    for index in range(1, squared_returns.size):
        variance[index] = (1.0 - lam) * squared_returns[index] + lam * variance[index - 1]
    return variance * (annualization_days / observation_interval_days)


def estimate_base_volatility(
    prices: ArrayLike,
    half_life_days: float | None = None,
    min_history_days: int | None = None,
    observation_interval_days: float = 1.0,
) -> BaseVolEstimate:
    """Estimate the latest annualized base volatility from price history."""
    returns_arr = logit_returns(prices)
    history_requirement = (
        _default_min_history_days() if min_history_days is None else int(min_history_days)
    )
    if history_requirement < 0:
        raise ValueError("min_history_days must be non-negative")

    variance_series = ewma_variance_series(
        returns_arr,
        half_life_days=half_life_days,
        observation_interval_days=observation_interval_days,
    )
    variance_x = float(variance_series[-1])
    return BaseVolEstimate(
        sigma_x=float(np.sqrt(max(variance_x, 0.0))),
        variance_x=variance_x,
        observations_used=int(returns_arr.size),
        meets_min_history=bool(returns_arr.size >= history_requirement),
    )


def gaussian_event_kernel(
    time_offset_days: ArrayLike, bandwidth_days: float | None = None
) -> NDArray[np.float64]:
    """Evaluate the Gaussian catalyst kernel centered at zero offset."""
    bandwidth = (
        _default_event_bandwidth_days() if bandwidth_days is None else float(bandwidth_days)
    )
    if bandwidth <= 0.0:
        raise ValueError("bandwidth_days must be positive")
    offsets = np.asarray(time_offset_days, dtype=np.float64)
    return np.exp(-(offsets**2) / (2.0 * bandwidth**2))


def event_instantaneous_variance(
    current_time: datetime,
    events: Iterable[EventVolInput] = (),
) -> float:
    """Sum annualized event-driven variance contributions at a point in time."""
    event_times, impacts, bandwidths = _event_arrays(events)
    current_days = _datetime_days(current_time)
    values = np.asarray(
        _event_variance_curve(current_days, event_times, impacts, bandwidths),
        dtype=np.float64,
    )
    return float(values.reshape(-1)[0])


def integrate_cumulative_variance(
    current_time: datetime,
    expiry_time: datetime,
    resolution_time: datetime,
    base_sigma_x: float,
    events: Iterable[EventVolInput] = (),
    step_days: float = 0.25,
    terminal_regime_days: float | None = None,
) -> CumulativeVarianceResult:
    """Integrate annualized variance over the option life."""
    current_utc = _as_utc(current_time)
    expiry_utc = _as_utc(expiry_time)
    resolution_utc = _as_utc(resolution_time)

    threshold_days = (
        _default_terminal_regime_days()
        if terminal_regime_days is None
        else float(terminal_regime_days)
    )
    if threshold_days < 0.0:
        raise ValueError("terminal_regime_days must be non-negative")
    if step_days <= 0.0:
        raise ValueError("step_days must be positive")

    terminal_regime = _timedelta_days(resolution_utc - current_utc) < threshold_days
    if expiry_utc <= current_utc:
        return CumulativeVarianceResult(
            total_variance=0.0,
            base_variance=0.0,
            event_variance=0.0,
            terminal_regime=terminal_regime,
        )

    tau_days = _timedelta_days(expiry_utc - current_utc)
    tau_years = tau_days / _DAYS_PER_YEAR
    sigma = max(float(base_sigma_x), 0.0)
    base_variance = sigma**2 * tau_years

    num_steps = max(int(np.ceil(tau_days / step_days)), 1)
    sample_days = np.linspace(0.0, tau_days, num_steps + 1, dtype=np.float64)
    current_days = _datetime_days(current_utc)
    event_times, impacts, bandwidths = _event_arrays(events)
    event_values = _event_variance_curve(
        current_days + sample_days,
        event_times,
        impacts,
        bandwidths,
    )
    event_variance = float(np.trapezoid(event_values, sample_days / _DAYS_PER_YEAR))

    return CumulativeVarianceResult(
        total_variance=base_variance + event_variance,
        base_variance=base_variance,
        event_variance=event_variance,
        terminal_regime=terminal_regime,
    )
