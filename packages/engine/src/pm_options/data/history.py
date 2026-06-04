"""Local JSONL-backed history store for normalized market snapshots."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from pm_options.models import Contract, HistoricalPricePoint, MarketAnalyticsHistoryPoint, OptionChain, OptionHistoryPoint


def _default_history_root() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "data" / "historical"
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Unable to locate data/historical from engine package")


class HistoryStore:
    """Append-only JSONL store for historical contract snapshots."""

    def __init__(self, root_dir: Path | None = None) -> None:
        self.root_dir = _default_history_root() if root_dir is None else Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _ticker_path(self, ticker: str) -> Path:
        if not ticker:
            raise ValueError("ticker must be non-empty")
        return self.root_dir / f"{ticker}.jsonl"

    def _analytics_path(self, ticker: str) -> Path:
        if not ticker:
            raise ValueError("ticker must be non-empty")
        return self.root_dir / f"{ticker}.analytics.jsonl"

    def _option_history_path(self, ticker: str) -> Path:
        if not ticker:
            raise ValueError("ticker must be non-empty")
        return self.root_dir / f"{ticker}.options.jsonl"

    def append_contract_snapshot(
        self,
        contract: Contract,
        observed_at: datetime | None = None,
    ) -> HistoricalPricePoint:
        """Convert a Contract snapshot into a historical point and persist it."""
        timestamp = datetime.now(timezone.utc) if observed_at is None else observed_at
        point = HistoricalPricePoint.from_contract(contract, timestamp)
        self.append_price_point(point)
        return point

    def append_price_point(self, point: HistoricalPricePoint) -> None:
        """Append a validated price point to the per-ticker JSONL file."""
        path = self._ticker_path(point.ticker)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(point.model_dump_json())
            handle.write("\n")

    def append_market_analytics_point(self, point: MarketAnalyticsHistoryPoint) -> None:
        """Append a validated analytics point to the per-ticker JSONL file."""
        path = self._analytics_path(point.ticker)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(point.model_dump_json())
            handle.write("\n")

    def append_option_history_point(self, point: OptionHistoryPoint) -> None:
        """Append a validated option snapshot to the per-ticker JSONL file."""
        path = self._option_history_path(point.ticker)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(point.model_dump_json())
            handle.write("\n")

    def append_option_chain_points(self, chain: OptionChain) -> None:
        """Persist one option-history snapshot for every priced contract in the chain."""
        for row in chain.calls + chain.puts:
            for pricing in row:
                self.append_option_history_point(OptionHistoryPoint.from_pricing(pricing))

    def load_price_history(
        self,
        ticker: str,
        limit: int | None = None,
    ) -> tuple[HistoricalPricePoint, ...]:
        """Load historical points for a ticker in ascending timestamp order."""
        if limit is not None and limit <= 0:
            raise ValueError("limit must be positive when provided")
        path = self._ticker_path(ticker)
        if not path.exists():
            return ()

        points: list[HistoricalPricePoint] = []
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                payload = line.strip()
                if not payload:
                    continue
                try:
                    json.loads(payload)
                    point = HistoricalPricePoint.model_validate_json(payload)
                except Exception as exc:  # pragma: no cover - normalized into ValueError
                    raise ValueError(
                        f"Malformed history line in {path.name} at line {line_number}"
                    ) from exc
                points.append(point)

        points.sort(key=lambda item: item.timestamp)
        if limit is not None:
            points = points[-limit:]
        return tuple(points)

    def load_mid_prices(
        self,
        ticker: str,
        limit: int | None = None,
    ) -> NDArray[np.float64]:
        """Load the mid-price series expected by the volatility estimator."""
        history = self.load_price_history(ticker, limit=limit)
        return np.asarray([point.mid_price for point in history], dtype=np.float64)

    def latest_price_point(self, ticker: str) -> HistoricalPricePoint | None:
        """Return the most recent history point for a ticker, if present."""
        history = self.load_price_history(ticker, limit=1)
        if not history:
            return None
        return history[0]

    def load_market_analytics_history(
        self,
        ticker: str,
        limit: int | None = None,
    ) -> tuple[MarketAnalyticsHistoryPoint, ...]:
        """Load analytics points for a ticker in ascending timestamp order."""
        if limit is not None and limit <= 0:
            raise ValueError("limit must be positive when provided")
        path = self._analytics_path(ticker)
        if not path.exists():
            return ()

        points: list[MarketAnalyticsHistoryPoint] = []
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                payload = line.strip()
                if not payload:
                    continue
                try:
                    json.loads(payload)
                    point = MarketAnalyticsHistoryPoint.model_validate_json(payload)
                except Exception as exc:  # pragma: no cover - normalized into ValueError
                    raise ValueError(
                        f"Malformed analytics history line in {path.name} at line {line_number}"
                    ) from exc
                points.append(point)

        points.sort(key=lambda item: item.timestamp)
        if limit is not None:
            points = points[-limit:]
        return tuple(points)

    def load_option_history(
        self,
        ticker: str,
        *,
        expiry: datetime | None = None,
        strike: float | None = None,
        option_type: str | None = None,
        limit: int | None = None,
    ) -> tuple[OptionHistoryPoint, ...]:
        """Load option snapshots for a ticker, optionally filtered to one contract."""
        if limit is not None and limit <= 0:
            raise ValueError("limit must be positive when provided")
        path = self._option_history_path(ticker)
        if not path.exists():
            return ()

        points: list[OptionHistoryPoint] = []
        with path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                payload = line.strip()
                if not payload:
                    continue
                try:
                    json.loads(payload)
                    point = OptionHistoryPoint.model_validate_json(payload)
                except Exception as exc:  # pragma: no cover - normalized into ValueError
                    raise ValueError(
                        f"Malformed option history line in {path.name} at line {line_number}"
                    ) from exc
                if expiry is not None and point.expiry != expiry:
                    continue
                if strike is not None and point.strike != float(strike):
                    continue
                if option_type is not None and point.option_type != option_type:
                    continue
                points.append(point)

        points.sort(key=lambda item: item.timestamp)
        if limit is not None:
            points = points[-limit:]
        return tuple(points)
