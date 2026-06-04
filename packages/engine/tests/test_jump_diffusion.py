"""Tests for jump-diffusion reference pricing."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from pm_options.core.jump_diffusion import (
    jump_intensity_series,
    price_jump_diffusion_option,
)
from pm_options.core.pricer import price_option
from pm_options.core.volatility import EventVolInput


def _event(days_from_now: float, vol_impact: float = 0.4) -> EventVolInput:
    return EventVolInput(
        name="Catalyst",
        event_time=datetime(2026, 4, 1, 16, tzinfo=timezone.utc)
        + timedelta(days=days_from_now),
        vol_impact=vol_impact,
        bandwidth_days=1.5,
    )


class TestJumpDiffusion:
    def test_zero_jump_regime_converges_toward_base_model_value(self):
        tau = 30.0 / 365.0
        base = price_option(0.50, 0.50, tau, 0.80**2 * tau, "call", r=0.05)
        result = price_jump_diffusion_option(
            p=0.50,
            strike=0.50,
            tau=tau,
            sigma_x=0.80,
            option_type="call",
            lambda_base=0.0,
            lambda_event_scale=0.0,
            jump_mean=0.0,
            jump_std=0.0,
            paths=12000,
            seed=7,
            current_time=datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
        )

        assert result.price == pytest.approx(base, abs=0.02)

    def test_event_driven_intensity_is_higher_near_catalyst(self):
        current_time = datetime(2026, 4, 1, 16, tzinfo=timezone.utc)
        near_times = [current_time + timedelta(hours=offset) for offset in (0, 6, 12)]
        far_times = [current_time + timedelta(days=5, hours=offset) for offset in (0, 6, 12)]
        events = (_event(0.25),)

        near = jump_intensity_series(near_times, events=events)
        far = jump_intensity_series(far_times, events=events)

        assert float(np.mean(near)) > float(np.mean(far))

    def test_otm_option_gets_higher_value_with_positive_jump_risk(self):
        current_time = datetime(2026, 4, 1, 16, tzinfo=timezone.utc)
        no_jump = price_jump_diffusion_option(
            p=0.40,
            strike=0.70,
            tau=21.0 / 365.0,
            sigma_x=0.70,
            option_type="call",
            events=(),
            lambda_base=0.0,
            lambda_event_scale=0.0,
            jump_mean=0.0,
            jump_std=0.0,
            paths=12000,
            seed=11,
            current_time=current_time,
        )
        with_jump = price_jump_diffusion_option(
            p=0.40,
            strike=0.70,
            tau=21.0 / 365.0,
            sigma_x=0.70,
            option_type="call",
            events=(_event(5.0),),
            lambda_base=12.0,
            lambda_event_scale=30.0,
            jump_mean=0.0,
            jump_std=0.35,
            paths=12000,
            seed=11,
            current_time=current_time,
        )

        assert with_jump.price > no_jump.price

    def test_standard_error_decreases_with_more_paths(self):
        current_time = datetime(2026, 4, 1, 16, tzinfo=timezone.utc)
        low_paths = price_jump_diffusion_option(
            p=0.45,
            strike=0.55,
            tau=14.0 / 365.0,
            sigma_x=0.80,
            option_type="call",
            paths=4000,
            seed=3,
            current_time=current_time,
        )
        high_paths = price_jump_diffusion_option(
            p=0.45,
            strike=0.55,
            tau=14.0 / 365.0,
            sigma_x=0.80,
            option_type="call",
            paths=16000,
            seed=3,
            current_time=current_time,
        )

        assert high_paths.standard_error < low_paths.standard_error

    def test_seeded_runs_are_reproducible(self):
        current_time = datetime(2026, 4, 1, 16, tzinfo=timezone.utc)
        first = price_jump_diffusion_option(
            p=0.48,
            strike=0.60,
            tau=10.0 / 365.0,
            sigma_x=0.75,
            option_type="put",
            paths=8000,
            seed=19,
            current_time=current_time,
        )
        second = price_jump_diffusion_option(
            p=0.48,
            strike=0.60,
            tau=10.0 / 365.0,
            sigma_x=0.75,
            option_type="put",
            paths=8000,
            seed=19,
            current_time=current_time,
        )

        assert first.price == pytest.approx(second.price)
        assert first.standard_error == pytest.approx(second.standard_error)
