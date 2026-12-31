"""Moving the pointer of the System Map, on a made-up map that pulls the pointer back like the game's."""
from __future__ import annotations

import math
import random
from types import SimpleNamespace
import unittest

from elite_access.i18n import use_language
from elite_access.system_flight import LATE_S, SystemFlight

# AY Indi on 2026-12-30: key, across, down, and how near the pointer has to be.
PLACES = {1: (0, .93, .35), 2: (1.34, .93, .15), 3: (1.91, .93, .12), 4: (2.26, .93, .15), 5: (2.26, .59, .12), 6: (2.61, .93, .12), 7: (2.96, .93, .15),
          8: (2.96, .58, .12), 9: (2.96, .23, .12), 10: (3.54, .93, .12), 11: (0, -1.11, .3), 12: (1.13, 0, .15), 13: (1.13, -.37, .12)}
KEYS = {'left': ('Key_A', ()), 'right': ('Key_D', ()), 'forward': ('Key_W', ()), 'backward': ('Key_S', ()), 'up': ('Key_R', ()), 'down': ('Key_F', ())}
MOVES = {'Key_D': (1, 0), 'Key_A': (-1, 0), 'Key_W': (0, 1), 'Key_S': (0, -1)}


class Map:
    """The clock runs only while somebody waits or a key is down."""

    def __init__(self, x: float = 0.0, y: float = .93, speed: float = 4.0, late: float = 0.06) -> None:
        self.x, self.y, self.speed, self.late, self.now, self.v = x, y, speed, late, 0.0, [0.0, 0.0]
        self.key: str | None = None
        self.seen = [(0.0, x, y, next((k for k, (px, py, r) in PLACES.items() if math.dist((x, y), (px, py)) < r), 0))]
        self.pressed: list[str] = []
        self.open, self.human, self.menu, self.stuck = True, (False, 0), False, False
        self.at_time: list[tuple[float, object]] = []
        self.let_go: float | None = None

    def step(self) -> None:
        dt = 0.01
        want = [w * self.speed for w in MOVES[self.key]] if self.key else [0.0, 0.0]
        self.v = [v + (w - v) * min(1.0, dt * 8) for v, w in zip(self.v, want)]
        if not self.stuck:
            self.x, self.y = self.x + self.v[0] * dt, self.y + self.v[1] * dt
        near = next((k for k, (px, py, r) in PLACES.items() if math.dist((self.x, self.y), (px, py)) < r), 0)
        if near and not self.key:
            self.x += (PLACES[near][0] - self.x) * dt * 3
            self.y += (PLACES[near][1] - self.y) * dt * 3
        self.now += dt
        self.seen.append((self.now, self.x, self.y, near))
        for due, act in list(self.at_time):
            if self.now >= due:
                self.at_time.remove((due, act))
                act()

    def look(self):
        if not self.open:
            return None
        t, x, y, near = next((s for s in reversed(self.seen) if s[0] <= self.now - self.late), self.seen[0])
        return SimpleNamespace(pointer=(x, y), under=near, captured_mono=t, system=1)

    def sleep(self, seconds: float) -> None:
        for _ in range(max(1, round(seconds / 0.01))):
            self.step()

    def press(self, key, modifiers, seconds, until) -> bool:
        self.pressed.append(key)
        self.key, end = key, self.now + seconds
        while self.now < end and not until():
            self.step()
        self.key, self.let_go = None, self.now
        return True

    def flight(self) -> SystemFlight:
        return SystemFlight(look=self.look, may_press=lambda: self.open, menu=lambda: self.menu, on_map=lambda: self.open, press=self.press,
                            human=lambda: self.human, clock=lambda: self.now, sleep=self.sleep)

    def go(self, key: int) -> str:
        return self.flight().run(SimpleNamespace(key=key, name=f'Place {key}', x=PLACES[key][0], y=PLACES[key][1]), KEYS)


class SystemFlightTests(unittest.TestCase):
    def setUp(self) -> None:
        language = use_language('en')
        language.__enter__()
        self.addCleanup(language.__exit__, None, None, None)

    def test_it_reaches_every_place_from_anywhere_at_any_speed(self) -> None:
        dice = random.Random(3)
        for run in range(260):
            game = Map(dice.uniform(-.8, 3.6), dice.uniform(-1.7, 1.7), dice.choice((1.0, 2.0, 4.0, 6.0)), dice.choice((0.03, 0.06, 0.12)))
            key = 1 + run % 13
            self.assertEqual(game.go(key), f'Place {key}, tap Space to open it, hold Space to plot', (run, key, game.speed, game.late))
            self.assertLess(game.now, 12.0)
            self.assertLessEqual(set(game.pressed), set(MOVES))

    def test_a_place_that_is_under_the_pointer_needs_no_key(self) -> None:
        game = Map()
        self.assertTrue(game.go(1).startswith('Place 1'))
        self.assertEqual(game.pressed, [])

    def test_the_key_goes_up_when_the_map_closes(self) -> None:
        game = Map()
        game.at_time.append((0.6, lambda: setattr(game, 'open', False)))
        self.assertIn('Did not reach Place 10', game.go(10))
        self.assertLess(game.let_go, 0.63)
        self.assertEqual(len(game.pressed), 1)

    def test_the_key_goes_up_when_the_readings_stop(self) -> None:
        game = Map()
        game.at_time.append((0.6, lambda: setattr(game, 'late', 1e6)))
        self.assertIn('the map can not be read', game.go(10))
        self.assertLess(game.let_go, 0.6 + LATE_S + 0.1)

    def test_any_key_from_the_player_ends_it(self) -> None:
        game = Map()
        game.at_time.append((0.6, lambda: setattr(game, 'human', (False, 5))))
        self.assertEqual(game.go(10), 'Did not reach Place 10, cancelled')
        self.assertLess(game.let_go, 0.63)

    def test_in_a_menu_nothing_is_pressed(self) -> None:
        game = Map()
        game.menu = True
        self.assertEqual(game.go(10), 'Not going to Place 10, a menu has the focus')
        self.assertEqual(game.pressed, [])

    def test_a_pointer_that_does_not_move_ends_it(self) -> None:
        game = Map()
        game.stuck = True
        self.assertEqual(game.go(10), 'Did not reach Place 10, the pointer does not move')
        self.assertLessEqual(len(game.pressed), 4)

    def test_a_missing_key_is_said(self) -> None:
        game = Map()
        text = game.flight().run(SimpleNamespace(key=10, name='Place 10', x=3.54, y=.93), {**KEYS, 'right': None})
        self.assertIn('no keyboard binding', text)


if __name__ == '__main__':
    unittest.main()
