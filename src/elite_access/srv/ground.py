"""The ground around the SRV as a height field.

The game gives the place of the SRV in two coordinate systems. ``Pose.position`` does not jump while the SRV drives. ``Pose.place`` is the
same point in the system of the ground grids, where y points up, and the game moves the origin of that one every few hundred meters. Two
poses a meter apart and the direction up give the turn between the two. The ground read before such a move therefore stays in use until
the new grids are there.

Plain functions of numbers, without memory or sound.
"""
from __future__ import annotations

from array import array
from dataclasses import dataclass
import math

Vec3 = tuple[float, float, float]

CELL_M = 2.0  # our own choice, close to the 2 to 3 meters between the points of a fine grid
REACH_M = 3.5  # our own choice of how far a point of the ground counts for the height next to it
FIRST_WAY_M = 0.99  # one meter of driving gives the turn, with a hair of room for rounding
BEST_WAY_M = 16.0  # our own choice: up to this far, a longer way makes the turn more exact
SAME_WAY = 0.05  # how much the two lengths of a way may differ, as a share
ORIGIN_STEP_M = 1.0
LEAP_M = 100.0  # our own choice: after a step this long across a moved origin, the old ground is of no use
AHEAD_M = (0.0, 12.0, 60.0, 150.0)  # where new ground has to be known before it replaces the old
FARTHEST_POINT_M = 1e5
_ROW = 1_000_003  # more than there are cells from one side to the other


@dataclass(frozen=True)
class Pose:
    """Where the SRV is and which way it points."""

    entity: int
    position: Vec3
    nose: Vec3
    up: Vec3  # away from the planet, not the roof of the SRV
    forward_ms: float  # below 0 in reverse
    place: Vec3  # the same point as position, in grid coordinates, y up


@dataclass(frozen=True)
class Grid:
    address: int
    points: array  # 'f', x y z x y z ...
    left: int | None = None  # how many grids are still to be read after this one


@dataclass(frozen=True)
class Turn:
    """From the coordinates of the pose to those of the grids."""

    rows: tuple[Vec3, Vec3, Vec3]
    shift: Vec3

    def point(self, p: Vec3) -> Vec3:
        return tuple(_dot(row, p) + s for row, s in zip(self.rows, self.shift))

    def direction(self, v: Vec3) -> Vec3:
        return tuple(_dot(row, v) for row in self.rows)


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _minus(a: Vec3, b: Vec3) -> Vec3:
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def fit_turn(a: Pose, b: Pose) -> Turn | None:
    """The turn between the two systems, from the way between two poses. None when the way is too short or the origin moved on it."""
    size = math.hypot(*a.up)
    if size < 1e-6:
        return None
    u = tuple(c / size for c in a.up)
    way, seen = _minus(b.position, a.position), _minus(b.place, a.place)
    rise = _dot(way, u)
    e = tuple(w - rise * c for w, c in zip(way, u))
    big_e = (seen[0], 0.0, seen[2])
    long, big_long = math.hypot(*e), math.hypot(*big_e)
    if min(long, big_long) < FIRST_WAY_M or abs(long - big_long) > SAME_WAY * max(long, big_long):
        return None
    e, big_e = tuple(c / long for c in e), tuple(c / big_long for c in big_e)
    f, big_f = _cross(u, e), _cross((0.0, 1.0, 0.0), big_e)
    rows = tuple(tuple(big_e[i] * e[k] + (u[k] if i == 1 else 0.0) + big_f[i] * f[k] for k in range(3)) for i in range(3))
    return Turn(rows, tuple(p - _dot(row, a.position) for p, row in zip(a.place, rows)))


class HeightField:
    """Points of the ground, gathered in cells. Points of several grids in one cell are averaged.

    There are about 300,000 cells around the SRV, so each is a number that leads to its place in one long row of floats."""

    def __init__(self) -> None:
        self._cells: dict[int, int] = {}
        self._sums = array('d')  # for each cell the number of points and the sums of x, z and y

    def add(self, grid: Grid) -> None:
        cells, sums, points = self._cells, self._sums, grid.points
        for n in range(0, len(points) - 2, 3):
            x, y, z = points[n], points[n + 1], points[n + 2]
            # A comparison with nan is never true, so broken numbers fall out here too.
            if not (-FARTHEST_POINT_M < x < FARTHEST_POINT_M and -FARTHEST_POINT_M < y < FARTHEST_POINT_M
                    and -FARTHEST_POINT_M < z < FARTHEST_POINT_M):
                continue
            key = int(x // CELL_M) * _ROW + int(z // CELL_M)
            at = cells.get(key)
            if at is None:
                at = len(sums)
                sums.extend((1.0, x, z, y))
                cells[key] = at  # last, because another thread may be looking
            else:
                n, sx, sz, sy = sums[at:at + 4]
                sums[at:at + 4] = array('d', (n + 1.0, sx + x, sz + z, sy + y))  # all at once, for the same reason

    def height(self, x: float, z: float) -> float | None:
        """The height at a point, by the plane through the points around it. None where no grid was read."""
        i, k = math.floor(x / CELL_M - 0.5), math.floor(z / CELL_M - 0.5)
        cells, sums = self._cells, self._sums
        w = wx = wz = wy = wxx = wzz = wxz = wxy = wzy = 0.0
        for a in range(i - 1, i + 3):
            for b in range(k - 1, k + 3):
                at = cells.get(a * _ROW + b)
                if at is None:
                    continue
                n, dx, dz, y = sums[at:at + 4]
                dx, dz, y = dx / n - x, dz / n - z, y / n
                near = 1.0 - math.sqrt(dx * dx + dz * dz) / REACH_M
                if near <= 0.0:
                    continue
                w += near
                wx += near * dx
                wz += near * dz
                wy += near * y
                wxx += near * dx * dx
                wzz += near * dz * dz
                wxz += near * dx * dz
                wxy += near * dx * y
                wzy += near * dz * y
        if w <= 0.0:
            return None
        mx, mz, my = wx / w, wz / w, wy / w
        # A little is added to the spread, so that points in one line give their mean and not a wild tilt.
        xx, zz, xz = wxx / w - mx * mx + 0.01, wzz / w - mz * mz + 0.01, wxz / w - mx * mz
        xy, zy = wxy / w - mx * my, wzy / w - mz * my
        det = xx * zz - xz * xz
        return my - (mx * (xy * zz - zy * xz) + mz * (zy * xx - xy * xz)) / det


@dataclass(frozen=True)
class GroundView:
    """The ground with the SRV on it. x and z are its place, dx and dz the level direction of its nose."""

    field: HeightField
    x: float
    z: float
    dx: float
    dz: float
    forward_ms: float
    to_grid: Turn


class _Set:
    """The ground in one place of the origin."""

    def __init__(self, first: Pose) -> None:
        self.first, self.field = first, HeightField()
        self.turn: Turn | None = None
        self.way = 0.0
        self.all_read = False

    def learn_turn(self, pose: Pose) -> None:
        way = math.dist(pose.position, self.first.position)
        if way >= FIRST_WAY_M and way >= 2.0 * self.way and self.way < BEST_WAY_M:
            turn = fit_turn(self.first, pose)
            if turn is not None:
                self.turn, self.way = turn, way

    def view(self, pose: Pose) -> GroundView | None:
        if self.turn is None:
            return None
        x, _y, z = self.turn.point(pose.position)
        dx, _dy, dz = self.turn.direction(pose.nose)
        level = math.hypot(dx, dz)
        if level < 1e-3:  # it stands on its nose
            return None
        return GroundView(self.field, x, z, dx / level, dz / level, pose.forward_ms, self.turn)

    def ready(self, pose: Pose) -> bool:
        view = self.view(pose)
        if view is None or view.field.height(view.x, view.z) is None:
            return False
        return self.all_read or all(view.field.height(view.x + view.dx * d, view.z + view.dz * d) is not None for d in AHEAD_M)


class Ground:
    """The ground around the SRV, kept over moves of the origin.

    ``feed_pose`` and ``feed_grid`` may run on two threads. Only ``feed_pose`` takes new ground into use."""

    def __init__(self) -> None:
        self.forget()

    def forget(self) -> None:
        self._last: Pose | None = None
        self._used: _Set | None = None
        self._new: _Set | None = None
        self._view: GroundView | None = None

    def feed_pose(self, pose: Pose) -> bool:
        """Take in where the SRV is. True when the grids have to be read again."""
        last = self._last
        moved = last is None or pose.entity != last.entity or self._origin_moved(last, pose)
        if moved:
            if last is None or pose.entity != last.entity or math.dist(pose.position, last.position) > LEAP_M:
                self.forget()
            self._new = _Set(pose)
        self._last = pose
        if self._new is not None:
            self._new.learn_turn(pose)
            if self._new.ready(pose):
                self._used, self._new = self._new, None
        elif self._used is not None:
            self._used.learn_turn(pose)
        self._view = self._used.view(pose) if self._used is not None else None
        return moved

    def _origin_moved(self, last: Pose, pose: Pose) -> bool:
        step, seen = _minus(pose.position, last.position), _minus(pose.place, last.place)
        turn = (self._new or self._used).turn
        if turn is not None:
            return math.dist(turn.direction(step), seen) > ORIGIN_STEP_M
        return abs(math.hypot(*step) - math.hypot(*seen)) > ORIGIN_STEP_M

    def feed_grid(self, grid: Grid) -> None:
        into = self._new or self._used
        if into is not None:
            into.field.add(grid)
            into.all_read = into.all_read or grid.left == 0

    def view(self) -> GroundView | None:
        """The ground as it is known, or None while it is not."""
        return self._view
