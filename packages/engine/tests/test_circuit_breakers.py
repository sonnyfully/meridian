"""Tests for risk.circuit_breakers."""

from __future__ import annotations

from datetime import timedelta

from pm_options.models import HistoricalPricePoint, PaperPortfolio
from pm_options.risk.circuit_breakers import daily_loss_check, theoretical_price_check, underlying_move_check

from ._risk_helpers import DEFAULT_NOW, make_chain, make_contract, make_option, make_pricing
from pm_options.models.option import OptionType


def _history_point(*, timestamp_offset_minutes: int, last_price: float) -> HistoricalPricePoint:
    return HistoricalPricePoint(
        ticker="KXFEDDECISION-26MAY06",
        series_ticker="KXFEDDECISION",
        timestamp=DEFAULT_NOW + timedelta(minutes=timestamp_offset_minutes),
        mid_price=last_price,
        bid=max(last_price - 0.01, 0.0),
        ask=min(last_price + 0.01, 1.0),
        last_price=last_price,
        volume_24h=1000.0,
        open_interest=250.0,
    )


def test_underlying_move_check_triggers_l1() -> None:
    prices = [
        _history_point(timestamp_offset_minutes=-4, last_price=0.40),
        _history_point(timestamp_offset_minutes=-1, last_price=0.58),
    ]

    state = underlying_move_check(prices, DEFAULT_NOW)

    assert state.level == "l1"
    assert state.halt_trading is True
    assert state.halt_minutes == 5


def test_underlying_move_check_triggers_l2() -> None:
    prices = [
        _history_point(timestamp_offset_minutes=-10, last_price=0.25),
        _history_point(timestamp_offset_minutes=-2, last_price=0.60),
    ]

    state = underlying_move_check(prices, DEFAULT_NOW)

    assert state.level == "l2"
    assert state.halt_trading is True
    assert state.halt_minutes == 30


def test_underlying_move_check_ignores_future_points() -> None:
    prices = [
        _history_point(timestamp_offset_minutes=-4, last_price=0.45),
        _history_point(timestamp_offset_minutes=1, last_price=0.90),
    ]

    state = underlying_move_check(prices, DEFAULT_NOW)

    assert state.halt_trading is False


def test_daily_loss_check_flags_widen_and_halt_quoting() -> None:
    underlying = make_contract()
    expiry = underlying.resolution_date - timedelta(days=14)
    option = make_option(underlying, OptionType.CALL, strike=0.45, expiry=expiry)
    chain = make_chain(
        underlying=underlying,
        expiries=[expiry],
        strikes=[0.45],
        calls=[[make_pricing(option)]],
        puts=[[make_pricing(make_option(underlying, OptionType.PUT, strike=0.45, expiry=expiry), delta=-0.25)]],
    )

    widen_state = daily_loss_check(
        PaperPortfolio(cash=-3500.0, last_updated=DEFAULT_NOW),
        chain,
        day_start_value=0.0,
    )
    halt_state = daily_loss_check(
        PaperPortfolio(cash=-5200.0, last_updated=DEFAULT_NOW),
        chain,
        day_start_value=0.0,
    )

    assert widen_state.widen_spreads is True
    assert widen_state.halt_quoting is False
    assert halt_state.widen_spreads is True
    assert halt_state.halt_quoting is True


def test_theoretical_price_check_rejects_prices_above_ratio_limit() -> None:
    report = theoretical_price_check(fill_price=0.31, theoretical_price=0.10)

    assert report.passed is False
    assert report.issues[0].check == "max_price_ratio"
