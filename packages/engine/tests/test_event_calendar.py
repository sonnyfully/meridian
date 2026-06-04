"""Tests for data/event_calendar.py."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pm_options.core.volatility import event_instantaneous_variance, integrate_cumulative_variance
from pm_options.data.event_calendar import (
    CalendarEvent,
    event_vol_inputs_for_window,
    events_for_series,
    events_in_window,
    load_event_calendar,
    relevant_events_for_expiry,
)


def _utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


class TestLoadEventCalendar:
    """Loader and validation behavior."""

    def test_default_config_loads_and_is_sorted(self):
        events = load_event_calendar()
        assert events
        assert all(isinstance(event, CalendarEvent) for event in events)
        assert all(event.event_time.tzinfo is not None for event in events)
        assert list(events) == sorted(events, key=lambda event: event.event_time)

    def test_missing_events_list_raises(self, tmp_path):
        path = tmp_path / "events.yaml"
        path.write_text("not_events: []\n", encoding="utf-8")
        with pytest.raises(ValueError, match="events"):
            load_event_calendar(path)

    def test_negative_vol_impact_is_rejected(self, tmp_path):
        path = tmp_path / "events.yaml"
        path.write_text(
            """
events:
  - name: Bad Event
    time: "2026-04-10T08:30:00-04:00"
    affects_series: [KXCPI]
    vol_impact: -0.1
    bandwidth_days: 1.0
""".strip()
            + "\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="vol_impact"):
            load_event_calendar(path)

    def test_zero_bandwidth_is_rejected(self, tmp_path):
        path = tmp_path / "events.yaml"
        path.write_text(
            """
events:
  - name: Bad Event
    time: "2026-04-10T08:30:00-04:00"
    affects_series: [KXCPI]
    vol_impact: 0.2
    bandwidth_days: 0
""".strip()
            + "\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="bandwidth_days"):
            load_event_calendar(path)

    def test_missing_affects_series_is_rejected(self, tmp_path):
        path = tmp_path / "events.yaml"
        path.write_text(
            """
events:
  - name: Bad Event
    time: "2026-04-10T08:30:00-04:00"
    vol_impact: 0.2
    bandwidth_days: 1.0
""".strip()
            + "\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="affects_series"):
            load_event_calendar(path)


class TestEventFilters:
    """Series and time-window filtering."""

    def test_events_for_series_returns_only_matching_events(self):
        fed_events = events_for_series("KXFEDDECISION")
        assert fed_events
        assert all("KXFEDDECISION" in event.affects_series for event in fed_events)
        assert all("FOMC" in event.name for event in fed_events)

    def test_events_in_window_filters_outside_window(self):
        window_events = events_in_window(
            "KXCPI",
            _utc(2026, 4, 1),
            _utc(2026, 4, 30, 23, 59),
        )
        assert [event.name for event in window_events] == ["March CPI Release"]

    def test_unknown_series_returns_empty_tuple(self):
        assert events_for_series("DOESNOTEXIST") == ()

    def test_naive_window_inputs_raise(self):
        with pytest.raises(ValueError, match="timezone-aware"):
            events_in_window(
                "KXCPI",
                datetime(2026, 4, 1),
                _utc(2026, 4, 30),
            )

    def test_window_results_remain_sorted(self):
        events = events_in_window(
            "KXFEDDECISION",
            _utc(2026, 3, 1),
            _utc(2026, 8, 1),
        )
        assert list(events) == sorted(events, key=lambda event: event.event_time)


class TestEventCalendarIntegration:
    """Integration with volatility helpers."""

    def test_event_vol_inputs_work_with_instantaneous_variance(self):
        inputs = event_vol_inputs_for_window(
            "KXCPI",
            _utc(2026, 4, 1),
            _utc(2026, 4, 30, 23, 59),
        )
        assert inputs
        value = event_instantaneous_variance(_utc(2026, 4, 10, 12), inputs)
        assert value > 0.0

    def test_relevant_events_for_expiry_increases_variance_when_event_is_in_range(self):
        current = _utc(2026, 4, 1)
        resolution = _utc(2026, 4, 30)
        before_inputs = relevant_events_for_expiry(
            "KXCPI",
            current,
            current + timedelta(days=4),
        )
        after_inputs = relevant_events_for_expiry(
            "KXCPI",
            current,
            current + timedelta(days=12),
        )

        before = integrate_cumulative_variance(
            current_time=current,
            expiry_time=current + timedelta(days=4),
            resolution_time=resolution,
            base_sigma_x=0.7,
            events=before_inputs,
        )
        after = integrate_cumulative_variance(
            current_time=current,
            expiry_time=current + timedelta(days=12),
            resolution_time=resolution,
            base_sigma_x=0.7,
            events=after_inputs,
        )

        assert after.total_variance > before.total_variance
        assert after.event_variance > before.event_variance
