"""Risk limit enforcement using config/risk_limits.yaml."""

from __future__ import annotations

from collections import defaultdict

from pm_options.models import PaperFill, PaperPortfolio, RiskCheckReport, RiskIssue
from pm_options.models.option_chain import OptionChain
from pm_options.risk._config import get_risk_config_value
from pm_options.risk.portfolio import (
    aggregate_portfolio_greeks,
    apply_fill,
    build_position_key,
    mark_portfolio,
    portfolio_notional_exposure,
)


def _empty_report() -> RiskCheckReport:
    return RiskCheckReport(passed=True, issues=[])


def _max_contracts_per_series() -> int:
    return int(
        get_risk_config_value(
            "position_limits",
            "per_user",
            "max_contracts_per_series",
            default=500,
        )
    )


def _max_notional_per_category() -> float:
    return float(
        get_risk_config_value(
            "position_limits",
            "per_user",
            "max_notional_per_category",
            default=50000.0,
        )
    )


def _max_delta_per_contract() -> float:
    return float(
        get_risk_config_value(
            "position_limits",
            "per_user",
            "max_delta_per_contract",
            default=10000.0,
        )
    )


def _market_wide_max_contracts_per_series() -> int:
    return int(
        get_risk_config_value(
            "position_limits",
            "market_wide",
            "max_contracts_per_series",
            default=5000,
        )
    )


def _max_portfolio_delta() -> float:
    return float(get_risk_config_value("portfolio_limits", "max_portfolio_delta", default=25000.0))


def _max_portfolio_gamma_per_cent() -> float:
    return float(
        get_risk_config_value(
            "portfolio_limits",
            "max_portfolio_gamma_per_cent",
            default=5000.0,
        )
    )


def _max_portfolio_vega_per_pct() -> float:
    return float(
        get_risk_config_value(
            "portfolio_limits",
            "max_portfolio_vega_per_pct",
            default=10000.0,
        )
    )


def _max_single_contract_concentration() -> float:
    return float(
        get_risk_config_value(
            "portfolio_limits",
            "max_single_contract_concentration",
            default=0.30,
        )
    )


def _max_single_category_concentration() -> float:
    return float(
        get_risk_config_value(
            "portfolio_limits",
            "max_single_category_concentration",
            default=0.50,
        )
    )


def _make_report(issues: list[RiskIssue]) -> RiskCheckReport:
    return RiskCheckReport(
        passed=not any(issue.severity == "error" for issue in issues),
        issues=issues,
    )


def check_market_wide_series_limit(
    current_series_contracts: int,
    proposed_additional_contracts: int,
    series_ticker: str,
) -> RiskCheckReport:
    """Validate the configured market-wide series cap."""
    total_contracts = int(current_series_contracts) + int(proposed_additional_contracts)
    limit = _market_wide_max_contracts_per_series()
    if total_contracts <= limit:
        return _empty_report()
    return _make_report(
        [
            RiskIssue(
                check="market_wide_series_limit",
                severity="error",
                message="Proposed trade breaches market-wide contracts-per-series limit.",
                context={
                    "series_ticker": series_ticker,
                    "current_contracts": int(current_series_contracts),
                    "proposed_additional_contracts": int(proposed_additional_contracts),
                    "limit": limit,
                },
            )
        ]
    )


def check_portfolio_limits(
    portfolio: PaperPortfolio,
    chain: OptionChain,
) -> RiskCheckReport:
    """Validate configured per-user and portfolio-wide limits."""
    marked = mark_portfolio(portfolio, chain)
    greeks = aggregate_portfolio_greeks(marked, chain)
    exposures = portfolio_notional_exposure(marked, chain)
    issues: list[RiskIssue] = []

    for warning in marked.warnings:
        issues.append(
            RiskIssue(
                check="portfolio_mark_warning",
                severity="warning",
                message=warning,
                context={},
            )
        )

    contracts_by_series: dict[str, int] = defaultdict(int)
    delta_by_underlying: dict[str, float] = defaultdict(float)
    priced_options = {
        build_position_key(pricing.option): pricing
        for row in chain.calls + chain.puts
        for pricing in row
    }
    for position in marked.positions:
        contracts_by_series[position.option.underlying.series_ticker] += position.quantity
        pricing = priced_options.get(build_position_key(position.option))
        if pricing is not None:
            signed_quantity = position.quantity if position.side == "long" else -position.quantity
            delta_by_underlying[position.option.underlying.ticker] += (
                pricing.greeks.delta * signed_quantity
            )

    for series_ticker, quantity in contracts_by_series.items():
        if quantity > _max_contracts_per_series():
            issues.append(
                RiskIssue(
                    check="max_contracts_per_series",
                    severity="error",
                    message="Contracts-per-series limit exceeded.",
                    context={
                        "series_ticker": series_ticker,
                        "quantity": quantity,
                        "limit": _max_contracts_per_series(),
                    },
                )
            )

    for category, notional in exposures.category_notionals.items():
        if notional > _max_notional_per_category():
            issues.append(
                RiskIssue(
                    check="max_notional_per_category",
                    severity="error",
                    message="Category notional limit exceeded.",
                    context={
                        "category": category,
                        "notional": float(notional),
                        "limit": _max_notional_per_category(),
                    },
                )
            )

    for underlying_ticker, delta in delta_by_underlying.items():
        if abs(delta) > _max_delta_per_contract():
            issues.append(
                RiskIssue(
                    check="max_delta_per_contract",
                    severity="error",
                    message="Underlying delta exposure limit exceeded.",
                    context={
                        "underlying_ticker": underlying_ticker,
                        "delta": float(delta),
                        "limit": _max_delta_per_contract(),
                    },
                )
            )

    if abs(greeks.delta) > _max_portfolio_delta():
        issues.append(
            RiskIssue(
                check="max_portfolio_delta",
                severity="error",
                message="Portfolio delta limit exceeded.",
                context={"delta": float(greeks.delta), "limit": _max_portfolio_delta()},
            )
        )
    if abs(greeks.gamma * 0.01) > _max_portfolio_gamma_per_cent():
        issues.append(
            RiskIssue(
                check="max_portfolio_gamma_per_cent",
                severity="error",
                message="Portfolio gamma-per-cent limit exceeded.",
                context={
                    "gamma_per_cent": float(greeks.gamma * 0.01),
                    "limit": _max_portfolio_gamma_per_cent(),
                },
            )
        )
    if abs(greeks.vega * 0.01) > _max_portfolio_vega_per_pct():
        issues.append(
            RiskIssue(
                check="max_portfolio_vega_per_pct",
                severity="error",
                message="Portfolio vega-per-percent limit exceeded.",
                context={
                    "vega_per_pct": float(greeks.vega * 0.01),
                    "limit": _max_portfolio_vega_per_pct(),
                },
            )
        )

    if len(exposures.concentration_by_contract) > 1:
        for key, concentration in exposures.concentration_by_contract.items():
            if concentration > _max_single_contract_concentration():
                issues.append(
                    RiskIssue(
                        check="max_single_contract_concentration",
                        severity="error",
                        message="Single-contract concentration limit exceeded.",
                        context={
                            "position_key": key,
                            "concentration": float(concentration),
                            "limit": _max_single_contract_concentration(),
                        },
                    )
                )
    if len(exposures.concentration_by_category) > 1:
        for category, concentration in exposures.concentration_by_category.items():
            if concentration > _max_single_category_concentration():
                issues.append(
                    RiskIssue(
                        check="max_single_category_concentration",
                        severity="error",
                        message="Single-category concentration limit exceeded.",
                        context={
                            "category": category,
                            "concentration": float(concentration),
                            "limit": _max_single_category_concentration(),
                        },
                    )
                )

    return _make_report(issues)


def check_fill_limits(
    portfolio: PaperPortfolio,
    fill: PaperFill,
    chain: OptionChain,
) -> RiskCheckReport:
    """Validate limits against the projected post-fill portfolio."""
    projected = mark_portfolio(apply_fill(portfolio, fill), chain)
    return check_portfolio_limits(projected, chain)
