"""Structured-family assembly and pricing helpers."""

from __future__ import annotations

from dataclasses import dataclass
from math import exp
from typing import Sequence

import numpy as np

from pm_options.core._config import get_config_value
from pm_options.data.range_ladders import StructuredBucketDefinition, StructuredFamilyConfig, structured_family
from pm_options.models import Contract, MarketFamily

_EPS = 1e-6


def _structured_family_config(key: str, default: object) -> object:
    return get_config_value("range_bucket", key, default)


def _paths() -> int:
    return int(_structured_family_config("monte_carlo_paths", 12000))


def _kernel_width_multiplier() -> float:
    return float(_structured_family_config("kernel_width_multiplier", 0.85))


def _latent_vol_multiplier() -> float:
    return float(_structured_family_config("latent_vol_multiplier", 1.0))


@dataclass(frozen=True)
class StructuredFamilyState:
    config: StructuredFamilyConfig
    contracts: tuple[Contract, ...]
    selected_index: int
    calibrated_probabilities: np.ndarray
    centers: np.ndarray
    widths: np.ndarray
    kernel_width: float
    latent_mean: float
    latent_std: float
    pricing_contract: Contract

    @property
    def selected_probability(self) -> float:
        return float(self.calibrated_probabilities[self.selected_index])


RangeBucketFamilyState = StructuredFamilyState


def _range_bounds(buckets: Sequence[StructuredBucketDefinition]) -> list[tuple[float | None, float | None]]:
    ordered = [(bucket.lower_bound, bucket.upper_bound) for bucket in buckets]
    for index, (lower_bound, upper_bound) in enumerate(ordered):
        if lower_bound is not None and upper_bound is not None and lower_bound >= upper_bound:
            raise ValueError(f"Invalid range bucket bounds for {buckets[index].key!r}")
        if index == 0:
            continue
        previous_upper = ordered[index - 1][1]
        if previous_upper is None or lower_bound is None:
            raise ValueError("Range bucket ladder must be ordered and contiguous")
        if abs(previous_upper - lower_bound) > 1e-9:
            raise ValueError("Range bucket ladder bounds must be contiguous")
    return ordered


def _range_widths(bounds: Sequence[tuple[float | None, float | None]]) -> np.ndarray:
    finite_widths = [
        upper - lower
        for lower, upper in bounds
        if lower is not None and upper is not None
    ]
    fallback_width = float(np.median(finite_widths)) if finite_widths else 1.0
    widths: list[float] = []
    for lower, upper in bounds:
        if lower is not None and upper is not None:
            widths.append(max(upper - lower, _EPS))
        else:
            widths.append(max(fallback_width, _EPS))
    return np.asarray(widths, dtype=np.float64)


def _range_centers(bounds: Sequence[tuple[float | None, float | None]], widths: np.ndarray) -> np.ndarray:
    centers: list[float] = []
    for index, (lower, upper) in enumerate(bounds):
        width = float(widths[index])
        if lower is None and upper is None:
            centers.append(0.0)
        elif lower is None:
            centers.append(float(upper) - (width / 2.0))
        elif upper is None:
            centers.append(float(lower) + (width / 2.0))
        else:
            centers.append((float(lower) + float(upper)) / 2.0)
    return np.asarray(centers, dtype=np.float64)


def _match_bucket_contracts(
    contract: Contract,
    series_contracts: Sequence[Contract],
    config: StructuredFamilyConfig,
) -> tuple[Contract, ...]:
    same_resolution = [
        item
        for item in series_contracts
        if item.resolution_date == contract.resolution_date
    ]
    if not same_resolution:
        raise ValueError("No matching family contracts found for this expiry")

    if config.family_type == MarketFamily.PARTITION_BUCKET and config.match_all_contracts:
        ordered = sorted(
            same_resolution,
            key=lambda item: (-float(item.current_price), item.ticker),
        )
        if len(ordered) < 2:
            raise ValueError("Partition family requires at least two contracts")
        return tuple(ordered)

    matched: list[Contract] = []
    used_tickers: set[str] = set()
    for bucket in config.buckets:
        candidates = [
            item
            for item in same_resolution
            if item.ticker not in used_tickers
            and all(token in item.title.lower() for token in bucket.match_substrings)
        ]
        if len(candidates) != 1:
            raise ValueError(f"Unable to match ladder bucket {bucket.key!r} for {contract.series_ticker}")
        matched_contract = candidates[0]
        matched.append(matched_contract)
        used_tickers.add(matched_contract.ticker)
    return tuple(matched)


def _normalize_probabilities(raw_probabilities: np.ndarray) -> np.ndarray:
    clipped = np.clip(np.asarray(raw_probabilities, dtype=np.float64), 0.0, 1.0)
    total = float(np.sum(clipped))
    if total <= 0.0:
        raise ValueError("Structured family probabilities are unavailable")
    return clipped / total


def _apply_selected_override(
    probabilities: np.ndarray,
    selected_index: int,
    selected_override: float | None,
) -> np.ndarray:
    normalized = np.asarray(probabilities, dtype=np.float64).copy()
    if selected_override is None:
        return normalized

    override = float(np.clip(selected_override, _EPS, 1.0 - _EPS))
    if normalized.size == 1:
        normalized[0] = 1.0
        return normalized

    others = np.delete(normalized, selected_index)
    others_total = float(np.sum(others))
    normalized[selected_index] = override
    remaining = max(1.0 - override, _EPS)
    if others_total <= 0.0:
        fill_value = remaining / max(normalized.size - 1, 1)
        for index in range(normalized.size):
            if index != selected_index:
                normalized[index] = fill_value
        return normalized / float(np.sum(normalized))

    scale = remaining / others_total
    for index in range(normalized.size):
        if index == selected_index:
            continue
        normalized[index] *= scale
    return normalized / float(np.sum(normalized))


def _calibrated_contract(contract: Contract, selected_probability: float, category: str, family_id: str) -> Contract:
    half_spread = max(float(contract.ask - contract.bid) / 2.0, 0.0)
    bid = max(0.0, min(1.0, selected_probability - half_spread))
    ask = max(0.0, min(1.0, selected_probability + half_spread))
    return contract.model_copy(
        update={
            "current_price": float(selected_probability),
            "bid": bid,
            "ask": ask,
            "category": category,
            "family_id": family_id,
        }
    )


def _partition_geometry(
    config: StructuredFamilyConfig,
    contract_count: int,
) -> tuple[np.ndarray, np.ndarray]:
    if contract_count < 2:
        raise ValueError("Partition family requires at least two contracts")
    if config.buckets:
        centers = np.asarray(
            [
                bucket.latent_position if bucket.latent_position is not None else float(index)
                for index, bucket in enumerate(config.buckets)
            ],
            dtype=np.float64,
        )
    else:
        centers = np.arange(contract_count, dtype=np.float64)
    centers = centers - float(np.mean(centers))
    if centers.size != contract_count:
        raise ValueError("Partition family bucket count does not match observed contract count")
    if centers.size == 1:
        widths = np.asarray([1.0], dtype=np.float64)
        return centers, widths
    ordered = np.sort(centers)
    gap = float(np.median(np.diff(ordered))) if ordered.size > 1 else 1.0
    widths = np.full(contract_count, max(gap, _EPS), dtype=np.float64)
    return centers, widths


def build_structured_family(
    contract: Contract,
    series_contracts: Sequence[Contract],
    *,
    selected_price_override: float | None = None,
) -> StructuredFamilyState:
    config = structured_family(contract.series_ticker)
    if config is None:
        raise ValueError("Structured family is not configured for this series")

    matched_contracts = _match_bucket_contracts(contract, series_contracts, config)
    selected_index = next(
        (index for index, item in enumerate(matched_contracts) if item.ticker == contract.ticker),
        -1,
    )
    if selected_index < 0:
        raise ValueError("Selected ticker is not part of the configured family")

    if config.family_type == MarketFamily.RANGE_BUCKET:
        bounds = _range_bounds(config.buckets)
        widths = _range_widths(bounds)
        centers = _range_centers(bounds, widths)
    elif config.family_type == MarketFamily.PARTITION_BUCKET:
        centers, widths = _partition_geometry(config, len(matched_contracts))
    else:
        raise ValueError(f"Unsupported structured family type {config.family_type!r}")

    raw_probabilities = np.asarray([item.current_price for item in matched_contracts], dtype=np.float64)
    normalized = _normalize_probabilities(raw_probabilities)
    calibrated = _apply_selected_override(normalized, selected_index, selected_price_override)

    selected_probability = float(calibrated[selected_index])
    if not (_EPS < selected_probability < 1.0 - _EPS):
        raise ValueError("No valid calibrated family probability for this bucket")

    latent_mean = float(np.dot(calibrated, centers))
    latent_var = float(np.dot(calibrated, (centers - latent_mean) ** 2))
    latent_std = max(np.sqrt(max(latent_var, 0.0)), float(np.mean(widths)) / 2.0, _EPS)
    kernel_width = max(float(np.mean(widths)) * _kernel_width_multiplier(), _EPS)

    return StructuredFamilyState(
        config=config,
        contracts=matched_contracts,
        selected_index=selected_index,
        calibrated_probabilities=calibrated,
        centers=centers,
        widths=widths,
        kernel_width=kernel_width,
        latent_mean=latent_mean,
        latent_std=latent_std,
        pricing_contract=_calibrated_contract(
            contract,
            selected_probability,
            config.category,
            config.family_id,
        ),
    )


def build_range_bucket_family(
    contract: Contract,
    series_contracts: Sequence[Contract],
    *,
    selected_price_override: float | None = None,
) -> RangeBucketFamilyState:
    state = build_structured_family(
        contract,
        series_contracts,
        selected_price_override=selected_price_override,
    )
    if state.config.family_type != MarketFamily.RANGE_BUCKET:
        raise ValueError("Configured family is not a range bucket")
    return state


def _soft_bucket_probabilities(samples: np.ndarray, centers: np.ndarray, kernel_width: float) -> np.ndarray:
    distance = (samples[:, None] - centers[None, :]) / max(kernel_width, _EPS)
    logits = -0.5 * distance**2
    logits -= np.max(logits, axis=1, keepdims=True)
    weights = np.exp(logits)
    return weights / np.sum(weights, axis=1, keepdims=True)


def price_structured_family_surface(
    family: StructuredFamilyState,
    *,
    strikes: np.ndarray,
    taus: np.ndarray,
    implied_vols: np.ndarray,
    rate: float,
) -> tuple[np.ndarray, np.ndarray]:
    strike_grid = np.asarray(strikes, dtype=np.float64)
    tau_grid = np.asarray(taus, dtype=np.float64)
    sigma_grid = np.asarray(implied_vols, dtype=np.float64)
    if sigma_grid.ndim != 2:
        raise ValueError("implied_vols must be a 2D matrix")

    call_prices = np.empty((tau_grid.size, strike_grid.size), dtype=np.float64)
    put_prices = np.empty_like(call_prices)
    current_price = family.selected_probability

    for expiry_index, tau in enumerate(tau_grid):
        discount = exp(-rate * float(tau))
        if tau <= 0.0:
            call_prices[expiry_index] = np.maximum(current_price - strike_grid, 0.0)
            put_prices[expiry_index] = np.maximum(strike_grid - current_price, 0.0)
            continue

        atm_index = min(
            range(strike_grid.size),
            key=lambda index: abs(float(strike_grid[index]) - current_price),
        )
        sigma_x = max(float(sigma_grid[expiry_index, atm_index]), _EPS)
        latent_std = max(
            family.latent_std * sigma_x * np.sqrt(float(tau)) * _latent_vol_multiplier(),
            _EPS,
        )
        rng = np.random.default_rng(10_000 + family.selected_index + expiry_index)
        samples = family.latent_mean + (latent_std * rng.standard_normal(_paths()))
        future_probs = _soft_bucket_probabilities(samples, family.centers, family.kernel_width)
        selected_probs = future_probs[:, family.selected_index]
        sample_mean = float(np.mean(selected_probs))
        if sample_mean > _EPS:
            selected_probs = np.clip(selected_probs * (current_price / sample_mean), 0.0, 1.0)

        call_payoffs = np.maximum(selected_probs[:, None] - strike_grid[None, :], 0.0)
        calls = discount * np.mean(call_payoffs, axis=0)
        puts = calls - current_price + (discount * strike_grid)
        call_prices[expiry_index] = np.clip(calls, 0.0, 1.0)
        put_prices[expiry_index] = np.clip(puts, 0.0, 1.0)

    return call_prices, put_prices


def price_range_bucket_surface(
    family: RangeBucketFamilyState,
    *,
    strikes: np.ndarray,
    taus: np.ndarray,
    implied_vols: np.ndarray,
    rate: float,
) -> tuple[np.ndarray, np.ndarray]:
    return price_structured_family_surface(
        family,
        strikes=strikes,
        taus=taus,
        implied_vols=implied_vols,
        rate=rate,
    )
