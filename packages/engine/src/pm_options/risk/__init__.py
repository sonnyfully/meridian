"""Risk-layer exports and high-level paper-trading transition helper."""

from __future__ import annotations

from pm_options.models import (
    CircuitBreakerState,
    OptionChain,
    PaperFill,
    PaperPortfolio,
    PortfolioTransitionResult,
    RiskCheckReport,
)
from pm_options.risk.circuit_breakers import daily_loss_check, theoretical_price_check, underlying_move_check
from pm_options.risk.limits import (
    check_fill_limits,
    check_market_wide_series_limit,
    check_portfolio_limits,
)
from pm_options.risk.margin import (
    available_buying_power,
    margin_for_position,
    portfolio_margin_requirement,
    premium_cash_flow,
)
from pm_options.risk.pnl import daily_pnl, portfolio_equity, realized_pnl_after_fill, unrealized_pnl
from pm_options.risk.portfolio import (
    aggregate_portfolio_greeks,
    apply_fill,
    build_position_key,
    mark_portfolio,
    portfolio_notional_exposure,
)


def _merge_reports(*reports: RiskCheckReport) -> RiskCheckReport:
    issues = [issue for report in reports for issue in report.issues]
    return RiskCheckReport(
        passed=not any(issue.severity == "error" for issue in issues),
        issues=issues,
    )


def _theoretical_price_for_fill(fill: PaperFill, chain: OptionChain) -> float | None:
    key = build_position_key(fill.option)
    for row in chain.calls + chain.puts:
        for pricing in row:
            if build_position_key(pricing.option) == key:
                return float(pricing.price)
    return None


def simulate_fill(
    portfolio: PaperPortfolio,
    fill: PaperFill,
    chain: OptionChain,
    day_start_value: float | None = None,
) -> PortfolioTransitionResult:
    """Run one fill through pre-trade checks, state transition, and post-trade refresh."""
    pre_trade = check_fill_limits(portfolio, fill, chain)
    theoretical_price = _theoretical_price_for_fill(fill, chain)
    if theoretical_price is not None:
        pre_trade = _merge_reports(pre_trade, theoretical_price_check(fill.fill_price, theoretical_price))

    if not pre_trade.passed:
        empty_post_trade = RiskCheckReport(passed=False, issues=list(pre_trade.issues))
        return PortfolioTransitionResult(
            portfolio=portfolio,
            pre_trade_checks=pre_trade,
            post_trade_checks=empty_post_trade,
            circuit_breaker_state=CircuitBreakerState(),
            fill_applied=False,
            warnings=list(portfolio.warnings),
        )

    updated = apply_fill(portfolio, fill)
    marked = mark_portfolio(updated, chain)
    post_trade = check_portfolio_limits(marked, chain)
    start_value = portfolio_equity(portfolio, chain) if day_start_value is None else float(day_start_value)
    circuit_state = daily_loss_check(marked, chain, start_value)
    return PortfolioTransitionResult(
        portfolio=marked,
        pre_trade_checks=pre_trade,
        post_trade_checks=post_trade,
        circuit_breaker_state=circuit_state,
        fill_applied=True,
        warnings=list(marked.warnings),
    )


__all__ = [
    "build_position_key",
    "apply_fill",
    "mark_portfolio",
    "aggregate_portfolio_greeks",
    "portfolio_notional_exposure",
    "margin_for_position",
    "premium_cash_flow",
    "portfolio_margin_requirement",
    "available_buying_power",
    "check_fill_limits",
    "check_portfolio_limits",
    "check_market_wide_series_limit",
    "realized_pnl_after_fill",
    "unrealized_pnl",
    "daily_pnl",
    "portfolio_equity",
    "underlying_move_check",
    "daily_loss_check",
    "theoretical_price_check",
    "simulate_fill",
]
