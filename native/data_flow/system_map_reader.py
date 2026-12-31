"""Everything on the open System Map, the pointer, the place under it, and where the ship's route ends.

Worked out on build ``b1e9c86c`` on 2026-12-30 in Owaha and AY Indi. ``SystemMap`` +0x218 leads to the top of a tree of places. In a place:

- +0x10: the game's description of a star, planet, moon, belt or station, with the kind at +0x20 and the name at +0x28.
- +0x40, +0x48: how many places belong to it, and the list of them. +0x60, +0x68: the same for what stands on the ground.
- +0xB0, +0xB8: where it is on the map, across and down, in the units of the pointer.
- +0x140: the system's number with the body's number from bit 55 on. +0x1F8: how many carriers a group has.
- +0x1D0: the drawn model, whose name is at +0x48. It tells a port from a settlement.

Carriers, installations and the ground have no name in the tree. ``SystemMapObjectStore`` +0x230 leads to what the game knows about the
shown system. +0x1C8 there is a number of groups and +0x1D0 their list. A group has at +0xC0 the first of its ports, settlements and
carriers, which hang together as a binary tree: +0x0 and +0x8 lead to the next ones, +0x30 is the name, +0xE8 the number of the planet,
+0x1F0 the kind of port and +0x238 what it stands on.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
import math
import struct
import time
from typing import Any

from native.component_lists import packet, pointer
from native.sensor_transforms import _read_batch_chunked as read_all
from native.ui_root import CobraComponentPoolSpec, CobraPoolRegistry

from .models import MapPlace, SystemMapSnapshot

_BUILD = 'b1e9c86ca6c3d7ea693cc86972562cedd6251702b19d1e1565b37108378ae8ae'
KNOWN_SYSTEM_MAP_POOLS_BY_BUILD: dict[str, tuple[CobraComponentPoolSpec, ...]] = {
    _BUILD: (
        CobraComponentPoolSpec('SystemMap', 0x6026970, vtable_rva=0x55E8ED0),
        CobraComponentPoolSpec('SystemMapCamera', 0x6026880, vtable_rva=0x55E79A0),
        CobraComponentPoolSpec('SystemMapUIComponent', 0x60A2B90, vtable_rva=0x55E7D68),
        CobraComponentPoolSpec('SystemMapObjectStore', 0x60A2F80, vtable_rva=0x55EC3B0),
        # Written out, because the tool for a new version carries over only what stands in the table.
        CobraComponentPoolSpec('PlayerRouteManager', 0x605BA70, vtable_rva=0x5350588),
        CobraComponentPoolSpec('StellarForgeLiveManager', 0x60A71E0, vtable_rva=0x55F6178),
    ),
}
KNOWN_MAP_PLACE_TYPES_BY_BUILD: dict[str, dict[str, int]] = {
    _BUILD: {
        'star': 0x55EA868, 'centre': 0x55E9968, 'planet': 0x55EA658, 'belt': 0x55E94B0, 'station': 0x55EAA78, 'installation': 0x55E9E30,
        'carrier': 0x55EA248, 'carriers': 0x55EA450, 'ground': 0x55EAC80,
    },
}
ON_THE_GROUND = {'Port_Miniature': 'port', 'SurfaceOutpost_Miniature': 'outpost', 'SurfaceOutpostOdyssey_Miniature': 'settlement'}
MOST_PLACES, MOST_GROUPS, MOST_RECORDS = 600, 100, 600  # our own choice, far above what was seen. AY Indi had 57 records
TREE_EVERY_S = 1.0  # our own choice: how long the tree is kept while only the pointer moves
ATTEMPTS = 3
_NODE, _RECORD, _MOST_LETTERS = 0x200, 0x240, 200
SURE = ('installation', 'carrier', 'squadron')  # the pointer goes to these themselves, so their names have to be certain


def _q(raw: bytes, at: int) -> int:
    return struct.unpack_from('<Q', raw, at)[0]


def _texts(session: Any, slots: dict[Any, tuple[int, int]]) -> dict[Any, str]:
    """The texts behind some pointers. A slot is where the pointer stands, with the pointer. The length comes first, the letters at +0x14."""
    wanted = [(key, slot, at) for key, (slot, at) in slots.items() if at]
    heads = read_all(session, [(at, 0x14, slot, at, 0x14) for _key, slot, at in wanted])
    long = [(key, slot, at, _q(head, 0)) for (key, slot, at), head in zip(wanted, heads) if 0 < _q(head, 0) <= _MOST_LETTERS]
    letters = read_all(session, [(at + 0x14, size, slot, at, 0x14 + size) for _key, slot, at, size in long])
    return {key: raw.decode('utf-8', 'replace').strip('\0') for (key, *_rest), raw in zip(long, letters)}


def _system_name(top: MapPlace) -> str:
    """The common centre of several stars is called like the system with their letters behind it, such as "AY Indi AB"."""
    name, _, letters = (top.name or '').rpartition(' ')
    return name if top.kind == 'centre' and name and letters.isalpha() and letters.isupper() else top.name or ''


class NativeSystemMapReader:
    def __init__(self) -> None:
        self._registry = CobraPoolRegistry(KNOWN_SYSTEM_MAP_POOLS_BY_BUILD)
        self._kept: tuple[int, float, SystemMapSnapshot] | None = None  # the top of the tree, when it was read, and the reading
        self._names_kept: tuple[Any, dict[tuple[int, str], list[str]]] | None = None  # which list the names are from, and the names

    def invalidate(self) -> None:
        self._registry.invalidate()
        self._kept = self._names_kept = None

    def read(self, session: Any, game: dict[str, Any] | None) -> SystemMapSnapshot | None:
        """None when the map is closed or still loading, or when anything moved while it was read."""
        build = str(getattr(session, 'build_id', '') or (game or {}).get('build_id') or '') if session is not None else ''
        if build not in KNOWN_SYSTEM_MAP_POOLS_BY_BUILD:
            return None
        for attempt in range(ATTEMPTS):  # the pointer may move in the middle of a reading
            # The last try goes without the names, because one address that can't be read spoils the whole reading.
            with_names = attempt < ATTEMPTS - 1
            found = packet(session, lambda: self._read(session, {**(game or {}), 'build_id': build}, build, with_names))
            if found is not None:
                self._kept = found
                return found[2] if found[2].top is not None or found[2].loading else None
            self._names_kept = None
        self._kept = None
        return None

    def _anchor(self, session: Any, name: str, at: int, offset: int, build: str) -> tuple[int, int, int]:
        """Owner slot, block and length that allow a read up to ``offset`` in a component."""
        spec = next(s for s in KNOWN_SYSTEM_MAP_POOLS_BY_BUILD[build] if s.name == name)
        cached = self._registry._slot_cache.get(name)
        slab = cached[0] if cached is not None else at - spec.instance_offset
        return session.module_base + spec.pool_rva + spec.slab_offset, slab, at - slab + offset

    def _read(self, session: Any, game: dict[str, Any], build: str, with_names: bool) -> tuple[int, float, SystemMapSnapshot] | None:
        """The top of the tree, when the tree was read, and the reading, which has no top while the map is closed. None to try again."""
        closed = 0, 0.0, SystemMapSnapshot(captured_mono=time.monotonic(), system=0, name='', top=None, pointer=(0.0, 0.0))
        # Alone first, because it is asked for all the time while the Galaxy Map is open.
        if not self._registry.resolve_active_components(session, game, names=('SystemMap',)):
            return closed
        parts = self._registry.resolve_active_components(session, game)
        if not {'SystemMap', 'SystemMapCamera', 'SystemMapUIComponent'} <= parts.keys():
            return closed

        def field(name: str, offset: int, size: int = 8) -> bytes:
            at = parts[name]
            return session.read(at + offset, size, *self._anchor(session, name, at, offset + size, build))

        top = pointer(field('SystemMap', 0x218))
        if not top:
            return 0, 0.0, replace(closed[2], loading=True)
        across, _, down = struct.unpack('<3f', field('SystemMapCamera', 0x110, 12))
        if not (math.isfinite(across) and math.isfinite(down)):
            return None
        now = {'captured_mono': time.monotonic(), 'pointer': (across, down), 'under': pointer(field('SystemMapUIComponent', 0x4B8)),
               'destination': _q(field('PlayerRouteManager', 0x1C0), 0) if 'PlayerRouteManager' in parts else 0,
               'ship_system': self._ship_system(session, parts['StellarForgeLiveManager'], field('StellarForgeLiveManager', 0x5D0))
               if 'StellarForgeLiveManager' in parts else 0}
        kept = self._kept
        if kept is not None and kept[0] == top and now['captured_mono'] - kept[1] < TREE_EVERY_S:
            return top, kept[1], replace(kept[2], **now)
        nodes, below, ground, cut = self._tree(session, parts['SystemMap'] + 0x218, top)
        places = self._places(session, session.module_base, build, nodes, below, ground)
        if with_names and 'SystemMapObjectStore' in parts:
            names = self._names(session, parts['SystemMapObjectStore'] + 0x230, pointer(field('SystemMapObjectStore', 0x230)))
            self._name(places, names)
        tree = self._assemble(top, None, places, below, ground)
        if len(tree) != 1:
            return closed
        tree = kept[2].top if kept is not None and kept[2].top == tree[0] else tree[0]  # the same object while nothing changed
        return top, now['captured_mono'], SystemMapSnapshot(system=tree.number & (1 << 55) - 1, name=_system_name(tree), top=tree, cut=cut, **now)

    @staticmethod
    def _ship_system(session: Any, manager: int, raw: bytes) -> int:
        model = pointer(raw)
        return _q(session.read(model + 0x258, 8, manager + 0x5D0, model, 0x260), 0) if model else 0

    def _tree(self, session: Any, slot: int, top: int) -> tuple[dict[int, bytes], dict[int, list[int]], dict[int, list[int]], bool]:
        """The bytes of every place, and what belongs to it and stands on it. Each place counts once, so a loop ends."""
        nodes: dict[int, bytes] = {}
        below: dict[int, list[int]] = defaultdict(list)
        ground: dict[int, list[int]] = defaultdict(list)
        fresh, seen, cut = [(top, slot)], {top}, False
        while fresh:
            blobs = read_all(session, [(at, _NODE, where, at, _NODE) for at, where in fresh])
            nodes.update((at, raw) for (at, _slot), raw in zip(fresh, blobs))
            lists = [(at, into, at + off + 8, pointer(raw, off + 8), _q(raw, off)) for (at, _slot), raw in zip(fresh, blobs)
                     for off, into in ((0x40, below), (0x60, ground))]
            lists = [row for row in lists if row[3] and row[4]]
            if any(row[4] > MOST_PLACES for row in lists):
                cut = True
            sizes = [min(row[4], MOST_PLACES) * 8 for row in lists]
            fresh = []
            for (at, into, _slot, start, _n), raw in zip(lists, read_all(session, [(r[3], size, r[2], r[3], size) for r, size in zip(lists, sizes)])):
                for i in range(0, len(raw), 8):
                    child = pointer(raw, i)
                    if not child or child in seen:
                        continue
                    if len(seen) >= MOST_PLACES:
                        cut = True
                        break
                    seen.add(child)
                    into[at].append(child)
                    fresh.append((child, start + i))
        return nodes, below, ground, cut

    @staticmethod
    def _places(session: Any, base: int, build: str, nodes: dict[int, bytes], below: dict, ground: dict) -> dict[int, MapPlace]:
        described = {at: pointer(raw, 0x10) for at, raw in nodes.items()}
        described = {at: d for at, d in described.items() if d}
        names = dict(zip(described, read_all(session, [(d + 0x28, 8, at + 0x10, d, 0x30) for at, d in described.items()])))
        texts = _texts(session, {at: (described[at] + 0x28, pointer(raw)) for at, raw in names.items()})
        on_ground = [child for children in ground.values() for child in children]
        lone = [at for at, raw in nodes.items() if _q(raw, 0) - base == KNOWN_MAP_PLACE_TYPES_BY_BUILD[build]['carrier']]
        drawn = {at: pointer(nodes[at], 0x1D0) for at in (*on_ground, *lone) if at in nodes}
        drawn = {at: d for at, d in drawn.items() if d}
        models = dict(zip(drawn, read_all(session, [(d + 0x48, 8, at + 0x1D0, d, 0x50) for at, d in drawn.items()])))
        model = _texts(session, {at: (drawn[at] + 0x48, pointer(raw)) for at, raw in models.items()})
        kinds = {rva: kind for kind, rva in KNOWN_MAP_PLACE_TYPES_BY_BUILD[build].items()}
        moons = {child for at, children in below.items() if kinds.get(_q(nodes[at], 0) - base) == 'planet' for child in children}
        out = {}
        for at, raw in nodes.items():
            kind = kinds.get(_q(raw, 0) - base)
            if kind == 'planet' and at in moons:
                kind = 'moon'
            elif kind == 'ground':
                kind = ON_THE_GROUND.get(model.get(at, ''), 'settlement')
            elif kind == 'carrier' and model.get(at, '').startswith('Squadron'):
                kind = 'squadron'
            across, _, down = struct.unpack_from('<3f', raw, 0xB0)
            if kind and math.isfinite(across) and math.isfinite(down):
                out[at] = MapPlace(key=at, kind=kind, name=texts.get(at) or None, x=across, y=down, number=_q(raw, 0x140),
                                   count=struct.unpack_from('<I', raw, 0x1F8)[0] if kind == 'carriers' else 0)
        return out

    def _names(self, session: Any, slot: int, about: int) -> dict[tuple[int, str], list[str]]:
        """The names of the ports, settlements, installations and carriers by planet and kind."""
        if not about:
            return {}
        count, start = struct.unpack('<QQ', session.read(about + 0x1C8, 16, slot, about, 0x1D8))
        if not 0 < count <= MOST_GROUPS or not pointer(struct.pack('<Q', start)):
            return {}
        listed = session.read(start, count * 8, about + 0x1D0, start, count * 8)
        groups = [(start + i * 8, pointer(listed, i * 8)) for i in range(count)]
        heads = read_all(session, [(g + 0xB8, 16, where, g, 0xC8) for where, g in groups if g])
        which = about, start, tuple(heads)
        if self._names_kept is not None and self._names_kept[0] == which:
            return self._names_kept[1]
        rows = self._records(session, [(pointer(head, 8), g + 0xC0) for head, (_w, g) in zip(heads, [x for x in groups if x[1]])])
        texts = _texts(session, {(at, off): (at + off, pointer(row, off)) for at, row in rows.items() for off in (0x30, 0x1F0, 0x238)})
        found: dict[tuple[int, str], list[str]] = defaultdict(list)
        for at, row in rows.items():
            name, stands, port, planet = texts.get((at, 0x30)), texts.get((at, 0x238), ''), texts.get((at, 0x1F0), ''), _q(row, 0xE8)
            if name and stands and planet:
                kind = ('installation' if stands.startswith('Installation') else 'settlement' if stands.startswith('OnFoot')
                        else ('squadron' if port.endswith('Squadron') else 'carrier') if stands.startswith('FleetCarrier')
                        else 'port' if port.startswith('PlanetPort') else 'outpost')
                found[planet, kind].append(name)
        self._names_kept = which, found
        return found

    @staticmethod
    def _records(session: Any, roots: list[tuple[int, int]]) -> dict[int, bytes]:
        """Every record of these binary trees. Each counts once, so a loop ends."""
        rows: dict[int, bytes] = {}
        fresh = [(at, slot) for at, slot in roots if at]
        while fresh and len(rows) < MOST_RECORDS:
            blobs = read_all(session, [(at, _RECORD, slot, at, _RECORD) for at, slot in fresh])
            rows.update((at, raw) for (at, _slot), raw in zip(fresh, blobs))
            fresh = [(child, at + off) for (at, _slot), raw in zip(fresh, blobs) for off in (0, 8) if (child := pointer(raw, off)) and child not in rows]
        return rows

    @staticmethod
    def _name(places: dict[int, MapPlace], names: dict[tuple[int, str], list[str]]) -> None:
        """Give out the names where a planet has at least as many places of the kind as names. Otherwise the table and the map disagree."""
        nameless: dict[tuple[int, str], list[int]] = defaultdict(list)
        for at, place in places.items():
            if place.name is None:
                nameless[place.number, place.kind].append(at)
        for key, found in names.items():
            if len(found) <= len(nameless.get(key, ())) and (key[1] not in SURE or len(nameless[key]) == 1):
                for at, name in zip(nameless[key], found):
                    places[at] = replace(places[at], name=name)

    def _assemble(self, at: int, parent: int | None, places: dict[int, MapPlace], below: dict, ground: dict) -> tuple[MapPlace, ...]:
        """The place with everything on it. What hangs on a place of an unknown kind moves up."""
        children = tuple(p for child in below.get(at, ()) for p in self._assemble(child, at, places, below, ground))
        if at not in places:
            return children
        return (replace(places[at], children=children, ground=tuple(places[g] for g in ground.get(at, ()) if g in places)),)
