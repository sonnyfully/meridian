"""Tests for core/volatility.py."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from math import erf, sqrt

import numpy as np
import pytest

from pm_options.core.pricer import price_call
from pm_options.core.transforms import logit, sigmoid
from pm_options.core.volatility import (
    BaseVolEstimate,
    EventVolInput,
    estimate_base_volatility,
    event_instantaneous_variance,
    ewma_decay,
    ewma_variance_series,
    gaussian_event_kernel,
    integrate_cumulative_variance,
    logit_returns,
)


def _utc(year: int, month: int, day: int, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


class TestBaseVolatility:
    """EWMA base-vol behavior."""

    def test_logit_returns_match_manual_difference(self):
        prices = np.array([0.40, 0.45, 0.42, 0.48], dtype=np.float64)
        returns = logit_returns(prices)
        expected = np.diff(logit(prices))
        np.testing.assert_allclose(returns, expected)

    def test_ewma_decay_matches_half_life_formula(self):
        decay = ewma_decay(half_life_days=5.0)
        expected = np.exp(-np.log(2.0) / 5.0)
        assert decay == pytest.approx(expected)

    def test_ewma_estimate_converges_on_constant_vol_paths(self, rng: np.random.Generator):
        sigma_x = 0.8
        num_days = 2_000
        returns = rng.normal(0.0, sigma_x / np.sqrt(365.0), size=num_days)
        x_path = np.concatenate([[0.0], np.cumsum(returns)])
        prices = sigmoid(x_path)

        estimate = estimate_base_volatility(prices, half_life_days=5.0, min_history_days=30)

        assert isinstance(estimate, BaseVolEstimate)
        assert estimate.meets_min_history is True
        assert estimate.sigma_x == pytest.approx(sigma_x, abs=0.12)

    def test_insufficient_history_sets_flag_but_returns_numeric_estimate(self):
        prices = np.array([0.45, 0.47, 0.46, 0.48, 0.49], dtype=np.float64)
        estimate = estimate_base_volatility(prices, min_history_days=30)
        assert estimate.meets_min_history is False
        assert np.isfinite(estimate.sigma_x)
        assert estimate.observations_used == 4

    def test_fewer_than_two_prices_raises(self):
        with pytest.raises(ValueError):
            estimate_base_volatility(np.array([0.5]))

    def test_ewma_variance_series_annualizes(self):
        returns = np.array([0.01, 0.02], dtype=np.float64)
        series = ewma_variance_series(
            returns,
            half_life_days=5.0,
            observation_interval_days=1.0,
            annualization_days=365.0,
        )
        assert series[0] == pytest.approx(0.01**2 * 365.0)
        assert series.shape == (2,)


class TestEventVolatility:
    """Catalyst-kernel behavior."""

    def test_gaussian_kernel_peaks_at_zero_and_is_symmetric(self):
        offsets = np.array([-2.0, -1.0, 0.0, 1.0, 2.0], dtype=np.float64)
        values = gaussian_event_kernel(offsets, bandwidth_days=1.5)
        assert values[2] == pytest.approx(1.0)
        assert values[0] == pytest.approx(values[-1])
        assert values[1] == pytest.approx(values[-2])

    def test_event_variance_increases_near_event(self):
        event = EventVolInput(
            name="FOMC",
            event_time=_utc(2026, 5, 6, 14),
            vol_impact=0.4,
            bandwidth_days=1.5,
        )
        near = event_instantaneous_variance(_utc(2026, 5, 6, 12), [event])
        far = event_instantaneous_variance(_utc(2026, 5, 1, 12), [event])
        assert near > far

    def test_multiple_events_add_linearly(self):
        event_a = EventVolInput(
            name="A",
            event_time=_utc(2026, 4, 10, 8),
            vol_impact=0.3,
            bandwidth_days=1.0,
        )
        event_b = EventVolInput(
            name="B",
            event_time=_utc(2026, 4, 11, 8),
            vol_impact=0.25,
            bandwidth_days=1.5,
        )
        current_time = _utc(2026, 4, 10, 12)
        combined = event_instantaneous_variance(current_time, [event_a, event_b])
        separate = event_instantaneous_variance(current_time, [event_a]) + event_instantaneous_variance(
            current_time, [event_b]
        )
        assert combined == pytest.approx(separate)

    def test_naive_datetimes_are_rejected(self):
        event = EventVolInput(
            name="Aware event",
            event_time=_utc(2026, 4, 10),
            vol_impact=0.3,
            bandwidth_days=1.0,
        )
        with pytest.raises(ValueError):
            event_instantaneous_variance(datetime(2026, 4, 10), [event])


class TestCumulativeVariance:
    """Integrated variance over option lifetimes."""

    def test_event_free_variance_reduces_to_sigma_squared_tau(self):
        result = integrate_cumulative_variance(
            current_time=_utc(2026, 4, 1),
            expiry_time=_utc(2026, 4, 11),
            resolution_time=_utc(2026, 4, 30),
            base_sigma_x=0.8,
            events=(),
            step_days=0.25,
        )
        expected = 0.8**2 * (10.0 / 365.0)
        assert result.base_variance == pytest.approx(expected)
        assert result.event_variance == pytest.approx(0.0)
        assert result.total_variance == pytest.approx(expected)

    def test_expiry_after_event_has_higher_total_variance(self):
        current = _utc(2026, 4, 1)
        event = EventVolInput(
            name="CPI",
            event_time=current + timedelta(days=5),
            vol_impact=0.3,
            bandwidth_days=1.0,
        )
        before = integrate_cumulative_variance(
            current_time=current,
            expiry_time=current + timedelta(days=4),
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.6,
            events=[event],
        )
        after = integrate_cumulative_variance(
            current_time=current,
            expiry_time=current + timedelta(days=6),
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.6,
            events=[event],
        )
        assert after.total_variance > before.total_variance
        assert after.event_variance > before.event_variance

    def test_expired_option_returns_zero_variance(self):
        current = _utc(2026, 4, 10)
        result = integrate_cumulative_variance(
            current_time=current,
            expiry_time=current,
            resolution_time=current + timedelta(days=10),
            base_sigma_x=0.7,
        )
        assert result.total_variance == 0.0
        assert result.base_variance == 0.0
        assert result.event_variance == 0.0

    def test_terminal_flag_flips_around_threshold(self):
        current = _utc(2026, 4, 1)
        normal = integrate_cumulative_variance(
            current_time=current,
            expiry_time=current + timedelta(days=2),
            resolution_time=current + timedelta(days=8),
            base_sigma_x=0.7,
            terminal_regime_days=7.0,
        )
        terminal = integrate_cumulative_variance(
            current_time=current,
            expiry_time=current + timedelta(days=2),
            resolution_time=current + timedelta(days=6),
            base_sigma_x=0.7,
            terminal_regime_days=7.0,
        )
        assert normal.terminal_regime is False
        assert terminal.terminal_regime is True

    def test_numerical_integration_matches_analytic_single_event(self):
        current = _utc(2026, 4, 1)
        expiry = current + timedelta(days=10)
        event_time = current + timedelta(days=5)
        event = EventVolInput(
            name="FOMC",
            event_time=event_time,
            vol_impact=0.4,
            bandwidth_days=1.5,
        )
        result = integrate_cumulative_variance(
            current_time=current,
            expiry_time=expiry,
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.0,
            events=[event],
            step_days=0.25,
        )

        start_days = 0.0
        end_days = 10.0
        event_day = 5.0
        bandwidth = 1.5
        scale = event.vol_impact**2 * bandwidth * sqrt(np.pi / 2.0) / 365.0
        analytic = scale * (
            erf((end_days - event_day) / (sqrt(2.0) * bandwidth))
            - erf((start_days - event_day) / (sqrt(2.0) * bandwidth))
        )
        assert result.event_variance == pytest.approx(analytic, rel=0.01, abs=1e-6)

    def test_post_event_expiry_produces_higher_atm_call_price(self):
        current = _utc(2026, 4, 1)
        resolution = current + timedelta(days=30)
        event = EventVolInput(
            name="CPI",
            event_time=current + timedelta(days=5),
            vol_impact=0.35,
            bandwidth_days=1.0,
        )

        before = integrate_cumulative_variance(
            current_time=current,
            expiry_time=current + timedelta(days=4),
            resolution_time=resolution,
            base_sigma_x=0.7,
            events=[event],
        )
        after = integrate_cumulative_variance(
            current_time=current,
            expiry_time=current + timedelta(days=6),
            resolution_time=resolution,
            base_sigma_x=0.7,
            events=[event],
        )

        before_price = price_call(0.5, 0.5, 4.0 / 365.0, before.total_variance, r=0.05)
        after_price = price_call(0.5, 0.5, 6.0 / 365.0, after.total_variance, r=0.05)
        assert after_price > before_price
