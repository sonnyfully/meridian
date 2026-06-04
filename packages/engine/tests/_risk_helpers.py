"""Shared builders for risk-layer tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pm_options.models import (
    Contract,
    ContractStatus,
    GreeksResultModel,
    Option,
    OptionChain,
    OptionType,
    PricingModelUsed,
    PricingResult,
    VolSurfaceSnapshot,
)

DEFAULT_NOW = datetime(2026, 4, 1, 16, tzinfo=timezone.utc)


def make_contract(
    *,
    ticker: str = "KXFEDDECISION-26MAY06",
    series_ticker: str = "KXFEDDECISION",
    current_price: float = 0.45,
    bid: float = 0.44,
    ask: float = 0.46,
    volume_24h: float = 15000.0,
    open_interest: float = 800.0,
    resolution_date: datetime | None = None,
    category: str = "economics",
) -> Contract:
    return Contract(
        ticker=ticker,
        series_ticker=series_ticker,
        title="Fed decision in May?",
        current_price=current_price,
        bid=bid,
        ask=ask,
        volume_24h=volume_24h,
        open_interest=open_interest,
        resolution_date=resolution_date
        or datetime(2026, 5, 6, 18, tzinfo=timezone.utc),
        status=ContractStatus.OPEN,
        category=category,
    )


def make_option(
    underlying: Contract,
    option_type: OptionType,
    *,
    strike: float = 0.50,
    expiry: datetime | None = None,
) -> Option:
    return Option.from_underlying(
        underlying,
        option_type,
        strike,
        expiry or (underlying.resolution_date - timedelta(days=14)),
    )


def make_pricing(
    option: Option,
    *,
    price: float = 0.12,
    bid: float | None = None,
    ask: float | None = None,
    delta: float = 0.50,
    gamma: float = 0.10,
    vega: float = 0.20,
    theta: float = -0.01,
    rho: float = 0.0,
    model_used: PricingModelUsed = PricingModelUsed.LOGIT_NORMAL,
    pricing_timestamp: datetime | None = None,
) -> PricingResult:
    return PricingResult(
        option=option,
        price=price,
        bid=price - 0.01 if bid is None else bid,
        ask=price + 0.01 if ask is None else ask,
        greeks=GreeksResultModel(
            delta=delta,
            gamma=gamma,
            vega=vega,
            theta=theta,
            rho=rho,
            theta_inverted=theta > 0.0,
        ),
        model_used=model_used,
        reference_price=None,
        reference_model_used=None,
        reference_price_std_error=None,
        cumulative_variance=0.04,
        implied_vol=0.20,
        pricing_timestamp=pricing_timestamp or DEFAULT_NOW,
        validation_passed=True,
    )


def make_chain(
    *,
    underlying: Contract,
    expiries: list[datetime],
    strikes: list[float],
    calls: list[list[PricingResult]],
    puts: list[list[PricingResult]],
    generated_at: datetime | None = None,
) -> OptionChain:
    expiry_count = len(expiries)
    strike_count = len(strikes)
    return OptionChain(
        underlying=underlying,
        expiries=expiries,
        strikes=strikes,
        calls=calls,
        puts=puts,
        vol_surface=VolSurfaceSnapshot(
            underlying_price=underlying.current_price,
            strikes=strikes,
            taus=[0.1] * expiry_count,
            base_sigma_x=0.8,
            implied_vols=[[0.20] * strike_count for _ in range(expiry_count)],
            cumulative_variances=[[0.04] * strike_count for _ in range(expiry_count)],
            butterfly_ok=True,
            calendar_ok=True,
        ),
        events_in_range=[],
        generated_at=generated_at or DEFAULT_NOW,
    )
