"""Config-backed structured family definitions."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from pm_options.models import MarketFamily


def _contracts_config_path() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "config" / "contracts.yaml"
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Unable to locate config/contracts.yaml from engine package")


@dataclass(frozen=True)
class StructuredBucketDefinition:
    key: str
    label: str
    match_substrings: tuple[str, ...]
    lower_bound: float | None = None
    upper_bound: float | None = None
    latent_position: float | None = None


@dataclass(frozen=True)
class StructuredFamilyConfig:
    series_ticker: str
    family_type: MarketFamily
    family_id: str
    category: str
    buckets: tuple[StructuredBucketDefinition, ...]
    match_all_contracts: bool = False


RangeBucketDefinition = StructuredBucketDefinition
RangeBucketLadderConfig = StructuredFamilyConfig


def _normalize_substrings(raw_match_substrings: object) -> tuple[str, ...]:
    if not isinstance(raw_match_substrings, list):
        return ()
    return tuple(
        token.strip().lower()
        for token in raw_match_substrings
        if isinstance(token, str) and token.strip()
    )


@lru_cache(maxsize=1)
def _structured_family_map() -> dict[str, StructuredFamilyConfig]:
    with _contracts_config_path().open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        return {}
    raw_families = data.get("structured_families", [])
    if not isinstance(raw_families, list):
        return {}

    result: dict[str, StructuredFamilyConfig] = {}
    for item in raw_families:
        if not isinstance(item, dict):
            continue
        series_ticker = item.get("series_ticker")
        family_id = item.get("family_id")
        category = item.get("category")
        family_type_raw = item.get("family_type")
        if not isinstance(series_ticker, str) or not series_ticker:
            continue
        if not isinstance(family_id, str) or not family_id:
            continue
        if not isinstance(category, str) or not category:
            continue
        try:
            family_type = MarketFamily(str(family_type_raw))
        except ValueError:
            continue
        match_all_contracts = bool(item.get("match_all_contracts", False))
        raw_buckets = item.get("buckets", [])
        if not isinstance(raw_buckets, list):
            raw_buckets = []

        buckets: list[StructuredBucketDefinition] = []
        for raw_bucket in raw_buckets:
            if not isinstance(raw_bucket, dict):
                buckets = []
                break
            key = raw_bucket.get("key")
            label = raw_bucket.get("label")
            if not isinstance(key, str) or not key:
                buckets = []
                break
            if not isinstance(label, str) or not label:
                buckets = []
                break
            match_substrings = _normalize_substrings(raw_bucket.get("match_substrings", []))
            if family_type == MarketFamily.RANGE_BUCKET and not match_substrings:
                buckets = []
                break
            if family_type == MarketFamily.PARTITION_BUCKET and not match_substrings and not match_all_contracts:
                buckets = []
                break
            lower_raw = raw_bucket.get("lower_bound")
            upper_raw = raw_bucket.get("upper_bound")
            latent_position_raw = raw_bucket.get("latent_position")
            buckets.append(
                StructuredBucketDefinition(
                    key=key,
                    label=label,
                    match_substrings=match_substrings,
                    lower_bound=None if lower_raw is None else float(lower_raw),
                    upper_bound=None if upper_raw is None else float(upper_raw),
                    latent_position=None if latent_position_raw is None else float(latent_position_raw),
                )
            )
        if family_type == MarketFamily.RANGE_BUCKET and not buckets:
            continue
        if family_type == MarketFamily.PARTITION_BUCKET and not match_all_contracts and not buckets:
            continue

        result[series_ticker] = StructuredFamilyConfig(
            series_ticker=series_ticker,
            family_type=family_type,
            family_id=family_id,
            category=category,
            buckets=tuple(buckets),
            match_all_contracts=match_all_contracts,
        )
    return result


def structured_family(series_ticker: str) -> StructuredFamilyConfig | None:
    return _structured_family_map().get(series_ticker)


def structured_families() -> tuple[StructuredFamilyConfig, ...]:
    return tuple(sorted(_structured_family_map().values(), key=lambda item: item.series_ticker))


def range_bucket_ladder(series_ticker: str) -> RangeBucketLadderConfig | None:
    config = structured_family(series_ticker)
    if config is None or config.family_type != MarketFamily.RANGE_BUCKET:
        return None
    return config


def range_bucket_ladders() -> tuple[RangeBucketLadderConfig, ...]:
    return tuple(
        sorted(
            (
                config
                for config in _structured_family_map().values()
                if config.family_type == MarketFamily.RANGE_BUCKET
            ),
            key=lambda item: item.series_ticker,
        )
    )
