"""Tests for configured structured-family support."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
import numpy as np
import pytest

from pm_options.core.range_bucket import build_range_bucket_family, build_structured_family
from pm_options.data.history import HistoryStore
from pm_options.data.kalshi_client import KalshiClient, normalize_market
from pm_options.engine import OptionEngine
from pm_options.models import MarketFamily, PricingModelUsed


def _json_response(payload: dict, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        headers={"Content-Type": "application/json"},
        json=payload,
    )


def _range_market_payload(
    *,
    ticker: str,
    title: str,
    price: float,
    bid: float,
    ask: float,
    open_interest: float = 700.0,
    volume: float = 9000.0,
) -> dict[str, object]:
    return {
        "ticker": ticker,
        "series_ticker": "KXCPIRANGE",
        "title": title,
        "yes_bid_dollars": bid,
        "yes_ask_dollars": ask,
        "last_price_dollars": price,
        "volume": volume,
        "open_interest": open_interest,
        "close_time": "2026-04-10T18:00:00Z",
        "status": "open",
    }


def _range_markets() -> list[dict[str, object]]:
    return [
        _range_market_payload(
            ticker="KXCPIRANGE-26APR10-COOL",
            title="Will CPI land below 2.0 in April?",
            price=0.22,
            bid=0.20,
            ask=0.24,
            open_interest=640.0,
            volume=4200.0,
        ),
        _range_market_payload(
            ticker="KXCPIRANGE-26APR10-TARGET",
            title="Will CPI land 2.0 to 3.0 in April?",
            price=0.51,
            bid=0.49,
            ask=0.53,
            open_interest=870.0,
            volume=5600.0,
        ),
        _range_market_payload(
            ticker="KXCPIRANGE-26APR10-HOT",
            title="Will CPI land above 3.0 in April?",
            price=0.27,
            bid=0.25,
            ask=0.29,
            open_interest=530.0,
            volume=4100.0,
        ),
    ]


def _partition_market_payload(
    *,
    ticker: str,
    title: str,
    price: float,
    bid: float,
    ask: float,
    open_interest: float = 2400.0,
    volume: float = 14000.0,
) -> dict[str, object]:
    return {
        "ticker": ticker,
        "series_ticker": "KXPRESNOMD-28",
        "title": title,
        "yes_bid_dollars": bid,
        "yes_ask_dollars": ask,
        "last_price_dollars": price,
        "volume": volume,
        "open_interest": open_interest,
        "close_time": "2028-08-20T18:00:00Z",
        "status": "open",
    }


def _partition_markets() -> list[dict[str, object]]:
    return [
        _partition_market_payload(
            ticker="KXPRESNOMD-28-NEWSOM",
            title="Will Gavin Newsom win the 2028 Democratic nomination?",
            price=0.42,
            bid=0.40,
            ask=0.44,
            open_interest=3400.0,
            volume=18000.0,
        ),
        _partition_market_payload(
            ticker="KXPRESNOMD-28-AOC",
            title="Will Alexandria Ocasio-Cortez win the 2028 Democratic nomination?",
            price=0.33,
            bid=0.31,
            ask=0.35,
            open_interest=2900.0,
            volume=16000.0,
        ),
        _partition_market_payload(
            ticker="KXPRESNOMD-28-OSSOFF",
            title="Will Jon Ossoff win the 2028 Democratic nomination?",
            price=0.25,
            bid=0.23,
            ask=0.27,
            open_interest=2100.0,
            volume=12000.0,
        ),
    ]


def test_build_range_bucket_family_normalizes_probabilities() -> None:
    contracts = tuple(normalize_market(payload) for payload in _range_markets())
    selected = contracts[1]

    state = build_range_bucket_family(selected, contracts)

    assert state.pricing_contract.market_family == MarketFamily.RANGE_BUCKET
    assert state.pricing_contract.family_id == "cpi_release_range"
    assert state.pricing_contract.current_price == pytest.approx(0.51)
    assert np.all(state.calibrated_probabilities >= 0.0)
    assert float(np.sum(state.calibrated_probabilities)) == pytest.approx(1.0)
    assert list(state.centers) == sorted(state.centers.tolist())


def test_build_range_bucket_family_rejects_misaligned_titles() -> None:
    bad_hot = _range_market_payload(
        ticker="KXCPIRANGE-26APR10-HOT",
        title="Will CPI land in the red zone in April?",
        price=0.27,
        bid=0.25,
        ask=0.29,
    )
    contracts = tuple(
        normalize_market(payload)
        for payload in [_range_markets()[0], _range_markets()[1], bad_hot]
    )

    with pytest.raises(ValueError, match="Unable to match ladder bucket"):
        build_range_bucket_family(contracts[1], contracts)


def test_build_partition_family_normalizes_probabilities() -> None:
    contracts = tuple(normalize_market(payload) for payload in _partition_markets())
    selected = contracts[0]

    state = build_structured_family(selected, contracts)

    assert state.pricing_contract.market_family == MarketFamily.PARTITION_BUCKET
    assert state.pricing_contract.family_id == "democratic_nominee_2028"
    assert state.pricing_contract.current_price == pytest.approx(0.42)
    assert np.all(state.calibrated_probabilities >= 0.0)
    assert float(np.sum(state.calibrated_probabilities)) == pytest.approx(1.0)
    assert state.centers.shape == (3,)


def test_build_partition_family_rejects_unavailable_probabilities() -> None:
    contracts = tuple(
        normalize_market({**payload, "last_price_dollars": 0.0, "yes_bid_dollars": 0.0, "yes_ask_dollars": 0.0})
        for payload in _partition_markets()
    )

    with pytest.raises(ValueError, match="Structured family probabilities are unavailable"):
        build_structured_family(contracts[0], contracts)


def test_engine_generates_range_bucket_chain_for_configured_ladder(tmp_path) -> None:
    markets = _range_markets()
    by_ticker = {str(market["ticker"]): market for market in markets}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/markets":
            series_ticker = request.url.params.get("series_ticker")
            cursor = request.url.params.get("cursor")
            if series_ticker == "KXCPIRANGE":
                if cursor == "page-2":
                    return _json_response({"markets": markets[2:], "cursor": None})
                return _json_response({"markets": markets[:2], "cursor": "page-2"})
        if request.url.path.startswith("/markets/"):
            ticker = request.url.path.split("/")[-1]
            market = by_ticker.get(ticker)
            if market is not None:
                return _json_response({"market": market})
        return _json_response({"message": "not found"}, status_code=404)

    client = KalshiClient(base_url="https://example.test", transport=httpx.MockTransport(handler))
    engine = OptionEngine(
        kalshi_client=client,
        history_store=HistoryStore(root_dir=tmp_path),
        now_fn=lambda: datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
    )
    try:
        chain = engine.generate_option_chain("KXCPIRANGE-26APR10-TARGET", identifier_type="market")
    finally:
        engine.close()

    assert chain.underlying.market_family == MarketFamily.RANGE_BUCKET
    assert chain.underlying.family_id == "cpi_release_range"
    assert chain.calls
    assert all(
        pricing["model_used"] == PricingModelUsed.RANGE_BUCKET
        for row in chain.model_dump()["calls"]
        for pricing in row
    )


def test_engine_generates_partition_bucket_chain_for_configured_family(tmp_path) -> None:
    markets = _partition_markets()
    by_ticker = {str(market["ticker"]): market for market in markets}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/markets":
            series_ticker = request.url.params.get("series_ticker")
            if series_ticker == "KXPRESNOMD-28":
                return _json_response({"markets": markets, "cursor": None})
        if request.url.path.startswith("/markets/"):
            ticker = request.url.path.split("/")[-1]
            market = by_ticker.get(ticker)
            if market is not None:
                return _json_response({"market": market})
        return _json_response({"message": "not found"}, status_code=404)

    client = KalshiClient(base_url="https://example.test", transport=httpx.MockTransport(handler))
    engine = OptionEngine(
        kalshi_client=client,
        history_store=HistoryStore(root_dir=tmp_path),
        now_fn=lambda: datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
    )
    try:
        chain = engine.generate_option_chain("KXPRESNOMD-28-NEWSOM", identifier_type="market")
    finally:
        engine.close()

    assert chain.underlying.market_family == MarketFamily.PARTITION_BUCKET
    assert chain.underlying.family_id == "democratic_nominee_2028"
    assert chain.calls
    assert all(
        pricing["model_used"] == PricingModelUsed.RANGE_BUCKET
        for row in chain.model_dump()["calls"]
        for pricing in row
    )


def test_list_contracts_uses_curated_tracked_selection_rules(tmp_path) -> None:
    markets = _range_markets() + _partition_markets() + [
        _range_market_payload(
            ticker="KXFEDDECISION-26JUN18-HOLD",
            title="Will the Federal Reserve hold rates in June?",
            price=0.60,
            bid=0.58,
            ask=0.62,
        )
        | {
            "series_ticker": "KXFEDDECISION-26JUN",
            "volume": 22000.0,
            "open_interest": 3200.0,
            "close_time": "2026-06-18T18:00:00Z",
        },
        _range_market_payload(
            ticker="KXFEDDECISION-26JUL18-HOLD",
            title="Will the Federal Reserve hold rates in July?",
            price=0.58,
            bid=0.56,
            ask=0.60,
        )
        | {
            "series_ticker": "KXFEDDECISION-26JUL",
            "volume": 21000.0,
            "open_interest": 3000.0,
            "close_time": "2026-07-18T18:00:00Z",
        },
        {
            "ticker": "KXCPI-26APR10-T0.6",
            "series_ticker": "KXCPI-26APR",
            "title": "Will CPI come in above 0.6%?",
            "yes_bid_dollars": 0.39,
            "yes_ask_dollars": 0.41,
            "last_price_dollars": 0.40,
            "volume": 9000.0,
            "open_interest": 900.0,
            "close_time": "2026-04-10T18:00:00Z",
            "status": "open",
        },
        {
            "ticker": "KXGDP-26APR30-T2.5",
            "series_ticker": "KXGDP-26APR30",
            "title": "Will GDP beat 2.5%?",
            "yes_bid_dollars": 0.54,
            "yes_ask_dollars": 0.56,
            "last_price_dollars": 0.55,
            "volume": 8500.0,
            "open_interest": 700.0,
            "close_time": "2026-04-30T18:00:00Z",
            "status": "open",
        },
    ]
    markets_by_series: dict[str, list[dict[str, object]]] = {
        "KXFEDDECISION": [market for market in markets if str(market["ticker"]).startswith("KXFEDDECISION")],
        "KXCPI": [market for market in markets if str(market["ticker"]).startswith("KXCPI-")],
        "KXGDP": [market for market in markets if str(market["ticker"]).startswith("KXGDP-")],
        "KXCPIRANGE": _range_markets(),
        "KXPRESNOMD-28": _partition_markets(),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/markets":
            series_ticker = request.url.params.get("series_ticker")
            if series_ticker in markets_by_series:
                return _json_response({"markets": markets_by_series[series_ticker], "cursor": None})
        return _json_response({"message": "not found"}, status_code=404)

    client = KalshiClient(base_url="https://example.test", transport=httpx.MockTransport(handler))
    engine = OptionEngine(
        kalshi_client=client,
        history_store=HistoryStore(root_dir=tmp_path),
        now_fn=lambda: datetime(2026, 4, 1, 16, tzinfo=timezone.utc),
    )
    try:
        tracked = engine.list_contracts()
    finally:
        engine.close()

    assert [contract.ticker for contract in tracked[:6]] == [
        "KXFEDDECISION-26JUN18-HOLD",
        "KXFEDDECISION-26JUL18-HOLD",
        "KXCPI-26APR10-T0.6",
        "KXCPIRANGE-26APR10-TARGET",
        "KXGDP-26APR30-T2.5",
        "KXPRESNOMD-28-NEWSOM",
    ]
