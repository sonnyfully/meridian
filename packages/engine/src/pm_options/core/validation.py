"""No-arbitrage validation helpers for priced option grids."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

from pm_options.core._config import get_config_value


def _default_risk_free_rate() -> float:
    return float(get_config_value("pricing", "risk_free_rate", 0.05))


def _parity_tolerance() -> float:
    return float(get_config_value("validation", "parity_tolerance", 0.001))


def _monotonicity_tolerance() -> float:
    return float(get_config_value("validation", "monotonicity_tolerance", 0.0001))


def _butterfly_tolerance() -> float:
    return float(get_config_value("validation", "butterfly_tolerance", -0.0001))


@dataclass(frozen=True)
class ValidationIssue:
    check: str
    message: str
    severity: str
    location: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ValidationReport:
    passed: bool
    issues: list[ValidationIssue]


def _make_report(issues: list[ValidationIssue]) -> ValidationReport:
    return ValidationReport(passed=not issues, issues=issues)


def _location(expiry_index: int, strike_index: int, option_type: str | None = None) -> dict[str, Any]:
    location = {"expiry_index": expiry_index, "strike_index": strike_index}
    if option_type is not None:
        location["option_type"] = option_type
    return location


def validate_option_pair(
    p: float,
    strike: float,
    tau: float,
    call_price: float,
    put_price: float,
    r: float | None = None,
    parity_tolerance: float | None = None,
) -> ValidationReport:
    """Validate parity and value bounds for a single strike/expiry pair."""
    rate = _default_risk_free_rate() if r is None else float(r)
    parity_tol = _parity_tolerance() if parity_tolerance is None else float(parity_tolerance)
    discount = np.exp(-rate * max(tau, 0.0))

    issues: list[ValidationIssue] = []
    parity_gap = call_price - put_price - (p - strike * discount)
    if abs(parity_gap) > parity_tol:
        issues.append(
            ValidationIssue(
                check="put_call_parity",
                message=(
                    f"Put-call parity gap {parity_gap:.6f} exceeds tolerance {parity_tol:.6f}."
                ),
                severity="error",
                location={"strike": strike, "tau": tau},
            )
        )

    call_upper = min(p, discount * (1.0 - strike))
    put_upper = min(1.0 - p, discount * strike)
    if not (0.0 <= call_price <= call_upper + parity_tol):
        issues.append(
            ValidationIssue(
                check="call_value_bounds",
                message=f"Call price {call_price:.6f} is outside [0, {call_upper:.6f}].",
                severity="error",
                location={"strike": strike, "tau": tau, "option_type": "call"},
            )
        )
    if not (0.0 <= put_price <= put_upper + parity_tol):
        issues.append(
            ValidationIssue(
                check="put_value_bounds",
                message=f"Put price {put_price:.6f} is outside [0, {put_upper:.6f}].",
                severity="error",
                location={"strike": strike, "tau": tau, "option_type": "put"},
            )
        )

    return _make_report(issues)


def validate_price_monotonicity(
    underlying_prices: ArrayLike,
    option_prices: ArrayLike,
    option_type: str,
    tolerance: float | None = None,
) -> ValidationReport:
    """Validate monotonicity of option price with respect to underlying price."""
    tol = _monotonicity_tolerance() if tolerance is None else float(tolerance)
    p_arr = np.asarray(underlying_prices, dtype=np.float64)
    price_arr = np.asarray(option_prices, dtype=np.float64)
    diffs = np.diff(price_arr)

    issues: list[ValidationIssue] = []
    if option_type == "call":
        failing = np.where(diffs < -tol)[0]
        for idx in failing:
            issues.append(
                ValidationIssue(
                    check="call_monotonicity_underlying",
                    message="Call price decreases as the underlying price increases.",
                    severity="error",
                    location={"underlying_index": int(idx), "p_left": float(p_arr[idx]), "p_right": float(p_arr[idx + 1])},
                )
            )
    elif option_type == "put":
        failing = np.where(diffs > tol)[0]
        for idx in failing:
            issues.append(
                ValidationIssue(
                    check="put_monotonicity_underlying",
                    message="Put price increases as the underlying price increases.",
                    severity="error",
                    location={"underlying_index": int(idx), "p_left": float(p_arr[idx]), "p_right": float(p_arr[idx + 1])},
                )
            )
    else:
        raise ValueError(f"Unsupported option_type={option_type!r}")

    return _make_report(issues)


def validate_variance_monotonicity(
    cumulative_variances: ArrayLike,
    option_prices: ArrayLike,
    tolerance: float | None = None,
) -> ValidationReport:
    """Validate that prices are non-decreasing in cumulative variance."""
    tol = _monotonicity_tolerance() if tolerance is None else float(tolerance)
    variance_arr = np.asarray(cumulative_variances, dtype=np.float64)
    price_arr = np.asarray(option_prices, dtype=np.float64)
    issues: list[ValidationIssue] = []

    for idx in range(len(variance_arr) - 1):
        if variance_arr[idx + 1] > variance_arr[idx] and price_arr[idx + 1] + tol < price_arr[idx]:
            issues.append(
                ValidationIssue(
                    check="variance_monotonicity",
                    message="Option price decreases as cumulative variance increases.",
                    severity="error",
                    location={
                        "left_index": idx,
                        "right_index": idx + 1,
                        "variance_left": float(variance_arr[idx]),
                        "variance_right": float(variance_arr[idx + 1]),
                    },
                )
            )

    return _make_report(issues)


def validate_option_grid(
    p: float,
    strikes: ArrayLike,
    taus: ArrayLike,
    call_prices: ArrayLike,
    put_prices: ArrayLike,
    r: float | None = None,
    cumulative_variances: ArrayLike | None = None,
    allow_calendar_violations: bool = False,
) -> ValidationReport:
    """Validate a full option price grid across strikes and expiries."""
    rate = _default_risk_free_rate() if r is None else float(r)
    parity_tol = _parity_tolerance()
    monotonicity_tol = _monotonicity_tolerance()
    butterfly_tol = _butterfly_tolerance()

    strikes_arr = np.asarray(strikes, dtype=np.float64)
    taus_arr = np.asarray(taus, dtype=np.float64)
    calls = np.asarray(call_prices, dtype=np.float64)
    puts = np.asarray(put_prices, dtype=np.float64)

    issues: list[ValidationIssue] = []

    for expiry_index, tau in enumerate(taus_arr):
        discount = np.exp(-rate * max(float(tau), 0.0))
        for strike_index, strike in enumerate(strikes_arr):
            call_price = float(calls[expiry_index, strike_index])
            put_price = float(puts[expiry_index, strike_index])
            pair_report = validate_option_pair(
                p=p,
                strike=float(strike),
                tau=float(tau),
                call_price=call_price,
                put_price=put_price,
                r=rate,
                parity_tolerance=parity_tol,
            )
            for issue in pair_report.issues:
                issues.append(
                    ValidationIssue(
                        check=issue.check,
                        message=issue.message,
                        severity=issue.severity,
                        location={**_location(expiry_index, strike_index), **issue.location},
                    )
                )

            call_upper = min(p, discount * (1.0 - strike))
            put_upper = min(1.0 - p, discount * strike)
            if call_price > call_upper + parity_tol:
                issues.append(
                    ValidationIssue(
                        check="call_upper_bound",
                        message="Call price exceeds its no-arbitrage upper bound.",
                        severity="error",
                        location=_location(expiry_index, strike_index, "call"),
                    )
                )
            if put_price > put_upper + parity_tol:
                issues.append(
                    ValidationIssue(
                        check="put_upper_bound",
                        message="Put price exceeds its no-arbitrage upper bound.",
                        severity="error",
                        location=_location(expiry_index, strike_index, "put"),
                    )
                )

        call_diffs = np.diff(calls[expiry_index])
        put_diffs = np.diff(puts[expiry_index])
        for strike_index in np.where(call_diffs > monotonicity_tol)[0]:
            issues.append(
                ValidationIssue(
                    check="vertical_spread",
                    message="Call prices must be non-increasing in strike.",
                    severity="error",
                    location=_location(expiry_index, int(strike_index), "call"),
                )
            )
        for strike_index in np.where(put_diffs < -monotonicity_tol)[0]:
            issues.append(
                ValidationIssue(
                    check="put_strike_monotonicity",
                    message="Put prices must be non-decreasing in strike.",
                    severity="error",
                    location=_location(expiry_index, int(strike_index), "put"),
                )
            )

        if strikes_arr.size >= 3:
            for strike_index in range(strikes_arr.size - 2):
                left, mid, right = strikes_arr[strike_index : strike_index + 3]
                if not np.isclose((mid - left), (right - mid), atol=1e-12):
                    continue
                butterfly = (
                    calls[expiry_index, strike_index]
                    - 2.0 * calls[expiry_index, strike_index + 1]
                    + calls[expiry_index, strike_index + 2]
                )
                if butterfly < butterfly_tol:
                    issues.append(
                        ValidationIssue(
                            check="butterfly",
                            message="Call butterfly spread is negative beyond tolerance.",
                            severity="error",
                            location=_location(expiry_index, strike_index + 1, "call"),
                        )
                    )

    if not allow_calendar_violations and taus_arr.size >= 2:
        for strike_index in range(strikes_arr.size):
            for expiry_index in range(taus_arr.size - 1):
                if calls[expiry_index + 1, strike_index] + monotonicity_tol < calls[expiry_index, strike_index]:
                    issues.append(
                        ValidationIssue(
                            check="calendar_spread",
                            message="Longer-dated call is cheaper than shorter-dated call.",
                            severity="error",
                            location=_location(expiry_index, strike_index, "call"),
                        )
                    )

    if cumulative_variances is not None:
        variance_arr = np.asarray(cumulative_variances, dtype=np.float64)
        if variance_arr.ndim == 1 and variance_arr.shape[0] == taus_arr.size:
            variance_arr = np.broadcast_to(variance_arr[:, None], calls.shape)
        else:
            variance_arr = np.broadcast_to(variance_arr, calls.shape)
        for strike_index in range(strikes_arr.size):
            call_variance_report = validate_variance_monotonicity(
                variance_arr[:, strike_index],
                calls[:, strike_index],
                tolerance=monotonicity_tol,
            )
            for issue in call_variance_report.issues:
                issues.append(
                    ValidationIssue(
                        check=issue.check,
                        message=issue.message,
                        severity=issue.severity,
                        location={**issue.location, "strike_index": strike_index, "option_type": "call"},
                    )
                )

    return _make_report(issues)
