"""Tests for option-chain model composition."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pm_options.core.greeks import GreeksResult
from pm_options.core.vol_surface import build_vol_surface
from pm_options.data.event_calendar import CalendarEvent
from pm_options.models import (
    CatalystEvent,
    Contract,
    ContractStatus,
    GreeksResultModel,
    Option,
    OptionChain,
    OptionType,
    PricingModelUsed,
    PricingResult,
    VolSurfaceSnapshot,
)
import pytest


def _utc(year: int, month: int, day: int, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


def _contract() -> Contract:
    return Contract(
        ticker="KXFEDDECISION-26MAY06",
        series_ticker="KXFEDDECISION",
        title="Fed decision in May?",
        current_price=0.45,
        bid=0.44,
        ask=0.46,
        volume_24h=1000.0,
        open_interest=100.0,
        resolution_date=_utc(2026, 5, 6, 18),
        status=ContractStatus.OPEN,
        category="economics",
    )


def _pricing_result(option: Option, price: float, timestamp: datetime) -> PricingResult:
    return PricingResult(
        option=option,
        price=price,
        bid=max(price - 0.01, 0.0),
        ask=min(price + 0.01, 1.0),
        greeks=GreeksResultModel.from_core(
            GreeksResult(
                delta=0.4,
                gamma=0.1,
                vega=0.2,
                theta=-0.05,
                rho=0.0,
                theta_inverted=False,
            )
        ),
        model_used=PricingModelUsed.LOGIT_NORMAL,
        cumulative_variance=0.04,
        implied_vol=0.8,
        pricing_timestamp=timestamp,
        validation_passed=True,
    )


class TestOptionChainModel:
    """Option chain validation and cross-module construction."""

    def test_option_chain_shape_validation(self):
        contract = _contract()
        expiry = _utc(2026, 5, 1, 18)
        option = Option.from_underlying(contract, OptionType.CALL, 0.5, expiry)
        pricing = _pricing_result(option, 0.08, _utc(2026, 4, 1, 12))
        surface = VolSurfaceSnapshot(
            underlying_price=0.45,
            strikes=[0.5],
            taus=[10 / 365],
            base_sigma_x=0.8,
            implied_vols=[[0.8]],
            cumulative_variances=[[0.04]],
            butterfly_ok=True,
            calendar_ok=True,
        )
        event = CatalystEvent(
            name="FOMC May Meeting",
            event_time=_utc(2026, 5, 6, 14),
            category="economics",
            expected_vol_impact=0.4,
            kernel_bandwidth=1.5,
        )
        with pytest.raises(ValueError):
            OptionChain(
                underlying=contract,
                expiries=[expiry],
                strikes=[0.5],
                calls=[],
                puts=[[pricing]],
                vol_surface=surface,
                events_in_range=[event],
                generated_at=_utc(2026, 4, 1, 12),
            )

    def test_option_chain_requires_timezone_aware_generated_at(self):
        contract = _contract()
        expiry = _utc(2026, 5, 1, 18)
        option = Option.from_underlying(contract, OptionType.CALL, 0.5, expiry)
        pricing = _pricing_result(option, 0.08, _utc(2026, 4, 1, 12))
        surface = VolSurfaceSnapshot(
            underlying_price=0.45,
            strikes=[0.5],
            taus=[10 / 365],
            base_sigma_x=0.8,
            implied_vols=[[0.8]],
            cumulative_variances=[[0.04]],
            butterfly_ok=True,
            calendar_ok=True,
        )
        with pytest.raises(ValueError):
            OptionChain(
                underlying=contract,
                expiries=[expiry],
                strikes=[0.5],
                calls=[[pricing]],
                puts=[[pricing]],
                vol_surface=surface,
                events_in_range=[],
                generated_at=datetime(2026, 4, 1, 12),
            )

    def test_cross_module_construction_validates(self):
        contract = _contract()
        current = _utc(2026, 4, 1, 12)
        expiry = _utc(2026, 5, 1, 18)
        option = Option.from_underlying(contract, OptionType.CALL, 0.5, expiry)
        pricing = _pricing_result(option, 0.08, current)
        core_surface = build_vol_surface(
            underlying_price=contract.current_price,
            strikes=[0.5],
            current_time=current,
            expiry_times=[expiry],
            resolution_time=contract.resolution_date,
            base_sigma_x=0.8,
        )
        surface = VolSurfaceSnapshot.from_core(core_surface)
        calendar_event = CalendarEvent(
            name="FOMC May Meeting",
            event_time=_utc(2026, 5, 6, 14),
            affects_series=("KXFEDDECISION",),
            vol_impact=0.4,
            bandwidth_days=1.5,
        )
        catalyst = CatalystEvent.from_calendar(calendar_event, category=contract.category)

        chain = OptionChain(
            underlying=contract,
            expiries=[expiry],
            strikes=[0.5],
            calls=[[pricing]],
            puts=[[pricing]],
            vol_surface=surface,
            events_in_range=[catalyst],
            generated_at=current,
        )
        assert chain.underlying.ticker == contract.ticker
        assert chain.vol_surface.strikes == [0.5]
