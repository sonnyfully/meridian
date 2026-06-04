"""Circuit-breaker and price-sanity checks."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Sequence

from pm_options.models import (
    CircuitBreakerState,
    HistoricalPricePoint,
    PaperPortfolio,
    RiskCheckReport,
    RiskIssue,
)
from pm_options.models.option_chain import OptionChain
from pm_options.risk._config import get_risk_config_value
from pm_options.risk.pnl import daily_pnl


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Datetime inputs must be timezone-aware")
    return value.astimezone(timezone.utc)


def _cb_value(level: str, key: str, default: float | int) -> float | int:
    return get_risk_config_value("circuit_breakers", level, key, default=default)


def underlying_move_check(
    prices: Sequence[HistoricalPricePoint],
    current_time: datetime,
) -> CircuitBreakerState:
    """Check the configured underlying-move circuit breakers."""
    current_utc = _as_utc(current_time)
    if not prices:
        return CircuitBreakerState()

    sorted_prices = sorted(prices, key=lambda point: _as_utc(point.timestamp))
    for level in ("l2", "l1"):
        window_minutes = int(_cb_value(level, "window_minutes", 15))
        move_threshold = float(_cb_value(level, "underlying_move", 0.30))
        halt_minutes = int(_cb_value(level, "halt_minutes", 30))
        window_start = current_utc - timedelta(minutes=window_minutes)
        relevant = [
            point.last_price
            for point in sorted_prices
            if window_start <= _as_utc(point.timestamp) <= current_utc
        ]
        if len(relevant) < 2:
            continue
        move = max(relevant) - min(relevant)
        if move >= move_threshold:
            return CircuitBreakerState(
                level=level,
                halt_trading=True,
                halt_minutes=halt_minutes,
                messages=[
                    f"{level.upper()} circuit breaker triggered by underlying move of {move:.3f}."
                ],
            )
    return CircuitBreakerState()


def daily_loss_check(
    portfolio: PaperPortfolio,
    chain: OptionChain,
    day_start_value: float,
) -> CircuitBreakerState:
    """Check the daily-loss spread-widening and halt-quoting thresholds."""
    pnl = daily_pnl(portfolio, chain, day_start_value)
    widen_at = float(get_risk_config_value("daily_loss", "widen_spreads_at", default=3000.0))
    halt_at = float(get_risk_config_value("daily_loss", "halt_quoting_at", default=5000.0))
    if pnl <= -halt_at:
        return CircuitBreakerState(
            widen_spreads=True,
            halt_quoting=True,
            messages=[f"Daily loss threshold breached: {pnl:.2f}."],
        )
    if pnl <= -widen_at:
        return CircuitBreakerState(
            widen_spreads=True,
            messages=[f"Spread-widen threshold breached: {pnl:.2f}."],
        )
    return CircuitBreakerState()


def theoretical_price_check(fill_price: float, theoretical_price: float) -> RiskCheckReport:
    """Reject fills priced far above the quoted theoretical value."""
    max_ratio = float(get_risk_config_value("circuit_breakers", "max_price_ratio", default=3.0))
    if theoretical_price <= 0.0:
        if fill_price <= 0.0:
            return RiskCheckReport(passed=True, issues=[])
        return RiskCheckReport(
            passed=False,
            issues=[
                RiskIssue(
                    check="max_price_ratio",
                    severity="error",
                    message="Positive fill price is not allowed when theoretical price is zero.",
                    context={
                        "fill_price": float(fill_price),
                        "theoretical_price": float(theoretical_price),
                    },
                )
            ],
        )
    if fill_price <= max_ratio * theoretical_price:
        return RiskCheckReport(passed=True, issues=[])
    return RiskCheckReport(
        passed=False,
        issues=[
            RiskIssue(
                check="max_price_ratio",
                severity="error",
                message="Fill price exceeds configured theoretical price ratio.",
                context={
                    "fill_price": float(fill_price),
                    "theoretical_price": float(theoretical_price),
                    "max_ratio": max_ratio,
                },
            )
        ],
    )
