"""Tests for core/transforms.py."""

import numpy as np
import pytest

from pm_options.core.transforms import (
    cumulative_variance,
    jacobian,
    logit,
    logit_vol_to_price_vol,
    price_vol_to_logit_vol,
    sigmoid,
)


class TestLogitSigmoidInverse:
    """Logit and sigmoid must be exact inverses."""

    def test_roundtrip_scalar(self):
        for p in np.arange(0.01, 1.0, 0.01):
            recovered = sigmoid(logit(p))
            np.testing.assert_allclose(recovered, p, atol=1e-12)

    def test_roundtrip_array(self):
        p = np.linspace(0.01, 0.99, 99)
        recovered = sigmoid(logit(p))
        np.testing.assert_allclose(recovered, p, atol=1e-12)

    def test_inverse_from_logit_space(self):
        x = np.linspace(-10, 10, 201)
        recovered = logit(sigmoid(x))
        np.testing.assert_allclose(recovered, x, atol=1e-10)


class TestLogitEdgeCases:
    """Boundary behavior near 0 and 1."""

    def test_near_zero(self):
        p = 1e-10
        x = logit(p)
        assert np.isfinite(x)
        assert x < -20  # very negative logit

    def test_near_one(self):
        p = 1.0 - 1e-10
        x = logit(p)
        assert np.isfinite(x)
        assert x > 20  # very positive logit

    def test_exact_zero_clamped(self):
        x = logit(0.0)
        assert np.isfinite(x)

    def test_exact_one_clamped(self):
        x = logit(1.0)
        assert np.isfinite(x)


class TestSigmoidStability:
    """Sigmoid must be numerically stable for extreme logit values."""

    def test_large_positive(self):
        p = sigmoid(100.0)
        np.testing.assert_allclose(p, 1.0, atol=1e-10)

    def test_large_negative(self):
        p = sigmoid(-100.0)
        np.testing.assert_allclose(p, 0.0, atol=1e-10)

    def test_zero(self):
        p = sigmoid(0.0)
        np.testing.assert_allclose(p, 0.5, atol=1e-15)

    def test_monotonic(self):
        # Non-decreasing (>= 0) because sigmoid saturates at float64 extremes
        x = np.linspace(-50, 50, 1000)
        p = sigmoid(x)
        assert np.all(np.diff(p) >= 0)

    def test_strictly_monotonic_in_range(self):
        x = np.linspace(-10, 10, 1000)
        p = sigmoid(x)
        assert np.all(np.diff(p) > 0)


class TestJacobian:
    """Jacobian dp/dx = p(1-p) must match numerical derivative of sigmoid."""

    def test_matches_numerical_derivative(self):
        x = np.linspace(-5, 5, 101)
        dx = 1e-7
        numerical = (sigmoid(x + dx) - sigmoid(x - dx)) / (2 * dx)
        analytical = jacobian(sigmoid(x))
        np.testing.assert_allclose(numerical, analytical, atol=1e-6)

    def test_max_at_half(self):
        assert jacobian(0.5) == pytest.approx(0.25)

    def test_vanishes_at_boundaries(self):
        assert jacobian(0.001) < 0.001
        assert jacobian(0.999) < 0.001


class TestVolConversion:
    """Logit ↔ price-space vol conversion roundtrip."""

    def test_roundtrip(self):
        sigma_x = 0.8
        p = 0.5
        sigma_p = logit_vol_to_price_vol(sigma_x, p)
        recovered = price_vol_to_logit_vol(sigma_p, p)
        np.testing.assert_allclose(recovered, sigma_x, atol=1e-12)

    def test_price_vol_highest_at_half(self):
        sigma_x = 1.0
        p = np.array([0.1, 0.3, 0.5, 0.7, 0.9])
        sigma_p = logit_vol_to_price_vol(sigma_x, p)
        assert np.argmax(sigma_p) == 2  # p=0.5

    def test_vectorized(self):
        sigma_x = np.array([0.5, 0.8, 1.0])
        p = np.array([0.3, 0.5, 0.7])
        sigma_p = logit_vol_to_price_vol(sigma_x, p)
        assert sigma_p.shape == (3,)
        expected = p * (1 - p) * sigma_x
        np.testing.assert_allclose(sigma_p, expected)


class TestCumulativeVariance:
    """Cumulative variance for constant vol."""

    def test_basic(self):
        sigma_x = 0.8
        tau = 30 / 365
        cv = cumulative_variance(sigma_x, tau)
        expected = sigma_x**2 * tau
        assert cv == pytest.approx(expected)

    def test_zero_tau(self):
        assert cumulative_variance(1.0, 0.0) == 0.0

    def test_zero_vol(self):
        assert cumulative_variance(0.0, 1.0) == 0.0
