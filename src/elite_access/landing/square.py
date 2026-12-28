"""What the game knows about the ship over the ground."""
from __future__ import annotations

from dataclasses import dataclass

from ..ground_map import Pose
from ..vectors import Vec3


@dataclass(frozen=True)
class Square:
    """The level square below the ship at whose four corners the game measures the ground. It is as large as the ship needs."""

    right_m: float  # where its middle is, as seen from the ship
    ahead_m: float
    width_m: float
    length_m: float


@dataclass(frozen=True)
class Footing:
    """The ground right below, as the game measured it with the landing gear down."""

    slope_deg: float
    lowest_m: float  # from the lowest-hanging corner of the square straight down to the ground. 0 when that corner is in the ground
    suitable: bool


@dataclass(frozen=True)
class LandingReading:
    pose: Pose
    right: Vec3  # level, whichever way the ship leans
    ahead: Vec3
    square: Square | None  # None before the first measurement near the ground
    footing: Footing | None
