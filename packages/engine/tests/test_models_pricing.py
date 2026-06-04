"""Tests for pricing and Greeks result models."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from pm_options.core.greeks import GreeksResult
from pm_options.models import (
    Contract,
    ContractStatus,
    GreeksResultModel,
    Option,
    OptionType,
    PricingModelUsed,
    PricingResult,
)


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


class TestPricingModels:
    """Greeks and pricing model wrappers."""

    def test_greeks_result_from_core_preserves_values(self):
        core = GreeksResult(
            delta=0.4,
            gamma=0.1,
            vega=0.2,
            theta=-0.05,
            rho=0.0,
            theta_inverted=False,
        )
        model = GreeksResultModel.from_core(core)
        assert model.delta == pytest.approx(0.4)
        assert model.gamma == pytest.approx(0.1)
        assert model.theta_inverted is False

    def test_pricing_result_accepts_valid_payload(self):
        option = Option.from_underlying(
            underlying=_contract(),
            option_type=OptionType.CALL,
            strike=0.5,
            expiry=_utc(2026, 5, 1, 18),
        )
        result = PricingResult(
            option=option,
            price=0.08,
            bid=0.07,
            ask=0.09,
            greeks=GreeksResultModel(
                delta=0.4,
                gamma=0.1,
                vega=0.2,
                theta=-0.05,
                rho=0.0,
                theta_inverted=False,
            ),
            model_used=PricingModelUsed.LOGIT_NORMAL,
            cumulative_variance=0.04,
            implied_vol=0.8,
            pricing_timestamp=_utc(2026, 4, 1, 12),
            validation_passed=True,
        )
        assert result.model_used is PricingModelUsed.LOGIT_NORMAL

    def test_pricing_result_rejects_naive_timestamp(self):
        option = Option.from_underlying(
            underlying=_contract(),
            option_type=OptionType.CALL,
            strike=0.5,
            expiry=_utc(2026, 5, 1, 18),
        )
        with pytest.raises(ValueError):
            PricingResult(
                option=option,
                price=0.08,
                bid=0.07,
                ask=0.09,
                greeks=GreeksResultModel(
                    delta=0.4,
                    gamma=0.1,
                    vega=0.2,
                    theta=-0.05,
                    rho=0.0,
                    theta_inverted=False,
                ),
                model_used=PricingModelUsed.LOGIT_NORMAL,
                cumulative_variance=0.04,
                implied_vol=0.8,
                pricing_timestamp=datetime(2026, 4, 1, 12),
                validation_passed=True,
            )

    def test_pricing_result_rejects_negative_variance(self):
        option = Option.from_underlying(
            underlying=_contract(),
            option_type=OptionType.CALL,
            strike=0.5,
            expiry=_utc(2026, 5, 1, 18),
        )
        with pytest.raises(ValueError):
            PricingResult(
                option=option,
                price=0.08,
                bid=0.07,
                ask=0.09,
                greeks=GreeksResultModel(
                    delta=0.4,
                    gamma=0.1,
                    vega=0.2,
                    theta=-0.05,
                    rho=0.0,
                    theta_inverted=False,
                ),
                model_used=PricingModelUsed.LOGIT_NORMAL,
                cumulative_variance=-0.01,
                implied_vol=0.8,
                pricing_timestamp=_utc(2026, 4, 1, 12),
                validation_passed=True,
            )
