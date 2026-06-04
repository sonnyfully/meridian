"""End-to-end paper-portfolio integration test for the risk layer."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from pm_options.data.history import HistoryStore
from pm_options.data.kalshi_client import KalshiClient
from pm_options.engine import OptionEngine
from pm_options.models import PaperFill, PaperOrderSide, PaperPortfolio, PositionSide
from pm_options.risk import simulate_fill


def _json_response(payload: dict, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        headers={"Content-Type": "application/json"},
        json=payload,
    )


def _market_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "ticker": "KXFEDDECISION-26MAY06",
        "series_ticker": "KXFEDDECISION",
        "title": "Fed decision in May?",
        "yes_bid_dollars": 0.44,
        "yes_ask_dollars": 0.46,
        "last_price_dollars": 0.45,
        "volume": 12345.0,
        "open_interest": 678.0,
        "close_time": "2026-05-06T18:00:00Z",
        "status": "open",
    }
    payload.update(overrides)
    return payload


def test_engine_chain_to_paper_portfolio_flow(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("pm_options.risk.limits._max_contracts_per_series", lambda: 10_000)
    monkeypatch.setattr("pm_options.risk.limits._max_notional_per_category", lambda: 1_000_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_delta_per_contract", lambda: 1_000_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_portfolio_delta", lambda: 1_000_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_portfolio_gamma_per_cent", lambda: 1_000_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_portfolio_vega_per_pct", lambda: 1_000_000.0)
    monkeypatch.setattr("pm_options.risk.limits._max_single_contract_concentration", lambda: 2.0)
    monkeypatch.setattr("pm_options.risk.limits._max_single_category_concentration", lambda: 2.0)

    def handler(request: httpx.Request) -> httpx.Response:
        return _json_response({"market": _market_payload()})

    client = KalshiClient(transport=httpx.MockTransport(handler))
    engine = OptionEngine(
        kalshi_client=client,
        history_store=HistoryStore(root_dir=tmp_path),
        now_fn=lambda: datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
    )
    try:
        chain = engine.generate_option_chain("KXFEDDECISION-26MAY06", identifier_type="market")
    finally:
        engine.close()

    entry = chain.calls[0][0]
    entry_fill = PaperFill(
        option=entry.option,
        side=PaperOrderSide.BUY,
        quantity=3,
        fill_price=entry.ask,
        filled_at=chain.generated_at,
    )
    first = simulate_fill(PaperPortfolio(last_updated=chain.generated_at), entry_fill, chain)

    assert first.fill_applied is True
    assert first.pre_trade_checks.passed is True
    assert first.post_trade_checks.passed is True
    assert len(first.portfolio.positions) == 1
    assert first.portfolio.positions[0].side is PositionSide.LONG
    assert first.portfolio.positions[0].quantity == 3
    assert first.portfolio.cash == pytest.approx(-entry.ask * 3)
    assert first.portfolio.reserved_margin == 0.0
    assert first.portfolio.aggregate_delta != 0.0
    assert first.circuit_breaker_state.halt_quoting is False

    exit_fill = PaperFill(
        option=entry.option,
        side=PaperOrderSide.SELL,
        quantity=5,
        fill_price=entry.bid,
        filled_at=chain.generated_at,
    )
    second = simulate_fill(first.portfolio, exit_fill, chain)

    assert second.fill_applied is True
    assert len(second.portfolio.positions) == 1
    assert second.portfolio.positions[0].side is PositionSide.SHORT
    assert second.portfolio.positions[0].quantity == 2
    assert second.portfolio.reserved_margin > 0.0
    assert second.portfolio.realized_pnl == pytest.approx((entry.bid - entry.ask) * 3)
    assert second.pre_trade_checks.passed is True
    assert second.post_trade_checks.passed is True
