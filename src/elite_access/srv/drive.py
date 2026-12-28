"""One drive in the SRV: the ground around it, the note of the beacon, and the lines about edges and the ground.

It knows the game only by the poses and grids it is given. The times and limits are our own choices.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Callable, Iterable

from ..i18n import pick, t
from ..vectors import dot
from ..ground_map import Grid, Ground, GroundView, Pose
from .guide import RouteGuide
from .raised import Raised
from .walls import Walls
from .speech import DriveSpeech
from .terrain import STANDING_MS, Edge, edge_ahead, slope_ahead

FRESH_S = 1.0  # an older pose says nothing about now, for example behind another window
GONE_S = 2.0  # without an SRV for this long, the pilot has left it
IN_THE_AIR_M = 4.0  # the middle of the SRV is about 2.4 meters above the ground while it stands
UNKNOWN_S = 3.0
EDGE_AGAIN_S = 3.5
NEW_EDGE_S = 1.0  # after this long without an edge, the next one is a new one
EDGE_PRIORITY, UNKNOWN_PRIORITY, KNOWN_PRIORITY = 100, 60, 50  # an edge is the only line here that may cut off another


@dataclass(frozen=True)
class Moment:
    pose: Pose
    at: float
    view: GroundView | None
    in_the_air: bool
    known: bool  # whether the ground ahead is

    @property
    def lean_deg(self) -> float | None:
        """How far the roof is from straight up. None in the air."""
        return None if self.in_the_air else math.degrees(math.acos(max(-1.0, min(1.0, dot(self.pose.roof, self.pose.up)))))


def edge_line(edge: Edge) -> str:
    far = max(5, 5 * round(edge.distance_m / 5.0))
    if edge.side is None:
        return t('낭떠러지, {far}미터', 'Edge, {far} meters', far=far)
    side = pick('왼쪽', 'left') if edge.side == 'left' else pick('오른쪽', 'right')
    return t('낭떠러지, {far}미터, {side}은 안전', 'Edge, {far} meters, clear to the {side}', far=far, side=side)


class Drive:
    """``feed`` belongs to the thread that reads the game and ``lines`` to the one that speaks. ``aside`` runs slow work elsewhere."""

    def __init__(self, aside: Callable[[Callable[[], None]], None]) -> None:
        self._aside = aside
        self._ground = Ground()
        self.speech, self.guide = DriveSpeech(), RouteGuide(aside)
        self._moment: Moment | None = None
        self.slope_deg: float | None = None
        self._raised: tuple[Raised, tuple, object] | None = None
        self.solids: tuple | None = None  # buildings, rocks and vehicles, as they were last read
        self._none_since: float | None = None
        self._fed_at = -math.inf
        self._unknown_since: float | None = None
        self._was_known = self._said_unknown = False
        self._edge: tuple[Moment | None, Edge | None] = (None, None)
        self._edge_said = self._edge_seen = -math.inf

    def close(self) -> None:
        self.guide.switch_off()

    @property
    def pose(self) -> Pose | None:
        """Where the SRV was when it was last read."""
        return self._moment.pose if self._moment is not None else None

    def moment(self, now: float) -> Moment | None:
        """The last reading, or None when it is too old."""
        moment = self._moment
        return moment if moment is not None and now - moment.at <= FRESH_S else None

    def feed(self, pose: Pose | None, grids: Iterable[Grid], now: float) -> bool:
        """Take in one reading. True when all grids have to be read again."""
        before, self._fed_at = self._fed_at, now
        if pose is None:
            if self._none_since is None or now - before > FRESH_S:
                self._none_since = now
            return False
        self._none_since = None
        self.solids = pose.solids if pose.solids is not None else self.solids
        again = self._ground.take(pose, grids, self._aside)
        view = self._on_top(self._ground.view(), pose)
        here = view.field.height(view.x, view.z) if view is not None else None
        in_the_air = here is not None and view.to_grid.point(pose.position)[1] - here > IN_THE_AIR_M
        slope = slope_ahead(view) if view is not None else None
        if not in_the_air:
            self.slope_deg = slope
        self._moment = Moment(pose, now, view, in_the_air, slope is not None)
        return again

    def _on_top(self, view: GroundView | None, pose: Pose) -> GroundView | None:
        """The view with ramps and platforms as ground, while the SRV is on one. From below they are walls."""
        if view is None or not self.solids:
            return view
        if self._raised is None or self._raised[1] is not self.solids or self._raised[2] is not view.to_grid or self._raised[0].field is not view.field:
            self._raised = Raised(view.field, Walls(self.solids, view.to_grid)), self.solids, view.to_grid
        raised = self._raised[0]
        return replace(view, field=raised) if raised.carries(view.x, view.to_grid.point(pose.position)[1], view.z) else view

    @property
    def without_pose(self) -> bool:
        """Whether the last reading found no SRV."""
        return self._none_since is not None

    @property
    def over(self) -> bool:
        """Whether the pilot has left the SRV, or it was destroyed."""
        return self._none_since is not None and self._fed_at - self._none_since >= GONE_S

    def lines(self, gravity_g: float | None, now: float) -> list[tuple[str, int, str]]:
        """What is to be said now, as text, priority and key."""
        moment = self.moment(now)
        if moment is None:
            self._unknown_since = None
            return []
        rolls = abs(moment.pose.forward_ms) >= STANDING_MS
        return (self._edge_lines(moment, gravity_g, now) if rolls else []) + self._ground_lines(moment, rolls, now)

    def _edge_lines(self, moment: Moment, gravity_g: float | None, now: float) -> list[tuple[str, int, str]]:
        if self._edge[0] is not moment:
            found = edge_ahead(moment.view, gravity_g) if moment.view is not None and not moment.in_the_air else None
            self._edge = (moment, found)
        edge = self._edge[1]
        if edge is None:
            return []
        new, self._edge_seen = now - self._edge_seen >= NEW_EDGE_S, now
        if not new and now - self._edge_said < EDGE_AGAIN_S:
            return []
        self._edge_said = now
        return [(edge_line(edge), EDGE_PRIORITY, 'srv:edge')]

    def _ground_lines(self, moment: Moment, rolls: bool, now: float) -> list[tuple[str, int, str]]:
        if moment.in_the_air:
            return []
        if moment.known:
            self._was_known, self._unknown_since = True, None
            if self._said_unknown:
                self._said_unknown = False
                return [(pick('지형 확인됨', 'Ground known'), KNOWN_PRIORITY, 'srv:ground')]
            return []
        if self._unknown_since is None or not rolls:
            self._unknown_since = now
        if self._was_known and not self._said_unknown and now - self._unknown_since >= UNKNOWN_S:
            self._said_unknown = True
            return [(pick('지형 알 수 없음', 'Ground not known'), UNKNOWN_PRIORITY, 'srv:ground')]
        return []
