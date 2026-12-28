"""Leading the driver along a planned route: when to plan, what to say, and where the beacon points.

The route stays in the coordinates of the ground it was planned on. The position of the SRV never jumps, and the turn of that ground
leads from one to the other, so nothing has to be planned again when the game moves the origin of the ground.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import threading
from typing import Callable

from ..i18n import pick, t
from ..ground_map import GroundView, Pose, Turn, Vec3
from .route import AIM_M, Route, RouteFollower, plan_route

# These numbers are our own choices, except for the 15 meters, which were agreed with the owner.
OFF_M = 15.0
GOES_ON_M = 60.0  # this near to the end of an unfinished route, the next piece is planned
MOVED_M = 40.0  # a goal that has moved this far needs a new plan
PLAN_AGAIN_S = 4.0
SLOW_S = 1.0  # without a result for this long, the driver hears that there is something going on


@dataclass(frozen=True)
class Goal:
    key: tuple
    position: Vec3  # in the coordinates of the SRV's position


@dataclass(frozen=True)
class _Plan:
    route: Route | None
    turn: Turn
    goal: Goal


def route_line(route: Route) -> str:
    far = f'{10 * round(route.length_m / 10.0):,}'
    if route.complete:
        return t('경로, {far}미터', 'Route, {far} meters', far=far)
    return t('경로, {far}미터, 이후 알 수 없음', 'Route, {far} meters, then not known', far=far)


def no_route_line() -> str:
    return pick('경로를 찾을 수 없음', 'No route found')


class RouteGuide:
    """``aside`` runs the planning on another thread. ``azimuth`` may be asked from any thread."""

    def __init__(self, aside: Callable[[Callable[[], None]], None]) -> None:
        self._aside, self._lock = aside, threading.RLock()
        self.on = False
        self._forget()

    def _forget(self) -> None:
        self._stop: threading.Event | None = None  # of the planning that is under way
        self._result: tuple[threading.Event, _Plan] | None = None
        self._plan: _Plan | None = None
        self._follower: RouteFollower | None = None
        self._asked_at = -math.inf
        self._waits_since: float | None = None
        self._quiet = False

    def switch_on(self, goal: Goal, view: GroundView, gravity_g: float | None, now: float, *, quiet: bool = False) -> None:
        """``quiet`` leaves out the line about the first plan, but not that there is no way."""
        with self._lock:
            self.switch_off()
            self.on, self._quiet = True, quiet
            self._waits_since = None if quiet else now
            self._start(goal, view, gravity_g, now)

    def switch_off(self) -> None:
        with self._lock:
            if self._stop is not None:
                self._stop.set()
            self.on = False
            self._forget()

    def _start(self, goal: Goal, view: GroundView, gravity_g: float | None, now: float) -> None:
        if self._stop is not None:
            self._stop.set()
        stop = self._stop = threading.Event()
        self._asked_at = now
        x, _y, z = view.to_grid.point(goal.position)

        def plan() -> None:
            route = plan_route(view.field, (view.x, view.z), (x, z), gravity_g, stop)
            if not stop.is_set():
                self._result = (stop, _Plan(route, view.to_grid, goal))
        self._aside(plan)

    def update(self, goal: Goal | None, view: GroundView | None, pose: Pose, gravity_g: float | None, now: float) -> list[str]:
        """Take in a finished plan and ask for a new one when it is time. What is to be said comes back."""
        with self._lock:
            if not self.on:
                return []
            said = self._take()
            if self._waits_since is not None and now - self._waits_since >= SLOW_S and self._stop is not None:
                self._waits_since = None
                said.append(pick('계획 중', 'Planning'))
            if self.on and self._stop is None and goal is not None and view is not None and now - self._asked_at >= PLAN_AGAIN_S and self._is_old(goal, pose):
                self._start(goal, view, gravity_g, now)
            return said

    def _take(self) -> list[str]:
        if self._result is None or self._result[0] is not self._stop:
            return []
        (_stop, plan), before = self._result, self._plan
        self._result = self._stop = self._waits_since = None
        if plan.route is None:
            self.on = False
            self._forget()
            return [no_route_line()]
        self._plan, self._follower = plan, RouteFollower(plan.route)
        return [route_line(plan.route)] if before is None and not self._quiet else []

    def _is_old(self, goal: Goal, pose: Pose) -> bool:
        if self._plan is None or self._follower is None:
            return True
        x, _y, z = self._plan.turn.point(pose.position)
        if self._follower.off_by(x, z) > OFF_M or math.dist(goal.position, self._plan.goal.position) > MOVED_M:
            return True
        return not self._plan.route.complete and self._follower.left_m(x, z) < GOES_ON_M

    def azimuth(self, pose: Pose) -> float | None:
        """How far to the side the route leads, right above 0. None without a route, and on its last meters, where the goal itself is near."""
        with self._lock:
            if self._plan is None or self._follower is None:
                return None
            x, _y, z = self._plan.turn.point(pose.position)
            if self._follower.left_m(x, z) < AIM_M:
                return None
            to_x, to_z = self._follower.aim(x, z)
            nose_x, _up, nose_z = self._plan.turn.direction(pose.nose)
            ahead, right = (to_x - x) * nose_x + (to_z - z) * nose_z, (to_x - x) * nose_z - (to_z - z) * nose_x
            return math.degrees(math.atan2(right, ahead)) if math.hypot(ahead, right) > 1e-3 else None
