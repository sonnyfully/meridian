"""Tests for core/validation.py."""

from __future__ import annotations

import numpy as np

from pm_options.core.pricer import price_grid
from pm_options.core.validation import (
    validate_option_grid,
    validate_price_monotonicity,
)


def _build_normal_chain() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    strikes = np.array([0.35, 0.50, 0.65])
    taus = np.array([14 / 365, 30 / 365, 60 / 365])
    sigma_x = 0.8
    variances = sigma_x**2 * taus
    priced = price_grid(0.5, strikes, taus, variances, r=0.05)
    return strikes, taus, priced["calls"], priced["puts"]


class TestValidationPasses:
    """A normal chain should pass all checks."""

    def test_normal_chain_passes(self):
        strikes, taus, calls, puts = _build_normal_chain()
        report = validate_option_grid(
            p=0.5,
            strikes=strikes,
            taus=taus,
            call_prices=calls,
            put_prices=puts,
            r=0.05,
            cumulative_variances=0.8**2 * taus,
        )
        assert report.passed is True
        assert report.issues == []

    def test_underlying_monotonicity_helper_passes(self):
        underlying = np.array([0.3, 0.4, 0.5, 0.6])
        prices = np.array([0.01, 0.03, 0.06, 0.10])
        report = validate_price_monotonicity(underlying, prices, "call")
        assert report.passed is True


class TestValidationFailures:
    """Deliberate violations should be surfaced with tight locations."""

    def test_parity_violation_is_detected(self):
        strikes, taus, calls, puts = _build_normal_chain()
        broken_puts = puts.copy()
        broken_puts[0, 1] += 0.02

        report = validate_option_grid(
            p=0.5,
            strikes=strikes,
            taus=taus,
            call_prices=calls,
            put_prices=broken_puts,
            r=0.05,
        )

        assert report.passed is False
        parity_issues = [issue for issue in report.issues if issue.check == "put_call_parity"]
        assert parity_issues
        assert parity_issues[0].location["expiry_index"] == 0
        assert parity_issues[0].location["strike_index"] == 1

    def test_strike_monotonicity_violation_is_detected(self):
        strikes, taus, calls, puts = _build_normal_chain()
        broken_calls = calls.copy()
        broken_calls[1, 2] = broken_calls[1, 1] + 0.03

        report = validate_option_grid(
            p=0.5,
            strikes=strikes,
            taus=taus,
            call_prices=broken_calls,
            put_prices=puts,
            r=0.05,
        )

        assert report.passed is False
        checks = {issue.check for issue in report.issues}
        assert "vertical_spread" in checks

    def test_butterfly_violation_is_detected(self):
        strikes, taus, calls, puts = _build_normal_chain()
        broken_calls = calls.copy()
        broken_calls[1, 1] = broken_calls[1, 0] + broken_calls[1, 2]

        report = validate_option_grid(
            p=0.5,
            strikes=strikes,
            taus=taus,
            call_prices=broken_calls,
            put_prices=puts,
            r=0.05,
        )

        assert report.passed is False
        butterfly_issues = [issue for issue in report.issues if issue.check == "butterfly"]
        assert butterfly_issues
        assert butterfly_issues[0].location["expiry_index"] == 1
        assert butterfly_issues[0].location["strike_index"] == 1

    def test_calendar_opt_out_skips_calendar_check(self):
        strikes, taus, calls, puts = _build_normal_chain()
        broken_calls = calls.copy()
        broken_calls[2, 1] = broken_calls[1, 1] - 0.02

        failing = validate_option_grid(
            p=0.5,
            strikes=strikes,
            taus=taus,
            call_prices=broken_calls,
            put_prices=puts,
            r=0.05,
        )
        passing = validate_option_grid(
            p=0.5,
            strikes=strikes,
            taus=taus,
            call_prices=broken_calls,
            put_prices=puts,
            r=0.05,
            allow_calendar_violations=True,
        )

        assert any(issue.check == "calendar_spread" for issue in failing.issues)
        assert all(issue.check != "calendar_spread" for issue in passing.issues)
