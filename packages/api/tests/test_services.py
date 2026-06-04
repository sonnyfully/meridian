"""Service-level tests for market cache behavior."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from pm_options.models import (
    CatalystEvent,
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

from pm_options_api.market_runtime import MarketDataService
from pm_options_api.market_sources import DemoSimulationResult


def _contract(price: float = 0.45) -> Contract:
    return Contract(
        ticker="TEST-1",
        series_ticker="TEST",
        title="Test",
        current_price=price,
        bid=price - 0.01,
        ask=price + 0.01,
        volume_24h=1000.0,
        open_interest=100.0,
        resolution_date=datetime(2026, 5, 6, 18, tzinfo=timezone.utc),
        status=ContractStatus.OPEN,
        category="test",
    )


def _chain(price: float = 0.45) -> OptionChain:
    underlying = _contract(price)
    expiry = datetime(2026, 4, 10, 20, tzinfo=timezone.utc)
    call = Option.from_underlying(underlying, OptionType.CALL, 0.50, expiry)
    put = Option.from_underlying(underlying, OptionType.PUT, 0.50, expiry)
    pricing = PricingResult(
        option=call,
        price=0.05,
        bid=0.04,
        ask=0.06,
        greeks=GreeksResultModel(
            delta=0.2,
            gamma=0.1,
            vega=0.05,
            theta=-0.01,
            rho=0.0,
            theta_inverted=False,
        ),
        model_used=PricingModelUsed.LOGIT_NORMAL,
        reference_price=None,
        reference_model_used=None,
        reference_price_std_error=None,
        cumulative_variance=0.02,
        implied_vol=0.7,
        pricing_timestamp=datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
        validation_passed=True,
    )
    return OptionChain(
        underlying=underlying,
        expiries=[expiry],
        strikes=[0.50],
        calls=[[pricing]],
        puts=[[pricing.model_copy(update={"option": put})]],
        vol_surface=VolSurfaceSnapshot(
            underlying_price=price,
            strikes=[0.50],
            taus=[0.05],
            base_sigma_x=0.8,
            implied_vols=[[0.7]],
            cumulative_variances=[[0.02]],
            butterfly_ok=True,
            calendar_ok=True,
        ),
        events_in_range=[],
        generated_at=datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
    )


class _FakeHistoryStore:
    def append_market_analytics_point(self, point) -> None:
        del point

    def append_option_chain_points(self, chain: OptionChain) -> None:
        del chain


class _FakeEngine:
    def __init__(self) -> None:
        self.generate_calls = 0
        self.generate_for_contract_calls = 0
        self.list_contract_calls = 0
        self.current_price = 0.45
        self.history_store = _FakeHistoryStore()

    def list_contracts(self, series_ticker: str | None = None):
        self.list_contract_calls += 1
        return (_contract(self.current_price),)

    def get_contract(self, ticker: str, identifier_type: str = "auto"):
        return _contract(self.current_price)

    def get_events(self, ticker: str):
        return []

    def get_events_for_contract(self, contract: Contract, current_time: datetime | None = None):
        del contract, current_time
        return []

    def generate_option_chain(self, ticker: str, identifier_type: str = "market", profile: str = "trading"):
        self.generate_calls += 1
        return _chain(self.current_price)

    def generate_option_chain_for_contract(
        self,
        contract: Contract,
        *,
        profile: str = "trading",
        current_time: datetime | None = None,
    ):
        del contract, profile, current_time
        self.generate_for_contract_calls += 1
        self.generate_calls += 1
        return _chain(self.current_price)

    def should_recompute(self, previous_chain, previous_underlying, current_underlying, current_time, current_events):
        return previous_underlying.current_price != current_underlying.current_price

    def close(self) -> None:
        return None


class _FakeWebSocket:
    def __init__(self) -> None:
        self.messages: list[dict[str, object]] = []
        self.closed = False

    async def send_json(self, payload: dict[str, object]) -> None:
        self.messages.append(payload)

    async def close(self) -> None:
        self.closed = True


class _FakeSimulationClient:
    def __init__(self) -> None:
        self.base_tick_interval_seconds = 5.0
        self.calls = 0

    def owns_ticker(self, ticker: str) -> bool:
        return ticker == "TEST-1"

    def list_catalyst_events(self, ticker: str) -> list[CatalystEvent]:
        return [
            CatalystEvent(
                name="Test Catalyst",
                event_time=datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
                category="test",
                expected_vol_impact=0.2,
                kernel_bandwidth=1.0,
                status="fired",
                fired_at=datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
            )
        ]

    def reset_state(self) -> None:
        return None

    def advance_simulation(
        self,
        current_time: datetime | None = None,
        *,
        elapsed_seconds: float | None = None,
    ) -> DemoSimulationResult:
        del current_time, elapsed_seconds
        self.calls += 1
        return DemoSimulationResult(
            changed_tickers=frozenset({"TEST-1"}),
            catalyst_fired_tickers=frozenset({"TEST-1"}),
        )


class _ForceRefreshEngine(_FakeEngine):
    def __init__(self) -> None:
        super().__init__()
        self.kalshi_client = _FakeSimulationClient()

    def should_recompute(self, previous_chain, previous_underlying, current_underlying, current_time, current_events):
        del previous_chain, previous_underlying, current_underlying, current_time, current_events
        return False


def test_read_through_cache_avoids_duplicate_generation_inside_fresh_window() -> None:
    async def scenario() -> None:
        engine = _FakeEngine()
        service = MarketDataService(engine, poll_interval_seconds=1.0)
        first = await service.get_chain("TEST-1")
        second = await service.get_chain("TEST-1")
        assert first.underlying.current_price == second.underlying.current_price
        assert engine.generate_calls == 1

    asyncio.run(scenario())


def test_stale_cache_triggers_refresh() -> None:
    async def scenario() -> None:
        engine = _FakeEngine()
        service = MarketDataService(engine, poll_interval_seconds=1.0)
        await service.get_chain("TEST-1")
        engine.current_price = 0.47
        refreshed = await service.get_chain("TEST-1")
        assert refreshed.underlying.current_price == 0.47
        assert engine.generate_calls == 2

    asyncio.run(scenario())


def test_get_chain_reuses_resolved_contract_context() -> None:
    class _TrackingEngine(_FakeEngine):
        def __init__(self) -> None:
            super().__init__()
            self.get_contract_calls = 0
            self.get_events_calls = 0

        def get_contract(self, ticker: str, identifier_type: str = "auto"):
            self.get_contract_calls += 1
            return super().get_contract(ticker, identifier_type)

        def get_events(self, ticker: str):
            self.get_events_calls += 1
            return super().get_events(ticker)

    async def scenario() -> None:
        engine = _TrackingEngine()
        service = MarketDataService(engine, poll_interval_seconds=1.0)
        await service.get_chain("TEST-1")
        assert engine.get_contract_calls == 1
        assert engine.get_events_calls == 0
        assert engine.generate_for_contract_calls == 1

    asyncio.run(scenario())


def test_refresh_active_subscriptions_only_generates_for_active_keys() -> None:
    async def scenario() -> None:
        engine = _FakeEngine()
        service = MarketDataService(engine, poll_interval_seconds=1.0)
        socket = _FakeWebSocket()
        await service.stream_hub.register(("TEST-1", "trading"), socket)
        await service.refresh_active_subscriptions()
        assert engine.generate_calls == 1
        assert socket.messages[0]["type"] == "snapshot"

    asyncio.run(scenario())


def test_live_mode_does_not_start_simulation_driver() -> None:
    async def scenario() -> None:
        engine = _FakeEngine()
        service = MarketDataService(engine, poll_interval_seconds=1.0)
        await service.start()
        try:
            assert service._simulation_client is None
            assert service._simulation_task is None
        finally:
            await service.stop()

    asyncio.run(scenario())


def test_catalyst_fire_forces_refresh_even_when_engine_stays_cached() -> None:
    async def scenario() -> None:
        engine = _ForceRefreshEngine()
        service = MarketDataService(engine, poll_interval_seconds=1.0)
        socket = _FakeWebSocket()
        await service.get_chain("TEST-1", profile="trading")
        await service.stream_hub.register(("TEST-1", "trading"), socket)
        await service.start_simulation()
        await service.run_simulation_step()
        assert engine.generate_calls == 2
        assert socket.messages[-1]["type"] == "snapshot"

    asyncio.run(scenario())
