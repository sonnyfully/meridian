"""Internal helpers for loading engine configuration defaults."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


def _pricing_config_path() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "config" / "pricing.yaml"
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Unable to locate config/pricing.yaml from engine package")


@lru_cache(maxsize=1)
def load_pricing_config() -> dict[str, Any]:
    """Load the shared pricing configuration once per process."""
    with _pricing_config_path().open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError("config/pricing.yaml must contain a mapping at the top level")
    return data


def get_config_value(section: str, key: str, default: Any) -> Any:
    """Read a nested config value, falling back to the provided default."""
    config = load_pricing_config()
    section_data = config.get(section, {})
    if not isinstance(section_data, dict):
        return default
    return section_data.get(key, default)
