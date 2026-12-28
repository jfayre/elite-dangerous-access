"""Directions for a driver, who can only turn left and right."""
from __future__ import annotations

from dataclasses import replace
import math
from typing import Any

from .ground import Pose, Vec3, dot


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
    way = tuple(vector[0] * r + vector[1] * n + vector[2] * u for r, n, u in zip(pose.right, pose.nose, pose.roof))
    rise = dot(pose.nose, pose.up)
    ahead = tuple(n - rise * u for n, u in zip(pose.nose, pose.up))
    up = pose.up
    right = (up[1] * ahead[2] - up[2] * ahead[1], up[2] * ahead[0] - up[0] * ahead[2], up[0] * ahead[1] - up[1] * ahead[0])
    x, y = dot(way, right), dot(way, ahead)
    return math.degrees(math.atan2(x, y)) if math.hypot(x, y) > 1e-3 else None
