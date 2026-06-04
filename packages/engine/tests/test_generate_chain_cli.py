"""Tests for the generate_chain CLI wrapper."""

from __future__ import annotations

import importlib.util
import io
import json
from datetime import datetime, timezone
from pathlib import Path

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


def _load_cli_module():
    path = (
        Path(__file__).resolve().parent.parent
        / "scripts"
        / "generate_chain.py"
    )
    spec = importlib.util.spec_from_file_location("generate_chain_cli", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _contract(current_price: float = 0.45) -> Contract:
    return Contract(
        ticker="KXFEDDECISION-26MAY06",
        series_ticker="KXFEDDECISION",
        title="Fed decision in May?",
        current_price=current_price,
        bid=max(current_price - 0.01, 0.0),
        ask=min(current_price + 0.01, 1.0),
        volume_24h=12345.0,
        open_interest=678.0,
        resolution_date=datetime(2026, 5, 6, 18, tzinfo=timezone.utc),
        status=ContractStatus.OPEN,
        category="economics",
    )


def _option_chain(current_price: float = 0.45, generated_at: datetime | None = None) -> OptionChain:
    underlying = _contract(current_price=current_price)
    expiry = datetime(2026, 4, 3, 20, tzinfo=timezone.utc)
    option = Option.from_underlying(
        underlying=underlying,
        option_type=OptionType.CALL,
        strike=0.50,
        expiry=expiry,
    )
    pricing = PricingResult(
        option=option,
        price=0.05,
        bid=0.04,
        ask=0.06,
        greeks=GreeksResultModel(
            delta=0.2,
            gamma=0.1,
            vega=0.05,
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
        pricing_timestamp=generated_at or datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
        validation_passed=True,
    )
    return OptionChain(
        underlying=underlying,
        expiries=[expiry],
        strikes=[0.50],
        calls=[[pricing]],
        puts=[[pricing.model_copy(update={"option": Option.from_underlying(underlying, OptionType.PUT, 0.50, expiry)})]],
        vol_surface=VolSurfaceSnapshot(
            underlying_price=current_price,
            strikes=[0.50],
            taus=[0.01],
            base_sigma_x=0.8,
            implied_vols=[[0.8]],
            cumulative_variances=[[0.02]],
            butterfly_ok=True,
            calendar_ok=True,
        ),
        events_in_range=[],
        generated_at=generated_at or datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
    )


class _FakeEngine:
    def __init__(
        self,
        generated_chains: list[OptionChain],
        context_chains: list[OptionChain] | None = None,
    ) -> None:
        self.generated_chains = generated_chains
        self.context_chains = generated_chains if context_chains is None else context_chains
        self.generate_calls = 0
        self.context_index = 0

    def generate_option_chain(self, identifier: str, identifier_type: str = "auto", profile: str = "trading") -> OptionChain:
        chain = self.generated_chains[min(self.generate_calls, len(self.generated_chains) - 1)]
        self.generate_calls += 1
        return chain

    def _context_for_identifier(self, identifier: str, identifier_type: str = "auto"):
        chain = self.context_chains[min(self.context_index, len(self.context_chains) - 1)]
        self.context_index += 1
        return type(
            "Context",
            (),
            {
                "contract": chain.underlying,
                "current_time": chain.generated_at,
                "catalyst_events": chain.events_in_range,
            },
        )()

    def should_recompute(self, previous_chain, previous_underlying, current_underlying, current_time, current_events):
        return current_underlying.current_price != previous_underlying.current_price

    def close(self) -> None:
        return None


class TestGenerateChainCli:
    def test_one_shot_cli_returns_json(self):
        module = _load_cli_module()
        engine = _FakeEngine([_option_chain()])
        output = io.StringIO()

        exit_code = module.main(
            ["KXFEDDECISION", "--identifier-type", "series"],
            stdout=output,
            engine_factory=lambda **_: engine,
        )

        assert exit_code == 0
        parsed = json.loads(output.getvalue())
        assert parsed["underlying"]["series_ticker"] == "KXFEDDECISION"
        assert "reference_price" in parsed["calls"][0][0]

    def test_pretty_cli_emits_indented_json(self):
        module = _load_cli_module()
        engine = _FakeEngine([_option_chain()])
        output = io.StringIO()

        module.main(
            ["KXFEDDECISION", "--pretty"],
            stdout=output,
            engine_factory=lambda **_: engine,
        )

        assert "\n  " in output.getvalue()

    def test_watch_mode_suppresses_until_recompute_and_emits_json(self):
        module = _load_cli_module()
        first = _option_chain(current_price=0.45)
        unchanged_context = _option_chain(
            current_price=0.45,
            generated_at=datetime(2026, 4, 1, 16, 0, 10, tzinfo=timezone.utc),
        )
        changed_context = _option_chain(
            current_price=0.47,
            generated_at=datetime(2026, 4, 1, 16, 0, 20, tzinfo=timezone.utc),
        )
        recomputed = _option_chain(
            current_price=0.47,
            generated_at=datetime(2026, 4, 1, 16, 0, 20, tzinfo=timezone.utc),
        )
        engine = _FakeEngine(
            generated_chains=[first, recomputed],
            context_chains=[first, unchanged_context, changed_context],
        )
        output = io.StringIO()

        exit_code = module.run_watch_loop(
            engine,
            identifier="KXFEDDECISION",
            identifier_type="series",
            profile="trading",
            poll_seconds=0.0,
            pretty=False,
            stdout=output,
            sleep_fn=lambda _: None,
            iterations=3,
        )

        assert exit_code == 0
        lines = [line for line in output.getvalue().splitlines() if line.strip()]
        assert len(lines) == 1
        parsed = json.loads(lines[0])
        assert parsed["underlying"]["current_price"] == 0.47
