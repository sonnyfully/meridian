"""Tests for the Milestone 4 engine orchestrator."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import pytest

from pm_options.engine import OptionEngine, build_strike_grid, compute_half_spread, generate_expiry_schedule
from pm_options.models import (
    CatalystEvent,
    Contract,
    ContractStatus,
    GreeksResultModel,
    LifecyclePhase,
    Option,
    OptionChain,
    OptionType,
    PricingModelUsed,
    PricingResult,
    VolSurfaceSnapshot,
)


def _contract(
    *,
    ticker: str = "KXFEDDECISION-26MAY06",
    series_ticker: str = "KXFEDDECISION",
    current_price: float = 0.45,
    bid: float = 0.44,
    ask: float = 0.46,
    volume_24h: float = 15000.0,
    open_interest: float = 800.0,
    resolution_date: datetime | None = None,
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
        category="economics",
    )


class _StubClient:
    def __init__(
        self,
        *,
        market: Contract | None = None,
        series_contracts: tuple[Contract, ...] = (),
        raise_not_found: bool = False,
    ) -> None:
        self.market = market
        self.series_contracts = series_contracts
        self.raise_not_found = raise_not_found

    def get_market(self, ticker: str) -> Contract:
        if self.raise_not_found:
            request = httpx.Request("GET", f"https://example.test/markets/{ticker}")
            response = httpx.Response(404, request=request)
            raise httpx.HTTPStatusError("Not Found", request=request, response=response)
        assert self.market is not None
        return self.market

    def list_series(self, series_ticker: str) -> tuple[Contract, ...]:
        return self.series_contracts

    def close(self) -> None:
        return None


class TestEngineHelpers:
    def test_strike_grid_shifts_and_preserves_count(self):
        strikes = build_strike_grid(0.67, profile="trading")
        assert len(strikes) == 5
        assert np.allclose(strikes, np.array([0.35, 0.50, 0.65, 0.80, 0.95]))

    def test_expiry_schedule_respects_weekly_and_buffer(self):
        current_time = datetime(2026, 4, 1, 16, tzinfo=timezone.utc)
        resolution_time = datetime(2026, 5, 6, 18, tzinfo=timezone.utc)
        expiries = generate_expiry_schedule(current_time, resolution_time)

        assert expiries
        assert all(expiry > current_time for expiry in expiries)
        assert all(expiry < resolution_time - timedelta(hours=24) for expiry in expiries)
        assert all(expiry.astimezone(ZoneInfo("America/New_York")).weekday() == 4 for expiry in expiries)

    def test_expiry_schedule_uses_daily_mode_under_one_week(self):
        current_time = datetime(2026, 5, 1, 14, tzinfo=timezone.utc)
        resolution_time = datetime(2026, 5, 6, 18, tzinfo=timezone.utc)
        expiries = generate_expiry_schedule(current_time, resolution_time)
        assert len(expiries) >= 2
        assert len({expiry.date() for expiry in expiries}) == len(expiries)

    def test_half_spread_widens_for_otm_and_terminal(self):
        underlying = _contract(current_price=0.45, bid=0.42, ask=0.48)
        atm = compute_half_spread(underlying, option_type="call", strike=0.45, lifecycle_phase=LifecyclePhase.CATALYST)
        otm = compute_half_spread(underlying, option_type="call", strike=0.65, lifecycle_phase=LifecyclePhase.CATALYST)
        terminal = compute_half_spread(underlying, option_type="call", strike=0.45, lifecycle_phase=LifecyclePhase.TERMINAL)

        assert otm > atm
        assert terminal > atm


class TestOptionEngine:
    def test_market_identifier_builds_valid_option_chain(self, tmp_path):
        market = _contract()
        engine = OptionEngine(
            kalshi_client=_StubClient(market=market),
            history_store=None,
            now_fn=lambda: datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
        )
        engine.history_store.root_dir = tmp_path

        chain = engine.generate_option_chain(market.ticker, identifier_type="market")

        assert isinstance(chain, OptionChain)
        assert chain.underlying.ticker == market.ticker
        assert len(chain.calls) == len(chain.expiries)
        assert len(chain.calls[0]) == len(chain.strikes)
        assert chain.vol_surface.base_sigma_x == pytest.approx(0.80)
        assert chain.calls[0][-1].reference_model_used is PricingModelUsed.JUMP_DIFFUSION
        assert chain.calls[0][-1].reference_price is not None
        assert chain.calls[0][0].reference_price is None

    def test_series_identifier_resolves_deterministically(self, tmp_path):
        current_time = datetime(2026, 4, 1, 16, tzinfo=timezone.utc)
        chosen = _contract(
            ticker="KXFEDDECISION-26JUN17",
            resolution_date=datetime(2026, 6, 17, 18, tzinfo=timezone.utc),
            open_interest=2000.0,
            volume_24h=12000.0,
        )
        other = _contract(
            ticker="KXFEDDECISION-26MAY06",
            open_interest=1000.0,
            volume_24h=25000.0,
        )
        engine = OptionEngine(
            kalshi_client=_StubClient(series_contracts=(other, chosen), raise_not_found=True),
            history_store=None,
            now_fn=lambda: current_time,
        )
        engine.history_store.root_dir = tmp_path

        chain = engine.generate_option_chain("KXFEDDECISION", identifier_type="series")
        assert chain.underlying.ticker == chosen.ticker

    def test_series_identifier_prefers_contracts_that_meet_liquidity_constraints(self, tmp_path):
        current_time = datetime(2026, 4, 1, 16, tzinfo=timezone.utc)
        wide_spread = _contract(
            ticker="KXFEDDECISION-26WIDE",
            bid=0.35,
            ask=0.45,
            volume_24h=25000.0,
            open_interest=5000.0,
            resolution_date=datetime(2026, 6, 17, 18, tzinfo=timezone.utc),
        )
        liquid = _contract(
            ticker="KXFEDDECISION-26LIQ",
            bid=0.44,
            ask=0.46,
            volume_24h=15000.0,
            open_interest=1200.0,
            resolution_date=datetime(2026, 6, 17, 18, tzinfo=timezone.utc),
        )
        engine = OptionEngine(
            kalshi_client=_StubClient(series_contracts=(wide_spread, liquid), raise_not_found=True),
            history_store=None,
            now_fn=lambda: current_time,
        )
        engine.history_store.root_dir = tmp_path

        chain = engine.generate_option_chain("KXFEDDECISION", identifier_type="series")
        assert chain.underlying.ticker == liquid.ticker

    def test_base_sigma_uses_cold_start_until_min_history_is_met(self, tmp_path):
        market = _contract()
        engine = OptionEngine(
            kalshi_client=_StubClient(market=market),
            history_store=None,
            now_fn=lambda: datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
        )
        engine.history_store.root_dir = tmp_path

        for day_offset, price in enumerate([0.45, 0.46, 0.44, 0.47, 0.46]):
            observed_at = datetime(2026, 4, 1 + day_offset, 16, tzinfo=timezone.utc)
            engine.history_store.append_contract_snapshot(
                _contract(
                    current_price=price,
                    bid=price - 0.01,
                    ask=price + 0.01,
                ),
                observed_at=observed_at,
            )

        assert engine._base_sigma_x(market.ticker) == pytest.approx(0.80)

    def test_terminal_options_switch_quoted_model(self, tmp_path):
        market = _contract()
        engine = OptionEngine(
            kalshi_client=_StubClient(market=market),
            history_store=None,
            now_fn=lambda: datetime(2026, 5, 1, 14, tzinfo=timezone.utc),
        )
        engine.history_store.root_dir = tmp_path

        chain = engine.generate_option_chain(market.ticker, identifier_type="market")

        assert chain.calls[0][0].model_used is PricingModelUsed.TERMINAL_MIXTURE
        assert chain.calls[0][0].reference_price is None

    def test_eventful_non_terminal_option_populates_reference_price_even_if_not_otm(self, tmp_path):
        market = _contract(
            ticker="KXFEDDECISION-26JUN17",
            resolution_date=datetime(2026, 6, 17, 18, tzinfo=timezone.utc),
            current_price=0.45,
            bid=0.44,
            ask=0.46,
        )
        engine = OptionEngine(
            kalshi_client=_StubClient(market=market),
            history_store=None,
            now_fn=lambda: datetime(2026, 4, 20, 16, tzinfo=timezone.utc),
        )
        engine.history_store.root_dir = tmp_path

        chain = engine.generate_option_chain(market.ticker, identifier_type="market")

        expiry_index = next(
            idx for idx, expiry in enumerate(chain.expiries)
            if expiry >= datetime(2026, 5, 6, 18, tzinfo=timezone.utc)
        )
        itm_index = min(range(len(chain.strikes)), key=lambda idx: abs(chain.strikes[idx] - 0.35))
        itm_call = chain.calls[expiry_index][itm_index]
        assert itm_call.model_used is PricingModelUsed.LOGIT_NORMAL
        assert itm_call.reference_model_used is PricingModelUsed.JUMP_DIFFUSION
        assert itm_call.reference_price is not None
        assert itm_call.reference_price_std_error is not None

    def test_should_recompute_fires_on_price_move_elapsed_and_event_change(self):
        previous_underlying = _contract()
        current_underlying = _contract(current_price=0.46)
        expiry = datetime(2026, 4, 3, 20, tzinfo=timezone.utc)
        option = Option.from_underlying(previous_underlying, OptionType.CALL, 0.35, expiry)
        pricing = PricingResult(
            option=option,
            price=0.12,
            bid=0.11,
            ask=0.13,
            greeks=GreeksResultModel(
                delta=0.5,
                gamma=0.1,
                vega=0.1,
                theta=0.01,
                rho=0.0,
                theta_inverted=False,
            ),
            model_used=PricingModelUsed.LOGIT_NORMAL,
            reference_price=None,
            reference_model_used=None,
            reference_price_std_error=None,
            cumulative_variance=0.02,
            implied_vol=0.8,
            pricing_timestamp=datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
            validation_passed=True,
        )
        chain = OptionChain(
            underlying=previous_underlying,
            expiries=[expiry],
            strikes=[0.35],
            calls=[[pricing]],
            puts=[[pricing.model_copy(update={"option": Option.from_underlying(previous_underlying, OptionType.PUT, 0.35, expiry)})]],
            vol_surface=VolSurfaceSnapshot(
                underlying_price=0.45,
                strikes=[0.35],
                taus=[0.01],
                base_sigma_x=0.8,
                implied_vols=[[0.8]],
                cumulative_variances=[[0.0064]],
                butterfly_ok=True,
                calendar_ok=True,
            ),
            events_in_range=[],
            generated_at=datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
        )
        engine = OptionEngine(
            kalshi_client=_StubClient(market=previous_underlying),
            now_fn=lambda: datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
        )

        assert engine.should_recompute(
            chain,
            previous_underlying,
            current_underlying,
            datetime(2026, 4, 1, 16, 0, 30, tzinfo=timezone.utc),
            [],
        )

        assert engine.should_recompute(
            chain,
            previous_underlying,
            previous_underlying,
            datetime(2026, 4, 1, 16, 1, tzinfo=timezone.utc),
            [],
        )

        events = [
            CatalystEvent(
                name="FOMC",
                event_time=datetime(2026, 4, 10, 18, tzinfo=timezone.utc),
                category="economics",
                expected_vol_impact=0.4,
                kernel_bandwidth=1.5,
            )
        ]
        assert engine.should_recompute(
            chain,
            previous_underlying,
            previous_underlying,
            datetime(2026, 4, 1, 16, 0, 5, tzinfo=timezone.utc),
            events,
        )
