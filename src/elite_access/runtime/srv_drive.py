"""Driving an SRV: joins the ground, the beacon and the object list, and speaks (agreed with the owner, 2026-12-27).

The provider's thread reads the SRV several times a second and tells the beacon at once. Speech comes from the worker's own thread.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from ..i18n import t
from ..srv.bearing import level_bearing
from ..srv.drive import Drive
from ..srv.steer_sound import DriveCue
from ..srv.terrain import STANDING_MS
from ..ui import UIProvider
from .object_tracking import tracked_name

REACHED_M, LEFT_AGAIN_M = 20.0, 40.0  # agreed with the owner
BEACON_FRESH_S = 2.5
LOG_EVERY_S = 1.0


class SrvDriveMixin:
    """Belongs to the worker."""

    _srv_lock = threading.RLock()  # so that no late cue reaches the beacon after the drive has ended, which would keep it silent in flight
    _srv_monitor_active = False
    _srv_drive: Drive | None = None  # exists from the start of a drive until the pilot is somewhere else
    _srv_arrived: tuple | None = None  # the object that was reached, while the beacon rests there
    _srv_gravity: tuple[float, int | None] | None = None  # with the number of the planet it was read at
    _srv_logged = 0.0

    def _sync_srv_monitoring(self, *, vehicle_ctx: str | None, open_screen: bool) -> None:
        """Read the SRV while the pilot drives. ``open_screen`` is a panel, a map or the mod's own dashboard."""
        if not isinstance(self.provider, UIProvider):
            return
        want = vehicle_ctx == 'srv' and not open_screen
        if want and self._srv_drive is None:
            self._srv_drive = Drive(self._drive_aside)
        if want != self._srv_monitor_active:
            self._srv_monitor_active = want
            self.provider.set_srv_monitoring(want, callback=self._on_srv_sample if want else None)
        if vehicle_ctx not in ('srv', None):  # None is a moment in which nobody knows
            self._end_srv_drive()

    def _end_srv_drive(self) -> None:
        with self._srv_lock:
            if self._srv_drive is not None:
                self._srv_drive = self._srv_arrived = None
                self._cue_driver(None)

    @staticmethod
    def _drive_aside(work: Callable[[], None]) -> None:
        threading.Thread(target=work, name='elite-srv-ground', daemon=True).start()

    def _on_srv_sample(self, pose: Any, grids: tuple) -> bool:
        """Runs on the provider's thread. True when all grids have to be read again."""
        drive = self._srv_drive
        if drive is None:
            return False
        again = drive.feed(pose, grids, time.monotonic())
        with self._srv_lock:
            if drive.over and drive.pose is not None and self._srv_drive is drive:
                self._srv_drive, self._srv_arrived = Drive(self._drive_aside), None
        self._point_drive_beacon()
        return again

    # --- the beacon -------------------------------------------------------------------------------------------

    def _beacon_is_driven(self) -> bool:
        """Whether the sounds for driving have taken over from those for flying. Safe on every thread."""
        drive = self._srv_drive
        return drive is not None and drive.pose is not None

    def _cue_driver(self, cue: DriveCue | None) -> None:
        tell = getattr(getattr(self, 'spatial_beacon', None), 'set_drive_cue', None)
        if callable(tell):
            tell(cue)

    def _point_drive_beacon(self) -> None:
        """Tell the beacon where the destination is for a driver. Safe on every thread."""
        with self._srv_lock:
            drive = self._srv_drive
            if drive is not None:
                self._cue_driver(self._drive_cue(drive, time.monotonic()))

    def _drive_cue(self, drive: Drive, now: float) -> DriveCue | None:
        moment, compass = drive.moment(now), self._driver_reading(now)
        if moment is None or compass is None:
            return None
        if self._srv_arrived is not None and self._picked(compass)[0] in (self._srv_arrived, None):
            return None
        side_only = bool(getattr(compass, 'side_only', False))
        azimuth = compass.azimuth_deg if compass.source == 'location_pointer' else level_bearing(compass.vector, moment.pose)
        if azimuth is None:
            azimuth = compass.azimuth_deg
        return DriveCue(azimuth, drive.slope_deg, abs(moment.pose.forward_ms) >= STANDING_MS, side_only)

    def _driver_reading(self, now: float) -> Any:
        """What the beacon is on, or None when it is on nothing."""
        reading, compass = getattr(self, '_latest_scoop_reference', None), getattr(self, '_latest_raw_compass_snap', None)
        if reading is None or now - reading[1] > BEACON_FRESH_S or compass is None or not compass.active:
            return None
        return compass

    def _picked(self, compass: Any) -> tuple[tuple | None, Any]:
        """The key of the object the beacon is on, and the object. The key is None while the scanner does not say."""
        if compass.source not in ('tracked', 'radar_target'):
            return ('elsewhere',), None  # a whole settlement or the arrow of the training
        objects, tracked = self._objects_around() or (), getattr(self, '_tracked_object', None)
        if compass.source == 'tracked':
            key = tracked.key if tracked is not None else None
        else:
            key = self._game_target(objects)
        return key, next((o for o in objects if o.key == key), None)

    # --- speech -----------------------------------------------------------------------------------------------

    def _gravity_here(self) -> float | None:
        """The gravity that the orbital display last showed for this planet. None is taken as 1 G."""
        gravity, planet = self._srv_gravity or (None, None)
        return gravity if planet == getattr(self, '_planet_here_id', None) else None

    def _poll_srv_drive(self) -> None:
        drive, now = self._srv_drive, time.monotonic()
        if drive is None or self.engine is None:
            return
        moment = drive.moment(now)
        said = drive.lines(self._gravity_here(), now)
        if moment is not None:
            said += self._arrival_lines(now)
        for text, priority, key in said:
            self.deliver([self.engine.make_message(text, priority, key, scope='status')])
            self.record('system', 'srv_line', {'text': text})
        if moment is not None and now - self._srv_logged >= LOG_EVERY_S:
            self._srv_logged = now
            cue = self._drive_cue(drive, now)
            self.record('system', 'srv_state', {
                'speed': round(moment.pose.forward_ms, 1), 'slope': None if drive.slope_deg is None else round(drive.slope_deg),
                'in_the_air': moment.in_the_air, 'ground': moment.known, 'azimuth': None if cue is None else round(cue.azimuth_deg)})

    def _arrival_lines(self, now: float) -> list[tuple[str, int, str]]:
        compass = self._driver_reading(now)
        if compass is None:
            return []
        key, found = self._picked(compass)
        if key is not None and key != self._srv_arrived:
            self._srv_arrived = None
        if found is None:
            return []
        if self._srv_arrived is not None:
            if found.distance_m > LEFT_AGAIN_M:
                self._srv_arrived = None
        elif found.distance_m <= REACHED_M:
            self._srv_arrived = key
            name = tracked_name(self._as_the_pilot_knows_them((found,))[0])
            self._point_drive_beacon()
            return [(t('{name} 도착', 'Reached {name}', name=name), 60, 'srv:reached')]
        self._point_drive_beacon()
        return []
