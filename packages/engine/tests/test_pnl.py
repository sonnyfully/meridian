"""Tests for risk.pnl."""

from __future__ import annotations

from datetime import timedelta

import pytest

from pm_options.models import PaperFill, PaperOrderSide, PaperPortfolio, PaperPosition, PositionSide
from pm_options.models.option import OptionType
from pm_options.risk.pnl import daily_pnl, portfolio_equity, realized_pnl_after_fill, unrealized_pnl

from ._risk_helpers import DEFAULT_NOW, make_chain, make_contract, make_option, make_pricing


def test_realized_pnl_on_long_closeout() -> None:
    option = make_option(make_contract(), OptionType.CALL, strike=0.45)
    portfolio = PaperPortfolio(
        positions=[
            PaperPosition(
                option=option,
                quantity=4,
                avg_entry_price=0.20,
                side=PositionSide.LONG,
                opened_at=DEFAULT_NOW,
            )
        ],
        last_updated=DEFAULT_NOW,
    )
    fill = PaperFill(
        option=option,
        side=PaperOrderSide.SELL,
        quantity=3,
        fill_price=0.35,
        filled_at=DEFAULT_NOW,
    )

    assert realized_pnl_after_fill(portfolio, fill) == pytest.approx((0.35 - 0.20) * 3)


def test_realized_pnl_on_short_closeout() -> None:
    option = make_option(make_contract(), OptionType.PUT, strike=0.55)
    portfolio = PaperPortfolio(
        positions=[
            PaperPosition(
                option=option,
                quantity=5,
                avg_entry_price=0.40,
                side=PositionSide.SHORT,
                opened_at=DEFAULT_NOW,
            )
        ],
        last_updated=DEFAULT_NOW,
    )
    fill = PaperFill(
        option=option,
        side=PaperOrderSide.BUY,
        quantity=2,
        fill_price=0.10,
        filled_at=DEFAULT_NOW,
    )

    assert realized_pnl_after_fill(portfolio, fill) == pytest.approx((0.40 - 0.10) * 2)


def test_unrealized_pnl_equity_and_daily_pnl_are_consistent() -> None:
    underlying = make_contract(current_price=0.50, bid=0.49, ask=0.51)
    expiry = underlying.resolution_date - timedelta(days=14)
    strikes = [0.45, 0.55]
    long_call = make_option(underlying, OptionType.CALL, strike=0.45, expiry=expiry)
    other_call = make_option(underlying, OptionType.CALL, strike=0.55, expiry=expiry)
    other_put = make_option(underlying, OptionType.PUT, strike=0.45, expiry=expiry)
    short_put = make_option(underlying, OptionType.PUT, strike=0.55, expiry=expiry)

    chain = make_chain(
        underlying=underlying,
        expiries=[expiry],
        strikes=strikes,
        calls=[[
            make_pricing(long_call, price=0.31, bid=0.30, ask=0.32),
            make_pricing(other_call, price=0.14, bid=0.13, ask=0.15),
        ]],
        puts=[[
            make_pricing(other_put, price=0.07, bid=0.06, ask=0.08, delta=-0.20),
            make_pricing(short_put, price=0.09, bid=0.08, ask=0.10, delta=-0.40),
        ]],
    )
    portfolio = PaperPortfolio(
        positions=[
            PaperPosition(
                option=long_call,
                quantity=2,
                avg_entry_price=0.20,
                side=PositionSide.LONG,
                opened_at=DEFAULT_NOW,
            ),
            PaperPosition(
                option=short_put,
                quantity=3,
                avg_entry_price=0.15,
                side=PositionSide.SHORT,
                opened_at=DEFAULT_NOW,
            ),
        ],
        cash=1.50,
        last_updated=DEFAULT_NOW,
    )

    expected_unrealized = (0.30 - 0.20) * 2 + (0.15 - 0.10) * 3
    expected_equity = 1.50 + expected_unrealized

    assert unrealized_pnl(portfolio, chain) == pytest.approx(expected_unrealized)
    assert portfolio_equity(portfolio, chain) == pytest.approx(expected_equity)
    assert daily_pnl(portfolio, chain, 1.00) == pytest.approx(expected_equity - 1.00)
