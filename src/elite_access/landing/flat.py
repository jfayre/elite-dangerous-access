"""Looking for ground that is flat enough to land on. Plain functions of numbers."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import math
import time
from typing import Sequence

from ..ground_map import HeightField
from .square import FLAT_DEG, Square

STEP_M = 8.0  # our own choice of how far apart the places are, which is also how far the ship may drift
FARTHEST_M = 1000.0  # our own choice. The grids around the ship reach a little farther
REST_EVERY = 200  # slopes. Python runs one thread at a time, and in one go the search held up all readings of the game for a second
REST_S = 0.001
BAND_M = 100.0
SKIP_M = 25.0  # our own choice: this near to a place that was offered, it is the same place


@dataclass(frozen=True)
class Spot:
    x: float  # in the coordinates of the grids
    z: float
    slope_deg: float
    height: float


@lru_cache(maxsize=1)
def _places() -> tuple[tuple[float, int, int], ...]:
    """The places to look at, the nearest first."""
    most = int(FARTHEST_M / STEP_M)
    steps = range(-most, most + 1)
    return tuple(sorted((far, i, k) for i in steps for k in steps if (far := STEP_M * math.hypot(i, k)) <= FARTHEST_M))


def slope_at(field: HeightField, x: float, z: float, dx: float, dz: float, square: Square) -> float | None:
    """The slope of the plane that the game lays through the four corners of the square. ``dx`` and ``dz`` are the level way of the nose."""
    along, across = square.length_m / 2.0, square.width_m / 2.0
    ax, az, rx, rz = dx * along, dz * along, dz * across, -dx * across  # the right of a direction (dx, dz) is (dz, -dx)
    corners = [field.height(x + a * ax + r * rx, z + a * az + r * rz) for a, r in ((1, -1), (1, 1), (-1, -1), (-1, 1))]
    if None in corners:
        return None
    front_left, front_right, back_left, back_right = corners
    ahead = (front_left + front_right - back_left - back_right) / (2.0 * square.length_m)
    aside = (front_right + back_right - front_left - back_left) / (2.0 * square.width_m)
    return math.degrees(math.atan(math.hypot(ahead, aside)))


def find_flat(field: HeightField, x: float, z: float, dx: float, dz: float, square: Square,
              skip: Sequence[tuple[float, float]] = ()) -> tuple[Spot | None, float]:
    """The nearest place that is flat, also when the ship drifts a few meters in any direction, and how far most of the ground is known.

    It takes up to two seconds, so it belongs on a thread of its own."""
    known: dict[tuple[int, int], float | None] = {}
    bands: dict[int, list[int]] = {}  # for each hundred meters, how many places there are and how many of them are known

    def slope(i: int, k: int) -> float | None:
        if (i, k) not in known:
            if len(known) % REST_EVERY == REST_EVERY - 1:
                time.sleep(REST_S)
            known[i, k] = slope_at(field, x + i * STEP_M, z + k * STEP_M, dx, dz, square)
        return known[i, k]

    def is_flat(i: int, k: int) -> bool:
        found = slope(i, k)
        return found is not None and found <= FLAT_DEG

    for far, i, k in _places():
        own = slope(i, k)
        band = bands.setdefault(int(far // BAND_M), [0, 0])
        band[0] += 1
        if own is None:
            continue
        band[1] += 1
        at_x, at_z = x + i * STEP_M, z + k * STEP_M
        if own > FLAT_DEG or any(math.hypot(at_x - sx, at_z - sz) < SKIP_M for sx, sz in skip):
            continue
        height = field.height(at_x, at_z)
        if height is not None and all(is_flat(i + a, k + b) for a in (-1, 0, 1) for b in (-1, 0, 1)):
            return Spot(at_x, at_z, own, height), far
    whole = 0
    while whole in bands and whole * BAND_M < FARTHEST_M and 2 * bands[whole][1] > bands[whole][0]:
        whole += 1
    return None, whole * BAND_M
