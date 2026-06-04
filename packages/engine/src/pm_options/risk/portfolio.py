"""In-memory paper portfolio state transitions and aggregations."""

from __future__ import annotations

from datetime import datetime
from typing import Sequence

from pm_options.models import (
    Option,
    OptionChain,
    PaperFill,
    PaperOrderSide,
    PaperPortfolio,
    PaperPosition,
    PaperPositionAttribution,
    PortfolioExposureSummary,
    PortfolioGreeksSummary,
    PricingResult,
    PositionSide,
)
from pm_options.risk.margin import portfolio_margin_requirement, premium_cash_flow
from pm_options.risk.pnl import realized_pnl_after_fill, unrealized_pnl


def build_position_key(option: Option) -> str:
    """Build a stable identifier for one option contract."""
    return (
        f"{option.underlying.ticker}|{option.expiry.isoformat()}|"
        f"{option.option_type.value}|{option.strike:.10f}"
    )


def _pricing_map(chain: OptionChain) -> dict[str, PricingResult]:
    priced_options: dict[str, PricingResult] = {}
    for row in chain.calls + chain.puts:
        for pricing in row:
            priced_options[build_position_key(pricing.option)] = pricing
    return priced_options


def _order_to_position_side(order_side: PaperOrderSide) -> PositionSide:
    return PositionSide.LONG if order_side == PaperOrderSide.BUY else PositionSide.SHORT


def _signed_quantity(position: PaperPosition) -> int:
    return position.quantity if position.side == PositionSide.LONG else -position.quantity


def _reset_attribution(*, attributed_through: datetime | None = None) -> PaperPositionAttribution:
    return PaperPositionAttribution(attributed_through=attributed_through)


def _scaled_attribution(
    attribution: PaperPositionAttribution,
    scale: float,
    *,
    attributed_through: datetime | None = None,
) -> PaperPositionAttribution:
    return attribution.model_copy(
        update={
            "delta_pnl": float(attribution.delta_pnl * scale),
            "theta_pnl": float(attribution.theta_pnl * scale),
            "vega_pnl": float(attribution.vega_pnl * scale),
            "residual_pnl": float(attribution.residual_pnl * scale),
            "attributed_through": attributed_through or attribution.attributed_through,
            "baseline_underlying_mid": None,
            "baseline_mark_price": None,
            "baseline_implied_vol": None,
            "baseline_delta": None,
            "baseline_theta": None,
            "baseline_vega": None,
            "baseline_timestamp": None,
        }
    )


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


def apply_fill(portfolio: PaperPortfolio, fill: PaperFill) -> PaperPortfolio:
    """Apply one fill to the in-memory portfolio state."""
    positions = list(portfolio.positions)
    fills = [*portfolio.fills, fill]
    key = build_position_key(fill.option)
    realized_increment = realized_pnl_after_fill(portfolio, fill)
    cash = float(portfolio.cash + premium_cash_flow(fill))

    matching_index = next(
        (index for index, position in enumerate(positions) if build_position_key(position.option) == key),
        None,
    )

    if matching_index is None:
        positions.append(
            PaperPosition(
                option=fill.option,
                quantity=fill.quantity,
                avg_entry_price=fill.fill_price,
                side=_order_to_position_side(fill.side),
                opened_at=fill.filled_at,
                mark_price=fill.fill_price,
                last_marked_at=fill.filled_at,
                attribution=_reset_attribution(attributed_through=fill.filled_at),
            )
        )
    else:
        existing = positions[matching_index]
        fill_side = _order_to_position_side(fill.side)
        if existing.side == fill_side:
            new_quantity = existing.quantity + fill.quantity
            new_avg = (
                existing.avg_entry_price * existing.quantity
                + fill.fill_price * fill.quantity
            ) / new_quantity
            positions[matching_index] = existing.model_copy(
                update={
                    "quantity": new_quantity,
                    "avg_entry_price": new_avg,
                    "mark_price": fill.fill_price,
                    "last_marked_at": fill.filled_at,
                    "attribution": _reset_attribution(attributed_through=fill.filled_at),
                }
            )
        else:
            closed_quantity = min(existing.quantity, fill.quantity)
            remaining_existing = existing.quantity - closed_quantity
            residual_fill = fill.quantity - closed_quantity
            if remaining_existing > 0:
                scale = remaining_existing / existing.quantity
                positions[matching_index] = existing.model_copy(
                    update={
                        "quantity": remaining_existing,
                        "last_marked_at": fill.filled_at,
                        "attribution": _scaled_attribution(
                            existing.attribution,
                            scale,
                            attributed_through=fill.filled_at,
                        ),
                    }
                )
            else:
                positions.pop(matching_index)

            if residual_fill > 0:
                positions.append(
                    PaperPosition(
                        option=fill.option,
                        quantity=residual_fill,
                        avg_entry_price=fill.fill_price,
                        side=fill_side,
                        opened_at=fill.filled_at,
                        mark_price=fill.fill_price,
                        last_marked_at=fill.filled_at,
                        attribution=_reset_attribution(attributed_through=fill.filled_at),
                    )
                )

    interim = portfolio.model_copy(
        update={
            "positions": positions,
            "fills": fills,
            "cash": cash,
            "realized_pnl": float(portfolio.realized_pnl + realized_increment),
            "warnings": list(portfolio.warnings),
            "last_updated": fill.filled_at,
        }
    )
    return interim.model_copy(
        update={"reserved_margin": portfolio_margin_requirement(interim)}
    )


def aggregate_portfolio_greeks(
    portfolio: PaperPortfolio,
    chain: OptionChain,
) -> PortfolioGreeksSummary:
    """Aggregate quoted Greeks across portfolio positions."""
    priced_options = _pricing_map(chain)
    warnings: list[str] = []
    delta = gamma = vega = theta = 0.0

    for position in portfolio.positions:
        pricing = priced_options.get(build_position_key(position.option))
        if pricing is None:
            warnings.append(f"Missing chain price for {build_position_key(position.option)}")
            continue
        signed_quantity = _signed_quantity(position)
        delta += pricing.greeks.delta * signed_quantity
        gamma += pricing.greeks.gamma * signed_quantity
        vega += pricing.greeks.vega * signed_quantity
        theta += pricing.greeks.theta * signed_quantity

    return PortfolioGreeksSummary(
        delta=float(delta),
        gamma=float(gamma),
        vega=float(vega),
        theta=float(theta),
        warnings=warnings,
    )


def portfolio_notional_exposure(
    portfolio: PaperPortfolio,
    chain: OptionChain,
) -> PortfolioExposureSummary:
    """Return marked notional exposure and concentration shares."""
    priced_options = _pricing_map(chain)
    warnings: list[str] = []
    contract_notionals: dict[str, float] = {}
    category_notionals: dict[str, float] = {}

    for position in portfolio.positions:
        key = build_position_key(position.option)
        pricing = priced_options.get(key)
        if pricing is None:
            warnings.append(f"Missing chain price for {key}")
            mark = position.mark_price if position.mark_price is not None else position.avg_entry_price
        else:
            mark = pricing.bid if position.side == PositionSide.LONG else pricing.ask

        notional = abs(mark * position.quantity)
        contract_notionals[key] = contract_notionals.get(key, 0.0) + notional
        category = position.option.underlying.category
        category_notionals[category] = category_notionals.get(category, 0.0) + notional

    total_abs_notional = float(sum(contract_notionals.values()))
    if total_abs_notional > 0.0:
        concentration_by_contract = {
            key: value / total_abs_notional for key, value in contract_notionals.items()
        }
        concentration_by_category = {
            key: value / total_abs_notional for key, value in category_notionals.items()
        }
    else:
        concentration_by_contract = {}
        concentration_by_category = {}

    return PortfolioExposureSummary(
        contract_notionals=contract_notionals,
        category_notionals=category_notionals,
        total_abs_notional=total_abs_notional,
        concentration_by_contract=concentration_by_contract,
        concentration_by_category=concentration_by_category,
        warnings=warnings,
    )


def mark_portfolio(portfolio: PaperPortfolio, chain: OptionChain) -> PaperPortfolio:
    """Mark positions against the current option chain and refresh aggregates."""
    priced_options = _pricing_map(chain)
    warnings = list(portfolio.warnings)
    positions: list[PaperPosition] = []
    for position in portfolio.positions:
        key = build_position_key(position.option)
        pricing = priced_options.get(key)
        if pricing is None:
            warnings.append(f"Missing chain price for {key}")
            mark_price = position.mark_price if position.mark_price is not None else position.avg_entry_price
            attribution = position.attribution
        else:
            mark_price = pricing.bid if position.side == PositionSide.LONG else pricing.ask
            attribution = _update_attribution(
                position.attribution,
                position=position,
                pricing=pricing,
                mark_price=mark_price,
                marked_at=chain.generated_at,
            )
        positions.append(
            position.model_copy(
                update={
                    "mark_price": mark_price,
                    "last_marked_at": chain.generated_at,
                    "attribution": attribution,
                }
            )
        )

    interim = portfolio.model_copy(
        update={
            "positions": positions,
            "reserved_margin": portfolio_margin_requirement(
                portfolio.model_copy(update={"positions": positions})
            ),
            "last_updated": chain.generated_at,
            "warnings": warnings,
        }
    )
    greeks = aggregate_portfolio_greeks(interim, chain)
    exposure = portfolio_notional_exposure(interim, chain)
    marked = interim.model_copy(
        update={
            "aggregate_delta": greeks.delta,
            "aggregate_gamma": greeks.gamma,
            "aggregate_vega": greeks.vega,
            "aggregate_theta": greeks.theta,
            "concentration_by_contract": exposure.concentration_by_contract,
            "concentration_by_category": exposure.concentration_by_category,
            "warnings": [*warnings, *greeks.warnings, *exposure.warnings],
        }
    )
    return marked.model_copy(
        update={"unrealized_pnl": unrealized_pnl(marked, chain)}
    )
