"""Tests for data/history.py."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from pm_options.data.history import HistoryStore
from pm_options.models import Contract, ContractStatus, HistoricalPricePoint, MarketAnalyticsHistoryPoint
from pm_options.core.volatility import estimate_base_volatility


def _utc(year: int, month: int, day: int, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


def _contract(
    *,
    ticker: str = "KXFEDDECISION-26MAY06",
    series_ticker: str = "KXFEDDECISION",
    current_price: float = 0.45,
    bid: float = 0.44,
    ask: float = 0.46,
    volume_24h: float = 12_345.0,
    open_interest: float = 678.0,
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
        resolution_date=_utc(2026, 5, 6, 18),
        status=ContractStatus.OPEN,
        category="economics",
    )


class TestHistoricalPricePoint:
    """Model validation and contract conversion."""

    def test_requires_timezone_aware_timestamp(self):
        with pytest.raises(ValueError):
            HistoricalPricePoint(
                ticker="KXFEDDECISION-26MAY06",
                series_ticker="KXFEDDECISION",
                timestamp=datetime(2026, 4, 1),
                mid_price=0.45,
                bid=0.44,
                ask=0.46,
                last_price=0.45,
                volume_24h=100.0,
                open_interest=10.0,
            )

    def test_from_contract_derives_mid_and_last_prices(self):
        point = HistoricalPricePoint.from_contract(_contract(), _utc(2026, 4, 1, 12))
        assert point.mid_price == pytest.approx(0.45)
        assert point.last_price == pytest.approx(0.45)
        assert point.bid == pytest.approx(0.44)
        assert point.ask == pytest.approx(0.46)
        assert point.ticker == "KXFEDDECISION-26MAY06"


class TestHistoryStore:
    """JSONL-backed storage and retrieval behavior."""

    def test_append_contract_snapshot_creates_file(self, tmp_path):
        store = HistoryStore(root_dir=tmp_path)
        observed_at = _utc(2026, 4, 1, 12)
        point = store.append_contract_snapshot(_contract(), observed_at=observed_at)

        file_path = tmp_path / "KXFEDDECISION-26MAY06.jsonl"
        assert file_path.exists()
        assert point.timestamp == observed_at

    def test_round_trip_history_is_sorted_ascending(self, tmp_path):
        store = HistoryStore(root_dir=tmp_path)
        timestamps = [_utc(2026, 4, 1, 14), _utc(2026, 4, 1, 12), _utc(2026, 4, 1, 13)]
        prices = [0.47, 0.45, 0.46]
        for timestamp, price in zip(timestamps, prices):
            store.append_contract_snapshot(
                _contract(current_price=price, bid=price - 0.01, ask=price + 0.01),
                observed_at=timestamp,
            )

        history = store.load_price_history("KXFEDDECISION-26MAY06")
        assert [point.timestamp for point in history] == sorted(timestamps)

    def test_limit_returns_latest_n_points_but_keeps_ascending_order(self, tmp_path):
        store = HistoryStore(root_dir=tmp_path)
        base_time = _utc(2026, 4, 1, 12)
        for offset in range(5):
            store.append_contract_snapshot(
                _contract(current_price=0.40 + 0.01 * offset, bid=0.39 + 0.01 * offset, ask=0.41 + 0.01 * offset),
                observed_at=base_time + timedelta(hours=offset),
            )

        history = store.load_price_history("KXFEDDECISION-26MAY06", limit=2)
        assert len(history) == 2
        assert history[0].timestamp < history[1].timestamp
        assert history[0].last_price == pytest.approx(0.43)
        assert history[1].last_price == pytest.approx(0.44)

    def test_latest_price_point_returns_newest_or_none(self, tmp_path):
        store = HistoryStore(root_dir=tmp_path)
        assert store.latest_price_point("missing") is None

        first = _utc(2026, 4, 1, 12)
        second = _utc(2026, 4, 1, 13)
        store.append_contract_snapshot(_contract(current_price=0.45), observed_at=first)
        store.append_contract_snapshot(_contract(current_price=0.46, bid=0.45, ask=0.47), observed_at=second)

        latest = store.latest_price_point("KXFEDDECISION-26MAY06")
        assert latest is not None
        assert latest.timestamp == second
        assert latest.last_price == pytest.approx(0.46)

    def test_load_mid_prices_returns_numpy_array(self, tmp_path):
        store = HistoryStore(root_dir=tmp_path)
        store.append_contract_snapshot(_contract(current_price=0.45, bid=0.44, ask=0.46), observed_at=_utc(2026, 4, 1, 12))
        store.append_contract_snapshot(_contract(current_price=0.47, bid=0.46, ask=0.48), observed_at=_utc(2026, 4, 1, 13))

        mids = store.load_mid_prices("KXFEDDECISION-26MAY06")
        assert isinstance(mids, np.ndarray)
        np.testing.assert_allclose(mids, np.array([0.45, 0.47]))

    def test_malformed_jsonl_raises_value_error(self, tmp_path):
        path = tmp_path / "KXFEDDECISION-26MAY06.jsonl"
        path.write_text("{bad json}\n", encoding="utf-8")
        store = HistoryStore(root_dir=tmp_path)
        with pytest.raises(ValueError, match="Malformed history line"):
            store.load_price_history("KXFEDDECISION-26MAY06")

    def test_market_analytics_history_round_trip_is_sorted_and_limitable(self, tmp_path):
        store = HistoryStore(root_dir=tmp_path)
        timestamps = [_utc(2026, 4, 1, 14), _utc(2026, 4, 1, 12), _utc(2026, 4, 1, 13)]
        for index, timestamp in enumerate(timestamps):
            store.append_market_analytics_point(
                MarketAnalyticsHistoryPoint(
                    ticker="KXFEDDECISION-26MAY06",
                    timestamp=timestamp,
                    underlying_mid=0.45 + 0.01 * index,
                    atm_iv=0.60 + 0.02 * index,
                    event_signature=[f"event-{index}"],
                )
            )

        history = store.load_market_analytics_history("KXFEDDECISION-26MAY06", limit=2)
        assert [point.timestamp for point in history] == sorted(timestamps)[-2:]
        assert [point.atm_iv for point in history] == pytest.approx([0.64, 0.60])

    def test_malformed_analytics_jsonl_raises_value_error(self, tmp_path):
        path = tmp_path / "KXFEDDECISION-26MAY06.analytics.jsonl"
        path.write_text("{bad json}\n", encoding="utf-8")
        store = HistoryStore(root_dir=tmp_path)
        with pytest.raises(ValueError, match="Malformed analytics history line"):
            store.load_market_analytics_history("KXFEDDECISION-26MAY06")

    def test_history_integrates_with_volatility_estimator(self, tmp_path):
        store = HistoryStore(root_dir=tmp_path)
        base_time = _utc(2026, 4, 1, 12)
        prices = [0.42, 0.44, 0.43, 0.46, 0.48, 0.47, 0.49]
        for offset, price in enumerate(prices):
            store.append_contract_snapshot(
                _contract(current_price=price, bid=price - 0.01, ask=price + 0.01),
                observed_at=base_time + timedelta(days=offset),
            )

        mids = store.load_mid_prices("KXFEDDECISION-26MAY06")
        estimate = estimate_base_volatility(mids, min_history_days=3)
        assert np.isfinite(estimate.sigma_x)
        assert estimate.observations_used == len(prices) - 1

    def test_snapshots_for_multiple_tickers_are_separated(self, tmp_path):
        store = HistoryStore(root_dir=tmp_path)
        store.append_contract_snapshot(_contract(ticker="A-1", series_ticker="A"), observed_at=_utc(2026, 4, 1, 12))
        store.append_contract_snapshot(_contract(ticker="B-1", series_ticker="B"), observed_at=_utc(2026, 4, 1, 13))

        history_a = store.load_price_history("A-1")
        history_b = store.load_price_history("B-1")
        assert len(history_a) == 1
        assert len(history_b) == 1
        assert history_a[0].ticker == "A-1"
        assert history_b[0].ticker == "B-1"
