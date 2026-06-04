"""Simplified event-aware volatility surface construction."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

import numpy as np
from numpy.typing import ArrayLike, NDArray

from pm_options.core.pricer import price_grid
from pm_options.core.transforms import logit
from pm_options.core.validation import ValidationIssue, validate_option_grid
from pm_options.core.volatility import EventVolInput, integrate_cumulative_variance

_DAYS_PER_YEAR = 365.0
_DEFAULT_CURVATURE = 0.06
_DEFAULT_SKEW_STRENGTH = 0.18
_DEFAULT_VOL_FLOOR_MULTIPLIER = 0.5
_SIGMA_FLOOR = 1e-6


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Datetime inputs must be timezone-aware")
    return dt.astimezone(timezone.utc)


def _tau_years(current_time: datetime, expiry_time: datetime) -> float:
    current_utc = _as_utc(current_time)
    expiry_utc = _as_utc(expiry_time)
    return max((expiry_utc - current_utc).total_seconds(), 0.0) / (24.0 * 60.0 * 60.0 * _DAYS_PER_YEAR)


@dataclass(frozen=True)
class SurfaceDiagnostics:
    butterfly_ok: bool
    calendar_ok: bool
    issues: list[ValidationIssue]


@dataclass(frozen=True)
class VolSurfaceResult:
    underlying_price: float
    strikes: NDArray[np.float64]
    taus: NDArray[np.float64]
    base_sigma_x: float
    implied_vols: NDArray[np.float64]
    cumulative_variances: NDArray[np.float64]
    call_prices: NDArray[np.float64]
    put_prices: NDArray[np.float64]
    diagnostics: SurfaceDiagnostics


def surface_moneyness(p: float, strikes: ArrayLike) -> NDArray[np.float64]:
    """Return logit-space moneyness for a strike grid."""
    strikes_arr = np.asarray(strikes, dtype=np.float64)
    if strikes_arr.size == 0:
        raise ValueError("strikes must be non-empty")
    return logit(strikes_arr) - logit(float(p))


def smile_adjustment(
    p: float,
    strikes: ArrayLike,
    base_sigma_x: float,
    curvature: float | None = None,
    skew_strength: float | None = None,
    vol_floor_multiplier: float = _DEFAULT_VOL_FLOOR_MULTIPLIER,
) -> NDArray[np.float64]:
    """Return multiplicative volatility smile adjustments."""
    sigma = float(base_sigma_x)
    if not np.isfinite(sigma) or sigma <= 0.0:
        raise ValueError("base_sigma_x must be positive and finite")
    if vol_floor_multiplier <= 0.0:
        raise ValueError("vol_floor_multiplier must be positive")

    curve = _DEFAULT_CURVATURE if curvature is None else float(curvature)
    skew = _DEFAULT_SKEW_STRENGTH if skew_strength is None else float(skew_strength)
    moneyness = surface_moneyness(p, strikes)
    quadratic = 1.0 + curve * moneyness**2
    skew_term = 1.0 - skew * (float(p) - 0.5) * moneyness
    multiplier = np.maximum(vol_floor_multiplier, quadratic * skew_term)
    return np.asarray(multiplier, dtype=np.float64)


def surface_cumulative_variances(
    underlying_price: float,
    strikes: ArrayLike,
    current_time: datetime,
    expiry_times: Iterable[datetime],
    resolution_time: datetime,
    base_sigma_x: float,
    events: Iterable[EventVolInput] = (),
    curvature: float | None = None,
    skew_strength: float | None = None,
    vol_floor_multiplier: float = _DEFAULT_VOL_FLOOR_MULTIPLIER,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Build strike-aware implied-vol and cumulative-variance grids."""
    current_utc = _as_utc(current_time)
    resolution_utc = _as_utc(resolution_time)
    strikes_arr = np.asarray(strikes, dtype=np.float64)
    expiry_list = tuple(_as_utc(expiry) for expiry in expiry_times)

    if strikes_arr.size == 0:
        raise ValueError("strikes must be non-empty")
    if not expiry_list:
        raise ValueError("expiry_times must be non-empty")
    if not np.isfinite(base_sigma_x) or float(base_sigma_x) <= 0.0:
        raise ValueError("base_sigma_x must be positive and finite")
    if any(expiry <= current_utc for expiry in expiry_list):
        raise ValueError("expiry_times must be after current_time")
    if any(expiry > resolution_utc for expiry in expiry_list):
        raise ValueError("expiry_times must not be after resolution_time")

    taus = np.array([_tau_years(current_utc, expiry) for expiry in expiry_list], dtype=np.float64)
    smile_multiplier = smile_adjustment(
        underlying_price,
        strikes_arr,
        float(base_sigma_x),
        curvature=curvature,
        skew_strength=skew_strength,
        vol_floor_multiplier=vol_floor_multiplier,
    )

    implied_vols = np.empty((len(expiry_list), strikes_arr.size), dtype=np.float64)
    cumulative_variances = np.empty_like(implied_vols)
    for expiry_index, expiry in enumerate(expiry_list):
        variance_result = integrate_cumulative_variance(
            current_time=current_utc,
            expiry_time=expiry,
            resolution_time=resolution_utc,
            base_sigma_x=float(base_sigma_x),
            events=events,
        )
        tau = taus[expiry_index]
        tenor_sigma = float(base_sigma_x)
        if tau > 0.0 and variance_result.total_variance > 0.0:
            tenor_sigma = max(np.sqrt(variance_result.total_variance / tau), _SIGMA_FLOOR)
        sigma_surface = np.maximum(tenor_sigma * smile_multiplier, _SIGMA_FLOOR)
        implied_vols[expiry_index] = sigma_surface
        cumulative_variances[expiry_index] = sigma_surface**2 * tau

    return implied_vols, cumulative_variances


def build_vol_surface(
    underlying_price: float,
    strikes: ArrayLike,
    current_time: datetime,
    expiry_times: Iterable[datetime],
    resolution_time: datetime,
    base_sigma_x: float,
    events: Iterable[EventVolInput] = (),
    curvature: float | None = None,
    skew_strength: float | None = None,
    r: float | None = None,
    allow_event_calendar_violations: bool = True,
) -> VolSurfaceResult:
    """Build an engine-ready volatility surface with validation diagnostics."""
    current_utc = _as_utc(current_time)
    expiry_list = tuple(_as_utc(expiry) for expiry in expiry_times)
    strikes_arr = np.asarray(strikes, dtype=np.float64)
    taus = np.array([_tau_years(current_utc, expiry) for expiry in expiry_list], dtype=np.float64)

    implied_vols, cumulative_variances = surface_cumulative_variances(
        underlying_price=underlying_price,
        strikes=strikes_arr,
        current_time=current_utc,
        expiry_times=expiry_list,
        resolution_time=resolution_time,
        base_sigma_x=base_sigma_x,
        events=events,
        curvature=curvature,
        skew_strength=skew_strength,
    )
    priced = price_grid(
        underlying_price,
        strikes_arr,
        taus,
        cumulative_variances,
        r=r,
    )
    report = validate_option_grid(
        p=underlying_price,
        strikes=strikes_arr,
        taus=taus,
        call_prices=priced["calls"],
        put_prices=priced["puts"],
        r=r,
        cumulative_variances=cumulative_variances,
        allow_calendar_violations=allow_event_calendar_violations,
    )
    diagnostics = SurfaceDiagnostics(
        butterfly_ok=all(issue.check != "butterfly" for issue in report.issues),
        calendar_ok=all(issue.check != "calendar_spread" for issue in report.issues),
        issues=report.issues,
    )
    return VolSurfaceResult(
        underlying_price=float(underlying_price),
        strikes=np.asarray(strikes_arr, dtype=np.float64),
        taus=taus,
        base_sigma_x=float(base_sigma_x),
        implied_vols=implied_vols,
        cumulative_variances=cumulative_variances,
        call_prices=priced["calls"],
        put_prices=priced["puts"],
        diagnostics=diagnostics,
    )
