"""Tests for risk.portfolio."""

from __future__ import annotations

from datetime import timedelta

import pytest

from pm_options.models import PaperFill, PaperOrderSide, PaperPortfolio, PaperPosition, PositionSide
from pm_options.models.option import OptionType
from pm_options.risk.portfolio import (
    aggregate_portfolio_greeks,
    apply_fill,
    build_position_key,
    mark_portfolio,
    portfolio_notional_exposure,
)

from ._risk_helpers import DEFAULT_NOW, make_chain, make_contract, make_option, make_pricing


def test_apply_fill_opens_and_increases_long_position() -> None:
    option = make_option(make_contract(), OptionType.CALL, strike=0.50)
    portfolio = PaperPortfolio(last_updated=DEFAULT_NOW)

    opened = apply_fill(
        portfolio,
        PaperFill(
            option=option,
            side=PaperOrderSide.BUY,
            quantity=2,
            fill_price=0.10,
            filled_at=DEFAULT_NOW,
        ),
    )
    increased = apply_fill(
        opened,
        PaperFill(
            option=option,
            side=PaperOrderSide.BUY,
            quantity=3,
            fill_price=0.20,
            filled_at=DEFAULT_NOW,
        ),
    )

    assert len(increased.positions) == 1
    assert increased.positions[0].side is PositionSide.LONG
    assert increased.positions[0].quantity == 5
    assert increased.positions[0].avg_entry_price == pytest.approx((2 * 0.10 + 3 * 0.20) / 5)
    assert increased.cash == pytest.approx(-(2 * 0.10 + 3 * 0.20))
    assert increased.reserved_margin == 0.0


def test_apply_fill_handles_partial_close_and_flip_through_zero() -> None:
    option = make_option(make_contract(), OptionType.PUT, strike=0.55)
    start = apply_fill(
        PaperPortfolio(last_updated=DEFAULT_NOW),
        PaperFill(
            option=option,
            side=PaperOrderSide.SELL,
            quantity=5,
            fill_price=0.25,
            filled_at=DEFAULT_NOW,
        ),
    )
    reduced = apply_fill(
        start,
        PaperFill(
            option=option,
            side=PaperOrderSide.BUY,
            quantity=3,
            fill_price=0.10,
            filled_at=DEFAULT_NOW,
        ),
    )
    flipped = apply_fill(
        reduced,
        PaperFill(
            option=option,
            side=PaperOrderSide.BUY,
            quantity=4,
            fill_price=0.12,
            filled_at=DEFAULT_NOW,
        ),
    )

    assert reduced.positions[0].side is PositionSide.SHORT
    assert reduced.positions[0].quantity == 2
    assert reduced.realized_pnl == pytest.approx((0.25 - 0.10) * 3)

    assert len(flipped.positions) == 1
    assert flipped.positions[0].side is PositionSide.LONG
    assert flipped.positions[0].quantity == 2
    assert flipped.positions[0].avg_entry_price == pytest.approx(0.12)
    assert flipped.realized_pnl == pytest.approx((0.25 - 0.10) * 3 + (0.25 - 0.12) * 2)


def test_aggregate_portfolio_greeks_uses_signed_quantities() -> None:
    underlying = make_contract()
    expiry = underlying.resolution_date - timedelta(days=14)
    strikes = [0.45, 0.55]
    long_call = make_option(underlying, OptionType.CALL, strike=0.45, expiry=expiry)
    short_put = make_option(underlying, OptionType.PUT, strike=0.55, expiry=expiry)

    chain = make_chain(
        underlying=underlying,
        expiries=[expiry],
        strikes=strikes,
        calls=[[
            make_pricing(long_call, delta=0.60, gamma=0.20, vega=0.40, theta=-0.05),
            make_pricing(make_option(underlying, OptionType.CALL, strike=0.55, expiry=expiry)),
        ]],
        puts=[[
            make_pricing(make_option(underlying, OptionType.PUT, strike=0.45, expiry=expiry), delta=-0.25),
            make_pricing(short_put, delta=-0.40, gamma=0.10, vega=0.30, theta=-0.02),
        ]],
    )
    portfolio = PaperPortfolio(
        positions=[
            PaperPosition(
                option=long_call,
                quantity=2,
                avg_entry_price=0.12,
                side=PositionSide.LONG,
                opened_at=DEFAULT_NOW,
            ),
            PaperPosition(
                option=short_put,
                quantity=3,
                avg_entry_price=0.09,
                side=PositionSide.SHORT,
                opened_at=DEFAULT_NOW,
            ),
        ],
        last_updated=DEFAULT_NOW,
    )

    greeks = aggregate_portfolio_greeks(portfolio, chain)

    assert greeks.delta == pytest.approx(2 * 0.60 + (-3) * (-0.40))
    assert greeks.gamma == pytest.approx(2 * 0.20 + (-3) * 0.10)
    assert greeks.vega == pytest.approx(2 * 0.40 + (-3) * 0.30)
    assert greeks.theta == pytest.approx(2 * -0.05 + (-3) * -0.02)


def test_mark_portfolio_uses_bid_for_longs_and_ask_for_shorts() -> None:
    underlying = make_contract()
    expiry = underlying.resolution_date - timedelta(days=14)
    strikes = [0.45, 0.55]
    long_call = make_option(underlying, OptionType.CALL, strike=0.45, expiry=expiry)
    short_put = make_option(underlying, OptionType.PUT, strike=0.55, expiry=expiry)

    chain = make_chain(
        underlying=underlying,
        expiries=[expiry],
        strikes=strikes,
        calls=[[
            make_pricing(long_call, price=0.20, bid=0.18, ask=0.22, delta=0.60),
            make_pricing(make_option(underlying, OptionType.CALL, strike=0.55, expiry=expiry), price=0.10),
        ]],
        puts=[[
            make_pricing(make_option(underlying, OptionType.PUT, strike=0.45, expiry=expiry), price=0.08),
            make_pricing(short_put, price=0.12, bid=0.11, ask=0.13, delta=-0.35),
        ]],
    )
    portfolio = PaperPortfolio(
        positions=[
            PaperPosition(
                option=long_call,
                quantity=2,
                avg_entry_price=0.12,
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
        last_updated=DEFAULT_NOW,
    )

    marked = mark_portfolio(portfolio, chain)
    long_position = next(
        position for position in marked.positions if build_position_key(position.option) == build_position_key(long_call)
    )
    short_position = next(
        position for position in marked.positions if build_position_key(position.option) == build_position_key(short_put)
    )
    exposures = portfolio_notional_exposure(marked, chain)

    assert long_position.mark_price == pytest.approx(0.18)
    assert short_position.mark_price == pytest.approx(0.13)
    assert marked.unrealized_pnl == pytest.approx((0.18 - 0.12) * 2 + (0.15 - 0.13) * 3)
    assert exposures.total_abs_notional == pytest.approx(0.18 * 2 + 0.13 * 3)


def test_mark_portfolio_preserves_prior_mark_and_surfaces_warning_when_option_is_missing() -> None:
    underlying = make_contract()
    expiry = underlying.resolution_date - timedelta(days=14)
    missing_option = make_option(underlying, OptionType.CALL, strike=0.35, expiry=expiry)
    present_option = make_option(underlying, OptionType.CALL, strike=0.45, expiry=expiry)
    chain = make_chain(
        underlying=underlying,
        expiries=[expiry],
        strikes=[0.45],
        calls=[[make_pricing(present_option, price=0.20, bid=0.18, ask=0.22)]],
        puts=[[make_pricing(make_option(underlying, OptionType.PUT, strike=0.45, expiry=expiry), price=0.06)]],
    )
    portfolio = PaperPortfolio(
        positions=[
            PaperPosition(
                option=missing_option,
                quantity=1,
                avg_entry_price=0.09,
                side=PositionSide.LONG,
                opened_at=DEFAULT_NOW,
                mark_price=0.11,
                last_marked_at=DEFAULT_NOW,
            )
        ],
        last_updated=DEFAULT_NOW,
    )

    marked = mark_portfolio(portfolio, chain)

    assert marked.positions[0].mark_price == pytest.approx(0.11)
    assert any("Missing chain price" in warning for warning in marked.warnings)
