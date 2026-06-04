"""Engine orchestrator that ties together data, volatility, pricing, and models."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable, Literal, Sequence
from zoneinfo import ZoneInfo

import httpx
import numpy as np

from pm_options.core._config import get_config_value
from pm_options.core.greeks import compute_greeks_grid
from pm_options.core.jump_diffusion import price_jump_diffusion_grid
from pm_options.core.range_bucket import (
    StructuredFamilyState,
    build_structured_family,
    price_structured_family_surface,
)
from pm_options.core.terminal import (
    is_terminal_regime,
    terminal_greeks,
    terminal_price_option,
)
from pm_options.core.validation import ValidationReport, validate_option_grid
from pm_options.core.vol_surface import VolSurfaceResult, build_vol_surface
from pm_options.core.volatility import estimate_base_volatility
from pm_options.data.event_calendar import CalendarEvent, events_in_window
from pm_options.data.history import HistoryStore
from pm_options.data.kalshi_client import (
    KalshiClient,
    series_constraints,
    tracked_market_configs,
)
from pm_options.models import (
    CatalystEvent,
    Contract,
    ContractStatus,
    GreeksResultModel,
    LifecyclePhase,
    MarketFamily,
    Option,
    OptionChain,
    OptionType,
    PricingModelUsed,
    PricingResult,
    VolSurfaceSnapshot,
)

IdentifierType = Literal["auto", "market", "series"]
ProfileType = Literal["trading", "dashboard"]

_EASTERN = ZoneInfo("America/New_York")
_UTC = timezone.utc
_SECONDS_PER_DAY = 24.0 * 60.0 * 60.0
_TRADING_STRIKES = [0.20, 0.35, 0.50, 0.65, 0.80]
_DASHBOARD_STRIKES = [
    0.10,
    0.15,
    0.20,
    0.25,
    0.30,
    0.35,
    0.40,
    0.45,
    0.50,
    0.55,
    0.60,
    0.65,
    0.70,
    0.75,
    0.80,
    0.85,
    0.90,
]
_MIN_GRID_BOUND = 0.05
_MAX_GRID_BOUND = 0.95
_SIGMA_FLOOR = 1e-6


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Datetime inputs must be timezone-aware")
    return value.astimezone(_UTC)


def _as_eastern(value: datetime) -> datetime:
    return _as_utc(value).astimezone(_EASTERN)


def _now_utc() -> datetime:
    return datetime.now(_UTC)


def _option_chain_config(key: str, default: object) -> object:
    return get_config_value("option_chain", key, default)


def _spreads_config(key: str, default: float) -> float:
    return float(get_config_value("spreads", key, default))


def _volatility_config(key: str, default: float) -> float:
    return float(get_config_value("volatility", key, default))


def _reprice_threshold() -> float:
    return float(_option_chain_config("reprice_threshold", 0.005))


def _reprice_interval_seconds() -> float:
    return float(_option_chain_config("reprice_interval_seconds", 30.0))


def _safety_buffer_hours() -> float:
    return float(_option_chain_config("safety_buffer_hours", 24.0))


def _cold_start_sigma_x() -> float:
    return _volatility_config("cold_start_sigma_x", 0.80)


def _reference_otm_only() -> bool:
    return bool(get_config_value("jump_diffusion", "reference_otm_only", False))


def _risk_free_rate() -> float:
    return float(get_config_value("pricing", "risk_free_rate", 0.05))


def _profile_strikes(profile: ProfileType) -> np.ndarray:
    if profile == "trading":
        configured = _option_chain_config("trading_strikes", _TRADING_STRIKES)
    elif profile == "dashboard":
        configured = _option_chain_config("dashboard_strikes", _DASHBOARD_STRIKES)
    else:
        raise ValueError(f"Unsupported profile={profile!r}")
    strikes = np.asarray(configured, dtype=np.float64)
    if strikes.ndim != 1 or strikes.size == 0:
        raise ValueError("Configured strikes must be a non-empty 1D list")
    return strikes


def build_strike_grid(current_price: float, profile: ProfileType = "trading") -> np.ndarray:
    """Build a shifted strike grid centered around the current underlying price."""
    price = float(current_price)
    if not np.isfinite(price) or not (0.0 < price < 1.0):
        raise ValueError("current_price must lie strictly between 0 and 1")

    strikes = _profile_strikes(profile).copy()
    if strikes.size == 1:
        return strikes

    step = float(strikes[1] - strikes[0])
    if step <= 0.0:
        raise ValueError("Configured strike grid must be strictly increasing")

    shift_steps = int(np.round((price - 0.5) / step))
    shifted = strikes + shift_steps * step

    translation = 0.0
    if shifted[0] < _MIN_GRID_BOUND:
        translation += _MIN_GRID_BOUND - shifted[0]
    if shifted[-1] + translation > _MAX_GRID_BOUND:
        translation += _MAX_GRID_BOUND - (shifted[-1] + translation)
    if shifted[0] + translation < _MIN_GRID_BOUND:
        translation += _MIN_GRID_BOUND - (shifted[0] + translation)
    shifted = shifted + translation

    if np.any(shifted <= 0.0) or np.any(shifted >= 1.0):
        raise ValueError("Shifted strike grid must remain within (0, 1)")
    return np.round(shifted, 10)


def _third_friday(year: int, month: int) -> date:
    month_matrix = calendar.monthcalendar(year, month)
    fridays = [week[calendar.FRIDAY] for week in month_matrix if week[calendar.FRIDAY] != 0]
    return date(year, month, fridays[2])


def _daterange(start: date, end: date) -> list[date]:
    days = (end - start).days
    return [start + timedelta(days=offset) for offset in range(days + 1)]


def generate_expiry_schedule(
    current_time: datetime,
    resolution_time: datetime,
) -> tuple[datetime, ...]:
    """Generate exchange-local expiries subject to the configured safety buffer."""
    current_et = _as_eastern(current_time)
    resolution_et = _as_eastern(resolution_time)
    cutoff = resolution_et - timedelta(hours=_safety_buffer_hours())
    if cutoff <= current_et:
        raise ValueError("No expiries available before the resolution safety buffer")

    remaining_days = (resolution_et - current_et).total_seconds() / _SECONDS_PER_DAY
    start_date = current_et.date()
    end_date = cutoff.date()
    expiry_time = time(hour=16, minute=0, tzinfo=_EASTERN)
    candidates: list[datetime] = []

    if remaining_days > 182.0:
        month_cursor = date(start_date.year, start_date.month, 1)
        end_month = date(end_date.year, end_date.month, 1)
        while month_cursor <= end_month:
            candidate_date = _third_friday(month_cursor.year, month_cursor.month)
            candidates.append(datetime.combine(candidate_date, expiry_time))
            if month_cursor.month == 12:
                month_cursor = date(month_cursor.year + 1, 1, 1)
            else:
                month_cursor = date(month_cursor.year, month_cursor.month + 1, 1)
    else:
        allowed_weekdays: set[int]
        if remaining_days > 28.0:
            allowed_weekdays = {calendar.FRIDAY}
        elif remaining_days >= 7.0:
            allowed_weekdays = {calendar.MONDAY, calendar.WEDNESDAY, calendar.FRIDAY}
        else:
            allowed_weekdays = set(range(7))
        for candidate_date in _daterange(start_date, end_date):
            if candidate_date.weekday() in allowed_weekdays:
                candidates.append(datetime.combine(candidate_date, expiry_time))

    expiries = tuple(
        candidate.astimezone(_UTC)
        for candidate in candidates
        if current_et < candidate < cutoff
    )
    if not expiries:
        raise ValueError("No expiries survive current_time and safety-buffer filtering")
    return expiries


def compute_half_spread(
    underlying: Contract,
    option_type: OptionType,
    strike: float,
    lifecycle_phase: LifecyclePhase,
) -> float:
    """Compute the half-spread around a theoretical option value."""
    base_half_spread = _spreads_config("base_half_spread", 0.01)
    otm_multiplier = _spreads_config("otm_multiplier", 1.5)
    terminal_multiplier = _spreads_config("terminal_multiplier", 2.0)
    min_spread = _spreads_config("min_spread", 0.005)
    max_spread = _spreads_config("max_spread", 0.10)

    if base_half_spread <= 0.0:
        raise ValueError("spreads.base_half_spread must be positive")

    half_spread = base_half_spread
    is_otm = (
        option_type == OptionType.CALL and underlying.current_price < strike
    ) or (
        option_type == OptionType.PUT and underlying.current_price > strike
    )
    if is_otm:
        half_spread *= otm_multiplier
    if lifecycle_phase == LifecyclePhase.TERMINAL:
        half_spread *= terminal_multiplier

    underlying_width = max(underlying.ask - underlying.bid, 0.0)
    half_spread *= max(1.0, underlying_width / (2.0 * base_half_spread))
    return float(np.clip(half_spread, min_spread, max_spread))


def _event_signature(events: Sequence[CatalystEvent]) -> tuple[tuple[str, str, str, float, float], ...]:
    signature = sorted(
        (
            event.name,
            event.event_time.isoformat(),
            event.category,
            float(event.expected_vol_impact),
            float(event.kernel_bandwidth),
        )
        for event in events
    )
    return tuple(signature)


def _validation_passed(
    failures: frozenset[tuple[int, int, str | None]],
    expiry_index: int,
    strike_index: int,
    option_type: OptionType,
) -> bool:
    location = (expiry_index, strike_index, option_type.value)
    generic_location = (expiry_index, strike_index, None)
    return location not in failures and generic_location not in failures


def _is_otm(underlying_price: float, option_type: OptionType, strike: float) -> bool:
    return (
        option_type == OptionType.CALL and underlying_price < strike
    ) or (
        option_type == OptionType.PUT and underlying_price > strike
    )


def _expiry_event_inputs(
    calendar_events: Sequence[CalendarEvent],
    expiry: datetime,
) -> tuple:
    return tuple(
        event.to_event_vol_input()
        for event in calendar_events
        if event.event_time <= expiry
    )


@dataclass(frozen=True)
class _EngineContext:
    current_time: datetime
    contract: Contract
    expiries: tuple[datetime, ...]
    calendar_events: tuple[CalendarEvent, ...]
    catalyst_events: tuple[CatalystEvent, ...]
    structured_family_state: StructuredFamilyState | None = None


@dataclass(frozen=True)
class _PricingInputs:
    option: Option
    price: float
    greeks: GreeksResultModel
    model_used: PricingModelUsed
    implied_vol: float
    cumulative_variance: float
    reference_price: float | None
    reference_model_used: PricingModelUsed | None
    reference_price_std_error: float | None
    expiry_index: int
    strike_index: int


def _grid_greeks_model(
    grid: dict[str, np.ndarray | np.bool_],
    strike_index: int,
) -> GreeksResultModel:
    return GreeksResultModel(
        delta=float(np.asarray(grid["delta"], dtype=np.float64)[0, strike_index]),
        gamma=float(np.asarray(grid["gamma"], dtype=np.float64)[0, strike_index]),
        vega=float(np.asarray(grid["vega"], dtype=np.float64)[0, strike_index]),
        theta=float(np.asarray(grid["theta"], dtype=np.float64)[0, strike_index]),
        rho=float(np.asarray(grid["rho"], dtype=np.float64)[0, strike_index]),
        theta_inverted=bool(np.asarray(grid["theta_inverted"], dtype=np.bool_)[0, strike_index]),
    )


def _validation_failures(
    report: ValidationReport,
) -> frozenset[tuple[int, int, str | None]]:
    failures: set[tuple[int, int, str | None]] = set()
    for issue in report.issues:
        location = issue.location
        expiry_index = location.get("expiry_index")
        strike_index = location.get("strike_index")
        if not isinstance(expiry_index, int) or not isinstance(strike_index, int):
            continue
        option_type = location.get("option_type")
        failures.add((expiry_index, strike_index, option_type if isinstance(option_type, str) else None))
    return frozenset(failures)


class OptionEngine:
    """Orchestrator entrypoint for building typed option chains."""

    def __init__(
        self,
        kalshi_client: KalshiClient | None = None,
        history_store: HistoryStore | None = None,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self.kalshi_client = kalshi_client or KalshiClient()
        self.history_store = history_store or HistoryStore()
        self.now_fn = _now_utc if now_fn is None else now_fn
        self._history_seed_attempted: set[str] = set()

    def close(self) -> None:
        close = getattr(self.kalshi_client, "close", None)
        if callable(close):
            close()

    def __enter__(self) -> OptionEngine:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def _current_time(self) -> datetime:
        return _as_utc(self.now_fn())

    def _resolve_series_contract(self, identifier: str, current_time: datetime) -> Contract:
        contracts = [
            contract
            for contract in self.kalshi_client.list_series(identifier)
            if contract.status == ContractStatus.OPEN and contract.resolution_date > current_time
        ]
        if not contracts:
            raise ValueError(f"No open future contracts available for series {identifier!r}")
        constraints = series_constraints(identifier)
        eligible_contracts = contracts
        if constraints is not None:
            constrained = [
                contract
                for contract in contracts
                if contract.volume_24h >= constraints.min_volume_24h
                and (contract.ask - contract.bid) <= constraints.max_spread
            ]
            if constrained:
                eligible_contracts = constrained
        return sorted(
            eligible_contracts,
            key=lambda contract: (
                -contract.open_interest,
                -contract.volume_24h,
                contract.resolution_date,
                contract.ticker,
            ),
        )[0]

    def _resolve_contract(
        self,
        identifier: str,
        identifier_type: IdentifierType,
        current_time: datetime,
    ) -> Contract:
        if identifier_type == "market":
            contract = self.kalshi_client.get_market(identifier)
        elif identifier_type == "series":
            contract = self._resolve_series_contract(identifier, current_time)
        elif identifier_type == "auto":
            try:
                contract = self.kalshi_client.get_market(identifier)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 404:
                    raise
                contract = self._resolve_series_contract(identifier, current_time)
            else:
                if contract.resolution_date <= current_time:
                    raise ValueError(f"Market {identifier!r} has already resolved")
        else:
            raise ValueError(f"Unsupported identifier_type={identifier_type!r}")

        if contract.resolution_date <= current_time:
            raise ValueError(f"Resolved contract {contract.ticker!r} cannot be priced")
        return contract

    def _pricing_contract_and_state(
        self,
        contract: Contract,
        current_time: datetime,
    ) -> tuple[Contract, StructuredFamilyState | None]:
        if contract.market_family not in {MarketFamily.RANGE_BUCKET, MarketFamily.PARTITION_BUCKET}:
            return contract, None

        series_contracts = tuple(
            item
            for item in self.kalshi_client.list_series(contract.series_ticker)
            if item.status == ContractStatus.OPEN and item.resolution_date > current_time
        )
        live_selected = next(
            (item for item in series_contracts if item.ticker == contract.ticker),
            None,
        )
        selected_override = None
        if live_selected is None or abs(float(live_selected.current_price) - float(contract.current_price)) > 1e-12:
            selected_override = float(contract.current_price)
        family_state = build_structured_family(
            contract,
            series_contracts,
            selected_price_override=selected_override,
        )
        return family_state.pricing_contract, family_state

    def prepare_contract_for_pricing(
        self,
        contract: Contract,
        current_time: datetime | None = None,
    ) -> Contract:
        resolved_time = self._current_time() if current_time is None else _as_utc(current_time)
        pricing_contract, _ = self._pricing_contract_and_state(contract, resolved_time)
        return pricing_contract

    def _context_for_identifier(
        self,
        identifier: str,
        identifier_type: IdentifierType = "auto",
    ) -> _EngineContext:
        current_time = self._current_time()
        contract = self._resolve_contract(identifier, identifier_type, current_time)
        return self._context_for_contract(contract, current_time)

    def _context_for_contract(
        self,
        contract: Contract,
        current_time: datetime | None = None,
    ) -> _EngineContext:
        resolved_time = self._current_time() if current_time is None else _as_utc(current_time)
        if contract.resolution_date <= resolved_time:
            raise ValueError(f"Resolved contract {contract.ticker!r} cannot be priced")

        pricing_contract, structured_family_state = self._pricing_contract_and_state(contract, resolved_time)

        expiries = generate_expiry_schedule(resolved_time, pricing_contract.resolution_date)
        calendar_events = events_in_window(
            pricing_contract.series_ticker,
            resolved_time,
            max(expiries),
        )
        catalyst_events = tuple(
            CatalystEvent.from_calendar(event, category=pricing_contract.category)
            for event in calendar_events
        )
        return _EngineContext(
            current_time=resolved_time,
            contract=pricing_contract,
            expiries=expiries,
            calendar_events=calendar_events,
            catalyst_events=catalyst_events,
            structured_family_state=structured_family_state,
        )

    def _seed_history_from_market_data(self, contract: Contract, current_time: datetime) -> None:
        if contract.ticker in self._history_seed_attempted:
            return
        self._history_seed_attempted.add(contract.ticker)
        backfill = getattr(self.kalshi_client, "backfill_recent_history", None)
        if not callable(backfill):
            return
        try:
            points = backfill(contract, now=current_time)
        except Exception:
            return
        for point in points:
            self.history_store.append_price_point(point)

    def _base_sigma_x(
        self,
        contract: Contract | str,
        current_time: datetime | None = None,
    ) -> float:
        ticker = contract.ticker if isinstance(contract, Contract) else contract
        history = self.history_store.load_mid_prices(ticker)
        if history.size < 2 and isinstance(contract, Contract) and current_time is not None:
            self._seed_history_from_market_data(contract, current_time)
            history = self.history_store.load_mid_prices(ticker)
        if history.size < 2:
            return _cold_start_sigma_x()
        estimate = estimate_base_volatility(history)
        if not estimate.meets_min_history:
            return _cold_start_sigma_x()
        return max(float(estimate.sigma_x), _SIGMA_FLOOR)

    def _surface_for_context(
        self,
        context: _EngineContext,
        profile: ProfileType,
    ) -> tuple[np.ndarray, VolSurfaceResult]:
        strikes = build_strike_grid(context.contract.current_price, profile=profile)
        event_inputs = tuple(event.to_event_vol_input() for event in context.calendar_events)
        surface = build_vol_surface(
            underlying_price=context.contract.current_price,
            strikes=strikes,
            current_time=context.current_time,
            expiry_times=context.expiries,
            resolution_time=context.contract.resolution_date,
            base_sigma_x=self._base_sigma_x(context.contract, context.current_time),
            events=event_inputs,
            allow_event_calendar_violations=True,
        )
        return strikes, surface

    @staticmethod
    def _contract_rank(contract: Contract) -> tuple[float, float, datetime, str]:
        return (-contract.open_interest, -contract.volume_24h, contract.resolution_date, contract.ticker)

    def _eligible_tracked_contracts(
        self,
        series_ticker: str,
        current_time: datetime,
        *,
        min_volume_24h: float,
        max_spread: float,
    ) -> tuple[Contract, ...]:
        contracts = tuple(
            contract
            for contract in self.kalshi_client.list_series(series_ticker)
            if contract.status == ContractStatus.OPEN and contract.resolution_date > current_time
        )
        if not contracts:
            return ()
        constrained = tuple(
            contract
            for contract in contracts
            if contract.volume_24h >= min_volume_24h and (contract.ask - contract.bid) <= max_spread
        )
        return constrained if constrained else contracts

    def _select_tracked_contract(
        self,
        series_ticker: str,
        current_time: datetime,
        *,
        min_volume_24h: float,
        max_spread: float,
        selection_rule: str,
    ) -> Contract:
        eligible = self._eligible_tracked_contracts(
            series_ticker,
            current_time,
            min_volume_24h=min_volume_24h,
            max_spread=max_spread,
        )
        if not eligible:
            raise ValueError(f"No open future contracts available for series {series_ticker!r}")

        if selection_rule == "highest_open_interest":
            return sorted(eligible, key=self._contract_rank)[0]

        contracts_by_event: dict[str, list[Contract]] = {}
        for contract in eligible:
            event_key = f"{contract.series_ticker}|{contract.resolution_date.isoformat()}"
            contracts_by_event.setdefault(event_key, []).append(contract)
        ordered_events = sorted(
            contracts_by_event.values(),
            key=lambda group: (min(item.resolution_date for item in group), group[0].series_ticker),
        )
        if selection_rule == "nearest_resolving":
            event_index = 0
        elif selection_rule == "next_after_nearest":
            event_index = 1
        else:
            raise ValueError(f"Unsupported tracked-market selection rule {selection_rule!r}")
        if event_index >= len(ordered_events):
            raise ValueError(f"No tracked contract available for selection rule {selection_rule!r}")
        return sorted(ordered_events[event_index], key=self._contract_rank)[0]

    def list_contracts(self, series_ticker: str | None = None) -> tuple[Contract, ...]:
        """List live contracts either for one series or for all curated tracked entries."""
        current_time = self._current_time()
        if series_ticker is not None:
            contracts = tuple(
                sorted(
                    (
                        contract
                        for contract in self.kalshi_client.list_series(series_ticker)
                        if contract.status == ContractStatus.OPEN
                        and contract.resolution_date > current_time
                    ),
                    key=lambda contract: (contract.resolution_date, contract.ticker),
                )
            )
            return contracts

        contracts: list[Contract] = []
        for config in tracked_market_configs():
            try:
                contract = self._select_tracked_contract(
                    config.series_ticker,
                    current_time,
                    min_volume_24h=config.min_volume_24h,
                    max_spread=config.max_spread,
                    selection_rule=config.selection_rule,
                )
            except (ValueError, httpx.HTTPStatusError):
                continue
            contracts.append(contract)
        return tuple(contracts)

    def get_contract(
        self,
        identifier: str,
        identifier_type: IdentifierType = "auto",
    ) -> Contract:
        """Resolve and return one current live contract."""
        return self._resolve_contract(identifier, identifier_type, self._current_time())

    def get_events(self, ticker: str) -> list[CatalystEvent]:
        """Return relevant catalyst events for a market ticker."""
        contract = self.get_contract(ticker, identifier_type="market")
        return self.get_events_for_contract(contract)

    def get_events_for_contract(
        self,
        contract: Contract,
        current_time: datetime | None = None,
    ) -> list[CatalystEvent]:
        """Return relevant catalyst events for a resolved contract."""
        return list(self._context_for_contract(contract, current_time).catalyst_events)

    def get_vol_surface(
        self,
        ticker: str,
        profile: ProfileType = "trading",
    ) -> VolSurfaceSnapshot:
        """Return a volatility surface snapshot for one market ticker."""
        context = self._context_for_identifier(ticker, identifier_type="market")
        self.history_store.append_contract_snapshot(
            context.contract,
            observed_at=context.current_time,
        )
        _, surface = self._surface_for_context(context, profile)
        return VolSurfaceSnapshot.from_core(surface)

    def generate_option_chain_for_contract(
        self,
        contract: Contract,
        *,
        profile: ProfileType = "trading",
        current_time: datetime | None = None,
        store_history: bool = True,
    ) -> OptionChain:
        """Generate a full typed option chain for an already-resolved contract."""
        context = self._context_for_contract(contract, current_time)
        return self._generate_option_chain_from_context(context, profile, store_history=store_history)

    def _generate_structured_family_option_chain_from_context(
        self,
        context: _EngineContext,
        profile: ProfileType,
        store_history: bool = True,
    ) -> OptionChain:
        if store_history:
            self.history_store.append_contract_snapshot(
                context.contract,
                observed_at=context.current_time,
            )
        strikes, surface = self._surface_for_context(context, profile)
        call_prices, put_prices = price_structured_family_surface(
            context.structured_family_state,
            strikes=strikes,
            taus=surface.taus,
            implied_vols=surface.implied_vols,
            rate=_risk_free_rate(),
        )

        call_inputs_rows: list[list[_PricingInputs]] = []
        put_inputs_rows: list[list[_PricingInputs]] = []
        for expiry_index, expiry in enumerate(context.expiries):
            tau = float(surface.taus[expiry_index])
            tau_grid = np.array([tau], dtype=np.float64)
            sigma_row = surface.implied_vols[expiry_index : expiry_index + 1, :]
            call_greeks_grid = compute_greeks_grid(
                p=context.contract.current_price,
                strikes=strikes,
                taus=tau_grid,
                sigma_x=sigma_row,
                option_type="call",
            )
            put_greeks_grid = compute_greeks_grid(
                p=context.contract.current_price,
                strikes=strikes,
                taus=tau_grid,
                sigma_x=sigma_row,
                option_type="put",
            )
            call_row_inputs: list[_PricingInputs] = []
            put_row_inputs: list[_PricingInputs] = []
            for strike_index, strike in enumerate(strikes):
                implied_vol = float(surface.implied_vols[expiry_index, strike_index])
                cumulative_variance = float(surface.cumulative_variances[expiry_index, strike_index])
                call_row_inputs.append(
                    _PricingInputs(
                        option=Option.from_underlying(
                            context.contract,
                            OptionType.CALL,
                            float(strike),
                            expiry,
                        ),
                        price=float(call_prices[expiry_index, strike_index]),
                        greeks=_grid_greeks_model(call_greeks_grid, strike_index),
                        model_used=PricingModelUsed.RANGE_BUCKET,
                        implied_vol=implied_vol,
                        cumulative_variance=cumulative_variance,
                        reference_price=None,
                        reference_model_used=None,
                        reference_price_std_error=None,
                        expiry_index=expiry_index,
                        strike_index=strike_index,
                    )
                )
                put_row_inputs.append(
                    _PricingInputs(
                        option=Option.from_underlying(
                            context.contract,
                            OptionType.PUT,
                            float(strike),
                            expiry,
                        ),
                        price=float(put_prices[expiry_index, strike_index]),
                        greeks=_grid_greeks_model(put_greeks_grid, strike_index),
                        model_used=PricingModelUsed.RANGE_BUCKET,
                        implied_vol=implied_vol,
                        cumulative_variance=cumulative_variance,
                        reference_price=None,
                        reference_model_used=None,
                        reference_price_std_error=None,
                        expiry_index=expiry_index,
                        strike_index=strike_index,
                    )
                )
            call_inputs_rows.append(call_row_inputs)
            put_inputs_rows.append(put_row_inputs)

        final_validation = validate_option_grid(
            p=context.contract.current_price,
            strikes=strikes,
            taus=surface.taus,
            call_prices=call_prices,
            put_prices=put_prices,
            cumulative_variances=None,
            allow_calendar_violations=True,
        )
        validation_failures = _validation_failures(final_validation)

        calls = [
            [
                self._pricing_result(
                    pricing_inputs=pricing_inputs,
                    pricing_timestamp=context.current_time,
                    validation_failures=validation_failures,
                )
                for pricing_inputs in row
            ]
            for row in call_inputs_rows
        ]
        puts = [
            [
                self._pricing_result(
                    pricing_inputs=pricing_inputs,
                    pricing_timestamp=context.current_time,
                    validation_failures=validation_failures,
                )
                for pricing_inputs in row
            ]
            for row in put_inputs_rows
        ]
        return OptionChain(
            underlying=context.contract,
            expiries=list(context.expiries),
            strikes=[float(strike) for strike in strikes],
            calls=calls,
            puts=puts,
            vol_surface=VolSurfaceSnapshot.from_core(surface),
            events_in_range=list(context.catalyst_events),
            generated_at=context.current_time,
        )

    def _pricing_result(
        self,
        *,
        pricing_inputs: _PricingInputs,
        pricing_timestamp: datetime,
        validation_failures: frozenset[tuple[int, int, str | None]],
    ) -> PricingResult:
        option = pricing_inputs.option
        half_spread = compute_half_spread(
            option.underlying,
            option.option_type,
            option.strike,
            option.lifecycle_phase,
        )
        return PricingResult(
            option=option,
            price=pricing_inputs.price,
            bid=float(np.clip(pricing_inputs.price - half_spread, 0.0, 1.0)),
            ask=float(np.clip(pricing_inputs.price + half_spread, 0.0, 1.0)),
            greeks=pricing_inputs.greeks,
            model_used=pricing_inputs.model_used,
            reference_price=pricing_inputs.reference_price,
            reference_model_used=pricing_inputs.reference_model_used,
            reference_price_std_error=pricing_inputs.reference_price_std_error,
            cumulative_variance=pricing_inputs.cumulative_variance,
            implied_vol=pricing_inputs.implied_vol,
            pricing_timestamp=pricing_timestamp,
            validation_passed=_validation_passed(
                validation_failures,
                pricing_inputs.expiry_index,
                pricing_inputs.strike_index,
                option.option_type,
            ),
        )

    def generate_option_chain(
        self,
        identifier: str,
        identifier_type: IdentifierType = "auto",
        profile: ProfileType = "trading",
    ) -> OptionChain:
        """Generate a full typed option chain for a Kalshi market or series."""
        context = self._context_for_identifier(identifier, identifier_type=identifier_type)
        return self._generate_option_chain_from_context(context, profile)

    def _generate_option_chain_from_context(
        self,
        context: _EngineContext,
        profile: ProfileType,
        store_history: bool = True,
    ) -> OptionChain:
        if context.structured_family_state is not None:
            return self._generate_structured_family_option_chain_from_context(
                context,
                profile,
                store_history=store_history,
            )
        if store_history:
            self.history_store.append_contract_snapshot(
                context.contract,
                observed_at=context.current_time,
            )
        strikes, surface = self._surface_for_context(context, profile)

        quoted_calls = np.empty_like(surface.call_prices)
        quoted_puts = np.empty_like(surface.put_prices)
        call_inputs_rows: list[list[_PricingInputs]] = []
        put_inputs_rows: list[list[_PricingInputs]] = []
        for expiry_index, expiry in enumerate(context.expiries):
            call_row_inputs: list[_PricingInputs] = []
            put_row_inputs: list[_PricingInputs] = []
            tau = float(surface.taus[expiry_index])
            expiry_events = _expiry_event_inputs(context.calendar_events, expiry)
            terminal_regime = is_terminal_regime(expiry, context.contract.resolution_date)

            call_reference_prices: np.ndarray | None = None
            put_reference_prices: np.ndarray | None = None
            call_reference_errors: np.ndarray | None = None
            put_reference_errors: np.ndarray | None = None
            if not terminal_regime:
                tau_grid = np.array([tau], dtype=np.float64)
                sigma_row = surface.implied_vols[expiry_index : expiry_index + 1, :]
                call_greeks_grid = compute_greeks_grid(
                    p=context.contract.current_price,
                    strikes=strikes,
                    taus=tau_grid,
                    sigma_x=sigma_row,
                    option_type="call",
                )
                put_greeks_grid = compute_greeks_grid(
                    p=context.contract.current_price,
                    strikes=strikes,
                    taus=tau_grid,
                    sigma_x=sigma_row,
                    option_type="put",
                )
                call_reference = price_jump_diffusion_grid(
                    p=context.contract.current_price,
                    strikes=strikes,
                    taus=tau_grid,
                    sigmas_x=sigma_row,
                    option_type="call",
                    events_by_expiry=(expiry_events,),
                    current_time=context.current_time,
                )
                put_reference = price_jump_diffusion_grid(
                    p=context.contract.current_price,
                    strikes=strikes,
                    taus=tau_grid,
                    sigmas_x=sigma_row,
                    option_type="put",
                    events_by_expiry=(expiry_events,),
                    current_time=context.current_time,
                )
                call_reference_prices = call_reference.prices[0]
                put_reference_prices = put_reference.prices[0]
                call_reference_errors = call_reference.standard_errors[0]
                put_reference_errors = put_reference.standard_errors[0]

            for strike_index, strike in enumerate(strikes):
                implied_vol = float(surface.implied_vols[expiry_index, strike_index])
                cumulative_variance = float(
                    surface.cumulative_variances[expiry_index, strike_index]
                )
                call_option = Option.from_underlying(
                    context.contract,
                    OptionType.CALL,
                    float(strike),
                    expiry,
                )
                put_option = Option.from_underlying(
                    context.contract,
                    OptionType.PUT,
                    float(strike),
                    expiry,
                )

                if terminal_regime:
                    call_price = terminal_price_option(
                        context.contract.current_price,
                        float(strike),
                        tau,
                        "call",
                    )
                    put_price = terminal_price_option(
                        context.contract.current_price,
                        float(strike),
                        tau,
                        "put",
                    )
                    call_greeks = GreeksResultModel.from_core(
                        terminal_greeks(
                            context.contract.current_price,
                            float(strike),
                            tau,
                            "call",
                        )
                    )
                    put_greeks = GreeksResultModel.from_core(
                        terminal_greeks(
                            context.contract.current_price,
                            float(strike),
                            tau,
                            "put",
                        )
                    )
                    call_model_used = PricingModelUsed.TERMINAL_MIXTURE
                    put_model_used = PricingModelUsed.TERMINAL_MIXTURE
                    call_reference_price = None
                    put_reference_price = None
                    call_reference_error = None
                    put_reference_error = None
                    call_reference_model = None
                    put_reference_model = None
                else:
                    call_price = float(surface.call_prices[expiry_index, strike_index])
                    put_price = float(surface.put_prices[expiry_index, strike_index])
                    call_greeks = _grid_greeks_model(call_greeks_grid, strike_index)
                    put_greeks = _grid_greeks_model(put_greeks_grid, strike_index)
                    call_model_used = PricingModelUsed.LOGIT_NORMAL
                    put_model_used = PricingModelUsed.LOGIT_NORMAL

                    event_triggered = bool(expiry_events) and not _reference_otm_only()
                    call_needs_reference = event_triggered or _is_otm(
                        context.contract.current_price,
                        OptionType.CALL,
                        float(strike),
                    )
                    put_needs_reference = event_triggered or _is_otm(
                        context.contract.current_price,
                        OptionType.PUT,
                        float(strike),
                    )
                    call_reference_price = (
                        float(call_reference_prices[strike_index])
                        if call_needs_reference and call_reference_prices is not None
                        else None
                    )
                    put_reference_price = (
                        float(put_reference_prices[strike_index])
                        if put_needs_reference and put_reference_prices is not None
                        else None
                    )
                    call_reference_error = (
                        float(call_reference_errors[strike_index])
                        if call_needs_reference and call_reference_errors is not None
                        else None
                    )
                    put_reference_error = (
                        float(put_reference_errors[strike_index])
                        if put_needs_reference and put_reference_errors is not None
                        else None
                    )
                    call_reference_model = (
                        PricingModelUsed.JUMP_DIFFUSION
                        if call_reference_price is not None
                        else None
                    )
                    put_reference_model = (
                        PricingModelUsed.JUMP_DIFFUSION
                        if put_reference_price is not None
                        else None
                    )

                quoted_calls[expiry_index, strike_index] = call_price
                quoted_puts[expiry_index, strike_index] = put_price
                call_row_inputs.append(
                    _PricingInputs(
                        option=call_option,
                        price=float(call_price),
                        greeks=call_greeks,
                        model_used=call_model_used,
                        implied_vol=implied_vol,
                        cumulative_variance=cumulative_variance,
                        reference_price=call_reference_price,
                        reference_model_used=call_reference_model,
                        reference_price_std_error=call_reference_error,
                        expiry_index=expiry_index,
                        strike_index=strike_index,
                    )
                )
                put_row_inputs.append(
                    _PricingInputs(
                        option=put_option,
                        price=float(put_price),
                        greeks=put_greeks,
                        model_used=put_model_used,
                        implied_vol=implied_vol,
                        cumulative_variance=cumulative_variance,
                        reference_price=put_reference_price,
                        reference_model_used=put_reference_model,
                        reference_price_std_error=put_reference_error,
                        expiry_index=expiry_index,
                        strike_index=strike_index,
                    )
                )
            call_inputs_rows.append(call_row_inputs)
            put_inputs_rows.append(put_row_inputs)

        final_validation = validate_option_grid(
            p=context.contract.current_price,
            strikes=strikes,
            taus=surface.taus,
            call_prices=quoted_calls,
            put_prices=quoted_puts,
            cumulative_variances=None,
            allow_calendar_violations=True,
        )
        validation_failures = _validation_failures(final_validation)

        calls = [
            [
                self._pricing_result(
                    pricing_inputs=pricing_inputs,
                    pricing_timestamp=context.current_time,
                    validation_failures=validation_failures,
                )
                for pricing_inputs in row
            ]
            for row in call_inputs_rows
        ]
        puts = [
            [
                self._pricing_result(
                    pricing_inputs=pricing_inputs,
                    pricing_timestamp=context.current_time,
                    validation_failures=validation_failures,
                )
                for pricing_inputs in row
            ]
            for row in put_inputs_rows
        ]

        return OptionChain(
            underlying=context.contract,
            expiries=list(context.expiries),
            strikes=[float(strike) for strike in strikes],
            calls=calls,
            puts=puts,
            vol_surface=VolSurfaceSnapshot.from_core(surface),
            events_in_range=list(context.catalyst_events),
            generated_at=context.current_time,
        )

    def should_recompute(
        self,
        previous_chain: OptionChain,
        previous_underlying: Contract,
        current_underlying: Contract,
        current_time: datetime,
        current_events: Sequence[CatalystEvent],
    ) -> bool:
        """Decide whether a fresh chain should be generated."""
        current_utc = _as_utc(current_time)
        if previous_underlying.ticker != current_underlying.ticker:
            return True
        if abs(current_underlying.current_price - previous_underlying.current_price) >= _reprice_threshold():
            return True
        elapsed_seconds = (current_utc - previous_chain.generated_at).total_seconds()
        if elapsed_seconds >= _reprice_interval_seconds():
            return True
        return _event_signature(previous_chain.events_in_range) != _event_signature(current_events)
