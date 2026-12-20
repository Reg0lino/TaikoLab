"""Guarded TaikoLab T2.1 patch. Run from the repository root with project Python."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

BRANCH = "feat/midi-alignment-refinement"
GUARDS = {
    "src/taikolab/ingest/tab_sync.py": "0adb352d224f842b04fa90992c5a0d042342bd30",
    "src/taikolab/ingest/gp_parser.py": "9f4a6cf2c6ca908582312a45609d6e839061f99f",
    "pyproject.toml": "7f8b0c0863967e30043ad868dde3b963656f5694",
    "tests/test_tab_sync.py": "ab40cdd2affdb503cac4471b839b64eb21d2604d",
}
TODO_SHA = "6e765a457e1e49af1fbb4f8ff2e08a0bcd16c4f0"
LANDMARK = b"## A/B \xe2\x80\x94 already implemented; retain as regression contracts"
PLAN = """## Alignment refinement addendum — T2/T3 experiment order

Both MIDI and Guitar Pro accompany the recording in the primary workflow. Audio-only remains compatible, but is not the target of this sprint.

- [ ] T2.1: pure immutable source-note/bar map and sparse class-aware one-to-one matcher. Validate synthetic fixtures and the real mido round trip; do not change production alignment selection.
- [ ] T2.2: persist versioned score-to-audio map, exact source identities and source-to-output lineage. Reconcile MIDI/GP repeats, alternate endings, meter, role mappings and lead-ins before alignment. Preserve old caches and manual work. Unmarked pickups or mismatched structure must not be guessed.
- [ ] T2.2/T2.3: exact pins and authoritative MIDI geometry downstream; report local match coverage, residuals, alternate phase and uncertainty. Calibrate feature time coordinates (decode, FFT windows, filters, stems) with known signals. Finish T1 trusted anchors/holdout in parallel.
- [ ] T3.1: compare direct symbolic-to-audio alignment (Peter/Hu/Widmer 2026, https://arxiv.org/abs/2605.20014; Parangonar) with existing SyncToolbox/rolling DP in an isolated experiment; piano results are not rock validation. Use independent annotations and baseline/candidate diagnostics.
- [ ] T3.2: independent drum, bass and guitar evidence (optional vocal evidence if scored); estimate tuning/transposition, distinctive phrase/GP section landmarks, confidence-weight local sources, and use raw existing detector activations where useful.
- [ ] T3.3: bounded bidirectional time/rate search, exact constraints, robust monotone fitting; distinguish systematic instrument/attack timing from overall tempo drift. Candidate repair must win on withheld evidence and preserve accepted topology.
- [ ] T3.4: test recording-specific percussion templates seeded by strong matches; only consider constrained NMF or switching state-space/particle methods if cheaper alternatives fail. Never accept self-reinforcing unverified matches.
- [ ] T4: cached confidence review, selective repair, undo and independent TJA timing round-trip, as already planned.
- [ ] Resource budget: no new mandatory model or GPU install, no dataset downloads by the app, and no new dependencies for T2. Optional research packages belong in a separate environment until measured. Decode/cache only as needed; bounded sparse search, chunked features, selective fallback and measured wall time/peak memory/cache size on Standard CPU. Reject any major package-size increase without review. Use small opt-in subsets of public datasets plus synthetic fixtures and actual local rock recordings; no uploads or redistribution of the user's music.

This is a refinement of the existing roadmap, not a completed implementation or a measured accuracy claim.

"""


FILES = {'src/taikolab/ingest/alignment/__init__.py': '"""CPU-first score alignment foundations. Not wired into the production solver yet."""\n', 'src/taikolab/ingest/alignment/matching.py': '"""Sparse, class-aware, ordered one-to-one event matching.\n\nWithin each class, maximize the number of eligible matches, then minimize\ntotal absolute timing residual. Different instruments can coincide or cross\nin time. Matching is evidence, not proof of a correct musical phase.\n"""\nfrom __future__ import annotations\n\nfrom bisect import bisect_left, bisect_right\nfrom dataclasses import dataclass\nfrom math import isfinite\nfrom typing import Sequence\n\n\n@dataclass(frozen=True)\nclass TimedEvent:\n    time_sec: float\n    event_class: str\n\n\n@dataclass(frozen=True)\nclass EventMatch:\n    expected_index: int\n    actual_index: int\n    event_class: str\n    residual_sec: float  # actual minus expected; positive means audio is later\n\n\n@dataclass(frozen=True)\nclass MatchResult:\n    matches: tuple[EventMatch, ...]\n    unmatched_expected: tuple[int, ...]\n    unmatched_actual: tuple[int, ...]\n\n    @property\n    def recall(self) -> float | None:\n        n = len(self.matches) + len(self.unmatched_expected)\n        return len(self.matches) / n if n else None\n\n    @property\n    def precision(self) -> float | None:\n        n = len(self.matches) + len(self.unmatched_actual)\n        return len(self.matches) / n if n else None\n\n\n@dataclass(frozen=True)\nclass _State:\n    count: int\n    error: float\n    previous: int\n    match: EventMatch | None\n\n\ndef _group(events: Sequence[TimedEvent]) -> dict[str, list[tuple[float, int]]]:\n    out: dict[str, list[tuple[float, int]]] = {}\n    for i, event in enumerate(events):\n        if not isfinite(event.time_sec) or not isinstance(event.event_class, str) or not event.event_class:\n            raise ValueError("Events need finite time and a nonempty class")\n        out.setdefault(event.event_class, []).append((event.time_sec, i))\n    for group in out.values():\n        group.sort()\n    return out\n\n\ndef match_ordered(\n    expected: Sequence[TimedEvent],\n    actual: Sequence[TimedEvent],\n    tolerance_sec: float = 0.035,\n    *,\n    max_candidate_pairs: int = 100_000,\n) -> MatchResult:\n    """Exact lexicographic objective per class; sparse O(K log M) search.\n\n    K is the number of candidate pairs in tolerance, M the actual event\n    count. Pair budget bounds pathological memory usage; fail explicitly\n    rather than silently returning incomplete metrics. Negative projected\n    times are legal. Original input indices are returned.\n    """\n    if not isfinite(tolerance_sec) or tolerance_sec < 0:\n        raise ValueError("Tolerance must be finite and nonnegative")\n    if not isinstance(max_candidate_pairs, int) or max_candidate_pairs <= 0:\n        raise ValueError("Candidate pair budget must be a positive integer")\n    exp_groups, act_groups = _group(expected), _group(actual)\n    selected: list[EventMatch] = []\n    total_pairs = 0\n    for cls, ex in sorted(exp_groups.items()):\n        ac = act_groups.get(cls, [])\n        if not ac:\n            continue\n        times = [t for t, _ in ac]\n        states = [_State(0, 0.0, -1, None)]\n        tree = [0] * (len(ac) + 1)\n\n        def better(a: int, b: int) -> bool:\n            x, y = states[a], states[b]\n            return (x.count, -x.error, -a) > (y.count, -y.error, -b)\n\n        def prefix(n: int) -> int:\n            best = 0\n            while n:\n                if better(tree[n], best):\n                    best = tree[n]\n                n -= n & -n\n            return best\n\n        def update(n: int, state: int) -> None:\n            while n < len(tree):\n                if better(state, tree[n]):\n                    tree[n] = state\n                n += n & -n\n\n        for t, ei in ex:\n            low = bisect_left(times, t - tolerance_sec)\n            high = bisect_right(times, t + tolerance_sec)\n            total_pairs += high - low\n            if total_pairs > max_candidate_pairs:\n                raise ValueError("Event match candidate budget exceeded")\n            pending = []\n            for j in range(low, high):\n                at, ai = ac[j]\n                residual = at - t\n                prev = prefix(j)  # strictly earlier actual index in sorted class\n                p = states[prev]\n                states.append(_State(p.count + 1, p.error + abs(residual), prev,\n                                     EventMatch(ei, ai, cls, residual)))\n                pending.append((j + 1, len(states) - 1))\n            # Delay updates: this expected event cannot be used twice.\n            for j, state in pending:\n                update(j, state)\n\n        cursor = prefix(len(ac))\n        while cursor:\n            state = states[cursor]\n            assert state.match is not None\n            selected.append(state.match)\n            cursor = state.previous\n\n    selected.sort(key=lambda m: (expected[m.expected_index].time_sec, m.expected_index))\n    used_e = {m.expected_index for m in selected}\n    used_a = {m.actual_index for m in selected}\n    return MatchResult(tuple(selected),\n                       tuple(i for i in range(len(expected)) if i not in used_e),\n                       tuple(i for i in range(len(actual)) if i not in used_a))\n', 'src/taikolab/ingest/alignment/score_map.py': '"""Immutable, unwarped MIDI geometry.\n\nAll tick coordinates are source coordinates. Bar IDs are zero-based within\none source MIDI; pair them with its fingerprint when persisting them.\nA MIDI file alone cannot reveal an unmarked anacrusis or repeat expansion.\n"""\nfrom __future__ import annotations\n\nfrom bisect import bisect_right\nfrom dataclasses import dataclass\nfrom fractions import Fraction\nfrom hashlib import sha256\nfrom io import BytesIO\nfrom pathlib import Path\nfrom typing import Any\n\n\n@dataclass(frozen=True)\nclass ScoreBar:\n    bar_id: int\n    start_tick: Fraction\n    end_tick: Fraction\n    numerator: int\n    denominator: int\n    nominal_end_tick: Fraction\n\n    @property\n    def is_partial(self) -> bool:\n        return self.end_tick != self.nominal_end_tick\n\n    def fraction_at(self, tick: int | Fraction) -> Fraction:\n        """Fraction of the actual source span; not an inferred pickup phase."""\n        if not self.start_tick <= tick < self.end_tick:\n            raise ValueError("Event lies outside the half-open source bar")\n        return (Fraction(tick) - self.start_tick) / (self.end_tick - self.start_tick)\n\n\n@dataclass(frozen=True)\nclass ScoreEvent:\n    track_index: int\n    message_index: int\n    channel: int\n    pitch: int\n    velocity: int\n    tick: int\n    bar_id: int\n    bar_fraction: Fraction\n\n    @property\n    def event_id(self) -> tuple[int, int]:\n        return self.track_index, self.message_index\n\n\n@dataclass(frozen=True)\nclass TempoPoint:\n    tick: int\n    microseconds_per_quarter: int\n    elapsed_microseconds: Fraction\n\n\n@dataclass(frozen=True)\nclass ScoreMap:\n    ticks_per_quarter: int\n    end_tick: int\n    bars: tuple[ScoreBar, ...]\n    events: tuple[ScoreEvent, ...]\n    tempo_points: tuple[TempoPoint, ...]\n    source_sha256: str | None = None\n\n    def seconds_at(self, tick: int | Fraction) -> float:\n        if not 0 <= tick <= self.end_tick:\n            raise ValueError("Tick outside source score")\n        starts = tuple(p.tick for p in self.tempo_points)\n        p = self.tempo_points[bisect_right(starts, tick) - 1]\n        elapsed = p.elapsed_microseconds + (\n            Fraction(tick - p.tick) * p.microseconds_per_quarter / self.ticks_per_quarter\n        )\n        return float(elapsed / 1_000_000)\n\n\ndef _register(mapping: dict, tick: int, value: Any, kind: str) -> None:\n    if tick in mapping and mapping[tick] != value:\n        raise ValueError(f"Conflicting {kind} messages at MIDI tick {tick}")\n    mapping[tick] = value\n\n\ndef build_score_map(midi: Any, *, source_sha256: str | None = None) -> ScoreMap:\n    """Read a mido MidiFile-like object without altering it.\n\n    Preserve every positive-velocity note-on, including simultaneous and\n    repeated notes. No instrument filtering, quantization or deduplication.\n    Meter changes inside a nominal bar end that bar at the change. Terminal\n    partial bars retain their actual extent and nominal length. No guessing\n    of unmarked pickups. Conflicting metadata is rejected, not resolved\n    silently. Format 2 and SMPTE time divisions are unsupported.\n    """\n    tpq = midi.ticks_per_beat\n    if midi.type not in (0, 1) or not isinstance(tpq, int) or tpq <= 0:\n        raise ValueError("Expected a synchronous PPQ MIDI (type 0 or 1)")\n    tempos: dict[int, int] = {}\n    meters: dict[int, tuple[int, int]] = {}\n    notes: list[tuple[int, int, int, int, int, int]] = []\n    end_tick = 0\n    for ti, track in enumerate(midi.tracks):\n        tick = 0\n        for mi, msg in enumerate(track):\n            if not isinstance(msg.time, int) or msg.time < 0:\n                raise ValueError("MIDI delta times must be nonnegative integer ticks")\n            tick += msg.time\n            if msg.type == "set_tempo":\n                if msg.tempo <= 0:\n                    raise ValueError("MIDI tempo must be positive")\n                _register(tempos, tick, msg.tempo, "tempo")\n            elif msg.type == "time_signature":\n                num, den = msg.numerator, msg.denominator\n                if num <= 0 or den <= 0 or den & (den - 1):\n                    raise ValueError("Invalid MIDI time signature")\n                _register(meters, tick, (num, den), "meter")\n            elif msg.type == "note_on" and msg.velocity > 0:\n                notes.append((tick, ti, mi, msg.channel, msg.note, msg.velocity))\n        end_tick = max(end_tick, tick)\n    if any(note[0] >= end_tick for note in notes):\n        raise ValueError("Note-on at terminal MIDI tick has no source span")\n    tempos.setdefault(0, 500_000)\n    meters.setdefault(0, (4, 4))\n\n    tempo_points: list[TempoPoint] = []\n    elapsed = Fraction(0)\n    last_tick = 0\n    last_tempo = tempos[0]\n    for tick, tempo in sorted(tempos.items()):\n        elapsed += Fraction((tick - last_tick) * last_tempo, tpq)\n        tempo_points.append(TempoPoint(tick, tempo, elapsed))\n        last_tick, last_tempo = tick, tempo\n\n    # Redundant signatures do not introduce new bar boundaries.\n    canonical_meters: dict[int, tuple[int, int]] = {}\n    previous = None\n    for tick, meter in sorted(meters.items()):\n        if meter != previous:\n            canonical_meters[tick] = meter\n        previous = meter\n    meters = canonical_meters\n    bars: list[ScoreBar] = []\n    meter_ticks = sorted(meters)\n    start = Fraction(0)\n    while start < end_tick:\n        meter_index = bisect_right(meter_ticks, start) - 1\n        num, den = meters[meter_ticks[meter_index]]\n        nominal_end = start + Fraction(tpq * 4 * num, den)\n        end = min(nominal_end, Fraction(end_tick))\n        if meter_index + 1 < len(meter_ticks):\n            end = min(end, Fraction(meter_ticks[meter_index + 1]))\n        bars.append(ScoreBar(len(bars), start, end, num, den, nominal_end))\n        start = end\n\n    starts = [bar.start_tick for bar in bars]\n    events: list[ScoreEvent] = []\n    for tick, ti, mi, ch, pitch, velocity in sorted(notes):\n        bar = bars[bisect_right(starts, tick) - 1]\n        events.append(ScoreEvent(ti, mi, ch, pitch, velocity, tick,\n                                 bar.bar_id, bar.fraction_at(tick)))\n    return ScoreMap(tpq, end_tick, tuple(bars), tuple(events),\n                    tuple(tempo_points), source_sha256)\n\n\ndef read_score_map(path: str | Path) -> ScoreMap:\n    """Fingerprint and parse the same bytes using the existing mido dependency."""\n    import mido\n\n    data = Path(path).read_bytes()\n    midi = mido.MidiFile(file=BytesIO(data))\n    return build_score_map(midi, source_sha256=sha256(data).hexdigest())\n', 'tests/test_alignment_matching.py': 'import itertools\nimport random\nimport unittest\n\nfrom taikolab.ingest.alignment.matching import TimedEvent as E, match_ordered\n\n\nclass OrderedMatchingTests(unittest.TestCase):\n    def test_single_transient_cannot_satisfy_two_expected_hits(self):\n        result = match_ordered([E(1.0, "kick"), E(1.025, "kick")],\n                               [E(1.02, "kick")])\n        self.assertEqual(len(result.matches), 1)\n        self.assertEqual(result.matches[0].expected_index, 1)\n        self.assertAlmostEqual(result.matches[0].residual_sec, -0.005)\n        self.assertEqual(result.unmatched_expected, (0,))\n        self.assertEqual(result.recall, 0.5)\n        self.assertEqual(result.precision, 1.0)\n\n    def test_class_swaps_and_simultaneous_instruments(self):\n        result = match_ordered([E(1, "kick"), E(1, "snare"), E(2, "snare")],\n                               [E(1.01, "snare"), E(0.99, "kick"), E(2, "kick")])\n        self.assertEqual([(m.expected_index, m.actual_index) for m in result.matches],\n                         [(0, 1), (1, 0)])\n        self.assertEqual(result.unmatched_expected, (2,))\n        self.assertEqual(result.unmatched_actual, (2,))\n        self.assertAlmostEqual(result.matches[0].residual_sec, -0.01)\n\n    def test_maximize_cardinality_before_minimizing_error(self):\n        result = match_ordered([E(0.125, "kick"), E(0.25, "kick")],\n                               [E(0, "kick"), E(0.125, "kick")], 0.125)\n        self.assertEqual(len(result.matches), 2)\n\n    def test_order_and_missing_extra_events(self):\n        result = match_ordered([E(3, "kick"), E(1, "kick"), E(2, "kick")],\n                               [E(3.01, "kick"), E(0.99, "kick"), E(4, "kick")])\n        self.assertEqual([(m.expected_index, m.actual_index) for m in result.matches],\n                         [(1, 1), (0, 0)])\n        self.assertEqual(result.unmatched_expected, (2,))\n        self.assertEqual(result.unmatched_actual, (2,))\n\n    def test_repeated_pattern_is_not_a_phase_confidence_measure(self):\n        # Equal-quality competing phases must not be interpreted as certainty.\n        exp = [E(1, "kick"), E(2, "kick")]\n        actual = [E(1, "kick"), E(2, "kick"), E(3, "kick")]\n        early = match_ordered(exp, actual, 0)\n        late = match_ordered([E(e.time_sec + 1, e.event_class) for e in exp], actual, 0)\n        self.assertEqual(early.recall, late.recall)\n        self.assertEqual(early.precision, late.precision)\n        self.assertNotEqual(early.matches, late.matches)\n\n    def test_no_evidence_and_input_validation(self):\n        self.assertIsNone(match_ordered([], []).recall)\n        self.assertIsNone(match_ordered([], []).precision)\n        self.assertEqual(match_ordered([E(1, "kick")], []).recall, 0)\n        for invalid in [float("nan"), -1, float("inf")]:\n            with self.assertRaises(ValueError):\n                match_ordered([], [], invalid)\n        with self.assertRaises(ValueError):\n            match_ordered([E(float("nan"), "kick")], [])\n        with self.assertRaisesRegex(ValueError, "budget"):\n            match_ordered([E(1, "kick")] * 2, [E(1, "kick")] * 2,\n                          max_candidate_pairs=3)\n\n    def test_sparse_match_agrees_with_exhaustive_small_cases(self):\n        rng = random.Random(42)\n        for _ in range(100):\n            e = sorted(rng.choices(range(10), k=rng.randint(0, 5)))\n            a = sorted(rng.choices(range(10), k=rng.randint(0, 5)))\n            # Binary-exact values prevent floating point tie ambiguity.\n            expected = [E(t / 8, "kick") for t in e]\n            actual = [E(t / 8, "kick") for t in a]\n            result = match_ordered(expected, actual, 0.25)\n            best = (0, 0)\n            for n in range(1, min(len(e), len(a)) + 1):\n                for ei in itertools.combinations(range(len(e)), n):\n                    for ai in itertools.combinations(range(len(a)), n):\n                        errors = [abs(e[i] - a[j]) for i, j in zip(ei, ai)]\n                        if all(d <= 2 for d in errors):\n                            best = max(best, (n, -sum(errors)))\n            got = (len(result.matches), -sum(abs(m.residual_sec) * 8 for m in result.matches))\n            self.assertEqual(got, best, (e, a))\n', 'tests/test_alignment_score_map.py': 'from fractions import Fraction\nimport hashlib\nfrom pathlib import Path\nimport tempfile\nfrom types import SimpleNamespace as NS\nimport unittest\n\nfrom taikolab.ingest.alignment.score_map import build_score_map, read_score_map\n\n\ndef midi(*tracks, tpq=480, kind=1):\n    return NS(ticks_per_beat=tpq, type=kind, tracks=tracks)\n\n\ndef track(*messages):\n    """Fixture events use absolute ticks, then become MIDI delta messages."""\n    out = []\n    previous = 0\n    for tick, kind, fields in messages:\n        out.append(NS(type=kind, time=tick - previous, **fields))\n        previous = tick\n    return out\n\n\ndef note(tick, pitch=36, channel=9, velocity=90):\n    return tick, "note_on", dict(channel=channel, note=pitch, velocity=velocity)\n\n\ndef meter(tick, num, den):\n    return tick, "time_signature", dict(numerator=num, denominator=den)\n\n\ndef tempo(tick, us):\n    return tick, "set_tempo", dict(tempo=us)\n\n\ndef end(tick):\n    return tick, "end_of_track", {}\n\n\nclass ScoreMapTests(unittest.TestCase):\n    def test_unequal_hits_offbeat_and_silence(self):\n        # 2 + 6 hits across 2 bars: the legacy equal-slice assumption\n        # would assign the first two hits of bar 1 to bar 0.\n        score = build_score_map(midi(track(\n            note(480), note(1440), note(2160), note(2400), note(2640),\n            note(2880), note(3120), note(3360), end(5760),\n        )))\n        self.assertEqual([e.bar_id for e in score.events], [0, 0] + [1] * 6)\n        self.assertEqual(score.events[0].bar_fraction, Fraction(1, 4))\n        self.assertEqual(score.events[2].bar_fraction, Fraction(1, 8))\n        self.assertEqual(len(score.bars), 3)  # last bar is silent\n        self.assertEqual(score.bars[2].start_tick, 3840)\n        self.assertNotEqual([e.bar_id for e in score.events], [0] * 4 + [1] * 4)\n\n    def test_meter_change_explicit_partial_and_silent_bar(self):\n        score = build_score_map(midi(\n            track(meter(0, 4, 4), meter(480, 6, 8), meter(1920, 3, 4), end(3660)),\n            track(note(0), note(480), note(1920), note(3600), end(3660)),\n        ))\n        self.assertEqual([(b.start_tick, b.end_tick, b.numerator, b.denominator)\n                          for b in score.bars],\n                         [(0, 480, 4, 4), (480, 1920, 6, 8),\n                          (1920, 3360, 3, 4), (3360, 3660, 3, 4)])\n        self.assertEqual([b.is_partial for b in score.bars], [True, False, False, True])\n        self.assertEqual([e.bar_id for e in score.events], [0, 1, 2, 3])\n        self.assertEqual(score.events[-1].bar_fraction, Fraction(4, 5))\n\n    def test_tempo_change_does_not_change_bar_or_fraction(self):\n        score = build_score_map(midi(\n            track(tempo(0, 500000), tempo(960, 1000000), end(1920)),\n            track(note(1440), end(1920)),\n        ))\n        self.assertEqual(score.events[0].bar_fraction, Fraction(3, 4))\n        self.assertEqual(score.seconds_at(960), 1.0)\n        self.assertEqual(score.seconds_at(1440), 2.0)\n        self.assertEqual(score.seconds_at(1920), 3.0)\n        self.assertEqual(len(score.bars), 1)\n\n    def test_concurrent_tracks_and_repeated_notes_have_unique_ids(self):\n        score = build_score_map(midi(\n            track(note(0), note(0), note(240, pitch=38), end(1920)),\n            track(note(0, channel=0, pitch=60), note(240, velocity=0), end(1920)),\n        ))\n        self.assertEqual(len(score.events), 4)\n        self.assertEqual(len({e.event_id for e in score.events}), 4)\n        self.assertEqual(sum(e.tick == 0 for e in score.events), 3)\n\n    def test_fractional_bar_boundaries_are_not_rounded(self):\n        score = build_score_map(midi(track(meter(0, 1, 8), note(1), end(5)), tpq=3))\n        self.assertEqual([b.end_tick for b in score.bars],\n                         [Fraction(3, 2), 3, Fraction(9, 2), 5])\n\n    def test_repeated_identical_signature_does_not_split_a_bar(self):\n        score = build_score_map(midi(track(meter(0, 4, 4), meter(480, 4, 4),\n                                           end(1920))))\n        self.assertEqual(len(score.bars), 1)\n\n    def test_conflicting_meter_or_tempo_is_not_guessed(self):\n        for a, b in [(meter(0, 4, 4), meter(0, 6, 8)),\n                     (tempo(0, 500000), tempo(0, 250000))]:\n            with self.assertRaisesRegex(ValueError, "Conflicting"):\n                build_score_map(midi(track(a, end(1920)), track(b, end(1920))))\n\n    def test_invalid_timing_formats_and_terminal_event(self):\n        for source in [midi(kind=2), midi(tpq=-30), midi(track(note(0), end(0)))]:\n            with self.assertRaises(ValueError):\n                build_score_map(source)\n\n    def test_source_bytes_and_real_mido_roundtrip(self):\n        try:\n            import mido\n        except ImportError:\n            self.skipTest("mido is not installed in this test environment")\n        with tempfile.TemporaryDirectory() as tmp:\n            path = Path(tmp) / "test.mid"\n            source = mido.MidiFile(ticks_per_beat=480)\n            source.add_track().extend([\n                mido.MetaMessage("time_signature", numerator=6, denominator=8, time=0),\n                mido.Message("note_on", channel=9, note=36, velocity=90, time=240),\n                mido.Message("note_off", channel=9, note=36, time=120),\n                mido.MetaMessage("end_of_track", time=1080),\n            ])\n            source.save(path)\n            score = read_score_map(path)\n            self.assertEqual(score.source_sha256, hashlib.sha256(path.read_bytes()).hexdigest())\n            self.assertEqual(score.events[0].bar_fraction, Fraction(1, 6))\n            self.assertEqual(score.bars[0].end_tick, 1440)\n            self.assertFalse(score.bars[0].is_partial)\n'}

def git(*args: str) -> str:
    result = subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8")
    return result.stdout.strip()


def canonical(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def checked_path(root: Path, relative: str) -> Path:
    path = root / relative
    if not path.resolve().is_relative_to(root):
        raise RuntimeError(f"Unsafe path: {relative}")
    for parent in [path, *path.parents]:
        if parent == root:
            break
        if parent.is_symlink():
            raise RuntimeError(f"Refusing symlink: {parent}")
    return path


def atomic_replace(path: Path, contents: bytes) -> None:
    fd, name = tempfile.mkstemp(prefix=".taikolab-t2-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(contents)
        shutil.copymode(path, name)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def apply(check_only: bool) -> None:
    root = Path.cwd().resolve()
    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        raise RuntimeError("Run from the TaikoLab repository root")
    if git("branch", "--show-current") != BRANCH:
        raise RuntimeError(f"Switch to {BRANCH} before running this patch")
    for relative, expected in GUARDS.items():
        path = checked_path(root, relative)
        if not path.is_file() or blob_sha(canonical(path.read_bytes())) != expected:
            raise RuntimeError(f"Source checkpoint mismatch: {relative}; no changes made")

    new_files: dict[Path, bytes] = {}
    for relative, content in FILES.items():
        path = checked_path(root, relative)
        payload = content.encode("utf-8")
        compile(content, relative, "exec")
        if path.exists():
            if not path.is_file() or canonical(path.read_bytes()) != payload:
                raise RuntimeError(f"Existing file differs: {relative}; no changes made")
        else:
            new_files[path] = payload

    todo = checked_path(root, "TODO.md")
    original = todo.read_bytes()
    norm = canonical(original)
    insertion = PLAN.encode("utf-8")
    if insertion in norm:
        if blob_sha(norm.replace(insertion, b"", 1)) != TODO_SHA:
            raise RuntimeError("TODO.md differs from the expected patched version")
        todo_new = original
    else:
        if blob_sha(norm) != TODO_SHA or norm.count(LANDMARK) != 1:
            raise RuntimeError("TODO.md checkpoint mismatch; no changes made")
        todo_new = norm.replace(LANDMARK, insertion + LANDMARK, 1)
        if b"\r\n" in original:
            todo_new = todo_new.replace(b"\n", b"\r\n")

    todo_changed = todo_new != original
    if not new_files and not todo_changed:
        print("T2.1 already applied; no changes made.")
        return
    print(f"Validated: {len(new_files)} new files, TODO update={todo_changed}")
    if check_only:
        print("Check only: no files changed.")
        return

    backup_base = checked_path(root, ".taikolab_patch_backup")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    backup = backup_base / f"T2_1-alignment-foundations-{stamp}"
    backup.mkdir(parents=True, exist_ok=False)
    if todo_changed:
        shutil.copy2(todo, backup / "TODO.md")
    manifest = {
        "branch": BRANCH,
        "head": git("rev-parse", "HEAD"),
        "new_files": [p.relative_to(root).as_posix() for p in new_files],
        "backed_up_files": ["TODO.md"] if todo_changed else [],
    }
    (backup / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                          encoding="utf-8")
    created: list[Path] = []
    changed_todo = False
    try:
        for path, payload in new_files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                created.append(path)
                stream.write(payload)
        if todo_changed:
            if todo.read_bytes() != original:
                raise RuntimeError("TODO.md changed during application")
            atomic_replace(todo, todo_new)
            changed_todo = True
        for path, payload in new_files.items():
            if path.read_bytes() != payload:
                raise RuntimeError(f"Post-write verification failed: {path}")
        if todo.read_bytes() != todo_new:
            raise RuntimeError("Post-write TODO.md verification failed")
    except BaseException:
        # Avoid removing someone else's concurrently created files.
        for path in reversed(created):
            path.unlink(missing_ok=True)
        if changed_todo:
            atomic_replace(todo, original)
        raise
    print("T2.1 applied. Production importer and requirements unchanged.")
    print(f"Backup/manifest: {backup.relative_to(root)}")
    print("Run focused tests, then your normal full pytest suite.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate without writing")
    args = parser.parse_args()
    try:
        apply(args.check)
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"Patch stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
