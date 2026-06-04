"""Jump-diffusion Monte Carlo reference pricing in logit space."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray

from pm_options.core._config import get_config_value
from pm_options.core.pricer import OptionType
from pm_options.core.transforms import logit, sigmoid
from pm_options.core.volatility import EventVolInput, gaussian_event_kernel

_DAYS_PER_YEAR = 365.0
_SECONDS_PER_DAY = 24.0 * 60.0 * 60.0


def _default_risk_free_rate() -> float:
    return float(get_config_value("pricing", "risk_free_rate", 0.05))


def _default_paths() -> int:
    return int(get_config_value("pricing", "monte_carlo_paths", 50000))


def _default_lambda_base() -> float:
    return float(get_config_value("jump_diffusion", "lambda_base_per_year", 12.0))


def _default_lambda_event_scale() -> float:
    return float(get_config_value("jump_diffusion", "lambda_event_scale_per_year", 30.0))


def _default_jump_mean() -> float:
    return float(get_config_value("jump_diffusion", "jump_mean", 0.0))


def _default_jump_std() -> float:
    return float(get_config_value("jump_diffusion", "jump_std", 0.35))


def _default_steps_per_day() -> int:
    return int(get_config_value("jump_diffusion", "steps_per_day", 8))


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Datetime inputs must be timezone-aware")
    return value.astimezone(timezone.utc)


def _datetime_days(value: datetime) -> float:
    return _as_utc(value).timestamp() / _SECONDS_PER_DAY


def _resolve_sample_times(
    current_time: datetime,
    tau: float,
    steps_per_day: int,
) -> tuple[datetime, ...]:
    current_utc = _as_utc(current_time)
    tau_days = max(float(tau), 0.0) * _DAYS_PER_YEAR
    num_steps = max(int(np.ceil(tau_days * steps_per_day)), 1)
    sample_days = np.linspace(0.0, tau_days, num_steps + 1)
    return tuple(
        current_utc + timedelta(seconds=int(round(day * _SECONDS_PER_DAY)))
        for day in sample_days
    )


def jump_intensity_series(
    sample_times: Sequence[datetime],
    events: Iterable[EventVolInput] = (),
    lambda_base: float | None = None,
    lambda_event_scale: float | None = None,
) -> NDArray[np.float64]:
    """Return annualized jump intensity across a series of sample timestamps."""
    times = tuple(_as_utc(sample_time) for sample_time in sample_times)
    if not times:
        return np.array([], dtype=np.float64)

    base = _default_lambda_base() if lambda_base is None else float(lambda_base)
    event_scale = (
        _default_lambda_event_scale()
        if lambda_event_scale is None
        else float(lambda_event_scale)
    )
    if base < 0.0:
        raise ValueError("lambda_base must be non-negative")
    if event_scale < 0.0:
        raise ValueError("lambda_event_scale must be non-negative")

    intensities = np.full(len(times), base, dtype=np.float64)
    event_list = tuple(events)
    if not event_list:
        return intensities

    sample_days = np.array([_datetime_days(sample_time) for sample_time in times], dtype=np.float64)
    for event in event_list:
        offsets = _datetime_days(event.event_time) - sample_days
        intensities += event_scale * event.vol_impact * gaussian_event_kernel(
            offsets,
            bandwidth_days=event.bandwidth_days,
        )
    return intensities


def _integrated_jump_intensity(
    *,
    current_time: datetime,
    tau: float,
    events: Iterable[EventVolInput] = (),
    lambda_base: float | None = None,
    lambda_event_scale: float | None = None,
    steps_per_day: int,
) -> float:
    if tau <= 0.0:
        return 0.0
    sample_times = _resolve_sample_times(current_time, tau, steps_per_day)
    intensities = jump_intensity_series(
        sample_times,
        events=events,
        lambda_base=lambda_base,
        lambda_event_scale=lambda_event_scale,
    )
    sample_days = np.array([_datetime_days(sample_time) for sample_time in sample_times], dtype=np.float64)
    elapsed_years = (sample_days - sample_days[0]) / _DAYS_PER_YEAR
    return float(np.trapezoid(intensities, elapsed_years))


def _draw_terminal_prices(
    *,
    p: float,
    tau: float,
    sigma_x: float,
    events: Iterable[EventVolInput] = (),
    current_time: datetime,
    paths: int,
    lambda_base: float | None = None,
    lambda_event_scale: float | None = None,
    jump_mean: float | None = None,
    jump_std: float | None = None,
    steps_per_day: int,
    seed: int | None = None,
) -> NDArray[np.float64]:
    prob = float(np.clip(p, 1e-15, 1.0 - 1e-15))
    tau_clamped = max(float(tau), 0.0)
    if tau_clamped == 0.0:
        return np.full(paths, prob, dtype=np.float64)

    sigma = max(float(sigma_x), 0.0)
    rng = np.random.default_rng(seed)
    total_paths = max(int(paths), 2)
    half_paths = total_paths // 2
    total_paths = half_paths * 2

    lambda_total = _integrated_jump_intensity(
        current_time=current_time,
        tau=tau_clamped,
        events=events,
        lambda_base=lambda_base,
        lambda_event_scale=lambda_event_scale,
        steps_per_day=steps_per_day,
    )
    jump_loc = _default_jump_mean() if jump_mean is None else float(jump_mean)
    jump_scale = _default_jump_std() if jump_std is None else float(jump_std)

    normals = rng.standard_normal(half_paths)
    counts = rng.poisson(lambda_total, size=half_paths)
    jump_scales = np.sqrt(counts) * jump_scale
    jump_component = rng.normal(
        loc=counts * jump_loc,
        scale=jump_scales,
    )
    diffusion = sigma * np.sqrt(tau_clamped) * normals
    x0 = logit(prob)
    terminal_x = np.concatenate(
        [
            x0 + diffusion + jump_component,
            x0 - diffusion + jump_component,
        ]
    )
    return np.asarray(sigmoid(terminal_x), dtype=np.float64)


@dataclass(frozen=True)
class JumpDiffusionPriceResult:
    price: float
    standard_error: float
    paths_used: int


@dataclass(frozen=True)
class JumpDiffusionGridResult:
    prices: NDArray[np.float64]
    standard_errors: NDArray[np.float64]
    paths_used: int


def price_jump_diffusion_grid(
    p: float,
    strikes: ArrayLike,
    taus: ArrayLike,
    sigmas_x: ArrayLike,
    option_type: OptionType,
    events_by_expiry: Sequence[Sequence[EventVolInput]] | None = None,
    r: float | None = None,
    paths: int | None = None,
    steps_per_day: int | None = None,
    seed: int | None = None,
    current_time: datetime | None = None,
    lambda_base: float | None = None,
    lambda_event_scale: float | None = None,
    jump_mean: float | None = None,
    jump_std: float | None = None,
) -> JumpDiffusionGridResult:
    """Price a strike/expiry grid with a logit-space jump-diffusion model."""
    rate = _default_risk_free_rate() if r is None else float(r)
    total_paths = _default_paths() if paths is None else int(paths)
    steps = _default_steps_per_day() if steps_per_day is None else int(steps_per_day)
    if total_paths <= 0:
        raise ValueError("paths must be positive")
    if steps <= 0:
        raise ValueError("steps_per_day must be positive")

    now = datetime.now(timezone.utc) if current_time is None else _as_utc(current_time)
    strikes_arr = np.asarray(strikes, dtype=np.float64)
    taus_arr = np.maximum(np.asarray(taus, dtype=np.float64), 0.0)
    sigma_input = np.asarray(sigmas_x, dtype=np.float64)
    sigma_grid = np.broadcast_to(sigma_input, (taus_arr.size, strikes_arr.size))
    if events_by_expiry is None:
        event_rows: tuple[tuple[EventVolInput, ...], ...] = tuple(() for _ in taus_arr)
    else:
        if len(events_by_expiry) != taus_arr.size:
            raise ValueError("events_by_expiry must align with taus")
        event_rows = tuple(tuple(row) for row in events_by_expiry)

    prices = np.empty((taus_arr.size, strikes_arr.size), dtype=np.float64)
    standard_errors = np.empty_like(prices)
    seed_sequence = None if seed is None else np.random.SeedSequence(seed)
    num_cells = taus_arr.size * strikes_arr.size
    child_seeds = [None] * num_cells if seed_sequence is None else seed_sequence.spawn(num_cells)

    for expiry_index, tau in enumerate(taus_arr):
        for strike_index, strike in enumerate(strikes_arr):
            seed_index = expiry_index * strikes_arr.size + strike_index
            terminal_prices = _draw_terminal_prices(
                p=p,
                tau=float(tau),
                sigma_x=float(sigma_grid[expiry_index, strike_index]),
                events=event_rows[expiry_index],
                current_time=now,
                paths=total_paths,
                lambda_base=lambda_base,
                lambda_event_scale=lambda_event_scale,
                jump_mean=jump_mean,
                jump_std=jump_std,
                steps_per_day=steps,
                seed=None
                if child_seeds[seed_index] is None
                else int(child_seeds[seed_index].generate_state(1)[0]),
            )
            discount = np.exp(-rate * float(tau))
            if option_type == "call":
                payoffs = discount * np.maximum(terminal_prices - strike, 0.0)
            elif option_type == "put":
                payoffs = discount * np.maximum(strike - terminal_prices, 0.0)
            else:
                raise ValueError(f"Unsupported option_type={option_type!r}")
            prices[expiry_index, strike_index] = np.mean(payoffs)
            standard_errors[expiry_index, strike_index] = np.std(payoffs, ddof=1) / np.sqrt(payoffs.shape[0])

    return JumpDiffusionGridResult(
        prices=prices,
        standard_errors=standard_errors,
        paths_used=int(total_paths if total_paths % 2 == 0 else total_paths - 1),
    )


def price_jump_diffusion_option(
    p: float,
    strike: float,
    tau: float,
    sigma_x: float,
    option_type: OptionType,
    events: Iterable[EventVolInput] = (),
    r: float | None = None,
    paths: int | None = None,
    steps_per_day: int | None = None,
    seed: int | None = None,
    current_time: datetime | None = None,
    lambda_base: float | None = None,
    lambda_event_scale: float | None = None,
    jump_mean: float | None = None,
    jump_std: float | None = None,
) -> JumpDiffusionPriceResult:
    """Price a single option with jump-diffusion Monte Carlo."""
    grid_result = price_jump_diffusion_grid(
        p=p,
        strikes=np.array([strike], dtype=np.float64),
        taus=np.array([tau], dtype=np.float64),
        sigmas_x=np.array([[sigma_x]], dtype=np.float64),
        option_type=option_type,
        events_by_expiry=(tuple(events),),
        r=r,
        paths=paths,
        steps_per_day=steps_per_day,
        seed=seed,
        current_time=current_time,
        lambda_base=lambda_base,
        lambda_event_scale=lambda_event_scale,
        jump_mean=jump_mean,
        jump_std=jump_std,
    )
    return JumpDiffusionPriceResult(
        price=float(grid_result.prices[0, 0]),
        standard_error=float(grid_result.standard_errors[0, 0]),
        paths_used=grid_result.paths_used,
    )
