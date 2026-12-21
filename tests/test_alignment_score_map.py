from fractions import Fraction
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest

from taikolab.ingest.alignment.score_map import build_score_map, read_score_map


def midi(*tracks, tpq=480, kind=1):
    return NS(ticks_per_beat=tpq, type=kind, tracks=tracks)


def track(*messages):
    """Fixture events use absolute ticks, then become MIDI delta messages."""
    out = []
    previous = 0
    for tick, kind, fields in messages:
        out.append(NS(type=kind, time=tick - previous, **fields))
        previous = tick
    return out


def note(tick, pitch=36, channel=9, velocity=90):
    return tick, "note_on", dict(channel=channel, note=pitch, velocity=velocity)


def meter(tick, num, den):
    return tick, "time_signature", dict(numerator=num, denominator=den)


def tempo(tick, us):
    return tick, "set_tempo", dict(tempo=us)


def end(tick):
    return tick, "end_of_track", {}


class ScoreMapTests(unittest.TestCase):
    def test_unequal_hits_offbeat_and_silence(self):
        # 2 + 6 hits across 2 bars: the legacy equal-slice assumption
        # would assign the first two hits of bar 1 to bar 0.
        score = build_score_map(midi(track(
            note(480), note(1440), note(2160), note(2400), note(2640),
            note(2880), note(3120), note(3360), end(5760),
        )))
        self.assertEqual([e.bar_id for e in score.events], [0, 0] + [1] * 6)
        self.assertEqual(score.events[0].bar_fraction, Fraction(1, 4))
        self.assertEqual(score.events[2].bar_fraction, Fraction(1, 8))
        self.assertEqual(len(score.bars), 3)  # last bar is silent
        self.assertEqual(score.bars[2].start_tick, 3840)
        self.assertNotEqual([e.bar_id for e in score.events], [0] * 4 + [1] * 4)

    def test_meter_change_explicit_partial_and_silent_bar(self):
        score = build_score_map(midi(
            track(meter(0, 4, 4), meter(480, 6, 8), meter(1920, 3, 4), end(3660)),
            track(note(0), note(480), note(1920), note(3600), end(3660)),
        ))
        self.assertEqual([(b.start_tick, b.end_tick, b.numerator, b.denominator)
                          for b in score.bars],
                         [(0, 480, 4, 4), (480, 1920, 6, 8),
                          (1920, 3360, 3, 4), (3360, 3660, 3, 4)])
        self.assertEqual([b.is_partial for b in score.bars], [True, False, False, True])
        self.assertEqual([e.bar_id for e in score.events], [0, 1, 2, 3])
        self.assertEqual(score.events[-1].bar_fraction, Fraction(4, 5))

    def test_tempo_change_does_not_change_bar_or_fraction(self):
        score = build_score_map(midi(
            track(tempo(0, 500000), tempo(960, 1000000), end(1920)),
            track(note(1440), end(1920)),
        ))
        self.assertEqual(score.events[0].bar_fraction, Fraction(3, 4))
        self.assertEqual(score.seconds_at(960), 1.0)
        self.assertEqual(score.seconds_at(1440), 2.0)
        self.assertEqual(score.seconds_at(1920), 3.0)
        self.assertEqual(len(score.bars), 1)

    def test_concurrent_tracks_and_repeated_notes_have_unique_ids(self):
        score = build_score_map(midi(
            track(note(0), note(0), note(240, pitch=38), end(1920)),
            track(note(0, channel=0, pitch=60), note(240, velocity=0), end(1920)),
        ))
        self.assertEqual(len(score.events), 4)
        self.assertEqual(len({e.event_id for e in score.events}), 4)
        self.assertEqual(sum(e.tick == 0 for e in score.events), 3)

    def test_fractional_bar_boundaries_are_not_rounded(self):
        score = build_score_map(midi(track(meter(0, 1, 8), note(1), end(5)), tpq=3))
        self.assertEqual([b.end_tick for b in score.bars],
                         [Fraction(3, 2), 3, Fraction(9, 2), 5])

    def test_repeated_identical_signature_does_not_split_a_bar(self):
        score = build_score_map(midi(track(meter(0, 4, 4), meter(480, 4, 4),
                                           end(1920))))
        self.assertEqual(len(score.bars), 1)

    def test_conflicting_meter_or_tempo_is_not_guessed(self):
        for a, b in [(meter(0, 4, 4), meter(0, 6, 8)),
                     (tempo(0, 500000), tempo(0, 250000))]:
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                build_score_map(midi(track(a, end(1920)), track(b, end(1920))))

    def test_invalid_timing_formats_and_terminal_event(self):
        for source in [midi(kind=2), midi(tpq=-30), midi(track(note(0), end(0)))]:
            with self.assertRaises(ValueError):
                build_score_map(source)

    def test_source_bytes_and_real_mido_roundtrip(self):
        try:
            import mido
        except ImportError:
            self.skipTest("mido is not installed in this test environment")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.mid"
            source = mido.MidiFile(ticks_per_beat=480)
            source.add_track().extend([
                mido.MetaMessage("time_signature", numerator=6, denominator=8, time=0),
                mido.Message("note_on", channel=9, note=36, velocity=90, time=240),
                mido.Message("note_off", channel=9, note=36, time=120),
                mido.MetaMessage("end_of_track", time=1080),
            ])
            source.save(path)
            score = read_score_map(path)
            self.assertEqual(score.source_sha256, hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(score.events[0].bar_fraction, Fraction(1, 6))
            self.assertEqual(score.bars[0].end_tick, 1440)
            self.assertFalse(score.bars[0].is_partial)
