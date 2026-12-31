"""The reader of the System Map, on a made-up memory with the shape that Owaha had on 2026-12-30."""
from __future__ import annotations

import struct
import unittest
from unittest import mock

from native.as3_catalog import BUILD_ID
from native.data_flow.system_map_reader import KNOWN_MAP_PLACE_TYPES_BY_BUILD, KNOWN_SYSTEM_MAP_POOLS_BY_BUILD, NativeSystemMapReader
from native.test_galaxy_map_reader import _FakeGalMapSession, _FakeMemory

SYSTEM = 0x24E25FFE4B68
TYPES = KNOWN_MAP_PLACE_TYPES_BY_BUILD[BUILD_ID]


def body(number: int) -> int:
    return SYSTEM | number << 55


class Game:
    """Writes places as the game keeps them."""

    def __init__(self) -> None:
        self.mem, self.next = _FakeMemory(), 0x20000000000
        self.parts = {}
        for i, spec in enumerate(KNOWN_SYSTEM_MAP_POOLS_BY_BUILD[BUILD_ID]):
            slab = 0x10000000000 + i * 0x100000
            self.mem.alloc(slab, 0x3000)
            self.mem.write(self.mem.mb + spec.pool_rva + spec.slab_offset, struct.pack('<Q', slab))
            self.parts[spec.name] = slab + spec.instance_offset
            self.mem.write(self.parts[spec.name], struct.pack('<Q', self.mem.mb + spec.vtable_rva))

    def put(self, data: bytes) -> int:
        at, self.next = self.next, self.next + (len(data) + 0x1F & ~0xF) + 0x100
        self.mem.alloc(at, len(data) + 0x10)
        self.mem.write(at, data)
        return at

    def text(self, text: str) -> int:
        raw = text.encode()
        return self.put(struct.pack('<QQI', len(raw), len(raw), 1) + raw + bytes(8))

    def q(self, at: int, value: int) -> None:
        self.mem.write(at, struct.pack('<Q', value))

    def node(self, kind: str, name: str | None = None, number: int = 0, at=(0.0, 0.0), children=(), ground=(), count: int = 0, rva: int | None = None, model: str = '') -> int:
        node = self.put(bytes(0x260))
        self.q(node, self.mem.mb + (TYPES['planet' if kind == 'moon' else kind] if rva is None else rva))
        if name is not None:
            description = self.put(bytes(0x40))
            self.q(description + 0x28, self.text(name))
            self.q(node + 0x10, description)
        for items, count_at, list_at in ((children, 0x40, 0x48), (ground, 0x60, 0x68)):
            if items:
                self.q(node + count_at, len(items))
                self.q(node + list_at, self.put(struct.pack(f'<{len(items)}Q', *items)))
        self.mem.write(node + 0xB0, struct.pack('<3f', at[0], 0.0, at[1]))
        self.q(node + 0x140, body(number))
        self.mem.write(node + 0x1F8, struct.pack('<I', count))
        if model:
            drawn = self.put(bytes(0x90))
            self.q(drawn + 0x48, self.text(model))
            self.q(node + 0x1D0, drawn)
        return node

    def site(self, model: str, number: int) -> int:
        return self.node('ground', number=number, model=model)

    def location(self, *rows: tuple[str, int, str, str]) -> int:
        """The ports, settlements and carriers of the shown system: name, planet, where it stands, kind of port. In groups of two."""
        groups = []
        for start in range(0, len(rows), 2):
            group, above = self.put(bytes(0xE0)), None
            for i, (name, number, stands, port) in enumerate(rows[start:start + 2]):
                row = self.put(bytes(0x240))
                self.q(row + 0x30, self.text(name))
                self.q(row + 0xE8, body(number) if number else 0)
                for at, text in ((0x238, stands), (0x1F0, port)):
                    if text:
                        self.q(row + at, self.text(text))
                self.q(group + 0xC0 if above is None else above + 8 * (start // 2 % 2), row)
                above = row
            self.q(group + 0xB8, len(rows[start:start + 2]))
            groups.append(group)
        about = self.put(bytes(0x200))
        self.q(about + 0x1C8, len(groups))
        self.q(about + 0x1D0, self.put(struct.pack(f'<{len(groups)}Q', *groups)))
        self.q(self.parts['SystemMapObjectStore'] + 0x230, about)
        return about

    def show(self, top: int, pointer=(0.0, 0.0), under: int = 0, destination: int = 0) -> None:
        self.q(self.parts['SystemMap'] + 0x218, top)
        self.mem.write(self.parts['SystemMapCamera'] + 0x110, struct.pack('<3f', pointer[0], 0.0, pointer[1]))
        self.q(self.parts['SystemMapUIComponent'] + 0x4B8, under)
        self.q(self.parts['PlayerRouteManager'] + 0x1C0, destination)

    def read(self, build: str = BUILD_ID):
        return NativeSystemMapReader().read(_FakeGalMapSession(self.mem, build_id=build), {'build_id': build})


def owaha(game: Game) -> dict[str, int]:
    n = {}
    n['depot'] = game.node('station', 'Stephan Depot', 22, (1.05, -0.35))
    n['installation'] = game.node('installation', None, 1, (1.05, -0.7))
    n['squadron'] = game.node('carrier', None, 1, (1.05, -1.05), model='SquadronCarrier_Miniature')
    n['stack'] = game.node('carriers', None, 1, (1.05, -1.4), count=10)
    n['port'], n['outpost'] = game.site('Port_Miniature', 1), game.site('SurfaceOutpost_Miniature', 1)
    n['1'] = game.node('planet', 'Owaha 1', 1, (1.05, 0.0), (n['depot'], n['installation'], n['squadron'], n['stack']), (n['port'], n['outpost']))
    n['terminal'] = game.node('station', 'Stephens Terminal', 21, (1.4, -0.36))
    n['2a'] = game.node('moon', 'Owaha 2 a', 3, (1.4, -0.69), (game.node('carrier', None, 3, (1.74, -0.69)),))
    n['2'] = game.node('planet', 'Owaha 2', 2, (1.4, 0.0), (n['terminal'], n['2a']), tuple(game.site('SurfaceOutpostOdyssey_Miniature', 2) for _ in range(3)))
    n['3'] = game.node('planet', 'Owaha 3', 4, (2.08, 0.0))
    n['stars carriers'] = game.node('carriers', None, 0, (0.7, 0.0), count=14)
    n['top'] = game.node('star', 'Owaha', 0, (0.0, 0.0), (n['stars carriers'], n['1'], n['2'], n['3']))
    return n


class SystemMapReaderTests(unittest.TestCase):
    def test_the_tree_comes_back_in_order(self) -> None:
        game = Game()
        nodes = owaha(game)
        game.show(nodes['top'], (1.4, -0.36), nodes['terminal'], body(21))
        got = game.read()
        self.assertEqual((got.system, got.name, got.top.kind), (SYSTEM, 'Owaha', 'star'))
        self.assertEqual([(p.kind, p.name) for p in got.top.children], [('carriers', None), ('planet', 'Owaha 1'), ('planet', 'Owaha 2'), ('planet', 'Owaha 3')])
        self.assertEqual(got.top.children[0].count, 14)
        self.assertEqual([p.kind for p in got.top.children[1].children], ['station', 'installation', 'squadron', 'carriers'])
        moon = got.top.children[2].children[1]
        self.assertEqual((moon.kind, moon.name, [p.kind for p in moon.children]), ('moon', 'Owaha 2 a', ['carrier']))
        self.assertAlmostEqual(got.pointer[0], 1.4, places=5)
        self.assertEqual((got.under, got.destination), (nodes['terminal'], body(21)))
        self.assertEqual(got.top.children[2].children[0].number, body(21))

    def test_the_ground_is_named_where_the_planet_and_the_kind_agree(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        game.location(('Stephens Terminal', 0, '', ''), ('Grushevsky Expedition', 1, 'BodySite', 'PlanetPortJ'), ('Stephan Reach', 1, 'InstallationBodySite', ''),
                      ('Bloom Biological Institution ++', 2, 'OnFootSettlementBodySite', ''), ('Stephen Works', 1, 'BodySite', ''))
        one, two = game.read().top.children[1:3]
        self.assertEqual([(p.kind, p.name) for p in one.ground], [('port', 'Grushevsky Expedition'), ('outpost', 'Stephen Works')])
        self.assertEqual(one.children[1].name, 'Stephan Reach')
        self.assertEqual([p.name for p in two.ground], ['Bloom Biological Institution ++', None, None])

    def test_a_lone_carrier_is_named_and_a_squadron_is_told_apart(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        game.location(('RPAC', 1, 'FleetCarrierBodySite', 'CarrierDockB_Squadron'), *((f'K8M-W4{i}', 1, 'FleetCarrierBodySite', 'CarrierDockB') for i in range(10)),
                      ('VHM-30X', 3, 'FleetCarrierBodySite', 'CarrierDockB'), ('N5M-8VB', 0, 'FleetCarrierBodySite', 'CarrierDockB'))
        one, two = game.read().top.children[1:3]
        self.assertEqual([(p.kind, p.name) for p in one.children[2:]], [('squadron', 'RPAC'), ('carriers', None)])
        self.assertEqual(two.children[1].children[0].name, 'VHM-30X')

    def test_the_names_are_read_again_only_when_the_list_changed(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        about = game.location(('Grushevsky Expedition', 1, 'BodySite', 'PlanetPortJ'))
        reader, session = NativeSystemMapReader(), _FakeGalMapSession(game.mem)
        with mock.patch('native.data_flow.system_map_reader.TREE_EVERY_S', 0.0):
            reader.read(session, {})
            with mock.patch.object(reader, '_records', side_effect=AssertionError):
                self.assertEqual(reader.read(session, {}).top.children[1].ground[0].name, 'Grushevsky Expedition')
            self.assertNotEqual(game.location(('New Port', 1, 'BodySite', 'PlanetPortJ')), about)
            self.assertEqual(reader.read(session, {}).top.children[1].ground[0].name, 'New Port')

    def test_names_of_another_system_or_too_many_names_are_not_used(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        game.location(('Away', 1 << 3, 'BodySite', 'PlanetPortA'), ('One', 1, 'BodySite', 'PlanetPortA'), ('Other', 1, 'BodySite', 'PlanetPortB'))
        self.assertEqual([p.name for p in game.read().top.children[1].ground], [None, None])

    def test_an_unknown_kind_is_left_out_but_not_what_hangs_on_it(self) -> None:
        game = Game()
        inside = game.node('station', 'Port', 5)
        game.show(game.node('star', 'S', 0, children=(game.node('planet', number=4, children=(inside,), rva=0x1234560), game.node('planet', 'P', 6))))
        self.assertEqual([p.name for p in game.read().top.children], ['Port', 'P'])

    def test_a_loop_ends_and_a_huge_tree_is_cut(self) -> None:
        game = Game()
        planet = game.node('planet', 'P', 1)
        top = game.node('star', 'S', 0, children=(planet,))
        game.q(planet + 0x40, 1)
        game.q(planet + 0x48, game.put(struct.pack('<Q', top)))
        game.show(top)
        self.assertEqual(game.read().top.children[0].children, ())
        many = Game()
        many.show(many.node('star', 'S', 0, children=tuple(many.node('planet', f'P{i}', i % 500) for i in range(1, 700))))
        got = many.read()
        self.assertTrue(got.cut)
        self.assertLessEqual(len(got.top.children), 600)

    def test_a_closed_map_or_another_build_gives_nothing(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        self.assertIsNone(game.read('0' * 64))
        game.q(game.parts['SystemMap'], 0)
        self.assertIsNone(game.read())
        loading = Game()
        loading.show(0)
        got = loading.read()
        self.assertEqual((got.loading, got.top), (True, None))

    def test_the_tree_is_kept_while_only_the_pointer_moves(self) -> None:
        game = Game()
        nodes = owaha(game)
        game.show(nodes['top'])
        reader, session = NativeSystemMapReader(), _FakeGalMapSession(game.mem)
        first = reader.read(session, {})
        game.show(nodes['top'], (2.0, 0.5), nodes['1'], body(1))
        with mock.patch.object(reader, '_tree', side_effect=AssertionError):
            second = reader.read(session, {})
        self.assertIs(second.top, first.top)
        self.assertEqual((second.pointer, second.under, second.destination), ((2.0, 0.5), nodes['1'], body(1)))
        game.show(game.node('star', 'Other', 0))
        self.assertEqual(reader.read(session, {}).name, 'Other')
        with mock.patch('native.data_flow.system_map_reader.TREE_EVERY_S', 0.0):
            self.assertIs((again := reader.read(session, {})).top, reader.read(session, {}).top)
            self.assertEqual(again.name, 'Other')

    def test_a_system_of_several_stars_is_named_without_their_letters(self) -> None:
        game = Game()
        game.show(game.node('centre', 'AY Indi AB', 0, children=(game.node('star', 'AY Indi A', 1), game.node('star', 'AY Indi B', 2))))
        self.assertEqual(game.read().name, 'AY Indi')

    def test_the_ship_is_known_to_be_here_or_elsewhere(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        self.assertEqual(game.read().ship_system, 0)
        model = game.put(bytes(0x270))
        game.q(model + 0x258, SYSTEM)
        game.q(game.parts['StellarForgeLiveManager'] + 0x5D0, model)
        self.assertEqual(game.read().ship_system, SYSTEM)

    def test_the_map_is_read_without_the_table_of_places(self) -> None:
        game = Game()
        game.show(owaha(game)['top'])
        about = game.location(('Grushevsky Expedition', 1, 'BodySite', 'PlanetPortJ'))
        for place in (about + 0x1D0, game.parts['SystemMapObjectStore'] + 0x230):
            game.q(place, 0x30000000000)  # it leads nowhere
            self.assertEqual(len(game.read().top.children), 4)

    def test_an_installation_is_named_only_when_there_is_no_other(self) -> None:
        for names in (('One', 'Two'), ('One',)):
            game = Game()
            game.show(game.node('star', 'S', 0, children=(game.node('planet', 'P', 1, children=tuple(game.node('installation', None, 1) for _ in range(2))),)))
            game.location(*((name, 1, 'InstallationBodySite', '') for name in names))
            self.assertEqual([p.name for p in game.read().top.children[0].children], [None, None])


if __name__ == '__main__':
    unittest.main()
