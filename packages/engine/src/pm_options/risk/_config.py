"""Internal helpers for loading risk configuration defaults."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


def _risk_config_path() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "config" / "risk_limits.yaml"
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Unable to locate config/risk_limits.yaml from engine package")


@lru_cache(maxsize=1)
def load_risk_config() -> dict[str, Any]:
    """Load the shared risk configuration once per process."""
    with _risk_config_path().open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError("config/risk_limits.yaml must contain a mapping at the top level")
    return data


def get_risk_config_value(*keys: str, default: Any) -> Any:
    """Read a nested config value, falling back to the provided default."""
    value: Any = load_risk_config()
    for key in keys:
        if not isinstance(value, dict):
            return default
        value = value.get(key, default)
    return value
