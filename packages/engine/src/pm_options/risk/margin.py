"""Margin and cash-flow rules for paper trading."""

from __future__ import annotations

from pm_options.models import PaperFill, PaperOrderSide, PaperPortfolio, PaperPosition, PositionSide


def margin_for_position(position: PaperPosition) -> float:
    """Return the reserved margin required for one open position."""
    if position.side == PositionSide.LONG:
        return 0.0
    if position.option.option_type == "call":
        return (1.0 - position.option.strike) * position.quantity
    return position.option.strike * position.quantity


def premium_cash_flow(fill: PaperFill) -> float:
    """Return the signed premium cash flow from a fill."""
    premium = fill.fill_price * fill.quantity
    if fill.side == PaperOrderSide.BUY:
        return -premium
    return premium


def portfolio_margin_requirement(portfolio: PaperPortfolio) -> float:
    """Return the total reserved margin across open short positions."""
    return float(sum(margin_for_position(position) for position in portfolio.positions))


def available_buying_power(portfolio: PaperPortfolio) -> float:
    """Return cash remaining after reserving required margin."""
    return float(portfolio.cash - portfolio_margin_requirement(portfolio))
