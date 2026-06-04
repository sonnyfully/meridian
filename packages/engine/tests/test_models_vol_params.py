"""Tests for catalyst and vol-surface snapshot models."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np

from pm_options.data.event_calendar import CalendarEvent
from pm_options.models import CatalystEvent, VolSurfaceSnapshot
from pm_options.core.vol_surface import build_vol_surface


def _utc(year: int, month: int, day: int, hour: int = 0) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


class TestVolParamModels:
    """Conversion helpers for catalyst and surface wrappers."""

    def test_catalyst_event_from_calendar_preserves_fields(self):
        calendar_event = CalendarEvent(
            name="FOMC May Meeting",
            event_time=_utc(2026, 5, 6, 14),
            affects_series=("KXFEDDECISION",),
            vol_impact=0.4,
            bandwidth_days=1.5,
        )
        catalyst = CatalystEvent.from_calendar(calendar_event, category="economics")
        assert catalyst.name == "FOMC May Meeting"
        assert catalyst.category == "economics"
        assert catalyst.expected_vol_impact == 0.4
        assert catalyst.kernel_bandwidth == 1.5

    def test_vol_surface_snapshot_from_core_converts_numpy_arrays(self):
        current = _utc(2026, 4, 1)
        surface = build_vol_surface(
            underlying_price=0.5,
            strikes=np.array([0.35, 0.50, 0.65]),
            current_time=current,
            expiry_times=[current + timedelta(days=7), current + timedelta(days=14)],
            resolution_time=current + timedelta(days=30),
            base_sigma_x=0.8,
        )
        snapshot = VolSurfaceSnapshot.from_core(surface)
        assert isinstance(snapshot.strikes, list)
        assert isinstance(snapshot.implied_vols, list)
        assert isinstance(snapshot.implied_vols[0], list)
        assert snapshot.butterfly_ok is True
