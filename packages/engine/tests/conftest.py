"""Shared test fixtures."""

import sys
from pathlib import Path

import numpy as np
import pytest

# Ensure the engine source is importable
ENGINE_SRC = Path(__file__).resolve().parent.parent / "src"
if str(ENGINE_SRC) not in sys.path:
    sys.path.insert(0, str(ENGINE_SRC))


@pytest.fixture
def rng() -> np.random.Generator:
    """Seeded random generator for reproducible tests."""
    return np.random.default_rng(42)
