"""The parts of a settlement that a driver goes to, read from the game's memory. Read-only.

Found on 4.5.0.2 in copies of the settlement of the SRV training, 27 December 2026.

- ``StaticLocationComponent`` holds the place of each part at +0x1D0, in the coordinates of the SRV's position.
- ``ItemHolder`` leads to its symbol, such as "poi_datalink", and ``TargetData`` to the key of its name where the game has one.
- ``KinematicRig`` +0x1A8 leads to the world of solid things. Its +0xF8 is a list with 0x20 bytes for each, starting with the address of a
  body. The list keeps places of things that are gone, and the copies used up to 583 of its places. A body belongs to the part whose entity
  plus 8 is at its +0x30, and its box is at +0x40 and +0x50, along the axes of the game. Rocks and the ground have bodies in it too.
- ``StateDrivenDestroyableObject`` +0x480 went from 0 to 1 when a turret was shot. The turret kept its place, and the scanner dropped it.
  The other turret and the generator had 0 in all six copies.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import struct
from typing import Any

from native.component_lists import entries, follow, letters, packet, pointer, read_each, text_key
from native.sensor_transforms import _finite_vec3, _read_batch_chunked

Vec3 = tuple[float, float, float]

KNOWN_SETTLEMENT_PLACES_BY_BUILD: dict[str, dict[str, Any]] = {
    'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae': {
        'places': (0x60A70F0, 0x200), 'place_at': 0x1D0,
        'names': (0x6098F20, 0x320), 'symbols': (0x603F910, 0x88),
        'states': (0x602D200, 0x4B0), 'wrecked_at': 0x480,
        'rigs': (0x608B8D0, 0x4A0), 'world_at': 0x1A8, 'world_type': 0x532D560,
        'bodies_at': 0xF8, 'body_entry': 0x20, 'most_bodies': 1024,
        'body_type': 0x5180B40, 'body_owner': 0x30, 'body_box': (0x40, 0x50),
    },
}
PARTS_EVERY_S = 5.0  # our own choice of how often the parts are read
_AT_ONCE = 64  # bodies in one packet, so that one that is gone spoils only these

TERMINAL, STRUCTURE, BUILDING = 'terminal', 'structure', 'building'
# What a symbol starts with, the kind, and which structure it is. Longer ones stand before the ones they begin with.
_KINDS = (
    ('poi_datalink', TERMINAL, None), ('poi_generatorshield', STRUCTURE, 'shield'), ('poi_generator', STRUCTURE, 'generator'),
    ('poi_smallhatch', STRUCTURE, 'hatch'), ('poi_canister', STRUCTURE, 'canister'), ('poi_turret', STRUCTURE, 'turret'), ('pb_gen_cargosilos', STRUCTURE, 'silos'),
    ('pb_gen_crategroup', STRUCTURE, 'crates'), ('pb_gen_building', BUILDING, None),
)


@dataclass(frozen=True)
class Part:
    entity: int
    kind: str
    model: str | None  # which structure it is
    name_key: str | None
    low: Vec3  # the corners of its box. Only buildings have one, for the others it is the middle
    high: Vec3
    middle: Vec3


def kind_of(symbol: str, name_key: str | None) -> tuple[str, str | None] | None:
    """The kind of a part and which structure it is. None for lamps, ramps, pipes and decoration."""
    symbol = symbol.casefold()
    for start, kind, model in _KINDS:
        if symbol.startswith(start):
            return kind, model
    if symbol.startswith('poi_') and 'terminal' in symbol:
        return TERMINAL, None
    return (STRUCTURE, None) if name_key else None


def read_parts(session: Any, build_id: str | None, before: tuple[Part, ...] = ()) -> tuple[Part, ...] | None:
    """All parts worth going to, without those that were shot. ``before`` are those of the last time, whose boxes still hold unless they have moved."""
    known = KNOWN_SETTLEMENT_PLACES_BY_BUILD.get(build_id or '')
    if known is None:
        return None

    def lists() -> tuple[dict[int, Vec3], list, list]:
        rows = entries(session, known['places'])
        found = _read_batch_chunked(session, [(r[1] + known['place_at'], 12, *r[3:]) for r in rows])
        at = {r[0]: struct.unpack('<3f', raw) for r, raw in zip(rows, found)}
        states = [r for r in entries(session, known['states']) if r[0] in at]
        wrecks = _read_batch_chunked(session, [(r[1] + known['wrecked_at'], 4, *r[3:]) for r in states])
        gone = {r[0] for r, raw in zip(states, wrecks) if any(raw)}
        at = {e: p for e, p in at.items() if _finite_vec3(p) and e not in gone}
        return at, *([r for r in entries(session, known[name]) if r[0] in at] for name in ('symbols', 'names'))

    def symbol(row: Any) -> str:
        thing = follow(session, row, 0x70)
        return letters(session, thing + 8, pointer(session.read(thing + 8, 8, row[1] + 0x70, thing, 0x10))) if thing else ''
    read = packet(session, lists)
    if read is None:
        return None
    places, symbol_rows, name_rows = read
    symbols, keys = read_each(session, symbol_rows, symbol), read_each(session, name_rows, lambda row: text_key(session, row, 0x270))
    parts = []
    for entity, middle in places.items():
        kind = kind_of(symbols.get(entity, ''), keys.get(entity))
        if kind is not None:
            parts.append(Part(entity, *kind, keys.get(entity), middle, middle, middle))
    return _with_boxes(session, known, parts, {p.entity: p for p in before if p.low != p.high})


def _with_boxes(session: Any, known: dict[str, Any], parts: list[Part], before: dict[int, Part]) -> tuple[Part, ...]:
    """The same parts, and the buildings with their boxes."""
    out, new = [], set()
    for part in parts:
        old = before.get(part.entity)
        if old is not None and math.dist(old.middle, part.middle) < 0.5:
            part = replace(part, low=old.low, high=old.high)
        elif part.kind == BUILDING:
            new.add(part.entity)
        out.append(part)
    boxes = _boxes(session, known, new) if new else {}
    return tuple(replace(p, low=boxes[p.entity][0], high=boxes[p.entity][1]) if p.entity in boxes else p for p in out)


def _boxes(session: Any, known: dict[str, Any], wanted: set[int]) -> dict[int, tuple[Vec3, Vec3]]:
    def bodies() -> tuple[int, bytes] | None:
        rig = next((r for r in entries(session, known['rigs']) if r[0] in wanted), None)
        world = follow(session, rig, known['world_at']) if rig is not None else 0
        if not world:
            return None
        head = session.read(world, known['bodies_at'] + 8, rig[1] + known['world_at'], world, known['bodies_at'] + 8)
        at = pointer(head, known['bodies_at'])
        if pointer(head) != session.module_base + known['world_type'] or not at:
            return None
        size = known['body_entry'] * known['most_bodies']
        return at, session.read(at, size, world + known['bodies_at'], at, size)
    found = packet(session, bodies)
    if found is None:
        return {}
    start, raw = found
    each, (low_at, high_at) = known['body_entry'], known['body_box']
    links = [(pointer(raw, i), start + i) for i in range(0, len(raw), each)]
    links = [link for link in links if link[0]]
    out: dict[int, tuple[Vec3, Vec3]] = {}
    for i in range(0, len(links), _AT_ONCE):
        some = links[i:i + _AT_ONCE]
        for body in packet(session, lambda some=some: _read_batch_chunked(session, [(b, high_at + 12, slot, b, high_at + 12) for b, slot in some])) or ():
            owner = pointer(body, known['body_owner']) - 8
            low, high = struct.unpack_from('<3f', body, low_at), struct.unpack_from('<3f', body, high_at)
            if owner in wanted and pointer(body) == session.module_base + known['body_type'] and _finite_vec3(low) and _finite_vec3(high):
                old = out.get(owner, (low, high))
                out[owner] = tuple(map(min, old[0], low)), tuple(map(max, old[1], high))
    return out
