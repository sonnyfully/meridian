"""End-to-end integration tests for the engine orchestrator."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from pm_options.data.history import HistoryStore
from pm_options.data.kalshi_client import KalshiClient
from pm_options.engine import OptionEngine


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


class TestIntegration:
    def test_mocked_kalshi_market_to_option_chain(self, tmp_path):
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

        assert chain.underlying.ticker == "KXFEDDECISION-26MAY06"
        assert len(chain.calls) == len(chain.expiries)
        assert len(chain.puts) == len(chain.expiries)
        assert len(chain.calls[0]) == len(chain.strikes)
        assert chain.vol_surface.butterfly_ok is True
        assert any(
            option.reference_model_used is not None
            for row in chain.calls
            for option in row
        )

    def test_profiles_produce_expected_strike_counts(self, tmp_path):
        def handler(request: httpx.Request) -> httpx.Response:
            return _json_response({"market": _market_payload()})

        client = KalshiClient(transport=httpx.MockTransport(handler))
        engine = OptionEngine(
            kalshi_client=client,
            history_store=HistoryStore(root_dir=tmp_path),
            now_fn=lambda: datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
        )
        try:
            trading = engine.generate_option_chain("KXFEDDECISION-26MAY06", profile="trading")
            dashboard = engine.generate_option_chain("KXFEDDECISION-26MAY06", profile="dashboard")
        finally:
            engine.close()

        assert len(trading.strikes) == 5
        assert len(dashboard.strikes) == 17
        assert "reference_price" in trading.model_dump()["calls"][0][0]
