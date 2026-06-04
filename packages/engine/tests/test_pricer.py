"""Tests for core/pricer.py."""

from __future__ import annotations

import numpy as np
import pytest

from pm_options.core.pricer import price_call, price_grid, price_option, price_put


def _variance(sigma_x: float, tau: float) -> float:
    return sigma_x**2 * tau


class TestReferenceValues:
    """Quadrature prices should match Monte Carlo references."""

    @staticmethod
    def _mc_call_price(
        *, p: float, strike: float, tau: float, sigma_x: float, r: float, paths: int = 250_000
    ) -> tuple[float, float]:
        rng = np.random.default_rng(1234)
        terminal_x = np.log(p / (1.0 - p)) + sigma_x * np.sqrt(tau) * rng.standard_normal(paths)
        terminal_p = 1.0 / (1.0 + np.exp(-terminal_x))
        discounted_payoff = np.exp(-r * tau) * np.maximum(terminal_p - strike, 0.0)
        mean = float(discounted_payoff.mean())
        stderr = float(discounted_payoff.std(ddof=1) / np.sqrt(paths))
        return mean, stderr

    def test_otm_call_reference(self):
        tau = 30 / 365
        sigma_x = 0.80
        call = price_call(
            p=0.50,
            strike=0.65,
            tau=tau,
            cumulative_variance=_variance(sigma_x, tau),
            r=0.05,
        )
        mc_mean, mc_stderr = self._mc_call_price(
            p=0.50, strike=0.65, tau=tau, sigma_x=sigma_x, r=0.05
        )
        assert call == pytest.approx(mc_mean, abs=3.0 * mc_stderr)

    def test_atm_call_reference(self):
        tau = 14 / 365
        sigma_x = 1.0
        call = price_call(
            p=0.50,
            strike=0.50,
            tau=tau,
            cumulative_variance=_variance(sigma_x, tau),
            r=0.05,
        )
        mc_mean, mc_stderr = self._mc_call_price(
            p=0.50, strike=0.50, tau=tau, sigma_x=sigma_x, r=0.05
        )
        assert call == pytest.approx(mc_mean, abs=3.0 * mc_stderr)


class TestParityAndBounds:
    """No-arbitrage relationships for individual prices."""

    @pytest.mark.parametrize("p", np.linspace(0.1, 0.9, 5))
    @pytest.mark.parametrize("strike", np.linspace(0.2, 0.8, 4))
    @pytest.mark.parametrize("sigma_x", [0.2, 0.6, 1.0, 1.5])
    @pytest.mark.parametrize("tau", [1 / 365, 14 / 365, 30 / 365, 90 / 365, 0.5])
    def test_put_call_parity(self, p: float, strike: float, sigma_x: float, tau: float):
        variance = _variance(sigma_x, tau)
        call = price_call(p, strike, tau, variance, r=0.05)
        put = price_put(p, strike, tau, variance, r=0.05)
        parity_gap = call - put - (p - strike * np.exp(-0.05 * tau))
        assert parity_gap == pytest.approx(0.0, abs=1e-12)

    def test_price_option_dispatch_matches_specialized_functions(self):
        variance = _variance(0.8, 30 / 365)
        call = price_option(0.5, 0.65, 30 / 365, variance, "call", r=0.05)
        put = price_option(0.5, 0.65, 30 / 365, variance, "put", r=0.05)
        assert call == pytest.approx(price_call(0.5, 0.65, 30 / 365, variance, r=0.05))
        assert put == pytest.approx(price_put(0.5, 0.65, 30 / 365, variance, r=0.05))

    def test_invalid_option_type_raises(self):
        with pytest.raises(ValueError):
            price_option(0.5, 0.5, 30 / 365, _variance(0.8, 30 / 365), "swap", r=0.05)  # type: ignore[arg-type]


class TestBoundaryBehavior:
    """Boundary and degenerate inputs."""

    def test_tau_zero_returns_intrinsic(self):
        assert price_call(0.7, 0.5, 0.0, 0.0, r=0.05) == pytest.approx(0.2)
        assert price_put(0.3, 0.5, 0.0, 0.0, r=0.05) == pytest.approx(0.2)

    def test_zero_variance_returns_intrinsic(self):
        assert price_call(0.7, 0.5, 30 / 365, 0.0, r=0.05) == pytest.approx(0.2)
        expected_put = max(0.5 * np.exp(-0.05 * 30 / 365) - 0.7 + 0.2, 0.0)
        assert price_put(0.7, 0.5, 30 / 365, 0.0, r=0.05) == pytest.approx(expected_put)

    def test_near_zero_price(self):
        call = price_call(1e-12, 0.5, 30 / 365, _variance(0.8, 30 / 365), r=0.05)
        put = price_put(1e-12, 0.5, 30 / 365, _variance(0.8, 30 / 365), r=0.05)
        assert 0.0 <= call < 1e-4
        assert put > 0.45

    def test_near_one_price(self):
        call = price_call(1.0 - 1e-12, 0.5, 30 / 365, _variance(0.8, 30 / 365), r=0.05)
        put = price_put(1.0 - 1e-12, 0.5, 30 / 365, _variance(0.8, 30 / 365), r=0.05)
        assert call > 0.45
        assert 0.0 <= put < 1e-4

    def test_large_variance_keeps_price_bounded(self):
        call = price_call(0.5, 0.5, 30 / 365, 25.0, r=0.05)
        put = price_put(0.5, 0.5, 30 / 365, 25.0, r=0.05)
        assert 0.0 <= call <= 0.5
        assert 0.0 <= put <= 0.5


class TestGridPricing:
    """Vectorized pricing across strike/expiry grids."""

    def test_grid_shape_and_scalar_consistency(self):
        strikes = np.array([0.35, 0.50, 0.65])
        taus = np.array([7 / 365, 30 / 365])
        sigma_x = 0.8
        variance_grid = sigma_x**2 * taus[:, None]

        result = price_grid(0.5, strikes, taus, variance_grid, r=0.05)

        assert result["calls"].shape == (2, 3)
        assert result["puts"].shape == (2, 3)

        for row, tau in enumerate(taus):
            for col, strike in enumerate(strikes):
                variance = sigma_x**2 * tau
                assert result["calls"][row, col] == pytest.approx(
                    price_call(0.5, float(strike), float(tau), variance, r=0.05)
                )
                assert result["puts"][row, col] == pytest.approx(
                    price_put(0.5, float(strike), float(tau), variance, r=0.05)
                )

    def test_vectorized_variance_input_by_expiry(self):
        strikes = np.array([0.35, 0.50, 0.65])
        taus = np.array([7 / 365, 30 / 365, 90 / 365])
        sigma_x = 0.7

        result = price_grid(0.5, strikes, taus, sigma_x**2 * taus, r=0.05)

        assert result["calls"].shape == (3, 3)
        assert result["puts"].shape == (3, 3)
