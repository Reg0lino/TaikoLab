"""Sprint D2 tests: Leading-edge drum attack snap, 200 BPM gallop Beat-1 disambiguation, drums.wav flux & tail-bar BPM."""

import wave
import numpy as np
import pytest
import soundfile as sf

from taikolab.arranger.quantizer import build_measure_slots
from taikolab.exporters.tja_writer import render_course_tja
from taikolab.ingest.drum_transcriber import snap_drum_hits_to_leading_edge
from taikolab.ingest.tab_sync import _find_global_drum_offset, _refine_knots_with_drum_stem_flux
from taikolab.schemas import BeatEvent, ChartDifficulty, ChartMeasure, DrumHit, SongAnalysis, TempoRegion


def test_leading_edge_snap_pulls_late_peak_to_attack(tmp_path):
    sr = 22050
    dur = 2.0
    y = np.zeros(int(sr * dur), dtype=np.float32)
    # Build kick-like transient starting at t=0.500s whose peak reaches max at t=0.520s
    i0 = int(0.500 * sr)
    ramp = np.linspace(0.05, 0.95, int(0.020 * sr), dtype=np.float32)
    tail = 0.95 * np.exp(-np.arange(int(0.080 * sr), dtype=np.float32) / (0.025 * sr))
    y[i0 : i0 + len(ramp)] = ramp * np.sin(2 * np.pi * 80 * np.arange(len(ramp)) / sr)
    y[i0 + len(ramp) : i0 + len(ramp) + len(tail)] = tail * np.sin(2 * np.pi * 65 * np.arange(len(tail)) / sr)

    wav_path = tmp_path / "kick_ramp.wav"
    sf.write(str(wav_path), y, sr, subtype="PCM_16")

    # Simulate ADTOF firing 22ms late at the peak (0.522s)
    hits = [DrumHit(time_sec=0.522, drum_class="kick", velocity=0.9)]
    snapped = snap_drum_hits_to_leading_edge(hits, wav_path)
    # Leading edge should pull back close to 0.500s (within <= 8ms)
    assert snapped[0].time_sec <= 0.508
    assert snapped[0].time_sec >= 0.495


def test_global_drum_offset_breaks_periodic_gallop_alias_with_crash():
    # Fast 200 BPM d-beat: kick every 0.300s, snare every 0.300s (+0.150s), crash ONLY at Bar 1 (0.0s, 2.4s)
    midi_drums = []
    for bar in range(6):
        bar_t = bar * 1.2
        midi_drums.append(DrumHit(time_sec=bar_t, drum_class="crash" if bar in (0, 2, 4) else "kick", velocity=0.95))
        for b in range(4):
            t = bar_t + b * 0.300
            midi_drums.append(DrumHit(time_sec=t, drum_class="kick", velocity=0.9))
            midi_drums.append(DrumHit(time_sec=t + 0.150, drum_class="snare", velocity=0.9))

    # True lag is +0.900s (3 beats = exact periodic alias for kick/snare, ONLY crash breaks the tie!)
    true_lag = 0.900
    real_drums = [
        DrumHit(time_sec=h.time_sec + true_lag, drum_class=h.drum_class, velocity=h.velocity)
        for h in midi_drums
    ]

    lag, matches, total = _find_global_drum_offset(midi_drums, real_drums, search_range_sec=5.0)
    assert abs(lag - true_lag) <= 0.010
    assert matches == total


def test_direct_drum_stem_flux_cross_correlation_aligns_fast_punk(tmp_path):
    sr = 22050
    dur = 10.0
    y = np.zeros(int(sr * dur), dtype=np.float32)

    midi_drums = []
    true_lag = 0.045  # +45ms shift in drums.wav relative to DTW knots
    for i in range(30):
        t_m = 1.0 + i * 0.250
        cls = "crash" if i % 8 == 0 else ("kick" if i % 2 == 0 else "snare")
        midi_drums.append(DrumHit(time_sec=t_m, drum_class=cls, velocity=0.9))
        t_a = t_m + true_lag
        idx = int(t_a * sr)
        tt = np.arange(int(0.025 * sr), dtype=np.float32) / sr
        y[idx : idx + len(tt)] += 0.8 * np.exp(-tt * 90.0)

    stem_path = tmp_path / "drums.wav"
    sf.write(str(stem_path), y, sr, subtype="PCM_16")

    knots_m = np.arange(0.0, 10.0, 1.0)
    knots_a = knots_m.copy()  # Start at 0.0s lag (45ms off!)
    refined_a, cnt = _refine_knots_with_drum_stem_flux(knots_m, knots_a, stem_path, midi_drums, 1.0, 8.5)
    assert cnt >= 4
    mid_err = abs(float(np.interp(5.0, knots_m, refined_a) - 5.0) - true_lag)
    assert mid_err <= 0.012


def test_quantizer_clipped_tail_bar_no_354_bpm_spike():
    # 4 bars at 120 BPM (2.0s each) + audio ends at 8.68s (leaving a 0.68s stub after bar 3's end)
    beats = []
    for m in range(5):
        beats.append(BeatEvent(time_sec=m * 2.0, is_downbeat=True))
        if m < 4:
            for b in range(1, 4):
                beats.append(BeatEvent(time_sec=m * 2.0 + b * 0.5, is_downbeat=False))
    analysis = SongAnalysis(
        song_id="tail_stub",
        title="Tail Stub",
        audio_path="a.wav",
        duration_sec=8.68,
        beats=beats,
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=8.68, bpm=120.0)],
    )
    slots = build_measure_slots(analysis)
    # Stub bar starting at 8.0s with only 0.68s (< 80% of 2.0s) must be dropped, never turning into 354 BPM!
    assert len(slots) == 4
    assert all(s.bpm < 130.0 for s in slots)


def test_tja_writer_tight_18ms_drift_guard():
    # Bar 0 at 120.0 BPM (2.00s), bars 1..5 at 121.212 BPM (1.98s -> 1.21 BPM < 2.5 deadzone, 20ms/bar drift)
    measures = [
        ChartMeasure(measure_idx=0, start_sec=0.0, end_sec=2.0, bpm=120.0, notes=[1] + [0] * 15)
    ]
    t = 2.0
    for i in range(1, 6):
        measures.append(
            ChartMeasure(measure_idx=i, start_sec=t, end_sec=t + 1.98, bpm=121.212, notes=[1] + [0] * 15)
        )
        t += 1.98
    course = ChartDifficulty(difficulty="hard", level_stars=6, measures=measures)
    lines = render_course_tja(course, initial_bpm=120.0, bpm_deadzone=2.5)
    # Because 1.21 BPM diff drifts 20ms (>18ms cap) on bar 1, writer emits #BPMCHANGE 121.212 right away
    bpm_lines = [l for l in lines if l.startswith("#BPMCHANGE ")]
    assert len(bpm_lines) >= 2


def test_drum_only_midi_with_guitar_intro_bypasses_chroma_dtw(tmp_path, monkeypatch):
    import mido
    from taikolab.ingest import tab_sync
    from taikolab.schemas import StemPaths

    # Build drum-only MIDI: 16 bars (~20s) of guitar-only silence followed by 20 bars of 200 BPM d-beat
    mid_path = tmp_path / "drum_only.mid"
    mid = mido.MidiFile(ticks_per_beat=480)
    tr = mido.MidiTrack()
    tr.append(mido.MetaMessage("set_tempo", tempo=300000, time=0))  # 200 BPM (0.3s/beat, 1.2s/bar)
    # 16 bars silent intro = 64 beats = 30720 ticks (19.2s)
    tr.append(mido.Message("note_on", channel=9, note=49, velocity=110, time=480 * 64))  # crash at 19.2s
    tr.append(mido.Message("note_on", channel=9, note=36, velocity=110, time=0))
    tr.append(mido.Message("note_off", channel=9, note=49, velocity=0, time=120))
    tr.append(mido.Message("note_off", channel=9, note=36, velocity=0, time=0))
    for _ in range(40):
        tr.append(mido.Message("note_on", channel=9, note=38, velocity=100, time=120))
        tr.append(mido.Message("note_off", channel=9, note=38, velocity=0, time=120))
        tr.append(mido.Message("note_on", channel=9, note=36, velocity=100, time=120))
        tr.append(mido.Message("note_off", channel=9, note=36, velocity=0, time=120))
    mid.tracks.append(tr)
    mid.save(str(mid_path))

    wav_path = tmp_path / "audio.wav"
    sf.write(str(wav_path), np.zeros(22050, dtype=np.float32), 22050, subtype="PCM_16")

    true_lag = 0.585
    _, midi_drums, _, _, _ = tab_sync._parse_midi_unified(mid_path)
    real_drums = [
        DrumHit(time_sec=round(h.time_sec + true_lag, 4), drum_class=h.drum_class, velocity=h.velocity)
        for h in midi_drums
    ]

    monkeypatch.setattr(tab_sync, "discover_song_files", lambda _: (wav_path, StemPaths()))
    monkeypatch.setattr(tab_sync, "get_audio_duration", lambda _: 50.0)
    monkeypatch.setattr(tab_sync, "_transcribe_real_drums_for_alignment", lambda *a, **kw: real_drums)

    analysis = tab_sync.import_midi_aligned(
        song_id="drum_only_test",
        song_dir=tmp_path,
        midi_path=mid_path,
    )
    # Must NOT drop bars 0..1; first downbeat must be near +0.585s and first crash near 19.2 + 0.585 = 19.785s!
    assert abs(analysis.beats[0].time_sec - true_lag) <= 0.050
    first_crash = next(h for h in analysis.drum_hits if h.drum_class == "crash")
    assert abs(first_crash.time_sec - (19.2 + true_lag)) <= 0.025


def test_closed_loop_phrase_convergence():
    from taikolab.ingest.tab_sync import _repair_4bar_drum_drift

    # 12 bars at 200 BPM (1.2s/bar = 14.4s total)
    raw_bars = [(i * 1.2, (i + 1) * 1.2, 200.0, 4, 4) for i in range(12)]
    midi_drums = []
    for b_idx, (b_start, _, _, _, _) in enumerate(raw_bars):
        for beat in range(4):
            t = b_start + beat * 0.300
            midi_drums.append(DrumHit(time_sec=t, drum_class="kick" if beat in (0, 2) else "snare", velocity=0.9))

    # Invert/inject a +52ms drift into bars 4..7 (middle phrase, 4.8s..9.6s)
    real_drums = []
    for h in midi_drums:
        shift = 0.052 if 4.8 <= h.time_sec < 9.6 else 0.0
        real_drums.append(DrumHit(time_sec=round(h.time_sec + shift, 4), drum_class=h.drum_class, velocity=h.velocity))

    knots_m = np.arange(0.0, 15.0, 1.0)
    knots_a = knots_m.copy()  # Initial unshifted timeline (has +52ms error in bars 4..7)

    dense_m, dense_a, repaired_cnt = _repair_4bar_drum_drift(
        knots_m, knots_a, raw_bars, midi_drums, real_drums, duration_sec=14.4
    )
    assert repaired_cnt >= 1
    # Check that residual error at the center of the drift (t=7.2s) was driven down to < 18ms
    warped_center = float(np.interp(7.2, dense_m, dense_a))
    residual_error = abs((7.2 + 0.052) - warped_center)
    assert residual_error <= 0.018
