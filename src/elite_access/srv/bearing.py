"""Directions for a driver, who can only turn left and right."""
from __future__ import annotations

from dataclasses import replace
import math
from typing import Any


def level_snapshot(snapshot: Any) -> Any:
    """The same compass reading without its height."""
    if snapshot is None or not getattr(snapshot, 'active', False):
        return snapshot
    side = math.radians(snapshot.azimuth_deg)
    return replace(snapshot, vector=(round(math.sin(side), 4), round(math.cos(side), 4), 0.0), elevation_deg=0.0,
                   off_axis_deg=abs(snapshot.azimuth_deg), in_front=abs(snapshot.azimuth_deg) < 90.0)
