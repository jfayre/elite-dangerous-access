"""The System Map in the worker: its walk, its search, moving the pointer, and what is said there."""
from __future__ import annotations

from dataclasses import replace
import time
from typing import Any

from ..galaxy_flight import map_keys
from ..i18n import t
from ..system_flight import SystemFlight
from ..system_walk import GROUND, SystemWalk, describe, rows
from ..ui import UIProvider

MAPS = (6, 7)  # GuiFocus. It stays on the Galaxy Map for some seconds after the System Map opened, so the map itself is asked.
# All numbers are our own choice.
POLL_OPEN_S, POLL_CLOSED_S = 0.1, 0.4
OLD_S = 1.0  # a reading older than this does not show that the map is open
EMPTY_S = 0.4  # how long the pointer is over nothing before that is said
QUIET_AFTER_S = 1.0  # after a trip, so that the line about its end is not said twice
WAYS = {'walk_right': 'out', 'walk_left': 'in', 'walk_rim': 'down', 'walk_centre': 'up', 'walk_down': 'next_star', 'walk_up': 'previous_star'}


class SystemWalkMixin:
    """Belongs to the worker. It comes before the mixins of the Galaxy Map and of the search, which ask it what is open."""

    _system_map: Any = None  # the newest reading of the open map
    _system_walk: SystemWalk | None = None
    _system_flight: SystemFlight | None = None
    _system_poll_due = 0.0
    _system_rows: tuple[Any, tuple] = (None, ())
    _system_empty_since: float | None = None
    _system_empty_said = True
    _system_quiet_until = 0.0

    def _on_system_map(self) -> bool:
        return self._system_map is not None

    def _system_answer(self) -> Any:
        """The newest reading, or None when the map is closed."""
        if self._read_valid_state('navigation.gui_focus') not in MAPS:
            return None
        seen = self.provider.poll_system_map()
        return seen if seen is not None and time.monotonic() - seen.captured_mono <= OLD_S else None

    def _sync_system_map(self) -> None:
        now = time.monotonic()
        if not isinstance(self.provider, UIProvider) or now < self._system_poll_due:
            return
        before, self._system_map = self._system_map, self._system_answer()
        self._system_poll_due = now + (POLL_OPEN_S if self._system_map is not None else POLL_CLOSED_S)
        flight = self._system_flight
        said = flight.take_result() if flight is not None else None
        if said:
            self._system_quiet_until = now + QUIET_AFTER_S
            self._say_walk(said)
        new = self._system_map
        if new is None:
            return
        walk = self._system_walk = self._system_walk or SystemWalk()
        walk.see(new)
        if before is None or before.system != new.system:
            self._system_empty_since, self._system_empty_said = None, True
            walk.first()
            self._say_walk(walk.opened())
            self.record('system', 'system_map', {'text': walk.opened(), 'cut': new.cut})
            return
        if new.destination != before.destination and new.destination:
            self._say_destination(new)
        if flight is not None and flight.running:
            self._system_empty_said = True
        else:
            self._follow_pointer(before, new, now)

    def _say_destination(self, new: Any) -> None:
        name = self._system_walk.name_of(new.destination)
        if new.ship_system == new.system:
            text = t('{name} 목표로 설정됨', 'Target set, {name}', name=name) if name else t('목표 설정됨', 'Target set')
        else:
            text = t('{name}까지 경로 설정 완료', 'Route plotted to {name}', name=name) if name else t('경로 설정 완료', 'Route plotted')
        self._say_walk(text)
        self.record('system', 'system_map', {'text': text, 'destination': f'{new.destination:#x}'})

    def _follow_pointer(self, before: Any, new: Any, now: float) -> None:
        """The walk goes on from what the pointer is on. The menu reader names that, but over nothing it would read the open card again."""
        if new.under:
            if new.under != before.under:
                self._system_walk.go_to(new.under)
            self._system_empty_since, self._system_empty_said = None, False
        elif self._system_empty_since is None:
            self._system_empty_since = now
        elif not self._system_empty_said and now - self._system_empty_since >= EMPTY_S and self._pointer_has_focus():
            self._system_empty_said = True
            self._say_walk(t('아무것도 없음', 'Nothing here'))

    def _pointer_has_focus(self) -> bool:
        focus = self.provider.focus_now()
        return focus is not None and focus.control_name == 'map_selection'

    def _nav_quiet(self, message: Any) -> bool:
        if super()._nav_quiet(message):
            return True
        if not self._on_system_map() or getattr(getattr(message, 'lease', None), 'scope', None) != 'current_menu':
            return False
        flight = self._system_flight
        if flight is not None and flight.running or time.monotonic() < self._system_quiet_until:
            return True
        return not self._system_map.under and self._pointer_has_focus()

    def _said_by_the_map(self, message: Any) -> bool:
        """Whether this line says less than what the open map says itself."""
        return self._on_system_map() and str(getattr(message, 'key', '')).startswith(('status:gui_focus', 'ship:nav_route_plotted'))

    def _handle_system_walk(self, topic: str) -> None:
        walk, flight = self._system_walk, self._system_flight
        if flight is not None and flight.running:  # the key ends the flight, which says so
            return
        if topic == 'walk_go':
            self._go_on_system_map()
            return
        text = walk.move(WAYS[topic]) if topic in WAYS else walk.where() if topic == 'walk_where' else walk.first()
        self._say_walk(text)
        self.record('system', 'system_walk', {'topic': topic, 'text': text})

    def _go_on_system_map(self) -> None:
        stop = self._system_walk.stop
        place, name = stop.place, stop.place.name or describe(stop)
        if place.kind in GROUND:  # these lie on the planet itself, too close together to point at
            place = stop.around
            name = t('{site}이(가) 있는 {planet}', '{planet}, where {site} is', planet=place.name, site=stop.place.name) if stop.place.name else place.name
        if self._system_flight is None:
            self._system_flight = SystemFlight(
                look=self._system_answer, may_press=self._may_move_pointer, menu=lambda: not self._pointer_soon(), press=self._send_align_key,
                on_map=lambda: self._system_answer() is not None, human=self._human_input_probe, note=lambda d: self.record('system', 'system_flight', d))
        self._say_walk(t('{name}(으)로 이동 중', 'Going to {name}', name=name))
        self._system_flight.start(replace(place, name=name), map_keys(self.bindings))

    def _pointer_soon(self) -> bool:
        """Whether the pointer has the focus. It is not known for a moment after every key."""
        end = time.monotonic() + 0.6
        while self.provider.focus_now() is None and time.monotonic() < end:
            time.sleep(0.02)
        return self._pointer_has_focus()

    def _may_move_pointer(self) -> bool:
        focus = self.provider.focus_now()
        return self._system_answer() is not None and not self.provider.in_text_input() and not getattr(focus, 'popup_label', None)

    def _map_rows(self) -> tuple:
        """The places for the search. They are the same object as long as the map has not changed."""
        if self._system_rows[0] is not self._system_map.top:
            self._system_rows = self._system_map.top, rows(self._system_map)
        return self._system_rows[1]

    def _go_to_found(self, key: int) -> None:
        self._system_walk.go_to(key)
        self._go_on_system_map()
