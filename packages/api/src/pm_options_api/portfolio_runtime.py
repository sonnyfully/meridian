"""Portfolio refresh helpers that operate across multiple underlying chains."""

from __future__ import annotations

from datetime import datetime
from typing import Iterable

from pm_options.models import (
    OptionChain,
    PaperPortfolio,
    PaperPosition,
    PaperPositionAttribution,
    PortfolioExposureSummary,
    PortfolioGreeksSummary,
    PricingResult,
    PositionSide,
)
from pm_options.risk.margin import portfolio_margin_requirement
from pm_options.risk.portfolio import build_position_key


def _pricing_map(chains: Iterable[OptionChain]) -> tuple[dict[str, PricingResult], datetime | None]:
    pricing_map: dict[str, PricingResult] = {}
    latest_generated_at = None
    for chain in chains:
        latest_generated_at = chain.generated_at if latest_generated_at is None else max(
            latest_generated_at,
            chain.generated_at,
        )
        for row in chain.calls + chain.puts:
            for pricing in row:
                pricing_map[build_position_key(pricing.option)] = pricing
    return pricing_map, latest_generated_at


def _signed_quantity(position: PaperPosition) -> int:
    return position.quantity if position.side == PositionSide.LONG else -position.quantity


def _initialize_attribution(
    attribution: PaperPositionAttribution,
    *,
    position: PaperPosition,
    pricing: PricingResult,
    mark_price: float,
    marked_at: datetime,
) -> PaperPositionAttribution:
    signed_quantity = _signed_quantity(position)
    underlying_mid = float((pricing.option.underlying.bid + pricing.option.underlying.ask) / 2.0)
    current_total = float((mark_price - position.avg_entry_price) * signed_quantity)
    return attribution.model_copy(
        update={
            "residual_pnl": float(current_total - attribution.delta_pnl - attribution.theta_pnl - attribution.vega_pnl),
            "attributed_through": marked_at,
            "baseline_underlying_mid": underlying_mid,
            "baseline_mark_price": float(mark_price),
            "baseline_implied_vol": float(pricing.implied_vol),
            "baseline_delta": float(pricing.greeks.delta * signed_quantity),
            "baseline_theta": float(pricing.greeks.theta * signed_quantity),
            "baseline_vega": float(pricing.greeks.vega * signed_quantity),
            "baseline_timestamp": marked_at,
        }
    )


def _update_attribution(
    attribution: PaperPositionAttribution,
    *,
    position: PaperPosition,
    pricing: PricingResult,
    mark_price: float,
    marked_at: datetime,
) -> PaperPositionAttribution:
    if (
        attribution.baseline_underlying_mid is None
        or attribution.baseline_mark_price is None
        or attribution.baseline_implied_vol is None
        or attribution.baseline_delta is None
        or attribution.baseline_theta is None
        or attribution.baseline_vega is None
        or attribution.baseline_timestamp is None
    ):
        return _initialize_attribution(
            attribution,
            position=position,
            pricing=pricing,
            mark_price=mark_price,
            marked_at=marked_at,
        )

    signed_quantity = _signed_quantity(position)
    underlying_mid = float((pricing.option.underlying.bid + pricing.option.underlying.ask) / 2.0)
    ds = underlying_mid - float(attribution.baseline_underlying_mid)
    dt_years = max((marked_at - attribution.baseline_timestamp).total_seconds(), 0.0) / (365.0 * 24.0 * 60.0 * 60.0)
    dvol = float(pricing.implied_vol) - float(attribution.baseline_implied_vol)
    explained = (
        float(attribution.baseline_delta) * ds
        + float(attribution.baseline_theta) * dt_years
        + float(attribution.baseline_vega) * dvol
    )
    actual = (float(mark_price) - float(attribution.baseline_mark_price)) * signed_quantity
    updated = attribution.model_copy(
        update={
            "delta_pnl": float(attribution.delta_pnl + float(attribution.baseline_delta) * ds),
            "theta_pnl": float(attribution.theta_pnl + float(attribution.baseline_theta) * dt_years),
            "vega_pnl": float(attribution.vega_pnl + float(attribution.baseline_vega) * dvol),
            "residual_pnl": float(attribution.residual_pnl + actual - explained),
        }
    )
    return _initialize_attribution(
        updated,
        position=position,
        pricing=pricing,
        mark_price=mark_price,
        marked_at=marked_at,
    )


def refresh_portfolio(
    portfolio: PaperPortfolio,
    chains: Iterable[OptionChain],
) -> PaperPortfolio:
    """Refresh portfolio marks and aggregates across multiple underlyings."""
    pricing_map, latest_generated_at = _pricing_map(chains)
    if latest_generated_at is None:
        return portfolio.model_copy(update={"reserved_margin": portfolio_margin_requirement(portfolio)})

    warnings: list[str] = []
    positions: list[PaperPosition] = []
    delta = gamma = vega = theta = unrealized = 0.0
    contract_notionals: dict[str, float] = {}
    category_notionals: dict[str, float] = {}

    for position in portfolio.positions:
        key = build_position_key(position.option)
        pricing = pricing_map.get(key)
        if pricing is None:
            warnings.append(f"Missing chain price for {key}")
            mark_price = position.mark_price if position.mark_price is not None else position.avg_entry_price
            attribution = position.attribution
        else:
            mark_price = pricing.bid if position.side == PositionSide.LONG else pricing.ask
            signed_quantity = position.quantity if position.side == PositionSide.LONG else -position.quantity
            delta += pricing.greeks.delta * signed_quantity
            gamma += pricing.greeks.gamma * signed_quantity
            vega += pricing.greeks.vega * signed_quantity
            theta += pricing.greeks.theta * signed_quantity
            attribution = _update_attribution(
                position.attribution,
                position=position,
                pricing=pricing,
                mark_price=mark_price,
                marked_at=latest_generated_at,
            )

        if position.side == PositionSide.LONG:
            unrealized += (mark_price - position.avg_entry_price) * position.quantity
        else:
            unrealized += (position.avg_entry_price - mark_price) * position.quantity

        notional = abs(mark_price * position.quantity)
        contract_notionals[key] = contract_notionals.get(key, 0.0) + notional
        category = position.option.underlying.category
        category_notionals[category] = category_notionals.get(category, 0.0) + notional
        positions.append(
            position.model_copy(
                update={
                    "mark_price": mark_price,
                    "last_marked_at": latest_generated_at,
                    "attribution": attribution,
                }
            )
        )

    total_abs_notional = float(sum(contract_notionals.values()))
    concentration_by_contract = (
        {
            key: value / total_abs_notional
            for key, value in contract_notionals.items()
        }
        if total_abs_notional > 0.0
        else {}
    )
    concentration_by_category = (
        {
            key: value / total_abs_notional
            for key, value in category_notionals.items()
        }
        if total_abs_notional > 0.0
        else {}
    )

    refreshed = portfolio.model_copy(
        update={
            "positions": positions,
            "unrealized_pnl": float(unrealized),
            "aggregate_delta": float(delta),
            "aggregate_gamma": float(gamma),
            "aggregate_vega": float(vega),
            "aggregate_theta": float(theta),
            "concentration_by_contract": concentration_by_contract,
            "concentration_by_category": concentration_by_category,
            "warnings": warnings,
            "last_updated": latest_generated_at,
        }
    )
    return refreshed.model_copy(
        update={"reserved_margin": portfolio_margin_requirement(refreshed)}
    )


def portfolio_equity_from_state(portfolio: PaperPortfolio) -> float:
    """Compute equity from already-refreshed portfolio state."""
    return float(portfolio.cash + portfolio.unrealized_pnl)
