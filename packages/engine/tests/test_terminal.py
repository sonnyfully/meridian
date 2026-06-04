"""Tests for terminal-regime pricing."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pytest

from pm_options.core.terminal import (
    is_terminal_regime,
    terminal_greeks,
    terminal_price_option,
)


class TestTerminalPricing:
    def test_terminal_call_and_put_match_documented_formulas(self):
        tau = 5.0 / 365.0
        discount = np.exp(-0.05 * tau)
        call = terminal_price_option(0.45, 0.65, tau, "call", r=0.05)
        put = terminal_price_option(0.45, 0.65, tau, "put", r=0.05)

        assert call == pytest.approx(discount * 0.45 * (1.0 - 0.65))
        assert put == pytest.approx(discount * (1.0 - 0.45) * 0.65)

    def test_terminal_regime_flips_at_threshold(self):
        resolution_time = datetime(2026, 5, 6, 18, tzinfo=timezone.utc)
        early_expiry = datetime(2026, 4, 28, 18, tzinfo=timezone.utc)
        terminal_expiry = datetime(2026, 5, 2, 18, tzinfo=timezone.utc)

        assert is_terminal_regime(terminal_expiry, resolution_time) is True
        assert is_terminal_regime(early_expiry, resolution_time) is False

    def test_terminal_greeks_have_expected_signs(self):
        call = terminal_greeks(0.55, 0.60, 4.0 / 365.0, "call", r=0.05)
        put = terminal_greeks(0.55, 0.60, 4.0 / 365.0, "put", r=0.05)

        assert call.delta > 0.0
        assert put.delta < 0.0
        assert call.gamma == pytest.approx(0.0)
        assert put.gamma == pytest.approx(0.0)
        assert call.vega == pytest.approx(0.0)
        assert put.vega == pytest.approx(0.0)

    def test_terminal_prices_remain_bounded_near_probability_edges(self):
        low_prob_call = terminal_price_option(0.001, 0.80, 3.0 / 365.0, "call")
        high_prob_put = terminal_price_option(0.999, 0.20, 3.0 / 365.0, "put")

        assert 0.0 <= low_prob_call <= 1.0
        assert 0.0 <= high_prob_put <= 1.0
        assert low_prob_call < 0.001
        assert high_prob_put < 0.001
