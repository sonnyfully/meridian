"""Tests for option definition models."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pm_options.models import Contract, ContractStatus, LifecyclePhase, Option, OptionType


def _utc(year: int, month: int, day: int, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


def _contract(resolution_date: datetime | None = None) -> Contract:
    return Contract(
        ticker="KXFEDDECISION-26MAY06",
        series_ticker="KXFEDDECISION",
        title="Fed decision in May?",
        current_price=0.45,
        bid=0.44,
        ask=0.46,
        volume_24h=1000.0,
        open_interest=100.0,
        resolution_date=resolution_date or _utc(2026, 5, 6, 18),
        status=ContractStatus.OPEN,
        category="economics",
    )


class TestOptionModel:
    """Validation and lifecycle-phase behavior."""

    def test_option_rejects_invalid_strike(self):
        with pytest.raises(ValueError):
            Option.from_underlying(
                underlying=_contract(),
                option_type=OptionType.CALL,
                strike=1.0,
                expiry=_utc(2026, 5, 1, 18),
            )

    def test_option_requires_expiry_before_resolution(self):
        with pytest.raises(ValueError):
            Option.from_underlying(
                underlying=_contract(),
                option_type=OptionType.CALL,
                strike=0.5,
                expiry=_utc(2026, 5, 6, 18),
            )

    def test_option_requires_timezone_aware_expiry(self):
        with pytest.raises(ValueError):
            Option.from_underlying(
                underlying=_contract(),
                option_type=OptionType.CALL,
                strike=0.5,
                expiry=datetime(2026, 5, 1, 18),
            )

    def test_lifecycle_phase_thresholds(self):
        resolution = _utc(2026, 6, 30, 18)
        underlying = _contract(resolution_date=resolution)

        early = Option.from_underlying(
            underlying=underlying,
            option_type=OptionType.CALL,
            strike=0.5,
            expiry=resolution - timedelta(days=100),
        )
        catalyst = Option.from_underlying(
            underlying=underlying,
            option_type=OptionType.CALL,
            strike=0.5,
            expiry=resolution - timedelta(days=30),
        )
        terminal = Option.from_underlying(
            underlying=underlying,
            option_type=OptionType.CALL,
            strike=0.5,
            expiry=resolution - timedelta(days=3),
        )

        assert early.lifecycle_phase is LifecyclePhase.EARLY
        assert catalyst.lifecycle_phase is LifecyclePhase.CATALYST
        assert terminal.lifecycle_phase is LifecyclePhase.TERMINAL
