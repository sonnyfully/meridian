"""Tests for core/greeks.py."""

from __future__ import annotations

import numpy as np
import pytest

from pm_options.core.greeks import compute_greeks, compute_greeks_grid


class TestGreekSigns:
    """Basic sign and range expectations."""

    @pytest.mark.parametrize("strike", [0.35, 0.50, 0.65])
    def test_call_greeks_have_expected_signs(self, strike: float):
        greeks = compute_greeks(
            p=0.5,
            strike=strike,
            tau=30 / 365,
            sigma_x=0.8,
            option_type="call",
            r=0.05,
        )
        assert 0.0 <= greeks.delta <= 1.0
        assert greeks.gamma >= 0.0
        assert greeks.vega >= 0.0

    @pytest.mark.parametrize("strike", [0.35, 0.50, 0.65])
    def test_put_delta_is_negative(self, strike: float):
        greeks = compute_greeks(
            p=0.5,
            strike=strike,
            tau=30 / 365,
            sigma_x=0.8,
            option_type="put",
            r=0.05,
        )
        assert -1.0 <= greeks.delta <= 0.0
        assert greeks.gamma >= 0.0


class TestGreekRelationships:
    """Analytical relationships that should approximately hold."""

    @pytest.mark.parametrize("strike", [0.35, 0.50, 0.65])
    def test_put_call_delta_relationship(self, strike: float):
        call = compute_greeks(
            p=0.5,
            strike=strike,
            tau=30 / 365,
            sigma_x=0.8,
            option_type="call",
            r=0.05,
        )
        put = compute_greeks(
            p=0.5,
            strike=strike,
            tau=30 / 365,
            sigma_x=0.8,
            option_type="put",
            r=0.05,
        )
        assert call.delta - put.delta == pytest.approx(1.0, abs=0.03)

    def test_boundary_uses_one_sided_difference(self):
        greeks = compute_greeks(
            p=0.998,
            strike=0.8,
            tau=14 / 365,
            sigma_x=0.9,
            option_type="call",
            r=0.05,
        )
        assert np.isfinite(greeks.delta)
        assert np.isfinite(greeks.gamma)


class TestThetaInversion:
    """Prediction-market options can have positive theta around catalysts."""

    @staticmethod
    def _event_variance(sigma_x: np.ndarray | float, tau: np.ndarray | float) -> np.ndarray:
        tau_arr = np.maximum(np.asarray(tau, dtype=np.float64), 0.0)
        sigma_arr = np.asarray(sigma_x, dtype=np.float64)
        # Synthetic term structure used only to verify that the theta
        # implementation can surface event-driven inversion.
        event_pressure = 0.002 / (tau_arr + 2.0 / 365.0)
        return sigma_arr**2 * tau_arr + event_pressure

    def test_theta_can_be_positive_before_event(self):
        greeks = compute_greeks(
            p=0.5,
            strike=0.5,
            tau=10 / 365,
            sigma_x=0.8,
            option_type="call",
            r=0.05,
            cumulative_variance_fn=self._event_variance,
        )
        assert greeks.theta > 0.0
        assert greeks.theta_inverted is True


class TestGridGreeks:
    """Vectorized grid output should align with scalar results."""

    def test_grid_shape_and_scalar_consistency(self):
        strikes = np.array([0.35, 0.50, 0.65])
        taus = np.array([14 / 365, 30 / 365])
        sigma_x = np.full((2, 3), 0.8)

        grid = compute_greeks_grid(
            p=0.5,
            strikes=strikes,
            taus=taus,
            sigma_x=sigma_x,
            option_type="call",
            r=0.05,
        )

        assert grid["delta"].shape == (2, 3)
        assert grid["gamma"].shape == (2, 3)
        assert grid["theta_inverted"].shape == (2, 3)

        scalar = compute_greeks(
            p=0.5,
            strike=0.50,
            tau=30 / 365,
            sigma_x=0.8,
            option_type="call",
            r=0.05,
        )
        assert grid["delta"][1, 1] == pytest.approx(scalar.delta, rel=1e-5, abs=1e-6)
        assert grid["gamma"][1, 1] == pytest.approx(scalar.gamma, rel=1e-5, abs=1e-6)
        assert grid["vega"][1, 1] == pytest.approx(scalar.vega, rel=1e-5, abs=1e-6)

    def test_grid_theta_matches_scalar(self):
        strikes = np.array([0.35, 0.50, 0.65])
        taus = np.array([14 / 365, 30 / 365])
        sigma_x = np.full((2, 3), 0.8)

        grid = compute_greeks_grid(
            p=0.5,
            strikes=strikes,
            taus=taus,
            sigma_x=sigma_x,
            option_type="call",
            r=0.05,
        )

        scalar = compute_greeks(
            p=0.5,
            strike=0.50,
            tau=30 / 365,
            sigma_x=0.8,
            option_type="call",
            r=0.05,
        )

        assert grid["theta"][1, 1] == pytest.approx(scalar.theta, rel=1e-5, abs=1e-6)
        assert bool(grid["theta_inverted"][1, 1]) is scalar.theta_inverted
