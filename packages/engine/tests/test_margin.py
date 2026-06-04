"""Tests for risk.margin."""

from __future__ import annotations

import pytest

from pm_options.models import PaperFill, PaperOrderSide, PaperPortfolio, PaperPosition, PositionSide
from pm_options.models.option import OptionType
from pm_options.risk.margin import (
    available_buying_power,
    margin_for_position,
    portfolio_margin_requirement,
    premium_cash_flow,
)

from ._risk_helpers import DEFAULT_NOW, make_contract, make_option


def test_long_buyer_pays_premium_and_posts_no_extra_margin() -> None:
    option = make_option(make_contract(), OptionType.CALL, strike=0.55)
    fill = PaperFill(
        option=option,
        side=PaperOrderSide.BUY,
        quantity=3,
        fill_price=0.20,
        filled_at=DEFAULT_NOW,
    )
    position = PaperPosition(
        option=option,
        quantity=3,
        avg_entry_price=0.20,
        side=PositionSide.LONG,
        opened_at=DEFAULT_NOW,
    )

    assert premium_cash_flow(fill) == pytest.approx(-0.60)
    assert margin_for_position(position) == 0.0


def test_short_call_margin_equals_one_minus_strike() -> None:
    option = make_option(make_contract(), OptionType.CALL, strike=0.65)
    position = PaperPosition(
        option=option,
        quantity=4,
        avg_entry_price=0.18,
        side=PositionSide.SHORT,
        opened_at=DEFAULT_NOW,
    )

    assert margin_for_position(position) == pytest.approx((1.0 - 0.65) * 4)


def test_short_put_margin_equals_strike() -> None:
    option = make_option(make_contract(), OptionType.PUT, strike=0.35)
    position = PaperPosition(
        option=option,
        quantity=5,
        avg_entry_price=0.10,
        side=PositionSide.SHORT,
        opened_at=DEFAULT_NOW,
    )

    assert margin_for_position(position) == pytest.approx(0.35 * 5)


def test_portfolio_margin_sums_only_open_short_exposure() -> None:
    underlying = make_contract()
    long_call = PaperPosition(
        option=make_option(underlying, OptionType.CALL, strike=0.45),
        quantity=2,
        avg_entry_price=0.14,
        side=PositionSide.LONG,
        opened_at=DEFAULT_NOW,
    )
    short_call = PaperPosition(
        option=make_option(underlying, OptionType.CALL, strike=0.60),
        quantity=3,
        avg_entry_price=0.08,
        side=PositionSide.SHORT,
        opened_at=DEFAULT_NOW,
    )
    short_put = PaperPosition(
        option=make_option(underlying, OptionType.PUT, strike=0.30),
        quantity=4,
        avg_entry_price=0.09,
        side=PositionSide.SHORT,
        opened_at=DEFAULT_NOW,
    )
    portfolio = PaperPortfolio(
        positions=[long_call, short_call, short_put],
        cash=10.0,
        last_updated=DEFAULT_NOW,
    )

    expected_margin = (1.0 - 0.60) * 3 + 0.30 * 4
    assert portfolio_margin_requirement(portfolio) == pytest.approx(expected_margin)
    assert available_buying_power(portfolio) == pytest.approx(10.0 - expected_margin)
