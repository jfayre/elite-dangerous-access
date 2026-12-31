"""The keys, the search and the lines of the System Map in the worker."""
from __future__ import annotations

from dataclasses import replace
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from elite_access.dashboard_input import DashboardKeyGate, WALK_KEY_MAP
from elite_access.i18n import use_language
from elite_access.runtime.galaxy_walk_keys import GalaxyWalkMixin
from elite_access.runtime.nav_search_keys import NavSearchMixin
from elite_access.runtime.system_walk_keys import SystemWalkMixin
from native.data_flow.models import MapPlace, SystemMapSnapshot
from test_system_walk import ay_indi, owaha

VK = {topic: vk for (vk, _mod), topic in WALK_KEY_MAP.items()}


class Provider:
    def __init__(self) -> None:
        self.map: SystemMapSnapshot | None = None
        self.focus = SimpleNamespace(control_name='map_selection', control_class=None, popup_label=None)
        self.galaxy_polls = 0

    def poll_system_map(self):
        return replace(self.map, captured_mono=time.monotonic()) if self.map is not None else None

    def poll_galaxy_map(self, **_wanted):
        self.galaxy_polls += 1

    def focus_now(self):
        return self.focus

    def in_text_input(self):
        return False


class Worker(SystemWalkMixin, GalaxyWalkMixin, NavSearchMixin):
    def __init__(self) -> None:
        self.provider, self.dashboard_gate, self.bindings = Provider(), DashboardKeyGate(), {}
        self.states, self.front, self.spoken, self.pressed = {'navigation.gui_focus': 7}, True, [], []
        self.engine = SimpleNamespace(make_message=lambda text, _p, key, scope: (text, key))

    def deliver(self, messages): self.spoken += [m[0] for m in messages]
    def record(self, *_a): pass
    def _read_valid_state(self, key): return self.states.get(key)
    def _is_game_foreground(self): return self.front
    def _is_in_game_cockpit(self): return True
    def _human_input_probe(self): return False, 0

    def _send_align_key(self, key, _modifiers, _seconds, until=None):
        self.pressed.append(key)
        self.provider.map = replace(self.provider.map, pointer=(self.target.x, self.target.y), under=self.target.key)
        return True

    def tick(self, seconds: float = 0.0) -> None:
        end = time.monotonic() + seconds
        while True:
            self._system_poll_due = 0.0
            self._sync_walk_keys()
            self._sync_nav_search()
            while not self.dashboard_gate.commands.empty():
                topic = self.dashboard_gate.commands.get().partition(':')[2]
                if topic.startswith('nav:'):
                    self._handle_nav_search_hotkey(topic.partition(':')[2])
                else:
                    self._handle_walk_hotkey(topic)
            if time.monotonic() >= end:
                return
            time.sleep(0.005)

    def key(self, vk: int, ctrl: bool = False) -> bool:
        taken = self.dashboard_gate.handle_key(vk, True, live_modifiers=(False, ctrl, False))
        self.dashboard_gate.handle_key(vk, False, live_modifiers=(False, ctrl, False))
        self.tick()
        return taken


def find(place: MapPlace, name: str) -> MapPlace | None:
    return place if place.name == name else next(filter(None, (find(p, name) for p in place.children)), None)


class SystemMapInTheWorker(unittest.TestCase):
    def setUp(self) -> None:
        language = use_language('en')
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)
        for name in ('galaxy_walk_keys', 'nav_search_keys', 'system_walk_keys'):
            patch = mock.patch(f'elite_access.runtime.{name}.UIProvider', Provider)
            patch.start()
            self.addCleanup(patch.stop)
        for name, value in (('nav_search_keys.journal_directory', lambda: None),
                            ('system_walk_keys.map_keys', lambda _b: {w: (w, ()) for w in ('left', 'right', 'forward', 'backward')})):
            patch = mock.patch(f'elite_access.runtime.{name}', value)
            patch.start()
            self.addCleanup(patch.stop)
        self.w = Worker()
        self.w.provider.map = ay_indi()
        self.w.tick()

    def line(self, key: str = 'menu', scope: str = 'current_menu'):
        return SimpleNamespace(key=key, lease=SimpleNamespace(scope=scope))

    def test_opening_is_said_once(self) -> None:
        self.w.tick(0.05)
        self.assertEqual(self.w.spoken, ['System Map, AY Indi AB, 14 places'])
        self.assertTrue(self.w._said_by_the_map(self.line('status:gui_focus', 'status')))

    def test_the_keys_walk_the_system_also_while_the_game_still_says_galaxy_map(self) -> None:
        self.w.states['navigation.gui_focus'] = 6
        self.w.tick()
        self.assertTrue(self.w.key(VK['walk_right'], ctrl=True))
        self.assertEqual(self.w.spoken[-1], 'AY Indi A A Belt, belt')
        self.w.key(VK['walk_down'], ctrl=True)
        self.assertEqual(self.w.spoken[-1], 'AY Indi B, star')
        self.assertEqual(self.w.provider.galaxy_polls, 0)

    def test_the_galaxy_map_gets_its_keys_back(self) -> None:
        self.w.provider.map, self.w.states['navigation.gui_focus'] = None, 6
        self.w.tick()
        self.assertFalse(self.w._on_system_map())
        self.assertTrue(self.w._on_galaxy_map())

    def test_search_goes_to_farkas_dock(self) -> None:
        w = self.w
        w.target = find(w.provider.map.top, 'Farkas Dock')
        w.key(ord('F'), ctrl=True)
        for letter in 'FARK':
            self.assertTrue(w.key(ord(letter)))
        w.tick(0.5)
        self.assertEqual(w.spoken[-1], 'Farkas Dock, station, AY Indi A 2, 1 of 1')
        w.key(0x0D)
        w.tick(1.5)
        self.assertEqual(w.spoken[-2:], ['Going to Farkas Dock', 'Farkas Dock, tap Space to open it, hold Space to plot'])
        self.assertEqual(w._system_walk.at.name, 'Farkas Dock')
        self.assertIsNone(w.dashboard_gate.status()['search'])

    def test_ctrl_enter_on_a_settlement_goes_to_its_planet(self) -> None:
        w = self.w
        w.provider.map = owaha()
        w.tick()
        w._system_walk.go_to(next(g.key for g in find(w.provider.map.top, 'Owaha 2').ground if g.name))
        w.target = find(w.provider.map.top, 'Owaha 2')
        w.key(VK['walk_go'], ctrl=True)
        w.tick(1.0)
        self.assertEqual(w.spoken[-2], 'Going to Owaha 2, where Bloom Biological Institution is')

    def test_the_destination_is_named_once(self) -> None:
        w = self.w
        top = w.provider.map.top
        dock = find(top, 'Farkas Dock')
        self.assertTrue(w._said_by_the_map(self.line('ship:nav_route_plotted', 'journal_event')))
        w.provider.map = replace(w.provider.map, top=replace(top, children=(replace(dock, number=77), *top.children)))
        w.tick()
        w.provider.map = replace(w.provider.map, destination=77)
        w.tick(0.05)
        self.assertEqual(w.spoken[1:], ['Route plotted to Farkas Dock'])
        w.provider.map = replace(w.provider.map, destination=99)
        w.tick(0.05)
        self.assertEqual(w.spoken[2:], ['Route plotted'])
        w.provider.map = replace(w.provider.map, destination=0)
        w.tick(0.05)
        self.assertEqual(len(w.spoken), 3)

    def test_empty_space_is_said_once_and_the_card_is_held_back(self) -> None:
        w = self.w
        dock = find(w.provider.map.top, 'Farkas Dock').key
        w.provider.map = replace(w.provider.map, under=dock)
        w.tick()
        self.assertFalse(w._nav_quiet(self.line()))
        self.assertEqual(w._system_walk.at.name, 'Farkas Dock')  # the walk follows the pointer
        w.provider.map = replace(w.provider.map, under=0)
        w.tick(0.7)
        self.assertEqual(w.spoken[1:], ['Nothing here'])
        self.assertTrue(w._nav_quiet(self.line()))
        self.assertFalse(w._nav_quiet(self.line(scope='flight_guidance')))
        w.provider.focus.control_name = 'backButton'
        self.assertFalse(w._nav_quiet(self.line()))

    def test_nothing_is_claimed_in_another_window_or_when_the_map_is_closed(self) -> None:
        w = self.w
        w.front = False
        w.tick()
        self.assertFalse(w.dashboard_gate.status()['walk_keys_active'])
        w.front, w.provider.map = True, None
        w.tick()
        self.assertFalse(w.dashboard_gate.status()['walk_keys_active'])
        self.assertFalse(w.key(ord('F'), ctrl=True))

    def test_an_old_answer_does_not_count_as_an_open_map(self) -> None:
        w = self.w
        w.provider.poll_system_map = lambda: replace(ay_indi(), captured_mono=time.monotonic() - 5)
        w.tick()
        self.assertFalse(w._on_system_map())


if __name__ == '__main__':
    unittest.main()
