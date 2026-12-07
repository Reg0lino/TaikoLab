"""Timing & sync overhaul tests: joint (rate, lag), piecewise linear regularization, and 5ms flux lock."""

from pathlib import Path
import numpy as np
import soundfile as sf

from taikolab.ingest.tab_sync import (
    _extract_two_band_percussive_flux,
    _find_global_rate_and_offset,
    _regularize_warped_bars_piecewise,
    _second_pass_flux_lock_and_audit,
)
from taikolab.schemas import DrumHit


def test_joint_rate_and_offset_recovers_tempo_mismatched_song():
    # MIDI at 150 BPM (0.40s/beat), real recording plays 2.2% slower (rate=1.022) + 6.2s offset
    midi_drums = []
    for bar in range(30):
        t_bar = bar * 1.6
        midi_drums.append(DrumHit(time_sec=round(t_bar, 4), drum_class="crash" if bar % 4 == 0 else "kick", velocity=0.95))
        for b in range(1, 4):
            midi_drums.append(DrumHit(time_sec=round(t_bar + b * 0.4, 4), drum_class="snare" if b in (1, 3) else "kick", velocity=0.9))

    true_rate = 1.022
    true_lag = 6.20
    real_drums = [
        DrumHit(time_sec=round(true_rate * h.time_sec + true_lag, 4), drum_class=h.drum_class, velocity=h.velocity)
        for h in midi_drums
    ]

    rate, lag, matches, total = _find_global_rate_and_offset(midi_drums, real_drums, search_range_sec=15.0)
    assert abs(rate - true_rate) <= 0.002
    assert abs(lag - true_lag) <= 0.06
    assert matches >= int(total * 0.90)


def test_piecewise_linear_regularization_removes_dtw_bpm_wobble():
    raw_bars = [(i * 1.6, (i + 1) * 1.6, 150.0, 4, 4) for i in range(16)]
    midi_drums = [
        DrumHit(time_sec=round(i * 0.4, 4), drum_class="kick" if i % 2 == 0 else "snare", velocity=0.9)
        for i in range(64)
    ]
    real_drums = [DrumHit(time_sec=round(h.time_sec + 0.50, 4), drum_class=h.drum_class, velocity=0.9) for h in midi_drums]

    # Inject jagged +-28ms DTW wobble across knots
    rng = np.random.default_rng(7)
    knots_m = np.arange(0.0, 28.0, 1.0)
    knots_a = knots_m + 0.50 + rng.uniform(-0.028, 0.028, size=len(knots_m))

    _, smooth_a, smoothed_n = _regularize_warped_bars_piecewise(knots_m, knots_a, raw_bars, midi_drums, real_drums)
    assert smoothed_n == 16
    bar_durs = np.diff(np.interp([b[0] for b in raw_bars] + [raw_bars[-1][1]], knots_m, smooth_a))
    # All bar durations stay rock-solid within 5ms of true 1.600s (no 133-202 BPM swings!)
    assert float(np.max(np.abs(bar_durs - 1.6))) <= 0.006


def test_second_pass_two_band_flux_locks_shifted_phrase(tmp_path: Path):
    sr = 22050
    dur = 14.0
    y = np.zeros(int(sr * dur), dtype=np.float32)

    # Real kick (80Hz) and snare (900Hz) hits at true +0.030s offset on bars 0..3
    warped_bars = [(i * 1.6, (i + 1) * 1.6, 150.0, 4, 4, i * 1.6, 1.6) for i in range(8)]
    warped_drums = []
    for i in range(32):
        t_m = 0.2 + i * 0.4
        cls = "kick" if i % 2 == 0 else "snare"
        warped_drums.append(DrumHit(time_sec=t_m, drum_class=cls, velocity=0.9))
        t_real = t_m + (0.030 if i < 16 else 0.0)
        idx = int(t_real * sr)
        tt = np.arange(int(0.030 * sr), dtype=np.float32) / sr
        freq = 75.0 if cls == "kick" else 950.0
        y[idx : idx + len(tt)] += 0.85 * np.sin(2.0 * np.pi * freq * tt) * np.exp(-tt * 70.0)

    wav = tmp_path / "drums.wav"
    sf.write(str(wav), y, sr, subtype="PCM_16")
    flux = _extract_two_band_percussive_flux(wav, is_isolated_drums=True)
    assert flux is not None

    new_bars, new_drums, rep = _second_pass_flux_lock_and_audit(warped_bars, warped_drums, [], flux=flux)
    assert rep >= 1
    assert abs(new_drums[2].time_sec - (warped_drums[2].time_sec + 0.030)) <= 0.012


def test_rolling_dp_tracks_fast_intro_and_breathing_live_tempo():
    from taikolab.ingest.tab_sync import _solve_bars_rolling_dp

    # MIDI is straight 162 BPM (1.4815s/bar), 2-bar snare roll + 22 bars riff
    midi_dur = 240.0 / 162.0
    raw_bars = [(i * midi_dur, (i + 1) * midi_dur, 162.0, 4, 4) for i in range(24)]
    midi_drums = []
    for b in range(24):
        s = raw_bars[b][0]
        if b < 2:
            for k in range(8):
                midi_drums.append(DrumHit(time_sec=round(s + k * (midi_dur / 8.0), 4), drum_class="snare", velocity=0.9))
            midi_drums.append(DrumHit(time_sec=round(s, 4), drum_class="kick", velocity=0.9))
        else:
            midi_drums.append(DrumHit(time_sec=round(s, 4), drum_class="crash" if b % 2 == 0 else "kick", velocity=0.95))
            midi_drums.append(DrumHit(time_sec=round(s, 4), drum_class="kick", velocity=0.9))
            for q in range(1, 4):
                midi_drums.append(DrumHit(time_sec=round(s + q * (midi_dur / 4.0), 4), drum_class="snare" if q in (1, 3) else "kick", velocity=0.9))

    # Real band starts at 0.86s, plays 2-bar intro at ~175 BPM (1.37s/bar), then breathes from 160 -> 152 BPM!
    real_bar_starts = [0.86]
    for b in range(24):
        if b < 2:
            d = 240.0 / 175.0
        else:
            bpm_b = 160.0 - 8.0 * ((b - 2) / 21.0)
            d = 240.0 / bpm_b
        real_bar_starts.append(real_bar_starts[-1] + d)

    real_drums = []
    for h in midi_drums:
        b = min(23, int(h.time_sec / midi_dur))
        rel = (h.time_sec - raw_bars[b][0]) / midi_dur
        t_real = real_bar_starts[b] + rel * (real_bar_starts[b + 1] - real_bar_starts[b])
        real_drums.append(DrumHit(time_sec=round(t_real, 4), drum_class=h.drum_class, velocity=h.velocity))

    res = _solve_bars_rolling_dp(raw_bars, midi_drums, real_drums, duration_sec=42.0)
    assert res is not None
    km, ka, pct = res
    assert pct >= 0.95
    assert abs(float(ka[0]) - 0.86) <= 0.030
    assert abs(float(ka[2]) - real_bar_starts[2]) <= 0.030
    assert abs(float(ka[24]) - real_bar_starts[24]) <= 0.035


def test_rescue_broken_dp_islands_recovers_35pct_slow_breakdown():
    from taikolab.ingest.tab_sync import _rescue_broken_dp_islands

    # 24 bars MIDI at 180 BPM (1.3333s/bar)
    midi_dur = 240.0 / 180.0
    raw_bars = [(i * midi_dur, (i + 1) * midi_dur, 180.0, 4, 4) for i in range(24)]
    midi_drums = []
    for b in range(24):
        s = raw_bars[b][0]
        for q in range(4):
            midi_drums.append(
                DrumHit(time_sec=round(s + q * (midi_dur / 4.0), 4), drum_class="kick" if q in (0, 2) else "snare", velocity=0.9)
            )

    # Real audio: bars 0..7 at 180 BPM, bars 8..15 drop 35% slower (~117 BPM = 2.05s/bar!), bars 16..23 back to 180 BPM
    real_starts = [0.20]
    for b in range(24):
        d = (240.0 / 117.0) if (8 <= b < 16) else midi_dur
        real_starts.append(real_starts[-1] + d)

    real_drums = []
    for h in midi_drums:
        b = min(23, int(h.time_sec / midi_dur))
        rel = (h.time_sec - raw_bars[b][0]) / midi_dur
        t_r = real_starts[b] + rel * (real_starts[b + 1] - real_starts[b])
        real_drums.append(DrumHit(time_sec=round(t_r, 4), drum_class=h.drum_class, velocity=h.velocity))

    # Start with broken bar_times where bars 0..7 and 16..23 are locked accurately,
    # while bars 8..15 are wrongly spaced at straight uniform interpolation between t_8 and t_16 (Wait: uniform IS exact here unless half/half!)
    # Make bars 8..11 slower (110 BPM) and bars 12..15 faster (135 BPM) so uniform straight line is >120ms off in the middle!
    real_starts_curved = [0.20]
    for b in range(24):
        if 8 <= b < 12:
            d = 240.0 / 108.0
        elif 12 <= b < 16:
            d = 240.0 / 145.0
        else:
            d = midi_dur
        real_starts_curved.append(real_starts_curved[-1] + d)

    real_drums_curved = []
    for h in midi_drums:
        b = min(23, int(h.time_sec / midi_dur))
        rel = (h.time_sec - raw_bars[b][0]) / midi_dur
        t_r = real_starts_curved[b] + rel * (real_starts_curved[b + 1] - real_starts_curved[b])
        real_drums_curved.append(DrumHit(time_sec=round(t_r, 4), drum_class=h.drum_class, velocity=h.velocity))

    broken_bt = np.array(real_starts_curved, dtype=np.float64)
    # Corrupt middle breakdown barlines 9..15 by linearly interpolating without tempo curve
    broken_bt[8:17] = np.linspace(real_starts_curved[8], real_starts_curved[16], 9)

    rescued_bt, rescued_n = _rescue_broken_dp_islands(
        raw_bars, broken_bt, midi_drums, real_drums_curved, duration_sec=45.0
    )
    assert rescued_n >= 6
    assert abs(float(rescued_bt[12]) - real_starts_curved[12]) <= 0.035
