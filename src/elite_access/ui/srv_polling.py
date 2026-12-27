"""Polling of the SRV: where it is, and one grid of the ground at a time."""
from __future__ import annotations

import time


class SrvPollingMixin:
    def set_srv_monitoring(self, enabled: bool, *, callback=None, interval_s: float = 0.15) -> None:
        """``callback`` gets the pose and a new grid, each of which may be None, on the provider's thread.

        Without an SRV the pose is None. When the callback returns True, all grids are read again."""
        with self._lock:
            self._srv_callback = callback if enabled else None
            self._srv_interval_s = max(0.05, float(interval_s))
            self._wake.set()
        if self._input_gate is not None:
            self._input_gate.wake_waiters()

    def _srv_wait_s(self, loop_state) -> float | None:
        """How long until the next reading, or None while nobody asks for one."""
        with self._lock:
            return None if self._srv_callback is None else loop_state.last_srv_poll + self._srv_interval_s - time.monotonic()

    def _poll_srv(self, reader, loop_state) -> None:
        with self._lock:
            callback = self._srv_callback
        wait, read = self._srv_wait_s(loop_state), getattr(reader, 'read_srv', None)
        if callback is None or wait is None or wait > 0.0 or not callable(read):
            return
        if self._input_gate is not None and not self._input_gate.is_foreground_active():
            return
        loop_state.last_srv_poll = time.monotonic()
        try:
            if callback(*read(self._context)):
                reader.read_srv_again()
        except Exception:
            pass
