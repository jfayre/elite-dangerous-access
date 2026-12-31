"""Moving the pointer of the System Map to a place with the game's own keys, when the player asks for it.

The map pulls the pointer back to the nearest place as soon as no key is down, and the pointer glides on a little. So a key is held for the
whole way, and it goes up as far before the place as the pointer glided the last time.
"""
from __future__ import annotations

import math
from typing import Any, Callable

from .i18n import t
from .map_flight import Keys, MapFlight, Stopped

# All numbers are our own choice. The first trip in the game took 2.4 seconds on 2026-12-30, with 2 to 4 units a second.
MOST_SECONDS = 20.0
MOST_PRESSES = 40
LONGEST_PRESS_S = 1.9  # InputGuard takes no more than 2
SHORTEST_PRESS_S = 0.03
NEAR = 0.03
SHORT_WAY = 0.6
SHARE = 0.85  # of a short way, so that it rather stops short than goes past
SETTLE_S = 0.15
LATE_S = 0.35  # a reading older than this does not count, and the key goes up
MOST_IN_VAIN = 4
STILL = 0.01


class SystemFlight(MapFlight):
    def __init__(self, *, look: Callable[[], Any], **more: Any) -> None:
        super().__init__(**more)
        self._look_now = look  # the newest reading, without waiting
        self.arrived = False  # whether the last trip got there

    def _name(self, place: Any) -> str:
        return place.name

    def _fresh(self) -> Any:
        """The newest reading, or None when the map is closed or the readings stopped."""
        seen = self._look_now()
        return seen if seen is not None and self._clock() - seen.captured_mono <= LATE_S else None

    def _settled(self) -> Any:
        """A reading from after this moment."""
        asked = self._clock()
        while self._clock() - asked < 1.0:
            self._check()
            seen = self._look_now()
            if seen is not None and seen.captured_mono >= asked:
                return seen
            self._sleep(0.02)
        raise Stopped(t('지도를 읽을 수 없음', 'the map can not be read'))

    def run(self, place: Any, keys: Keys) -> str:
        """Go there and return what to say."""
        name, self.arrived = place.name, False
        self._until = self._clock() + MOST_SECONDS
        if not self._hands_off():
            return t('{name}: 키를 놓고 다시 시도', '{name}: let go of the keys and try again', name=name)
        self._pressed = False
        try:
            if self._menu():
                raise Stopped(t('메뉴에 포커스가 있음', 'a menu has the focus'))
            self._go(place, keys)
            self.arrived = True
            return t('{name}, 스페이스를 짧게 누르면 열기, 길게 누르면 경로 설정', '{name}, tap Space to open it, hold Space to plot', name=name)
        except Stopped as why:
            self._note({'step': 'stopped', 'why': str(why)})
            if not self._pressed:
                return t('{name}(으)로 이동 안 됨, {why}', 'Not going to {name}, {why}', name=name, why=why)
            return t('{name}에 도달하지 못함, {why}', 'Did not reach {name}, {why}', name=name, why=why)

    def _go(self, place: Any, keys: Keys) -> None:
        in_vain, glide, speed = 0, 0.0, 0.0
        for _ in range(MOST_PRESSES):
            seen = self._settled()
            if seen.under == place.key:
                self._sleep(SETTLE_S)
                if self._settled().under == place.key:
                    self._note({'step': 'there', 'at': list(seen.pointer)})
                    return
                continue
            away = place.x - seen.pointer[0], place.y - seen.pointer[1]
            axis = 0 if abs(away[0]) >= abs(away[1]) else 1
            left, sign = abs(away[axis]), 1 if away[axis] > 0 else -1
            way = ('right' if sign > 0 else 'left') if axis == 0 else ('forward' if sign > 0 else 'backward')
            if keys.get(way) is None:
                raise Stopped(t('지도를 움직이는 키가 없음', 'a key that moves the map has no keyboard binding'))
            goal, early = (place.x, place.y)[axis], max(NEAR, min(glide, 0.7 * left))

            def far_enough() -> bool:
                if self._let_go():
                    return True
                now = self._fresh()
                return now is None or (goal - now.pointer[axis]) * sign <= early

            # On a short way the readings come too late to stop in time, so the time decides. On a long one it is only a limit.
            enough = left / speed * (SHARE if left < SHORT_WAY else 1.5) if speed else LONGEST_PRESS_S
            longest = min(LONGEST_PRESS_S, max(SHORTEST_PRESS_S, enough))
            self._check()
            self._pressed, began = True, self._clock()
            if not self._press(*keys[way], longest, far_enough):
                raise Stopped(t('게임이 앞에 있지 않음', 'the game is not in front'))
            held = max(self._clock() - began, 0.01)
            if self._fresh() is None and not self._player_acted() and self._on_map():
                raise Stopped(t('지도를 읽을 수 없음', 'the map can not be read'))
            up = self._fresh()
            self._check()
            self._sleep(SETTLE_S)
            after = self._settled()
            moved = (after.pointer[axis] - seen.pointer[axis]) * sign
            glide = min(0.8, max(0.0, (after.pointer[axis] - up.pointer[axis]) * sign)) if up is not None else glide
            speed = moved / held if moved > STILL else speed
            self._note({'step': way, 'away': round(left, 2), 'held': round(held, 3), 'moved': round(moved, 2), 'glide': round(glide, 2)})
            in_vain = in_vain + 1 if math.dist(after.pointer, seen.pointer) < STILL else 0
            if in_vain >= MOST_IN_VAIN:
                raise Stopped(t('포인터가 움직이지 않음', 'the pointer does not move'))
        raise Stopped(t('시간이 너무 오래 걸림', 'it took too long'))
