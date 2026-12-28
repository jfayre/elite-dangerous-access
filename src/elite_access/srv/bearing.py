"""Directions for a driver, who can only turn left and right."""
from __future__ import annotations

from dataclasses import replace
import math
from typing import Any

from ..vectors import Vec3, cross, dot
from ..ground_map import Pose


def level_snapshot(snapshot: Any) -> Any:
    """The same compass reading without its height."""
    if snapshot is None or not getattr(snapshot, 'active', False):
        return snapshot
    side = math.radians(snapshot.azimuth_deg)
    return replace(snapshot, vector=(round(math.sin(side), 4), round(math.cos(side), 4), 0.0), elevation_deg=0.0,
                   off_axis_deg=abs(snapshot.azimuth_deg), in_front=abs(snapshot.azimuth_deg) < 90.0)


def level_bearing(vector: Vec3, pose: Pose) -> float | None:
    """How far to the side a direction is for the driver, in degrees and right above 0. ``vector`` counts right, forward and up of the
    SRV, which leans. None for a direction straight up or down, and for an SRV on its nose."""
    way = tuple(a - b for a, b in zip(pose.at(vector, 1.0), pose.position))
    rise = dot(pose.nose, pose.up)
    ahead = tuple(n - rise * u for n, u in zip(pose.nose, pose.up))
    right = cross(pose.up, ahead)
    x, y = dot(way, right), dot(way, ahead)
    return math.degrees(math.atan2(x, y)) if math.hypot(x, y) > 1e-3 else None
