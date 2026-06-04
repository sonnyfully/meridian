"""Tests for core/vol_surface.py."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from pm_options.core.validation import validate_option_grid
from pm_options.core.vol_surface import (
    build_vol_surface,
    smile_adjustment,
    surface_cumulative_variances,
    surface_moneyness,
)
from pm_options.data.event_calendar import relevant_events_for_expiry


def _utc(year: int, month: int, day: int, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


class TestSurfaceConstruction:
    """Shape and baseline construction behavior."""

    def test_surface_result_shapes_and_positive_outputs(self):
        strikes = np.array([0.35, 0.50, 0.65], dtype=np.float64)
        current = _utc(2026, 4, 1)
        expiries = [current + timedelta(days=7), current + timedelta(days=14)]
        result = build_vol_surface(
            underlying_price=0.5,
            strikes=strikes,
            current_time=current,
            expiry_times=expiries,
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.8,
        )

        assert result.implied_vols.shape == (2, 3)
        assert result.cumulative_variances.shape == (2, 3)
        assert result.call_prices.shape == (2, 3)
        assert result.put_prices.shape == (2, 3)
        assert np.all(result.implied_vols > 0.0)
        assert np.all(result.cumulative_variances > 0.0)

    def test_atm_vol_matches_tenor_base_when_spot_is_half_and_smile_disabled(self):
        strikes = np.array([0.35, 0.50, 0.65], dtype=np.float64)
        current = _utc(2026, 4, 1)
        expiries = [current + timedelta(days=10)]
        result = build_vol_surface(
            underlying_price=0.5,
            strikes=strikes,
            current_time=current,
            expiry_times=expiries,
            resolution_time=current + timedelta(days=40),
            base_sigma_x=0.8,
            curvature=0.0,
            skew_strength=0.0,
        )
        assert result.implied_vols[0, 1] == pytest.approx(0.8, abs=1e-8)

    def test_invalid_inputs_raise(self):
        current = _utc(2026, 4, 1)
        with pytest.raises(ValueError):
            build_vol_surface(
                underlying_price=0.5,
                strikes=[],
                current_time=current,
                expiry_times=[current + timedelta(days=10)],
                resolution_time=current + timedelta(days=20),
                base_sigma_x=0.8,
            )
        with pytest.raises(ValueError):
            build_vol_surface(
                underlying_price=0.5,
                strikes=[0.5],
                current_time=current,
                expiry_times=[],
                resolution_time=current + timedelta(days=20),
                base_sigma_x=0.8,
            )
        with pytest.raises(ValueError):
            build_vol_surface(
                underlying_price=0.5,
                strikes=[0.5],
                current_time=current,
                expiry_times=[current + timedelta(days=10)],
                resolution_time=current + timedelta(days=5),
                base_sigma_x=0.8,
            )
        with pytest.raises(ValueError):
            build_vol_surface(
                underlying_price=0.5,
                strikes=[0.5],
                current_time=current,
                expiry_times=[current + timedelta(days=10)],
                resolution_time=current + timedelta(days=20),
                base_sigma_x=0.0,
            )
        with pytest.raises(ValueError):
            build_vol_surface(
                underlying_price=0.5,
                strikes=[0.5],
                current_time=datetime(2026, 4, 1),
                expiry_times=[current + timedelta(days=10)],
                resolution_time=current + timedelta(days=20),
                base_sigma_x=0.8,
            )


class TestSmileBehavior:
    """Strike smile and skew behavior."""

    def test_surface_moneyness_uses_logit_space(self):
        strikes = np.array([0.35, 0.50, 0.65], dtype=np.float64)
        moneyness = surface_moneyness(0.5, strikes)
        assert moneyness[1] == pytest.approx(0.0, abs=1e-12)
        assert moneyness[0] == pytest.approx(-moneyness[2], rel=1e-10)

    def test_smile_is_symmetric_near_half(self):
        strikes = np.array([0.35, 0.50, 0.65], dtype=np.float64)
        multipliers = smile_adjustment(0.5, strikes, 0.8)
        assert multipliers[0] == pytest.approx(multipliers[2], rel=1e-10)
        assert multipliers[1] < multipliers[0]

    def test_skew_appears_near_boundary(self):
        strikes = np.array([0.65, 0.85, 0.95], dtype=np.float64)
        multipliers = smile_adjustment(0.85, strikes, 0.8)
        assert multipliers[0] > multipliers[2]

    def test_further_otm_has_higher_vol_with_positive_curvature(self):
        strikes = np.array([0.45, 0.50, 0.70], dtype=np.float64)
        multipliers = smile_adjustment(0.5, strikes, 0.8, curvature=0.06, skew_strength=0.0)
        assert multipliers[2] > multipliers[0] > multipliers[1]


class TestTenorAndEventBehavior:
    """Tenor/event structure behavior."""

    def test_surface_is_flat_by_strike_when_smile_disabled_and_no_events(self):
        strikes = np.array([0.35, 0.50, 0.65], dtype=np.float64)
        current = _utc(2026, 4, 1)
        expiries = [current + timedelta(days=7), current + timedelta(days=14)]
        implied_vols, cumulative_variances = surface_cumulative_variances(
            underlying_price=0.5,
            strikes=strikes,
            current_time=current,
            expiry_times=expiries,
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.8,
            events=(),
            curvature=0.0,
            skew_strength=0.0,
        )
        assert np.allclose(implied_vols[0], implied_vols[0, 0])
        assert np.allclose(implied_vols[1], implied_vols[1, 0])
        assert np.allclose(cumulative_variances[0], cumulative_variances[0, 0])

    def test_expiry_after_event_has_higher_tenor_vol(self):
        current = _utc(2026, 4, 1)
        strikes = np.array([0.5], dtype=np.float64)
        events = relevant_events_for_expiry(
            "KXCPI",
            current,
            current + timedelta(days=20),
        )
        implied_vols, _ = surface_cumulative_variances(
            underlying_price=0.5,
            strikes=strikes,
            current_time=current,
            expiry_times=[current + timedelta(days=4), current + timedelta(days=12)],
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.7,
            events=events,
            curvature=0.0,
            skew_strength=0.0,
        )
        assert implied_vols[1, 0] > implied_vols[0, 0]


class TestSurfaceDiagnostics:
    """Validator and diagnostic behavior."""

    def test_normal_surface_has_clean_butterfly_diagnostics(self):
        current = _utc(2026, 4, 1)
        result = build_vol_surface(
            underlying_price=0.5,
            strikes=np.array([0.35, 0.50, 0.65], dtype=np.float64),
            current_time=current,
            expiry_times=[current + timedelta(days=7), current + timedelta(days=14)],
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.8,
        )
        assert result.diagnostics.butterfly_ok is True
        assert all(issue.check != "butterfly" for issue in result.diagnostics.issues)

    def test_calendar_issues_suppressed_when_allowed(self):
        current = _utc(2026, 4, 1)
        events = relevant_events_for_expiry(
            "KXCPI",
            current,
            current + timedelta(days=20),
        )
        result = build_vol_surface(
            underlying_price=0.5,
            strikes=np.array([0.35, 0.50, 0.65], dtype=np.float64),
            current_time=current,
            expiry_times=[current + timedelta(days=4), current + timedelta(days=12)],
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.7,
            events=events,
            curvature=0.0,
            skew_strength=0.0,
            allow_event_calendar_violations=True,
        )
        assert result.diagnostics.calendar_ok is True
        assert all(issue.check != "calendar_spread" for issue in result.diagnostics.issues)

    def test_calendar_issues_surface_when_not_allowed(self):
        current = _utc(2026, 4, 1)
        result = build_vol_surface(
            underlying_price=0.5,
            strikes=np.array([0.35, 0.50, 0.65], dtype=np.float64),
            current_time=current,
            expiry_times=[current + timedelta(days=4), current + timedelta(days=12)],
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.7,
            curvature=0.0,
            skew_strength=0.0,
        )
        broken_calls = result.call_prices.copy()
        broken_calls[1, 1] = broken_calls[0, 1] - 0.01
        report = validate_option_grid(
            p=result.underlying_price,
            strikes=result.strikes,
            taus=result.taus,
            call_prices=broken_calls,
            put_prices=result.put_prices,
            cumulative_variances=result.cumulative_variances,
            allow_calendar_violations=False,
        )
        calendar_issues = [issue for issue in report.issues if issue.check == "calendar_spread"]
        assert calendar_issues
        assert calendar_issues[0].location["expiry_index"] == 0

    def test_surface_prices_remain_validator_compatible(self):
        current = _utc(2026, 4, 1)
        result = build_vol_surface(
            underlying_price=0.5,
            strikes=np.array([0.35, 0.50, 0.65], dtype=np.float64),
            current_time=current,
            expiry_times=[current + timedelta(days=7), current + timedelta(days=14)],
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.8,
        )
        report = validate_option_grid(
            p=result.underlying_price,
            strikes=result.strikes,
            taus=result.taus,
            call_prices=result.call_prices,
            put_prices=result.put_prices,
            cumulative_variances=result.cumulative_variances,
            allow_calendar_violations=True,
        )
        assert report.passed is True
