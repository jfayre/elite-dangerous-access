"""Where the SRV is and what the ground around it looks like, read from the game's memory. Read-only.

Found on 4.5.0.2 in the training "Advanced - Surface Recon Vehicles" on 27 December 2026.

- ``VehicleComponent`` exists only while an SRV is out. +0x920, +0x930 and +0x940 point to its right side, its roof and its nose, and +0x960 is the speed sideways, up and forward.
- ``TerrainSensors`` has an entry for the ship, the SRV and other ships. +0x12A0 is the place of the SRV and +0x12F0 the same place
  in the coordinates of the grids, where y points up. +0x1230, +0x1240 and +0x1250 are the x, y and z of the grids in the coordinates of
  +0x12A0, and +0x1260 is where their origin is there. That fitted all 839 readings of a drive but one, in the instant of a change. The game moves the origin of the grids every few
  hundred meters and builds them anew. +0x11A8 is the number of the fine grids and +0x11B0 leads to their table.
- An entry of the table has 0x60 bytes and at +0x50 the address of 81 by 81 points of the ground, 2 to 3 meters apart, three floats each.
- ``SineWaveScannerComponent`` is the wave scanner, which only our own SRV had. It tells ours from the SRVs of others.
"""
from __future__ import annotations

from array import array
import math
import struct
import time
from typing import Any

from elite_access.srv.ground import SAME_ORIGIN_M, Grid, Pose, Turn, Vec3
from native.component_lists import Row, entries, packet, pointer
from native.sensor_transforms import _finite_vec3, _read_batch_chunked

BUILD = 'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae'
KNOWN_SRV_PLACES_BY_BUILD: dict[str, dict[str, Any]] = {
    BUILD: {
        'vehicle': (0x6074110, 0xAA0), 'terrain': (0x6098180, 0x1650), 'scanner': (0x606FD90, 0x120),
        'right': 0x920, 'roof': 0x930, 'nose': 0x940, 'velocity': 0x960,  # in the vehicle; forward is the third number
        'turn': (0x1230, 0x1240, 0x1250), 'shift': 0x1260, 'position': 0x12A0, 'place': 0x12F0,  # in the terrain sensors
        'fine': (0x11A8, 0x11B0), 'grid_entry': (0x60, 0x50), 'grid_points': 81 * 81,
    },
}

LARGEST_READ = 65536
MOST_GRIDS = 256  # the copies had 49
GRIDS_AT_ONCE = 3  # our own choice, so that all 49 are read within three seconds
AHEAD_M = 30.0  # our own choice: the ground around this point is read first
DRIVING_S = 2.0  # our own choice
STILL_THERE_M = 30.0  # our own choice. No SRV drives this far between two reads of its place


class SrvReader:
    """Reads the pose with every call and a few grids at a time, so that nothing else has to wait for long."""

    def __init__(self) -> None:
        self.invalidate()

    def invalidate(self) -> None:
        self._row: Row | None = None  # the terrain sensors of the SRV
        self._last: tuple[Pose, float] | None = None
        self.read_again()

    def read_again(self) -> None:
        """Forget which grids were read."""
        self._read: dict[int, bytes] = {}  # the first and the last point of each grid, by its address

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
        begin, stop = known['turn'][0], known['place'] + 12
        standing = session.read(terrain[1] + begin, stop - begin, *terrain[3:])
        right, roof, nose, velocity = (struct.unpack_from('<3f', moving, known[k] - start) for k in ('right', 'roof', 'nose', 'velocity'))
        rows = tuple(struct.unpack_from('<3f', standing, at - begin) for at in known['turn'])
        shift, position, place = (struct.unpack_from('<3f', standing, known[k] - begin) for k in ('shift', 'position', 'place'))
        if not (all(_finite_vec3(v) for v in (velocity, shift, position, place)) and all(map(_is_direction, (right, roof, nose, *rows)))):
            return None
        turn = Turn(rows, tuple(-sum(a * b for a, b in zip(row, shift)) for row in rows))
        fits = math.dist(turn.point(position), place) <= SAME_ORIGIN_M
        self._row = terrain
        return Pose(entity=vehicle[0], position=position, right=right, roof=roof, nose=nose, up=rows[1], forward_ms=velocity[2], place=place,
                    turn=turn if fits else None)

    def next_grid(self, session: Any, build_id: str | None, pose: Pose | None) -> Grid | None:
        """The nearest grid to the ground ahead that is new since the last call. None when there is none."""
        known, row = KNOWN_SRV_PLACES_BY_BUILD.get(build_id or ''), self._row
        if known is None or pose is None or row is None or row[0] != pose.entity:
            return None
        found = packet(session, lambda: self._grid(session, known, row, pose))
        if found is None:
            return None
        grid, ends = found
        self._read[grid.address] = ends
        return grid

    def next_grids(self, session: Any, build_id: str | None, pose: Pose | None) -> tuple[Grid, ...]:
        """A few new grids. Three of them took 6 milliseconds in the game."""
        grids: list[Grid] = []
        while len(grids) < GRIDS_AT_ONCE and (grid := self.next_grid(session, build_id, pose)) is not None:
            grids.append(grid)
        return tuple(grids)

    def _grid(self, session: Any, known: dict[str, Any], row: Row, pose: Pose) -> tuple[Grid, bytes] | None:
        at, owner = row[1], row[3:]
        number, table_at = known['fine']
        place = struct.unpack('<3f', session.read(at + known['place'], 12, *owner))
        if not _finite_vec3(place) or math.dist(place, pose.place) > STILL_THERE_M:
            return None  # the origin has moved since the pose was read
        head = session.read(at + number, table_at + 8 - number, *owner)
        count, table = struct.unpack_from('<Q', head)[0], pointer(head, table_at - number)
        if not 0 < count <= MOST_GRIDS or not table:
            return None
        each, points_at = known['grid_entry']
        size = known['grid_points'] * 12
        raw = session.read(table, count * each, at + table_at, table, count * each)
        grids = [(pointer(raw, i * each + points_at), table + i * each + points_at) for i in range(count)]
        grids = [g for g in grids if g[0]]
        points = _read_batch_chunked(session, [(p + off, 12, slot, p, size) for p, slot in grids for off in (0, size - 12)])
        new = []
        for i, (address, slot) in enumerate(grids):
            ends = points[2 * i] + points[2 * i + 1]
            if self._read.get(address) != ends:
                new.append((address, slot, ends))
        self._read = {address: self._read[address] for address, _slot in grids if address in self._read}
        if not new:
            return None
        x, z = self._ahead(pose)
        address, slot, ends = min(new, key=lambda g: _far(g[2], x, z))
        data = b''.join(session.read(address + off, min(LARGEST_READ, size - off), slot, address, size) for off in range(0, size, LARGEST_READ))
        numbers = array('f')
        numbers.frombytes(data)
        return Grid(address, numbers, len(new) - 1), ends

    def _ahead(self, pose: Pose) -> tuple[float, float]:
        nose: Vec3 = pose.turn.direction(pose.nose) if pose.turn is not None else (0.0, 0.0, 0.0)
        return pose.place[0] + AHEAD_M * nose[0], pose.place[2] + AHEAD_M * nose[2]


def _is_direction(v: Vec3) -> bool:
    return 0.98 < math.hypot(*v) < 1.02


def _far(ends: bytes, x: float, z: float) -> float:
    """How far a grid is from a point, by its two outer corners. It is least for a grid that has the point between them."""
    ax, _ay, az, bx, _by, bz = struct.unpack('<6f', ends)
    far = math.hypot(ax - x, az - z) + math.hypot(bx - x, bz - z) - math.hypot(ax - bx, az - bz)
    return far if math.isfinite(far) else math.inf
