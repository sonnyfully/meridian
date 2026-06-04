"""Tests for data/kalshi_client.py."""

from __future__ import annotations

import json
from datetime import datetime
from datetime import timezone
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import ValidationError

from pm_options.data.kalshi_auth import KalshiAuthSigner
from pm_options.data.kalshi_client import (
    KalshiClient,
    MarketPage,
    normalize_market,
    normalize_orderbook,
)
from pm_options.models import ContractStatus


def _json_response(payload: dict, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        headers={"Content-Type": "application/json"},
        content=json.dumps(payload).encode("utf-8"),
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


class TestNormalizeMarket:
    """Payload normalization into Contract."""

    def test_single_market_payload_normalizes(self):
        contract = normalize_market(_market_payload())
        assert contract.ticker == "KXFEDDECISION-26MAY06"
        assert contract.series_ticker == "KXFEDDECISION"
        assert contract.current_price == pytest.approx(0.45)
        assert contract.bid == pytest.approx(0.44)
        assert contract.ask == pytest.approx(0.46)
        assert contract.status is ContractStatus.OPEN
        assert contract.category == "economics"
        assert contract.resolution_date.tzinfo == timezone.utc

    def test_midpoint_fallback_when_last_price_missing(self):
        contract = normalize_market(_market_payload(last_price_dollars=None))
        assert contract.current_price == pytest.approx(0.45)

    def test_unknown_series_maps_to_unknown_category(self):
        contract = normalize_market(
            _market_payload(
                ticker="UNKNOWN-1",
                series_ticker="KXUNKNOWN",
                title="Unknown event",
            )
        )
        assert contract.category == "unknown"

    def test_expiration_time_fallback_is_supported(self):
        contract = normalize_market(
            _market_payload(close_time=None, expiration_time="2026-05-06T18:00:00-04:00")
        )
        assert contract.resolution_date.tzinfo == timezone.utc

    def test_fp_volume_and_open_interest_fields_are_supported(self):
        contract = normalize_market(
            _market_payload(
                volume=None,
                volume_24h_fp="456.00",
                open_interest=None,
                open_interest_fp="789.00",
            )
        )
        assert contract.volume_24h == pytest.approx(456.0)
        assert contract.open_interest == pytest.approx(789.0)

    def test_malformed_price_field_raises_validation_error(self):
        with pytest.raises((ValueError, ValidationError)):
            normalize_market(_market_payload(yes_bid_dollars=1.2))

    def test_missing_required_identifier_raises(self):
        with pytest.raises(ValueError):
            normalize_market(_market_payload(ticker=""))


class TestKalshiClient:
    """HTTP behavior using MockTransport."""

    def test_get_market_returns_normalized_contract(self):
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path.endswith("/markets/KXFEDDECISION-26MAY06")
            return _json_response({"market": _market_payload()})

        client = KalshiClient(transport=httpx.MockTransport(handler))
        try:
            contract = client.get_market("KXFEDDECISION-26MAY06")
        finally:
            client.close()

        assert contract.current_price == pytest.approx(0.45)
        assert contract.category == "economics"

    def test_list_markets_parses_pagination(self):
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path.endswith("/markets")
            assert request.url.params["series_ticker"] == "KXFEDDECISION"
            assert request.url.params["status"] == "open"
            assert request.url.params["limit"] == "1000"
            return _json_response(
                {
                    "markets": [_market_payload(), _market_payload(ticker="KXFEDDECISION-26JUN17")],
                    "cursor": "next-cursor",
                }
            )

        client = KalshiClient(transport=httpx.MockTransport(handler))
        try:
            page = client.list_markets(series_ticker="KXFEDDECISION")
        finally:
            client.close()

        assert isinstance(page, MarketPage)
        assert len(page.markets) == 2
        assert page.cursor == "next-cursor"

    def test_list_series_follows_cursor_until_complete(self):
        call_count = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            call_count["count"] += 1
            cursor = request.url.params.get("cursor")
            if cursor is None:
                return _json_response(
                    {
                        "markets": [_market_payload()],
                        "cursor": "page-2",
                    }
                )
            assert cursor == "page-2"
            return _json_response(
                {
                    "markets": [_market_payload(ticker="KXFEDDECISION-26JUN17")],
                    "cursor": None,
                }
            )

        client = KalshiClient(transport=httpx.MockTransport(handler))
        try:
            markets = client.list_series("KXFEDDECISION")
        finally:
            client.close()

        assert len(markets) == 2
        assert call_count["count"] == 2

    def test_non_200_response_raises_http_status_error(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return _json_response({"error": "bad request"}, status_code=400)

        client = KalshiClient(transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(httpx.HTTPStatusError):
                client.get_market("KXFEDDECISION-26MAY06")
        finally:
            client.close()

    def test_transport_failure_propagates(self):
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("boom", request=request)

        client = KalshiClient(transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(httpx.ConnectError):
                client.list_markets()
        finally:
            client.close()


def test_normalize_orderbook_supports_fp_payload() -> None:
    orderbook = normalize_orderbook(
        "KXFEDDECISION-26MAY06",
        {
            "orderbook_fp": {
                "yes_dollars": [["0.4400", "125.00"]],
                "no_dollars": [["0.5400", "100.00"]],
            }
        },
        observed_at=datetime(2026, 4, 5, 12, tzinfo=timezone.utc),
    )
    assert orderbook.best_yes_bid == pytest.approx(0.44)
    assert orderbook.best_yes_ask == pytest.approx(0.46)
    assert orderbook.yes_bids[0].quantity == pytest.approx(125.0)


def test_signer_canonicalizes_path_and_creates_headers(tmp_path: Path) -> None:
    key_path = tmp_path / "kalshi.key"
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_path.write_bytes(
        private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )

    signer = KalshiAuthSigner(api_key_id="test-key", private_key_path=key_path)
    headers = signer.create_headers(
        method="GET",
        path="/trade-api/v2/portfolio/orders?limit=5",
        timestamp_ms="1703123456789",
    )

    assert headers.access_key == "test-key"
    assert headers.access_timestamp == "1703123456789"
    assert headers.access_signature


def test_signer_rejects_missing_private_key(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        KalshiAuthSigner(api_key_id="test-key", private_key_path=tmp_path / "missing.key")
