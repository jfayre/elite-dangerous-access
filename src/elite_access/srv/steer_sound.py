"""The sounds of the beacon while driving an SRV. They ask only for left and right, and their note is the ground ahead.

- Behind, the buzz of the space beacon comes from the side of the shorter turn. It never changes its note.
- To a side, the hollow tick of the space beacon comes from there and gets faster towards the middle.
- In the middle a soft choir plays, whose voices rise and fall one by one. The owner chose it by ear on 27 December 2026, because a tone
  that stays on the same frequencies hurts their ears. Its recipe is ``choir1`` in the owner's sound page.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from .._spatial_synth import SAMPLE_RATE, _encode_wav_mono
from ..beacon_ticks import BEHIND_PERIOD_S, SLOWEST_HZ, Tick, TickPlanner, tick_rate_hz

BEHIND_DEG, BEHIND_BACK_DEG = 92.0, 88.0
MIDDLE_DEG, MIDDLE_OUT_DEG = 10.0, 13.0  # the owner tried and approved 10 degrees
LEVEL_SLOPE_DEG = 3.0  # our own choice of what counts as level
FULL_SLOPE_DEG, FULL_SEMITONES = 30.0, 12.0  # approved by ear
MOST_SEMITONES = 1.4 * FULL_SEMITONES
CHOIR_HZ = 311.1
# The owner approved 0.14 on the sound page, where only a soft hum played under it. In the game the engine, the wind and the wheels covered
# it completely on the first drive (27 December 2026), and four times as much was still too quiet. Now it is about as strong as the ticks,
# which is as loud as it can get without distortion. Our own choice, to be corrected by ear.
CHOIR_GAIN = 0.7
LEAST_VOICE, LEAST_WHOLE = 0.45, 0.75  # how far a voice and all of them together sink. On the page they went down to 0 and 0.35
CHOIR_RATIOS = (0.5, 1.0, 1.005, 0.995, 2.0, 2.009, 3.0)
_AMOUNTS = ((0.25, 4), (0.4, 0), (0.4, 1), (0.4, 2), (0.2, 3), (0.2, 5), (0.06, 6))  # how loud each voice gets, and which sway it follows
# Each voice is a loop of one second with whole waves, so that the end meets the start. The loops are 1.5 times too high, because the
# highest note is 2.6 times the level one and the output can only double a note.
_LOOPS_HZ, _WAV_PEAK = tuple(round(1.5 * CHOIR_HZ * ratio) for ratio in CHOIR_RATIOS), 0.9


@dataclass(frozen=True)
class DriveCue:
    """What the beacon has to tell the driver now."""

    azimuth_deg: float  # to the destination, right above 0
    slope_deg: float | None  # of the ground ahead, None while it is not known
    moving: bool
    side_only: bool = False  # only the side is known, not the angle


def semitones(slope_deg: float | None) -> float:
    """How far the note is from the level one: up for a climb and down for a descent."""
    if slope_deg is None or abs(slope_deg) < LEVEL_SLOPE_DEG:
        return 0.0
    note = (abs(slope_deg) - LEVEL_SLOPE_DEG) / (FULL_SLOPE_DEG - LEVEL_SLOPE_DEG) * FULL_SEMITONES
    return math.copysign(min(MOST_SEMITONES, note), slope_deg)


def loudness(semis: float) -> float:
    """Low notes play louder and high ones softer, so that they sound alike."""
    return 2.0 ** (-semis / 24.0)


class SteerPlanner(TickPlanner):
    """Decides which tick is due for a bearing. In the middle there is none, because the choir plays there."""

    def reset(self) -> None:
        super().reset()
        self.zone = 'ticks'

    def _find_zone(self, cue: DriveCue) -> str:
        off = abs(cue.azimuth_deg)
        if off > (BEHIND_BACK_DEG if self.zone == 'behind' else BEHIND_DEG):
            return 'behind'
        if not cue.side_only and off <= (MIDDLE_OUT_DEG if self.zone == 'tone' else MIDDLE_DEG):
            return 'tone'
        return 'ticks'

    def plan(self, now: float, cue: DriveCue) -> Tick | None:
        zone = self._find_zone(cue)
        if zone != self._mode:
            super().reset()
            self._mode = self.zone = zone
        if zone == 'tone':
            self.next_due = now + 0.02
            return None
        if zone == 'behind':
            return Tick('behind', BEHIND_PERIOD_S) if self._advance(now, BEHIND_PERIOD_S) else None
        gap = 1.0 / (SLOWEST_HZ if cue.side_only else tick_rate_hz(cue.azimuth_deg, MIDDLE_DEG))
        return Tick('level', gap) if self._advance(now, gap) else None


def _sway(t: float, k: int) -> float:
    """Between 0 and 1, never in the same rhythm twice."""
    return 0.5 + 0.5 * math.sin(t * (0.9 + k * 0.23) + k * 2.1) * math.sin(t * (0.37 + k * 0.11) + k * 4.7)


def choir_levels(now: float) -> tuple[float, ...]:
    """How loud each voice of the choir is, one for each of ``CHOIR_RATIOS``."""
    whole = LEAST_WHOLE + (1.0 - LEAST_WHOLE) * _sway(now, 7)
    return tuple(amount * (LEAST_VOICE + (1.0 - LEAST_VOICE) * _sway(now, k)) * whole for amount, k in _AMOUNTS)


class ChoirVoices:
    """The choir as one looping sine for each voice, on a 3D source of its own. Nothing is made before it sounds."""

    def __init__(self, sy: Any, ctx: Any) -> None:
        self._sy, self._ctx = sy, ctx
        self._source: Any = None
        self._buffers: list[Any] = []
        self._voices: list[Any] = []
        self._silent = True

    def _make(self) -> None:
        self._source = self._sy.Source3D(self._ctx, self._sy.PannerStrategy.HRTF)
        for hz in _LOOPS_HZ:
            wave = [math.sin(2.0 * math.pi * hz * i / SAMPLE_RATE) for i in range(SAMPLE_RATE)]
            self._buffers.append(self._sy.Buffer.from_encoded_data(_encode_wav_mono(wave, peak_target=_WAV_PEAK)))
            voice = self._sy.BufferGenerator(self._ctx)
            self._voices.append(voice)
            voice.gain.value = 0.0
            voice.buffer.value = self._buffers[-1]
            voice.looping.value = True
            self._source.add_generator(voice)

    def update(self, position: tuple[float, float, float], levels: tuple[float, ...], pitch: float, gain: float) -> None:
        if gain <= 0.0 and self._silent:
            return
        if self._source is None:
            self._make()
        self._silent = gain <= 0.0
        self._source.position.value = position
        for voice, ratio, hz, level in zip(self._voices, CHOIR_RATIOS, _LOOPS_HZ, levels):
            voice.pitch_bend.value = ratio * pitch * CHOIR_HZ / hz
            voice.gain.value = level * max(0.0, gain) / _WAV_PEAK

    def close(self) -> None:
        for voice in self._voices:
            try:
                self._source.remove_generator(voice)
            except Exception:
                pass
        for thing in (*self._voices, *self._buffers, self._source):
            try:
                if thing is not None:
                    thing.dec_ref()
            except Exception:
                pass
        self._voices, self._buffers, self._source, self._silent = [], [], None, True
