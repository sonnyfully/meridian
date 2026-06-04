"""Core mathematical transforms for bounded price ↔ logit space mapping.

All functions operate on both scalars and NumPy arrays (vectorized).
"""

import numpy as np
from numpy.typing import ArrayLike, NDArray

# Safe bounds to avoid log(0) / division by zero
_CLAMP_LO = 1e-10
_CLAMP_HI = 1.0 - 1e-10


def logit(p: ArrayLike) -> NDArray[np.float64]:
    """Map bounded price p ∈ (0, 1) to unbounded logit space x ∈ (-∞, +∞).

    x = ln(p / (1 - p))
    """
    p = np.asarray(p, dtype=np.float64)
    p_safe = np.clip(p, _CLAMP_LO, _CLAMP_HI)
    return np.log(p_safe / (1.0 - p_safe))


def sigmoid(x: ArrayLike) -> NDArray[np.float64]:
    """Map logit space x ∈ (-∞, +∞) back to price space p ∈ (0, 1).

    p = 1 / (1 + exp(-x))

    Numerically stable: uses different branches for positive and negative x.
    """
    x = np.asarray(x, dtype=np.float64)
    result = np.empty_like(x)
    pos = x >= 0
    neg = ~pos
    # For x >= 0: 1 / (1 + exp(-x))  — exp(-x) is small, no overflow
    exp_neg = np.exp(-x[pos])
    result[pos] = 1.0 / (1.0 + exp_neg)
    # For x < 0: exp(x) / (1 + exp(x))  — exp(x) is small, no overflow
    exp_pos = np.exp(x[neg])
    result[neg] = exp_pos / (1.0 + exp_pos)
    return result


def jacobian(p: ArrayLike) -> NDArray[np.float64]:
    """Jacobian dp/dx = p(1 - p).

    Derivative of sigmoid with respect to logit-space value.
    Maximized at p = 0.5 (value 0.25), vanishes at boundaries.
    """
    p = np.asarray(p, dtype=np.float64)
    return p * (1.0 - p)


def logit_vol_to_price_vol(
    sigma_x: ArrayLike, p: ArrayLike
) -> NDArray[np.float64]:
    """Convert logit-space volatility to price-space volatility.

    σ_p = p(1 - p) × σ_x
    """
    p = np.asarray(p, dtype=np.float64)
    sigma_x = np.asarray(sigma_x, dtype=np.float64)
    return jacobian(p) * sigma_x


def price_vol_to_logit_vol(
    sigma_p: ArrayLike, p: ArrayLike
) -> NDArray[np.float64]:
    """Convert price-space volatility to logit-space volatility.

    σ_x = σ_p / (p(1 - p))
    """
    p = np.asarray(p, dtype=np.float64)
    sigma_p = np.asarray(sigma_p, dtype=np.float64)
    j = jacobian(p)
    j_safe = np.maximum(j, 1e-15)
    return sigma_p / j_safe


def cumulative_variance(
    sigma_x: float, tau: float
) -> float:
    """Cumulative logit-space variance for constant vol over time period τ.

    Σ² = σ²_x × τ

    For non-constant vol (event-adjusted), use the volatility module's
    integration functions instead.
    """
    return sigma_x ** 2 * tau
