"""Tests for risk.limits."""

from __future__ import annotations

from datetime import timedelta

import pytest

from pm_options.models import PaperFill, PaperOrderSide, PaperPortfolio, PaperPosition, PositionSide
from pm_options.models.option import OptionType
from pm_options.risk.limits import (
    check_fill_limits,
    check_market_wide_series_limit,
    check_portfolio_limits,
)

from ._risk_helpers import DEFAULT_NOW, make_chain, make_contract, make_option, make_pricing


def test_rejects_contracts_per_series_breach() -> None:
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
    portfolio = PaperPortfolio(
        positions=[
            PaperPosition(
                option=option,
                quantity=600,
                avg_entry_price=0.10,
                side=PositionSide.LONG,
                opened_at=DEFAULT_NOW,
            )
        ],
        last_updated=DEFAULT_NOW,
    )

    report = check_portfolio_limits(portfolio, chain)

    assert report.passed is False
    assert {issue.check for issue in report.issues} >= {"max_contracts_per_series"}


def test_rejects_category_notional_breach(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pm_options.risk.limits._max_contracts_per_series", lambda: 10_000)
    monkeypatch.setattr("pm_options.risk.limits._max_notional_per_category", lambda: 500.0)
    monkeypatch.setattr("pm_options.risk.limits._max_single_contract_concentration", lambda: 2.0)
    monkeypatch.setattr("pm_options.risk.limits._max_single_category_concentration", lambda: 2.0)

    underlying = make_contract(category="macro")
    expiry = underlying.resolution_date - timedelta(days=14)
    option = make_option(underlying, OptionType.CALL, strike=0.45, expiry=expiry)
    chain = make_chain(
        underlying=underlying,
        expiries=[expiry],
        strikes=[0.45],
        calls=[[make_pricing(option, price=0.90, bid=0.90, ask=0.92)]],
        puts=[[make_pricing(make_option(underlying, OptionType.PUT, strike=0.45, expiry=expiry), price=0.06)]],
    )
    portfolio = PaperPortfolio(
        positions=[
            PaperPosition(
                option=option,
                quantity=700,
                avg_entry_price=0.10,
                side=PositionSide.LONG,
                opened_at=DEFAULT_NOW,
            )
        ],
        last_updated=DEFAULT_NOW,
    )

    report = check_portfolio_limits(portfolio, chain)

    assert any(issue.check == "max_notional_per_category" for issue in report.issues)


def test_rejects_delta_gamma_vega_and_concentration_breaches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pm_options.risk.limits._max_contracts_per_series", lambda: 10_000)
    monkeypatch.setattr("pm_options.risk.limits._max_notional_per_category", lambda: 10_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_delta_per_contract", lambda: 1.5)
    monkeypatch.setattr("pm_options.risk.limits._max_portfolio_delta", lambda: 1.5)
    monkeypatch.setattr("pm_options.risk.limits._max_portfolio_gamma_per_cent", lambda: 1.0)
    monkeypatch.setattr("pm_options.risk.limits._max_portfolio_vega_per_pct", lambda: 1.0)
    monkeypatch.setattr("pm_options.risk.limits._max_single_contract_concentration", lambda: 0.30)
    monkeypatch.setattr("pm_options.risk.limits._max_single_category_concentration", lambda: 0.50)

    underlying = make_contract(category="elections")
    expiry = underlying.resolution_date - timedelta(days=14)
    option = make_option(underlying, OptionType.CALL, strike=0.45, expiry=expiry)
    chain = make_chain(
        underlying=underlying,
        expiries=[expiry],
        strikes=[0.45],
        calls=[[make_pricing(option, delta=1.0, gamma=400.0, vega=300.0, price=0.20, bid=0.19, ask=0.21)]],
        puts=[[make_pricing(make_option(underlying, OptionType.PUT, strike=0.45, expiry=expiry), delta=-0.25)]],
    )
    portfolio = PaperPortfolio(
        positions=[
            PaperPosition(
                option=option,
                quantity=2,
                avg_entry_price=0.10,
                side=PositionSide.LONG,
                opened_at=DEFAULT_NOW,
            )
        ],
        last_updated=DEFAULT_NOW,
    )

    report = check_portfolio_limits(portfolio, chain)
    checks = {issue.check for issue in report.issues}

    assert {
        "max_delta_per_contract",
        "max_portfolio_delta",
        "max_portfolio_gamma_per_cent",
        "max_portfolio_vega_per_pct",
    } <= checks


def test_warning_only_report_does_not_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pm_options.risk.limits._max_contracts_per_series", lambda: 10_000)
    monkeypatch.setattr("pm_options.risk.limits._max_notional_per_category", lambda: 10_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_delta_per_contract", lambda: 10_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_portfolio_delta", lambda: 10_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_portfolio_gamma_per_cent", lambda: 10_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_portfolio_vega_per_pct", lambda: 10_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_single_contract_concentration", lambda: 2.0)
    monkeypatch.setattr("pm_options.risk.limits._max_single_category_concentration", lambda: 2.0)

    underlying = make_contract()
    expiry = underlying.resolution_date - timedelta(days=14)
    missing = make_option(underlying, OptionType.CALL, strike=0.35, expiry=expiry)
    present = make_option(underlying, OptionType.CALL, strike=0.45, expiry=expiry)
    chain = make_chain(
        underlying=underlying,
        expiries=[expiry],
        strikes=[0.45],
        calls=[[make_pricing(present)]],
        puts=[[make_pricing(make_option(underlying, OptionType.PUT, strike=0.45, expiry=expiry), delta=-0.25)]],
    )
    portfolio = PaperPortfolio(
        positions=[
            PaperPosition(
                option=missing,
                quantity=1,
                avg_entry_price=0.09,
                side=PositionSide.LONG,
                opened_at=DEFAULT_NOW,
            )
        ],
        last_updated=DEFAULT_NOW,
    )

    report = check_portfolio_limits(portfolio, chain)

    assert report.passed is True
    assert any(issue.severity == "warning" for issue in report.issues)


def test_check_fill_limits_applies_projected_post_trade_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pm_options.risk.limits._max_contracts_per_series", lambda: 1)
    monkeypatch.setattr("pm_options.risk.limits._max_single_contract_concentration", lambda: 2.0)
    monkeypatch.setattr("pm_options.risk.limits._max_single_category_concentration", lambda: 2.0)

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
    portfolio = PaperPortfolio(last_updated=DEFAULT_NOW)
    fill = PaperFill(
        option=option,
        side=PaperOrderSide.BUY,
        quantity=2,
        fill_price=0.10,
        filled_at=DEFAULT_NOW,
    )

    report = check_fill_limits(portfolio, fill, chain)

    assert report.passed is False
    assert any(issue.check == "max_contracts_per_series" for issue in report.issues)


def test_market_wide_helper_enforces_series_cap() -> None:
    report = check_market_wide_series_limit(4900, 200, "KXFEDDECISION")

    assert report.passed is False
    assert report.issues[0].check == "market_wide_series_limit"
