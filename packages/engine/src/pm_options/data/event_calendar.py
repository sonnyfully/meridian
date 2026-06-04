"""Config-backed event calendar helpers for volatility inputs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Sequence

import yaml

from pm_options.core.volatility import EventVolInput


def _event_config_path() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "config" / "events.yaml"
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Unable to locate config/events.yaml from engine package")


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Datetime inputs must be timezone-aware")
    return dt.astimezone(timezone.utc)


def _parse_event_time(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Event time must be an ISO8601 string")
    parsed = datetime.fromisoformat(value)
    return _as_utc(parsed)


@dataclass(frozen=True)
class CalendarEvent:
    name: str
    event_time: datetime
    affects_series: tuple[str, ...]
    vol_impact: float
    bandwidth_days: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "event_time", _as_utc(self.event_time))
        if not self.name:
            raise ValueError("Event name must be non-empty")
        if not self.affects_series:
            raise ValueError("affects_series must contain at least one series ticker")
        if any((not isinstance(series, str)) or (not series) for series in self.affects_series):
            raise ValueError("affects_series must contain non-empty strings")
        if self.vol_impact < 0.0:
            raise ValueError("vol_impact must be non-negative")
        if self.bandwidth_days <= 0.0:
            raise ValueError("bandwidth_days must be positive")

    def to_event_vol_input(self) -> EventVolInput:
        return EventVolInput(
            name=self.name,
            event_time=self.event_time,
            vol_impact=self.vol_impact,
            bandwidth_days=self.bandwidth_days,
        )


def _build_calendar_event(raw_event: Any) -> CalendarEvent:
    if not isinstance(raw_event, dict):
        raise ValueError("Each event entry must be a mapping")

    try:
        name = raw_event["name"]
        event_time = raw_event["time"]
        affects_series = raw_event["affects_series"]
        vol_impact = raw_event["vol_impact"]
        bandwidth_days = raw_event["bandwidth_days"]
    except KeyError as exc:
        raise ValueError(f"Missing required event field: {exc.args[0]}") from exc

    if not isinstance(affects_series, list) or not affects_series:
        raise ValueError("affects_series must be a non-empty list")

    return CalendarEvent(
        name=str(name),
        event_time=_parse_event_time(event_time),
        affects_series=tuple(str(series) for series in affects_series),
        vol_impact=float(vol_impact),
        bandwidth_days=float(bandwidth_days),
    )


def _load_event_calendar_from_path(config_path: Path) -> tuple[CalendarEvent, ...]:
    with config_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    if not isinstance(data, dict):
        raise ValueError("events.yaml must contain a mapping at the top level")

    raw_events = data.get("events")
    if not isinstance(raw_events, list):
        raise ValueError("events.yaml must contain an 'events' list")

    events = tuple(sorted((_build_calendar_event(event) for event in raw_events), key=lambda item: item.event_time))
    return events


@lru_cache(maxsize=1)
def _cached_default_event_calendar() -> tuple[CalendarEvent, ...]:
    return _load_event_calendar_from_path(_event_config_path())


def load_event_calendar(path: Path | None = None) -> tuple[CalendarEvent, ...]:
    """Load and validate the event calendar config."""
    if path is None:
        return _cached_default_event_calendar()
    return _load_event_calendar_from_path(Path(path))


def events_for_series(
    series_ticker: str,
    events: Sequence[CalendarEvent] | None = None,
) -> tuple[CalendarEvent, ...]:
    """Return all events that affect the requested series."""
    source_events = load_event_calendar() if events is None else tuple(events)
    filtered = [event for event in source_events if series_ticker in event.affects_series]
    return tuple(sorted(filtered, key=lambda item: item.event_time))


def events_in_window(
    series_ticker: str,
    start_time: datetime,
    end_time: datetime,
    events: Sequence[CalendarEvent] | None = None,
) -> tuple[CalendarEvent, ...]:
    """Return sorted series events that fall within an inclusive time window."""
    start_utc = _as_utc(start_time)
    end_utc = _as_utc(end_time)
    if end_utc < start_utc:
        raise ValueError("end_time must be greater than or equal to start_time")

    filtered = [
        event
        for event in events_for_series(series_ticker, events)
        if start_utc <= event.event_time <= end_utc
    ]
    return tuple(filtered)


def event_vol_inputs_for_window(
    series_ticker: str,
    start_time: datetime,
    end_time: datetime,
    events: Sequence[CalendarEvent] | None = None,
) -> tuple[EventVolInput, ...]:
    """Return volatility-ready event inputs for a series within a time window."""
    return tuple(
        event.to_event_vol_input()
        for event in events_in_window(series_ticker, start_time, end_time, events)
    )


def relevant_events_for_expiry(
    series_ticker: str,
    current_time: datetime,
    expiry_time: datetime,
    events: Sequence[CalendarEvent] | None = None,
) -> tuple[EventVolInput, ...]:
    """Return events that can affect cumulative variance through the given expiry."""
    return event_vol_inputs_for_window(series_ticker, current_time, expiry_time, events)
