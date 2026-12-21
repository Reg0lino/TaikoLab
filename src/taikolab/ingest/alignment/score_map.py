"""Immutable, unwarped MIDI geometry.

All tick coordinates are source coordinates. Bar IDs are zero-based within
one source MIDI; pair them with its fingerprint when persisting them.
A MIDI file alone cannot reveal an unmarked anacrusis or repeat expansion.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ScoreBar:
    bar_id: int
    start_tick: Fraction
    end_tick: Fraction
    numerator: int
    denominator: int
    nominal_end_tick: Fraction

    @property
    def is_partial(self) -> bool:
        return self.end_tick != self.nominal_end_tick

    def fraction_at(self, tick: int | Fraction) -> Fraction:
        """Fraction of the actual source span; not an inferred pickup phase."""
        if not self.start_tick <= tick < self.end_tick:
            raise ValueError("Event lies outside the half-open source bar")
        return (Fraction(tick) - self.start_tick) / (self.end_tick - self.start_tick)


@dataclass(frozen=True)
class ScoreEvent:
    track_index: int
    message_index: int
    channel: int
    pitch: int
    velocity: int
    tick: int
    bar_id: int
    bar_fraction: Fraction

    @property
    def event_id(self) -> tuple[int, int]:
        return self.track_index, self.message_index


@dataclass(frozen=True)
class TempoPoint:
    tick: int
    microseconds_per_quarter: int
    elapsed_microseconds: Fraction


@dataclass(frozen=True)
class ScoreMap:
    ticks_per_quarter: int
    end_tick: int
    bars: tuple[ScoreBar, ...]
    events: tuple[ScoreEvent, ...]
    tempo_points: tuple[TempoPoint, ...]
    source_sha256: str | None = None

    def seconds_at(self, tick: int | Fraction) -> float:
        if not 0 <= tick <= self.end_tick:
            raise ValueError("Tick outside source score")
        starts = tuple(p.tick for p in self.tempo_points)
        p = self.tempo_points[bisect_right(starts, tick) - 1]
        elapsed = p.elapsed_microseconds + (
            Fraction(tick - p.tick) * p.microseconds_per_quarter / self.ticks_per_quarter
        )
        return float(elapsed / 1_000_000)


def _register(mapping: dict, tick: int, value: Any, kind: str) -> None:
    if tick in mapping and mapping[tick] != value:
        raise ValueError(f"Conflicting {kind} messages at MIDI tick {tick}")
    mapping[tick] = value


def build_score_map(midi: Any, *, source_sha256: str | None = None) -> ScoreMap:
    """Read a mido MidiFile-like object without altering it.

    Preserve every positive-velocity note-on, including simultaneous and
    repeated notes. No instrument filtering, quantization or deduplication.
    Meter changes inside a nominal bar end that bar at the change. Terminal
    partial bars retain their actual extent and nominal length. No guessing
    of unmarked pickups. Conflicting metadata is rejected, not resolved
    silently. Format 2 and SMPTE time divisions are unsupported.
    """
    tpq = midi.ticks_per_beat
    if midi.type not in (0, 1) or not isinstance(tpq, int) or tpq <= 0:
        raise ValueError("Expected a synchronous PPQ MIDI (type 0 or 1)")
    tempos: dict[int, int] = {}
    meters: dict[int, tuple[int, int]] = {}
    notes: list[tuple[int, int, int, int, int, int]] = []
    end_tick = 0
    for ti, track in enumerate(midi.tracks):
        tick = 0
        for mi, msg in enumerate(track):
            if not isinstance(msg.time, int) or msg.time < 0:
                raise ValueError("MIDI delta times must be nonnegative integer ticks")
            tick += msg.time
            if msg.type == "set_tempo":
                if msg.tempo <= 0:
                    raise ValueError("MIDI tempo must be positive")
                _register(tempos, tick, msg.tempo, "tempo")
            elif msg.type == "time_signature":
                num, den = msg.numerator, msg.denominator
                if num <= 0 or den <= 0 or den & (den - 1):
                    raise ValueError("Invalid MIDI time signature")
                _register(meters, tick, (num, den), "meter")
            elif msg.type == "note_on" and msg.velocity > 0:
                notes.append((tick, ti, mi, msg.channel, msg.note, msg.velocity))
        end_tick = max(end_tick, tick)
    if any(note[0] >= end_tick for note in notes):
        raise ValueError("Note-on at terminal MIDI tick has no source span")
    tempos.setdefault(0, 500_000)
    meters.setdefault(0, (4, 4))

    tempo_points: list[TempoPoint] = []
    elapsed = Fraction(0)
    last_tick = 0
    last_tempo = tempos[0]
    for tick, tempo in sorted(tempos.items()):
        elapsed += Fraction((tick - last_tick) * last_tempo, tpq)
        tempo_points.append(TempoPoint(tick, tempo, elapsed))
        last_tick, last_tempo = tick, tempo

    # Redundant signatures do not introduce new bar boundaries.
    canonical_meters: dict[int, tuple[int, int]] = {}
    previous = None
    for tick, meter in sorted(meters.items()):
        if meter != previous:
            canonical_meters[tick] = meter
        previous = meter
    meters = canonical_meters
    bars: list[ScoreBar] = []
    meter_ticks = sorted(meters)
    start = Fraction(0)
    while start < end_tick:
        meter_index = bisect_right(meter_ticks, start) - 1
        num, den = meters[meter_ticks[meter_index]]
        nominal_end = start + Fraction(tpq * 4 * num, den)
        end = min(nominal_end, Fraction(end_tick))
        if meter_index + 1 < len(meter_ticks):
            end = min(end, Fraction(meter_ticks[meter_index + 1]))
        bars.append(ScoreBar(len(bars), start, end, num, den, nominal_end))
        start = end

    starts = [bar.start_tick for bar in bars]
    events: list[ScoreEvent] = []
    for tick, ti, mi, ch, pitch, velocity in sorted(notes):
        bar = bars[bisect_right(starts, tick) - 1]
        events.append(ScoreEvent(ti, mi, ch, pitch, velocity, tick,
                                 bar.bar_id, bar.fraction_at(tick)))
    return ScoreMap(tpq, end_tick, tuple(bars), tuple(events),
                    tuple(tempo_points), source_sha256)


def read_score_map(path: str | Path) -> ScoreMap:
    """Fingerprint and parse the same bytes using the existing mido dependency."""
    import mido

    data = Path(path).read_bytes()
    midi = mido.MidiFile(file=BytesIO(data))
    return build_score_map(midi, source_sha256=sha256(data).hexdigest())
