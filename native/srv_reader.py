"""Where the SRV is and which way it points, read from the game's memory. Read-only. The ground around it is in ``ground_reader``.

Found on 4.5.0.2 in the training "Advanced - Surface Recon Vehicles" on 27 December 2026.

- ``VehicleComponent`` exists only while an SRV is out. +0x920, +0x930 and +0x940 point to its right side, its roof and its nose, and +0x960 is the speed sideways, up and forward.
- ``SineWaveScannerComponent`` is the wave scanner, which only our own SRV had. It tells ours from the SRVs of others.
"""
from __future__ import annotations

import struct
import time
from typing import Any

from elite_access.ground_map import Pose, Vec3
from native.component_lists import entries, packet
from native.ground_reader import BUILD, KNOWN_GROUND_PLACES_BY_BUILD, GridReader, is_direction, read_stand
from native.sensor_transforms import _finite_vec3

KNOWN_SRV_PLACES_BY_BUILD: dict[str, dict[str, Any]] = {
    BUILD: {
        **KNOWN_GROUND_PLACES_BY_BUILD[BUILD], 'vehicle': (0x6074110, 0xAA0), 'scanner': (0x606FD90, 0x120),
        'right': 0x920, 'roof': 0x930, 'nose': 0x940, 'velocity': 0x960,  # in the vehicle; forward is the third number
    },
}

DRIVING_S = 2.0  # our own choice


class SrvReader(GridReader):
    """Reads the pose with every call."""

    def invalidate(self) -> None:
        super().invalidate()
        self._last: tuple[Pose, float] | None = None

    def read_pose(self, session: Any, build_id: str | None) -> Pose | None:
        """None without an SRV of our own."""
        known = KNOWN_SRV_PLACES_BY_BUILD.get(build_id or '')
        self._row = None
        pose = packet(session, lambda: self._pose(session, known)) if known is not None else None
        if pose is not None:  # one failed reading does not end the drive
            self._last = (pose, time.monotonic())
        return pose

    def driver_nose(self) -> Vec3 | None:
        """Which way the SRV pointed a moment ago, or None while nobody drives one."""
        return self._last[0].nose if self._last is not None and time.monotonic() - self._last[1] <= DRIVING_S else None

    def _pose(self, session: Any, known: dict[str, Any]) -> Pose | None:
        vehicles = entries(session, known['vehicle'])
        if len(vehicles) > 1:
            ours = {row[0] for row in entries(session, known['scanner'])}
            vehicles = [row for row in vehicles if row[0] in ours]
        if len(vehicles) != 1:
            return None
        vehicle = vehicles[0]
        terrain = next((row for row in entries(session, known['terrain']) if row[0] == vehicle[0]), None)
        if terrain is None:
            return None
        start, end = known['right'], known['velocity'] + 12
        moving = session.read(vehicle[1] + start, end - start, *vehicle[3:])
        stand = read_stand(session, terrain, known)
        right, roof, nose, velocity = (struct.unpack_from('<3f', moving, known[k] - start) for k in ('right', 'roof', 'nose', 'velocity'))
        if stand is None or not _finite_vec3(velocity) or not all(map(is_direction, (right, roof, nose))):
            return None
        self._row = terrain
        return Pose(entity=vehicle[0], position=stand.position, right=right, roof=roof, nose=nose, up=stand.up, forward_ms=velocity[2],
                    place=stand.place, turn=stand.turn)
