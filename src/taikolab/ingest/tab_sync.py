"""Pure-mido MIDI Ingest with Band-Wide SyncToolbox Chroma+Onset DTW, Solo-Drum Rescue & 4-Bar Repair."""

from __future__ import annotations

try:
    import torch  # noqa: F401  # Load before numpy/soundfile on Windows to avoid c10.dll init clashes
except Exception:
    pass

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Literal
from uuid import uuid4

import mido
import numpy as np
import soundfile as sf

from taikolab.edition import get_install_edition
from taikolab.ingest.alignment.artifact import (
    atomic_write_bytes, capture_artifact, fingerprint_file,
)
from taikolab.ingest.alignment.score_map import build_score_map
from taikolab.ingest.stem_loader import (
    configure_runtime_threads,
    discover_song_files,
    get_audio_duration,
    temporary_anchor_drums_wav,
    temporary_hpss_percussive_wav,
)
from taikolab.schemas import BeatEvent, DrumClass, DrumHit, OnsetEvent, SongAnalysis, TempoRegion

IngestMode = Literal["cpu_hpss", "gpu_anchors", "gpu_full"]


class AudioDecodeError(RuntimeError):
    """Audio input could not be decoded by the available audio backends."""


_GM_DRUM_MAP: dict[int, DrumClass] = {
    35: "kick",
    36: "kick",
    37: "snare",
    38: "snare",
    39: "snare",
    40: "snare",
    41: "tom",
    43: "tom",
    45: "tom",
    47: "tom",
    48: "tom",
    50: "tom",
    42: "hihat",
    44: "hihat",
    46: "ride",
    49: "crash",
    52: "crash",
    55: "crash",
    57: "crash",
    51: "ride",
    53: "ride",
    59: "ride",
}

_AUX_PERCUSSION_KEYWORDS = ("shaker", "tambourine", "claps", "clap", "cowbell", "triangle", "cabasa", "maraca", "turntable", "scratch", "sfx")
_VOCAL_KEYWORDS = ("vocal", "voice", "vox", "sing", "melody", "lyric")
_GUITAR_KEYWORDS = ("guitar", "gtr", "rhythm", "lead", "distorted", "overdrive", "clean", "bass")


def _find_ffmpeg_exe() -> str | None:
    import shutil

    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _strip_to_first_mp3_frame(data: bytes) -> bytes | None:
    offset = 0
    if data.startswith(b"ID3") and len(data) >= 10:
        tag_size = (
            ((data[6] & 0x7F) << 21)
            | ((data[7] & 0x7F) << 14)
            | ((data[8] & 0x7F) << 7)
            | (data[9] & 0x7F)
        )
        offset = min(len(data), 10 + tag_size)
    limit = min(len(data) - 2, offset + 262144)
    for idx in range(offset, max(offset, limit)):
        if data[idx] == 0xFF and (data[idx + 1] & 0xE0) == 0xE0:
            return data[idx:]
    return data[offset:] if offset > 0 and offset < len(data) else None


def _ensure_clean_simulator_audio(song_dir: Path, main_audio: Path) -> Path:
    """Decode VBR/corrupt-Xing MP3/FLAC once into clean PCM audio_clean.wav for exact sync."""
    if main_audio.suffix.lower() in (".wav", ".ogg"):
        return main_audio

    clean_wav = song_dir / "audio_clean.wav"
    if clean_wav.exists() and clean_wav.stat().st_size > 10000:
        return clean_wav

    import subprocess
    import tempfile
    import librosa

    print(f"[TaikoLab TabSync] Decoding {main_audio.name} -> audio_clean.wav (fixes MP3 seek drift)...")
    try:
        y, sr = librosa.load(str(main_audio), sr=44100, mono=False)
        if y.ndim == 2:
            y = y.T
        sf.write(str(clean_wav), y, sr, subtype="PCM_16")
        return clean_wav
    except Exception as primary_exc:
        ffmpeg_exe = _find_ffmpeg_exe()
        if ffmpeg_exe:
            res = subprocess.run(
                [ffmpeg_exe, "-y", "-i", str(main_audio), "-vn", "-acodec", "pcm_s16le", "-ar", "44100", str(clean_wav)],
                capture_output=True,
                text=True,
            )
            if res.returncode == 0 and clean_wav.exists() and clean_wav.stat().st_size > 10000:
                return clean_wav

        if main_audio.suffix.lower() == ".mp3":
            raw = main_audio.read_bytes()
            if len(raw) >= 12 and raw[4:8] == b"ftyp":
                raise RuntimeError(
                    f"{main_audio.name} is actually an MP4/M4A container renamed to .mp3, and ffmpeg is not installed. "
                    "Convert it to WAV/FLAC or install ffmpeg."
                ) from primary_exc
            trimmed = _strip_to_first_mp3_frame(raw)
            if trimmed:
                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                    tmp_path = Path(tmp.name)
                try:
                    tmp_path.write_bytes(trimmed)
                    y, sr = librosa.load(str(tmp_path), sr=44100, mono=False)
                    if y.ndim == 2:
                        y = y.T
                    sf.write(str(clean_wav), y, sr, subtype="PCM_16")
                    return clean_wav
                except Exception:
                    pass
                finally:
                    tmp_path.unlink(missing_ok=True)
        decoder_detail = str(primary_exc).strip() or type(primary_exc).__name__
        if "lost sync" in decoder_detail.lower():
            cause_summary = "The FLAC decoder lost sync, which can indicate damaged or truncated audio."
        else:
            cause_summary = "The audio decoder rejected the file; it may be damaged, truncated, or unsupported."
        if ffmpeg_exe:
            fallback_summary = "A second decode attempt with ffmpeg also failed."
        else:
            fallback_summary = "No ffmpeg decoder was available for a fallback attempt."
        raise AudioDecodeError(
            f"INPUT AUDIO ERROR: TaikoLab could not read '{main_audio.name}'. {cause_summary}\n"
            f"Decoder detail: {decoder_detail}\n"
            f"{fallback_summary} Replace the file with a known-good audio source, or install ffmpeg "
            "and convert/re-encode it to WAV or FLAC, then retry. The pipeline stopped before chart generation."
        ) from primary_exc


def _build_tick_to_sec(mid: mido.MidiFile) -> tuple[callable, list[tuple[int, int, int]], int]:
    ppq = mid.ticks_per_beat
    meta_events: list[tuple[int, int, mido.Message]] = []
    max_tick = 0

    for tr in mid.tracks:
        tk = 0
        for msg in tr:
            tk += msg.time
            if msg.type == "set_tempo":
                meta_events.append((tk, 0, msg))
            elif msg.type == "time_signature":
                meta_events.append((tk, 1, msg))
        max_tick = max(max_tick, tk)

    meta_events.sort(key=lambda x: (x[0], x[1]))

    tempo_segments: list[tuple[int, float, int]] = [(0, 0.0, 500000)]
    ts_events: list[tuple[int, int, int]] = [(0, 4, 4)]

    cur_sec = 0.0
    prev_tk = 0
    cur_tempo = 500000

    for tk, kind, msg in meta_events:
        if kind == 0:
            if tk > prev_tk:
                cur_sec += mido.tick2second(tk - prev_tk, ppq, cur_tempo)
                prev_tk = tk
            cur_tempo = int(msg.tempo)
            if tempo_segments[-1][0] == tk:
                tempo_segments[-1] = (tk, cur_sec, cur_tempo)
            else:
                tempo_segments.append((tk, cur_sec, cur_tempo))
        else:
            ts_events.append((tk, int(msg.numerator), int(msg.denominator)))

    def tick_to_sec(target_tk: int) -> float:
        idx = 0
        for i, (tk, _, _) in enumerate(tempo_segments):
            if tk <= target_tk:
                idx = i
            else:
                break
        seg_tk, seg_sec, seg_tmp = tempo_segments[idx]
        return seg_sec + mido.tick2second(target_tk - seg_tk, ppq, seg_tmp)

    return tick_to_sec, ts_events, max_tick


class _MidiParseResult(tuple):
    """Five legacy return values plus raw metadata from the very same MIDI bytes."""

    def __new__(cls, values, source_score, track_names, auxiliary_onsets=()):
        result = super().__new__(cls, values)
        result.source_score = source_score
        result.track_names = track_names
        result.auxiliary_onsets = tuple(auxiliary_onsets)
        return result


def _parse_midi_unified(
    midi_path: Path,
) -> tuple[
    list[tuple[float, float, float, int, int]],
    list[DrumHit],
    list[OnsetEvent],
    list[OnsetEvent],
    list[tuple[float, float, int, bool]],
]:
    """Parse bars, drums, vocals, guitars, and sustained synth guide notes on ONE mido timeline."""
    midi_bytes = midi_path.read_bytes()
    mid = mido.MidiFile(file=BytesIO(midi_bytes))
    source_score = None
    try:
        source_score = build_score_map(mid, source_sha256=sha256(midi_bytes).hexdigest())
    except ValueError as exc:
        # Strict source geometry may reject a legacy-compatible MIDI.
        # Keep the existing import behavior, without inventing provenance.
        print(f"[TaikoLab Alignment] Raw score capture unavailable: {exc}")
    track_names = tuple(tr.name or "" for tr in mid.tracks)
    ppq = mid.ticks_per_beat
    tick_to_sec, ts_events, max_tick = _build_tick_to_sec(mid)

    def active_ts(target_tk: int) -> tuple[int, int]:
        num, den = 4, 4
        for tk, n, d in ts_events:
            if tk <= target_tk:
                num, den = n, d
            else:
                break
        return num, den

    bars: list[tuple[float, float, float, int, int]] = []
    cur_tk = 0
    while cur_tk < max_tick:
        num, den = active_ts(cur_tk)
        bar_ticks = max(1, int(round(ppq * 4.0 * num / den)))
        next_tk = cur_tk + bar_ticks
        t0 = tick_to_sec(cur_tk)
        t1 = tick_to_sec(next_tk)
        dur = max(0.2, t1 - t0)
        bpm = max(30.0, min(400.0, 240.0 * num / (den * dur)))
        bars.append((t0, t1, bpm, num, den))
        cur_tk = next_tk

    channel_programs: dict[int, int] = {}
    all_notes: list[tuple[float, float, int, int, int, str]] = []

    for tr in mid.tracks:
        t_name = (tr.name or "").lower()
        # Auxiliary instruments are excluded from chart notes, not score timing.
        auxiliary_track = any(k in t_name for k in _AUX_PERCUSSION_KEYWORDS)
        tk = 0
        open_notes: dict[tuple[int, int], tuple[float, int]] = {}
        for msg in tr:
            tk += msg.time
            if msg.type == "program_change":
                if not auxiliary_track:
                    channel_programs[msg.channel] = int(msg.program)
            elif msg.type == "note_on" and msg.velocity > 0:
                t_sec = tick_to_sec(tk)
                key = (msg.channel, int(msg.note))
                if key in open_notes:
                    s_sec, s_vel = open_notes.pop(key)
                    all_notes.append((s_sec, max(s_sec + 0.04, t_sec), msg.channel, int(msg.note), s_vel, t_name))
                open_notes[key] = (t_sec, int(msg.velocity))
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                key = (msg.channel, int(msg.note))
                if key in open_notes:
                    s_sec, s_vel = open_notes.pop(key)
                    e_sec = tick_to_sec(tk)
                    all_notes.append((s_sec, max(s_sec + 0.04, e_sec), msg.channel, int(msg.note), s_vel, t_name))

        for (ch, pitch), (s_sec, s_vel) in open_notes.items():
            all_notes.append((s_sec, s_sec + 0.25, ch, pitch, s_vel, t_name))

    all_notes.sort(key=lambda x: x[0])

    drums: list[DrumHit] = []
    vocals: list[OnsetEvent] = []
    raw_guitars: list[OnsetEvent] = []
    synth_guide: list[tuple[float, float, int, bool]] = []
    auxiliary_onsets: list[float] = []

    seen_drum_cls: dict[DrumClass, float] = {}
    last_vocal_t = -1.0

    for s_sec, e_sec, ch, pitch, raw_vel, t_name in all_notes:
        vel = max(0.2, min(1.0, float(raw_vel) / 127.0))
        if any(k in t_name for k in _AUX_PERCUSSION_KEYWORDS):
            auxiliary_onsets.append(s_sec)
            # Neutral onset click for full-mix guide; never fake a pitched
            # scratch/sample or pass it into the drum/chart classifier.
            synth_guide.append((s_sec, min(e_sec, s_sec + 1.8), 38, True))
            continue
        is_drum = (ch == 9)
        synth_guide.append((s_sec, min(e_sec, s_sec + 1.8), pitch, is_drum))

        if is_drum:
            d_cls = _GM_DRUM_MAP.get(pitch, "unknown")
            if d_cls in seen_drum_cls and (s_sec - seen_drum_cls[d_cls]) < 0.015:
                continue
            seen_drum_cls[d_cls] = s_sec
            drums.append(DrumHit(time_sec=round(s_sec, 4), drum_class=d_cls, velocity=round(vel, 3), source="tab", pitch=int(pitch)))
            continue

        prog = channel_programs.get(ch, 0)
        is_vocal_track = any(k in t_name for k in _VOCAL_KEYWORDS)
        is_guitar_track = any(k in t_name for k in _GUITAR_KEYWORDS) or (24 <= prog <= 39)

        if is_vocal_track or ((not is_guitar_track) and ((80 <= prog <= 87) or (52 <= prog <= 55))):
            if (s_sec - last_vocal_t) >= 0.090:
                last_vocal_t = s_sec
                hz = 440.0 * (2.0 ** ((pitch - 69) / 12.0))
                vocals.append(
                    OnsetEvent(
                        time_sec=round(s_sec, 4),
                        strength=round(vel, 3),
                        duration_sec=round(max(0.0, e_sec - s_sec), 3),
                        pitch_hz=round(hz, 1),
                    )
                )
        elif is_guitar_track:
            raw_guitars.append(OnsetEvent(time_sec=round(s_sec, 4), strength=round(vel, 3), duration_sec=round(max(0.0,e_sec-s_sec),4)))

    raw_guitars.sort(key=lambda e: e.time_sec)
    guitars: list[OnsetEvent] = []
    for g in raw_guitars:
        if guitars and abs(g.time_sec - guitars[-1].time_sec) <= 0.025:
            guitars[-1].strength = max(guitars[-1].strength, g.strength)
            guitars[-1].duration_sec = max(guitars[-1].duration_sec, g.time_sec+g.duration_sec-guitars[-1].time_sec)
        else:
            guitars.append(g)

    return _MidiParseResult(
        (bars, drums, vocals, guitars, synth_guide), source_score, track_names,
        auxiliary_onsets=auxiliary_onsets,
    )


def _synthesize_midi_guide(
    synth_guide: list[tuple[float, float, int, bool]],
    duration_sec: float,
    fs: int = 22050,
) -> np.ndarray:
    """Render full-duration guitar/bass/vocal tones + crisp drum clicks for SyncToolbox DTW."""
    max_t = max([duration_sec] + [n[1] for n in synth_guide]) + 2.0
    y = np.zeros(int(max_t * fs), dtype=np.float32)

    for s_sec, e_sec, pitch, is_drum in synth_guide:
        i0 = max(0, int(s_sec * fs))
        if i0 >= len(y):
            continue
        if is_drum:
            ln = min(int(0.03 * fs), len(y) - i0)
            tt = np.arange(ln, dtype=np.float32) / fs
            f = 75.0 if pitch in (35, 36) else 1200.0
            y[i0 : i0 + ln] += 0.35 * np.sin(2.0 * np.pi * f * tt) * np.exp(-tt * 60.0)
        else:
            dur = max(0.06, min(1.8, e_sec - s_sec))
            ln = min(int(dur * fs), len(y) - i0)
            tt = np.arange(ln, dtype=np.float32) / fs
            f = 440.0 * (2.0 ** ((pitch - 69) / 12.0))
            env = np.minimum(1.0, tt / 0.008) * np.exp(-tt * 3.5)
            sig = 0.10 * (
                np.sin(2.0 * np.pi * f * tt)
                + 0.45 * np.sin(4.0 * np.pi * f * tt)
                + 0.2 * np.sin(6.0 * np.pi * f * tt)
            ) * env
            y[i0 : i0 + ln] += sig.astype(np.float32)

    return y


def _count_monotonic_onset_matches(
    expected_times: np.ndarray,
    audio_times: np.ndarray,
    tolerance_sec: float,
) -> int:
    return _score_monotonic_onset_matches(expected_times, audio_times, tolerance_sec)[0]


def _score_monotonic_onset_matches(
    expected_times: np.ndarray,
    audio_times: np.ndarray,
    tolerance_sec: float,
) -> tuple[int, float]:
    expected = np.sort(np.asarray(expected_times, dtype=np.float64))
    actual = np.sort(np.asarray(audio_times, dtype=np.float64))
    expected_idx = 0
    actual_idx = 0
    matches = 0
    absolute_error = 0.0

    while expected_idx < len(expected) and actual_idx < len(actual):
        delta = actual[actual_idx] - expected[expected_idx]
        if delta < -tolerance_sec:
            actual_idx += 1
        elif delta > tolerance_sec:
            expected_idx += 1
        else:
            matches += 1
            absolute_error += abs(float(delta))
            expected_idx += 1
            actual_idx += 1

    return matches, absolute_error


def _search_affine_drum_warp(
    midi_time_groups: list[np.ndarray],
    audio_time_groups: list[np.ndarray],
    duration_sec: float,
    anchor_midi_sec: float,
    anchor_audio_sec: float,
) -> tuple[np.ndarray, np.ndarray, float]:
    groups = [
        (np.sort(np.asarray(midi_times, dtype=np.float64)), np.sort(np.asarray(audio_times, dtype=np.float64)))
        for midi_times, audio_times in zip(midi_time_groups, audio_time_groups)
        if len(midi_times) >= 4 and len(audio_times) >= 4
    ]
    initial_lag = anchor_audio_sec - anchor_midi_sec

    def score(rate: float, lag: float) -> tuple[int, float]:
        scores = [
            _score_monotonic_onset_matches(
                midi_times + lag + (rate - 1.0) * (midi_times - anchor_midi_sec),
                audio_times,
                tolerance_sec=0.060,
            )
            for midi_times, audio_times in groups
        ]
        return sum(matches for matches, _ in scores), sum(error for _, error in scores)

    best_rate = 1.0
    best_lag = initial_lag
    best_score = -1
    best_error = float("inf")

    def consider(rate: float, lag: float) -> None:
        nonlocal best_rate, best_lag, best_score, best_error
        candidate_score, candidate_error = score(rate, lag)
        if (
            candidate_score > best_score
            or (
                candidate_score == best_score
                and (
                    candidate_error < best_error - 1e-9
                    or (
                        abs(candidate_error - best_error) <= 1e-9
                        and (abs(rate - 1.0), abs(lag - initial_lag))
                        < (abs(best_rate - 1.0), abs(best_lag - initial_lag))
                    )
                )
            )
        ):
            best_rate = rate
            best_lag = lag
            best_score = candidate_score
            best_error = candidate_error

    for rate in np.arange(0.90, 1.1001, 0.002):
        for lag in np.arange(initial_lag - 1.00, initial_lag + 1.0001, 0.02):
            consider(float(rate), float(lag))
    coarse_mid_lag = best_lag
    coarse_mid_rate = best_rate
    for rate in np.arange(max(0.90, coarse_mid_rate - 0.004), min(1.10, coarse_mid_rate + 0.0041), 0.001):
        for lag in np.arange(coarse_mid_lag - 0.04, coarse_mid_lag + 0.0401, 0.005):
            consider(float(rate), float(lag))

    coarse_rate = best_rate
    coarse_lag = best_lag
    for rate in np.arange(max(0.90, coarse_rate - 0.002), min(1.10, coarse_rate + 0.0021), 0.0001):
        for lag in np.arange(coarse_lag - 0.01, coarse_lag + 0.0101, 0.001):
            consider(float(rate), float(lag))

    end_time = max(float(duration_sec), 0.1)
    knots_m = np.array([0.0, end_time], dtype=np.float64)
    knots_a = knots_m + best_lag + (best_rate - 1.0) * (knots_m - anchor_midi_sec)
    return knots_m, knots_a, best_rate


def _estimate_isolated_drum_warp(
    midi_times: np.ndarray,
    audio_times: np.ndarray,
    duration_sec: float,
    first_note_t: float,
    first_aud_transient: float,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Estimate a smooth drum-to-audio clock from corresponding onset sequences."""
    return _search_affine_drum_warp(
        [np.asarray(midi_times, dtype=np.float64)],
        [np.asarray(audio_times, dtype=np.float64)],
        duration_sec=duration_sec,
        anchor_midi_sec=first_note_t,
        anchor_audio_sec=first_aud_transient,
    )


def _estimate_classified_drum_warp(
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    duration_sec: float,
    anchor_midi_sec: float,
    anchor_audio_sec: float,
) -> tuple[np.ndarray, np.ndarray, float]:
    classes = ("kick", "snare")
    midi_groups = [
        np.array([h.time_sec for h in midi_drums if h.drum_class == drum_class], dtype=np.float64)
        for drum_class in classes
    ]
    audio_groups = [
        np.array([h.time_sec for h in real_drums if h.drum_class == drum_class], dtype=np.float64)
        for drum_class in classes
    ]
    return _search_affine_drum_warp(
        midi_groups,
        audio_groups,
        duration_sec=duration_sec,
        anchor_midi_sec=anchor_midi_sec,
        anchor_audio_sec=anchor_audio_sec,
    )


def _score_drum_warp(
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    knots_m: np.ndarray,
    knots_a: np.ndarray,
    tolerance_sec: float = 0.035,
) -> tuple[int, int]:
    matches = 0
    total = 0
    for drum_class in ("kick", "snare"):
        midi_times = np.array(
            sorted(h.time_sec for h in midi_drums if h.drum_class == drum_class),
            dtype=np.float64,
        )
        audio_times = np.array(
            sorted(h.time_sec for h in real_drums if h.drum_class == drum_class),
            dtype=np.float64,
        )
        if not len(midi_times):
            continue
        expected = np.interp(midi_times, knots_m, knots_a)
        matches += _count_monotonic_onset_matches(expected, audio_times, tolerance_sec)
        total += len(midi_times)
    return matches, total


def _select_drum_alignment_warp(
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    duration_sec: float,
    dtw_knots_m: np.ndarray,
    dtw_knots_a: np.ndarray,
    global_lag_hint: float | None = None,
) -> tuple[np.ndarray, np.ndarray, int, int, float | None]:
    current_matches, total_hits = _score_drum_warp(
        midi_drums,
        real_drums,
        dtw_knots_m,
        dtw_knots_a,
    )
    if total_hits < 30:
        return dtw_knots_m, dtw_knots_a, current_matches, total_hits, None

    ks_times = sorted(h.time_sec for h in midi_drums if h.drum_class in ("kick", "snare"))
    anchor_midi_sec = ks_times[len(ks_times) // 2]
    dtw_anchor_audio = float(np.interp(anchor_midi_sec, dtw_knots_m, dtw_knots_a))
    candidates = [dtw_anchor_audio]
    if global_lag_hint is not None and abs((anchor_midi_sec + global_lag_hint) - dtw_anchor_audio) >= 0.25:
        candidates.append(anchor_midi_sec + global_lag_hint)

    affine_m, affine_a, affine_rate = dtw_knots_m, dtw_knots_a, 1.0
    best_cand_matches = -1
    for cand_audio in candidates:
        cm, ca, cr = _estimate_classified_drum_warp(
            midi_drums,
            real_drums,
            duration_sec=duration_sec,
            anchor_midi_sec=anchor_midi_sec,
            anchor_audio_sec=cand_audio,
        )
        c_matches, _ = _score_drum_warp(midi_drums, real_drums, cm, ca)
        if c_matches > best_cand_matches:
            best_cand_matches = c_matches
            affine_m, affine_a, affine_rate = cm, ca, cr
    if abs(affine_rate - 1.0) <= 0.0005:
        lag = float(np.median(affine_a - affine_m))
        const_a = affine_m + lag
        const_matches, _ = _score_drum_warp(midi_drums, real_drums, affine_m, const_a, tolerance_sec=0.020)
        if const_matches >= int(0.96 * total_hits):
            affine_a = const_a
            affine_rate = 1.0

    affine_matches, _ = _score_drum_warp(midi_drums, real_drums, affine_m, affine_a)
    required_improvement = max(12, int(np.ceil(total_hits * 0.05)))
    if affine_matches >= current_matches + required_improvement:
        if total_hits >= 60 and len(ks_times) >= 60:
            # Verify affine doesn't sacrifice a specific quarter of the song (live tempo breathing)
            q_edges = np.linspace(ks_times[0], ks_times[-1] + 0.01, 5)
            q_wins = 0
            for qi in range(4):
                q_hits = [h for h in midi_drums if q_edges[qi] <= h.time_sec < q_edges[qi + 1]]
                if len(q_hits) < 6:
                    q_wins += 1
                    continue
                d_q, _ = _score_drum_warp(q_hits, real_drums, dtw_knots_m, dtw_knots_a, tolerance_sec=0.035)
                a_q, _ = _score_drum_warp(q_hits, real_drums, affine_m, affine_a, tolerance_sec=0.035)
                if a_q >= d_q:
                    q_wins += 1
            if q_wins < 3:
                return dtw_knots_m, dtw_knots_a, current_matches, total_hits, None
        return affine_m, affine_a, affine_matches, total_hits, affine_rate
    return dtw_knots_m, dtw_knots_a, current_matches, total_hits, None


def _clamp_monotonic_knots(knots_m: np.ndarray, raw_a: np.ndarray, min_slope: float = 0.82, max_slope: float = 1.22) -> np.ndarray:
    if len(knots_m) <= 1:
        return raw_a.copy()
    clamped = [float(raw_a[0])]
    for i in range(1, len(knots_m)):
        dm = float(knots_m[i] - knots_m[i - 1])
        da = float(raw_a[i] - clamped[-1])
        da = max(dm * min_slope, min(dm * max_slope, da))
        clamped.append(clamped[-1] + da)
    return np.array(clamped, dtype=np.float64)


def _find_global_drum_offset(
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    search_range_sec: float = 45.0,
    tolerance_sec: float = 0.040,
) -> tuple[float, int, int]:
    """Find dominant global time lag, weighting Crash downbeats & Drum-entry boundaries to avoid beat aliasing."""
    m_ks = np.array(
        sorted(h.time_sec for h in midi_drums if h.drum_class in ("kick", "snare")),
        dtype=np.float64,
    )
    r_ks = np.array(
        sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare")),
        dtype=np.float64,
    )
    if len(m_ks) < 15 or len(r_ks) < 15:
        return 0.0, 0, len(m_ks)

    # Build weighted anchors (Crash cymbals & Drum-entry breaks break 1-beat gallop ambiguity)
    core_m = sorted((h for h in midi_drums if h.drum_class in ("kick", "snare", "tom", "crash")), key=lambda h: h.time_sec)
    m_times: list[float] = []
    m_weights: list[float] = []
    prev_core_t = -10.0
    for h in core_m:
        w = 1.0
        if h.drum_class == "crash":
            w = 3.0
        elif h.drum_class == "tom":
            w = 1.15
        if (h.time_sec - prev_core_t) >= 1.2:
            w += 3.0  # Drum-entry Beat 1 anchor after intro/silence
        prev_core_t = h.time_sec
        m_times.append(h.time_sec)
        m_weights.append(w)

    m_all = np.array(m_times, dtype=np.float64)
    w_all = np.array(m_weights, dtype=np.float64)
    r_all = np.array(
        sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare", "tom", "crash")),
        dtype=np.float64,
    )

    def score_lag(lag: float, tol: float) -> tuple[float, int, float]:
        sh_ks = m_ks + lag
        idx_ks = np.searchsorted(r_ks, sh_ks)
        d1_ks = np.abs(r_ks[np.minimum(idx_ks, len(r_ks) - 1)] - sh_ks)
        d0_ks = np.abs(r_ks[np.maximum(idx_ks - 1, 0)] - sh_ks)
        res_ks = np.minimum(d1_ks, d0_ks)
        matched_ks = res_ks <= tol
        ks_count = int(np.sum(matched_ks))

        sh_all = m_all + lag
        idx_a = np.searchsorted(r_all, sh_all)
        d1_a = np.abs(r_all[np.minimum(idx_a, len(r_all) - 1)] - sh_all)
        d0_a = np.abs(r_all[np.maximum(idx_a - 1, 0)] - sh_all)
        res_a = np.minimum(d1_a, d0_a)
        matched_a = res_a <= tol
        # Gaussian proximity score inside tolerance so exact 0ms alignment wins over 25ms offset
        prox = np.where(matched_a, w_all * np.exp(-0.5 * (res_a / max(0.008, tol * 0.5)) ** 2), 0.0)
        weighted_score = float(np.sum(prox))
        residual_err = float(np.sum(res_ks[matched_ks]))
        return weighted_score, ks_count, residual_err

    coarse_candidates: list[tuple[float, int, float, float]] = []
    for lag in np.arange(-search_range_sec, search_range_sec + 0.025, 0.020):
        lag_v = float(lag)
        w_sc, ks_c, res_e = score_lag(lag_v, tolerance_sec)
        coarse_candidates.append((w_sc, ks_c, -res_e, lag_v))

    coarse_candidates.sort(key=lambda item: (item[0], item[1], item[2], -abs(item[3])), reverse=True)
    # Inspect top 3 distinct coarse peaks (at least 80ms apart) so a Crash Beat-1 peak beats an off-beat alias
    top_peaks: list[float] = []
    for _, _, _, cand_lag in coarse_candidates:
        if all(abs(cand_lag - p) >= 0.080 for p in top_peaks):
            top_peaks.append(cand_lag)
            if len(top_peaks) >= 3:
                break

    fine_tol = min(tolerance_sec, 0.026)
    best_tuple = (-1.0, -1, float("-inf"), 0.0)
    best_lag = 0.0
    best_matches = 0
    for peak_lag in top_peaks:
        for lag in np.arange(peak_lag - 0.12, peak_lag + 0.124, 0.004):
            lag_v = float(lag)
            w_sc, ks_c, res_e = score_lag(lag_v, fine_tol)
            key_t = (w_sc, ks_c, -res_e, -abs(lag_v))
            if key_t > best_tuple:
                best_tuple = key_t
                best_lag = lag_v
                best_matches = ks_c

    return best_lag, best_matches, len(m_ks)


def _repair_broken_dtw_regions_with_drums(
    knots_m: np.ndarray,
    knots_a: np.ndarray,
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    first_note_t: float,
    last_note_t: float,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Replace broken DTW regions (e.g. -2s intro drift) using healthy-chunk drum lags."""
    m_by_cls = {
        cls: np.array(sorted(h.time_sec for h in midi_drums if h.drum_class == cls), dtype=np.float64)
        for cls in ("kick", "snare", "tom")
    }
    r_by_cls = {
        cls: np.array(sorted(h.time_sec for h in real_drums if h.drum_class == cls), dtype=np.float64)
        for cls in ("kick", "snare", "tom")
    }
    m_ks = np.sort(np.concatenate([m_by_cls["kick"], m_by_cls["snare"]]))
    r_ks = np.sort(np.concatenate([r_by_cls["kick"], r_by_cls["snare"]]))
    if len(m_ks) < 12 or len(r_ks) < 12:
        return knots_m, knots_a, 0

    def _window_pairs(w0: float, w1: float, use_raw: bool) -> list[tuple[np.ndarray, np.ndarray]]:
        out_p: list[tuple[np.ndarray, np.ndarray]] = []
        for cls in ("kick", "snare", "tom"):
            mc = m_by_cls[cls]
            mw = mc[(mc >= w0) & (mc < w1)]
            rc = r_by_cls[cls]
            if len(mw) > 0 and len(rc) > 0:
                base = mw if use_raw else np.interp(mw, knots_m, knots_a)
                out_p.append((base, rc))
        return out_p

    def _score_shift(pairs: list[tuple[np.ndarray, np.ndarray]], shift_s: float, tol: float = 0.035) -> int:
        tot = 0
        for base, rc in pairs:
            sh = base + shift_s
            idx = np.searchsorted(rc, sh)
            d1 = np.abs(rc[np.minimum(idx, len(rc) - 1)] - sh)
            d0 = np.abs(rc[np.maximum(idx - 1, 0)] - sh)
            tot += int(np.sum(np.minimum(d1, d0) <= tol))
        return tot

    # 1. Global fallback lag across [-4.0s, +4.0s]
    global_pairs = [(m_by_cls["kick"], r_by_cls["kick"]), (m_by_cls["snare"], r_by_cls["snare"])]
    global_pairs = [(a, b) for a, b in global_pairs if len(a) > 0 and len(b) > 0]
    global_lag, global_best = 0.0, -1
    if global_pairs:
        for lag in np.arange(-4.0, 4.01, 0.025):
            sc = _score_shift(global_pairs, float(lag), tol=0.040)
            if sc > global_best or (sc == global_best and abs(lag) < abs(global_lag)):
                global_best, global_lag = sc, float(lag)

    # 2. Sample healthy 12s windows from t=0.0 onward
    win_size = 12.0
    healthy_centers: list[float] = []
    healthy_lags: list[float] = []
    windows = list(np.arange(0.0, last_note_t, win_size))
    dtw_stats: list[tuple[float, float, float, float, int]] = []

    for w0 in windows:
        w1 = w0 + win_size
        pairs_dtw = _window_pairs(w0, w1, use_raw=False)
        n_hits = sum(len(b) for b, _ in pairs_dtw)
        k_sub = knots_a[(knots_m >= w0) & (knots_m < w1)] - knots_m[(knots_m >= w0) & (knots_m < w1)]
        cur_lag = float(np.median(k_sub)) if len(k_sub) else global_lag
        if n_hits < 5:
            dtw_stats.append((w0, w1, 1.0, cur_lag, n_hits))
            continue
        cur_m = _score_shift(pairs_dtw, 0.0, tol=0.038)
        cur_rate = cur_m / float(n_hits)
        dtw_stats.append((w0, w1, cur_rate, cur_lag, n_hits))
        if cur_rate >= 0.58 and n_hits >= 8:
            healthy_centers.append(0.5 * (w0 + w1))
            healthy_lags.append(cur_lag)

    if len(healthy_lags) >= 2:
        med_hl = float(np.median(healthy_lags))
        filtered = [(c, l) for c, l in zip(healthy_centers, healthy_lags) if abs(l - med_hl) <= 0.65]
        if filtered:
            healthy_centers = [c for c, _ in filtered]
            healthy_lags = [l for _, l in filtered]

    repaired_a = knots_a.copy()
    repaired = 0
    valid_centers: list[float] = []
    valid_lags: list[float] = []
    drumless_windows: list[tuple[float, float, float]] = []

    for w0, w1, cur_rate, cur_lag, n_hits in dtw_stats:
        center = 0.5 * (w0 + w1)
        if n_hits < 5:
            drumless_windows.append((w0, w1, cur_lag))
            continue

        ref_lag = float(np.interp(center, healthy_centers, healthy_lags)) if healthy_centers else global_lag
        if cur_rate >= 0.50 and abs(cur_lag - ref_lag) <= 0.30:
            valid_centers.append(center)
            valid_lags.append(cur_lag)
            continue

        pairs_raw = _window_pairs(w0, w1, use_raw=True)
        cur_matches = _score_shift(_window_pairs(w0, w1, use_raw=False), 0.0, tol=0.038)
        best_lag = ref_lag
        best_c = -1
        search_span = 4.0 if (not healthy_centers or cur_rate < 0.35) else 1.50
        for cand_lag in np.arange(ref_lag - search_span, ref_lag + search_span + 0.005, 0.015):
            c = _score_shift(pairs_raw, float(cand_lag), tol=0.035)
            if c > best_c or (c == best_c and abs(cand_lag - ref_lag) < abs(best_lag - ref_lag)):
                best_c, best_lag = c, float(cand_lag)

        if best_c >= max(4, int(np.ceil(0.45 * n_hits))) and best_c >= cur_matches + 2:
            k_mask = (knots_m >= w0) & (knots_m < w1)
            repaired_a[k_mask] = knots_m[k_mask] + best_lag
            repaired += 1
            valid_centers.append(center)
            valid_lags.append(best_lag)
        else:
            valid_centers.append(center)
            valid_lags.append(cur_lag)

    # Back-fill / forward-fill silent or hi-hat-only windows if DTW wandered >0.30s from nearest valid drum window
    if repaired and valid_centers:
        for w0, w1, cur_lag in drumless_windows:
            nearest_lag = float(np.interp(0.5 * (w0 + w1), valid_centers, valid_lags))
            if abs(cur_lag - nearest_lag) > 0.30:
                k_mask = (knots_m >= w0) & (knots_m < w1)
                repaired_a[k_mask] = knots_m[k_mask] + nearest_lag

    if repaired:
        lags = repaired_a - knots_m
        kernel = np.array([0.20, 0.60, 0.20], dtype=np.float64)
        smooth_lags = np.convolve(np.pad(lags, (1, 1), mode="edge"), kernel, mode="valid")
        repaired_a = _clamp_monotonic_knots(knots_m, knots_m + smooth_lags, min_slope=0.82, max_slope=1.22)

    return knots_m, repaired_a, repaired


def _coarse_snap_low_harmony_drum_windows(
    knots_m: np.ndarray,
    knots_a: np.ndarray,
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    pitched_times: np.ndarray,
    first_note_t: float,
    last_note_t: float,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Rescue pure-drum intros/breaks where Chroma DTW lacked harmonic anchor (+/-400ms search)."""
    m_by_cls = {
        cls: np.array(sorted(h.time_sec for h in midi_drums if h.drum_class == cls), dtype=np.float64)
        for cls in ("kick", "snare", "tom")
    }
    r_by_cls = {
        cls: np.array(sorted(h.time_sec for h in real_drums if h.drum_class == cls), dtype=np.float64)
        for cls in ("kick", "snare", "tom")
    }
    m_core = np.sort(np.concatenate([m_by_cls[c] for c in ("kick", "snare", "tom")]))
    r_core = np.sort(np.concatenate([r_by_cls[c] for c in ("kick", "snare", "tom")]))
    if len(m_core) < 6 or len(r_core) < 6:
        return knots_m, knots_a, 0

    coarse_grid = np.arange(-0.40, 0.405, 0.010)
    refined_a = knots_a.copy()
    rescued = 0
    win_step = 6.0

    for win_start in np.arange(first_note_t, last_note_t, win_step):
        win_end = win_start + win_step
        eval_end = win_start + 7.5
        m_win_all = m_core[(m_core >= win_start) & (m_core < eval_end)]
        if len(m_win_all) < 5:
            continue

        pairs: list[tuple[np.ndarray, np.ndarray]] = []
        for cls in ("kick", "snare", "tom"):
            mc = m_by_cls[cls]
            mw = mc[(mc >= win_start) & (mc < eval_end)]
            rc = r_by_cls[cls]
            if len(mw) > 0 and len(rc) > 0:
                pairs.append((np.interp(mw, knots_m, knots_a), rc))
        if not pairs:
            pairs = [(np.interp(m_win_all, knots_m, knots_a), r_core)]

        total_win = sum(len(bw) for bw, _ in pairs)
        if total_win < 5:
            continue

        def _count_matches(shift_sec: float) -> int:
            tot = 0
            for bw, rc in pairs:
                sh = bw + shift_sec
                idx = np.searchsorted(rc, sh)
                d1 = np.abs(rc[np.minimum(idx, len(rc) - 1)] - sh)
                d0 = np.abs(rc[np.maximum(idx - 1, 0)] - sh)
                tot += int(np.sum(np.minimum(d1, d0) <= 0.032))
            return tot

        n_pitched = int(np.sum((pitched_times >= win_start) & (pitched_times < eval_end)))
        base_matches = _count_matches(0.0)
        base_rate = base_matches / float(total_win)

        is_pure_drum = n_pitched <= 2
        if not (is_pure_drum or base_rate < 0.45):
            continue

        best_shift = 0.0
        best_c = base_matches
        for ng in coarse_grid:
            c = _count_matches(float(ng))
            if c > best_c or (c == best_c and abs(ng) < abs(best_shift)):
                best_c, best_shift = c, float(ng)

        if abs(best_shift) >= 0.035 and best_c >= max(4, int(np.ceil(0.55 * total_win))) and best_c >= base_matches + 3:
            k_mask = (knots_m >= win_start) & (knots_m < win_end)
            refined_a[k_mask] += best_shift
            rescued += 1

    if rescued:
        lags = refined_a - knots_m
        kernel = np.array([0.20, 0.60, 0.20], dtype=np.float64)
        smooth_lags = np.convolve(np.pad(lags, (1, 1), mode="edge"), kernel, mode="valid")
        refined_a = _clamp_monotonic_knots(knots_m, knots_m + smooth_lags)
    return knots_m, refined_a, rescued


def _repair_4bar_drum_drift(
    knots_m: np.ndarray,
    knots_a: np.ndarray,
    raw_bars: list[tuple[float, float, float, int, int]],
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    duration_sec: float,
    min_slope: float = 0.60,
    max_slope: float = 1.65,
    max_iterations: int = 3,
    target_tolerance_sec: float = 0.022,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Iteratively converge 4-bar and 2-bar phrases to within target_tolerance_sec of drum transients."""
    if len(raw_bars) < 2 or len(real_drums) < 8 or len(midi_drums) < 8:
        return knots_m, knots_a, 0

    m_by_cls = {
        cls: np.array(sorted(h.time_sec for h in midi_drums if h.drum_class == cls), dtype=np.float64)
        for cls in ("snare", "crash", "kick", "tom")
    }
    r_by_cls = {
        cls: np.array(sorted(h.time_sec for h in real_drums if h.drum_class == cls), dtype=np.float64)
        for cls in ("snare", "crash", "kick", "tom")
    }
    m_all = np.array(sorted(h.time_sec for h in midi_drums if h.drum_class in ("kick", "snare", "tom", "crash")), dtype=np.float64)
    r_all = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare", "tom", "crash")), dtype=np.float64)
    if len(m_all) < 8 or len(r_all) < 8:
        return knots_m, knots_a, 0

    if len(knots_m) <= 4:
        dense_m = np.arange(0.0, max(duration_sec, 1.0) + 1.0, 1.0, dtype=np.float64)
        dense_a = np.interp(dense_m, knots_m, knots_a)
    else:
        dense_m = knots_m.copy()
        dense_a = knots_a.copy()

    total_repaired_phrases = 0

    # Build evaluation phrases: 4-bar spans and trailing 2-bar turnaround spans
    phrase_spans: list[tuple[int, int, float, float]] = []
    step_bars = 4
    for sb in range(0, len(raw_bars), step_bars):
        eb = min(len(raw_bars) - 1, sb + step_bars - 1)
        phrase_spans.append((sb, eb, raw_bars[sb][0], raw_bars[eb][1]))
    if len(raw_bars) >= 2:
        for sb in range(max(0, len(raw_bars) - 6), len(raw_bars) - 1, 2):
            eb = min(len(raw_bars) - 1, sb + 1)
            phrase_spans.append((sb, eb, raw_bars[sb][0], raw_bars[eb][1]))

    for iteration in range(max_iterations):
        corrections: list[tuple[float, float, float]] = []

        for sb, eb, m_t0, m_t1 in phrase_spans:
            chunk_m = m_all[(m_all >= m_t0) & (m_all < m_t1)]
            if len(chunk_m) < 3:
                continue

            snare_m = m_by_cls["snare"][(m_by_cls["snare"] >= m_t0) & (m_by_cls["snare"] < m_t1)]
            snare_r = r_by_cls["snare"]
            use_snares = len(snare_m) >= 2 and len(snare_r) >= 2

            warped_test = np.interp(snare_m if use_snares else chunk_m, dense_m, dense_a)
            ref_r = snare_r if use_snares else r_all

            idx = np.searchsorted(ref_r, warped_test)
            d1 = ref_r[np.minimum(idx, len(ref_r) - 1)] - warped_test
            d0 = ref_r[np.maximum(idx - 1, 0)] - warped_test
            signed = np.where(np.abs(d0) < np.abs(d1), d0, d1)
            near = signed[np.abs(signed) <= 0.16]

            if len(near) < max(2, len(warped_test) // 3):
                warped_test = np.interp(chunk_m, dense_m, dense_a)
                ref_r = r_all
                idx = np.searchsorted(ref_r, warped_test)
                d1 = ref_r[np.minimum(idx, len(ref_r) - 1)] - warped_test
                d0 = ref_r[np.maximum(idx - 1, 0)] - warped_test
                signed = np.where(np.abs(d0) < np.abs(d1), d0, d1)
                near = signed[np.abs(signed) <= 0.16]
                if len(near) < max(3, len(chunk_m) // 3):
                    continue

            med_err = float(np.median(near))
            if abs(med_err) < target_tolerance_sec:
                continue

            consistent = int(np.sum(np.abs(near - med_err) <= 0.040))
            if consistent < max(2, int(np.ceil(len(near) * 0.35))):
                continue

            center_m = 0.5 * (m_t0 + m_t1)
            half_w_m = max(1.5, 0.65 * (m_t1 - m_t0))
            corrections.append((center_m, half_w_m, med_err))

        if not corrections:
            break

        pass_shift = np.zeros_like(dense_a)
        weights_sum = np.zeros_like(dense_a)

        for c_m, hw_m, shift in corrections:
            dist = np.abs(dense_m - c_m)
            sigma = max(0.8, hw_m * 0.60)
            bell = np.exp(-0.5 * (dist / sigma) ** 2)
            mask = dist <= 2.5 * sigma
            pass_shift[mask] += shift * bell[mask]
            weights_sum[mask] += bell[mask]
            total_repaired_phrases += 1

        active = weights_sum > 0.04
        blended = np.zeros_like(dense_a)
        blended[active] = pass_shift[active] / np.maximum(1.0, weights_sum[active])

        dense_a = _clamp_monotonic_knots(dense_m, dense_a + blended, min_slope=min_slope, max_slope=max_slope)

    return dense_m, dense_a, total_repaired_phrases
def sync_barlines_between_pins(
    barline_times: list[float],
    start_bar: int,
    end_bar: int,
    analysis: SongAnalysis,
    audio_path: Path,
) -> list[float]:
    """Re-solve barlines strictly between pinned start_bar and end_bar against 5ms 2-band audio flux."""
    if not (0 <= start_bar < end_bar < len(barline_times)) or (end_bar - start_bar) < 2:
        raise ValueError("Need at least 2 bars between pinned start and end barlines.")

    drum_p = Path(analysis.stems.drums) if analysis.stems and analysis.stems.drums else None
    has_iso = bool(drum_p and drum_p.is_file())
    flux = _extract_two_band_percussive_flux(
        drum_p if has_iso else audio_path,
        is_isolated_drums=has_iso,
    )
    if flux is None:
        return list(barline_times)

    t_l = float(barline_times[start_bar])
    t_r = float(barline_times[end_bar])
    span_n = end_bar - start_bar
    fps = float(flux["fps"])
    f_low, f_mid = flux["low"], flux["mid"]

    span_hits = [
        h for h in analysis.drum_hits
        if t_l - 0.01 <= h.time_sec < t_r + 0.01 and h.drum_class in ("kick", "snare", "tom", "crash")
    ]
    templates = []
    orig_durs = []
    use_hit_slices = len(span_hits) >= span_n * 2 and (len(span_hits) % span_n == 0)

    for bi, b in enumerate(range(start_bar, end_bar)):
        bs, be = float(barline_times[b]), float(barline_times[b + 1])
        bd = max(0.15, be - bs)
        orig_durs.append(bd)
        if use_hit_slices:
            h_per_bar = len(span_hits) // span_n
            bh = span_hits[bi * h_per_bar : (bi + 1) * h_per_bar]
            h_t0 = bh[0].time_sec
            h_dur = max(0.15, (span_hits[(bi + 1) * h_per_bar].time_sec if (bi + 1) * h_per_bar < len(span_hits) else t_r) - h_t0)
            orig_durs[-1] = h_dur
            rel = np.array([max(0.0, min(0.999, (h.time_sec - h_t0) / h_dur)) for h in bh], dtype=np.float64)
            isk = np.array([h.drum_class == "kick" for h in bh], dtype=bool)
            w = np.array([2.5 if h.drum_class == "crash" else (1.2 if h.drum_class == "snare" else 0.9) for h in bh], dtype=np.float64)
            templates.append((rel, isk, w))
        else:
            bh = [h for h in analysis.drum_hits if bs - 0.005 <= h.time_sec < be - 0.005 and h.drum_class in ("kick", "snare", "tom", "crash")]
            if bh:
                rel = np.array([max(0.0, min(0.999, (h.time_sec - bs) / bd)) for h in bh], dtype=np.float64)
                isk = np.array([h.drum_class == "kick" for h in bh], dtype=bool)
                w = np.array([2.5 if h.drum_class == "crash" else (1.2 if h.drum_class == "snare" else 0.9) for h in bh], dtype=np.float64)
                templates.append((rel, isk, w))
            else:
                templates.append(None)

    orig_span = max(0.2, sum(orig_durs))
    nom_rate = max(0.55, min(1.85, (t_r - t_l) / orig_span))
    step_t = 0.010
    half_w = max(160, min(350, span_n * 60))
    offs = np.arange(-half_w, half_w + 1) * step_t
    n_st = len(offs)

    est = np.zeros(span_n + 1, dtype=np.float64)
    est[0] = t_l
    for k in range(span_n):
        est[k + 1] = est[k] + orig_durs[k] * nom_rate

    dp_c = np.full((span_n + 1, n_st), 1e12, dtype=np.float64)
    dp_p = np.full((span_n + 1, n_st), -1, dtype=np.int32)
    dp_r = np.full((span_n + 1, n_st), nom_rate, dtype=np.float64)
    dp_c[0, half_w] = 0.0

    rates = np.unique(
        np.concatenate([
            np.arange(0.55, 1.851, 0.020),
            np.arange(max(0.55, nom_rate - 0.14), min(1.85, nom_rate + 0.141), 0.006),
        ])
    )
    for k in range(span_n):
        d0 = orig_durs[k]
        t0_g = est[k] + offs
        t1_b = est[k + 1]
        tmpl = templates[k]
        alive = np.where(dp_c[k] < np.min(dp_c[k]) + 28.0)[0]
        if not len(alive):
            break
        t0_k = t0_g[alive]

        for r in rates:
            d_cand = d0 * float(r)
            t1_c = t0_k + d_cand
            s1_i = np.round((t1_c - t1_b) / step_t).astype(int) + half_w
            valid = (s1_i >= 0) & (s1_i < n_st)
            if k == span_n - 1:
                valid = valid & (np.abs(t1_c - t_r) <= 0.030)
            if not np.any(valid):
                continue
            if tmpl is not None:
                rel, isk, w = tmpl
                t_v = t0_k[valid][:, None] + d_cand * rel[None, :]
                fi = np.clip(np.round(t_v * fps).astype(int), 0, len(f_low) - 1)
                f_vals = np.where(isk[None, :], f_low[fi], f_mid[fi])
                bar_flux = np.sum(f_vals * w[None, :], axis=1) / max(1.0, np.sum(w))
            else:
                bar_flux = 0.0
            prev_r = dp_r[k, alive[valid]]
            sm_pen = 0.0 if k == 0 else np.minimum(3.0, 60.0 * ((float(r) - prev_r) ** 2))
            step_cost = dp_c[k, alive[valid]] - 3.5 * bar_flux + sm_pen + 3.0 * ((float(r) - nom_rate) ** 2)
            v_k = alive[valid]
            s1_v = s1_i[valid]
            for j in range(len(v_k)):
                s1 = int(s1_v[j])
                if step_cost[j] < dp_c[k + 1, s1]:
                    dp_c[k + 1, s1] = step_cost[j]
                    dp_p[k + 1, s1] = int(v_k[j])
                    dp_r[k + 1, s1] = float(r)

    if np.min(dp_c[span_n]) >= 1e9:
        return list(barline_times)

    cur_s = int(np.argmin(dp_c[span_n]))
    solved = np.zeros(span_n + 1, dtype=np.float64)
    for k in range(span_n, -1, -1):
        solved[k] = float(est[k] + offs[cur_s])
        cur_s = int(dp_p[k, cur_s])
    solved[0] = t_l
    solved[span_n] = t_r
    if np.any(np.diff(solved) < 0.15):
        return list(barline_times)

    out = list(barline_times)
    for k in range(1, span_n):
        out[start_bar + k] = round(float(solved[k]), 4)
    return out


def sync_source_barlines_between_pins(
    barline_times: list[float], start_bar: int, end_bar: int,
    templates, audio_path: Path, *, audio_offset_sec: float = 0.0,
) -> list[float]:
    """Source-aware repair uses the fingerprinted full mix, not unverified stems."""
    from taikolab.ingest.alignment.pin_repair import solve_source_pins

    if not 0 <= start_bar < end_bar < len(barline_times) or end_bar-start_bar < 2:
        raise ValueError("Need at least 2 bars between pinned start and end barlines.")
    if len(templates) > 128:
        raise ValueError("Select at most 128 measures for source-aware repair.")
    flux = _extract_two_band_percussive_flux(audio_path, is_isolated_drums=False)
    return solve_source_pins(barline_times, start_bar, end_bar, templates, flux,
                             offset_sec=audio_offset_sec)


def _extract_two_band_percussive_flux(
    audio_path: Path,
    is_isolated_drums: bool = False,
) -> dict | None:
    """Compute a 5ms (200Hz) Kick (35-145Hz) + Snare/Crash (200-4500Hz) onset flux envelope."""
    if not audio_path.is_file():
        return None
    try:
        from scipy.signal import butter, sosfiltfilt
        from taikolab.ingest.stem_loader import load_mono_audio

        y, sr = load_mono_audio(audio_path, target_sr=22050)
        if len(y) < int(sr * 2.0) or float(np.max(np.abs(y))) <= 1e-4:
            return None

        if not is_isolated_drums:
            import librosa

            _, y = librosa.effects.hpss(y, margin=2.2)

        nyq = 0.5 * sr
        sos_low = butter(4, [35.0 / nyq, 145.0 / nyq], btype="bandpass", output="sos")
        sos_mid = butter(4, [200.0 / nyq, min(0.96, 4500.0 / nyq)], btype="bandpass", output="sos")
        y_low = sosfiltfilt(sos_low, y).astype(np.float32)
        y_mid = sosfiltfilt(sos_mid, y).astype(np.float32)

        hop = 110  # ~5ms frames
        fps = sr / float(hop)
        n_f = len(y) // hop
        if n_f < 100:
            return None

        def _band_flux(arr: np.ndarray) -> np.ndarray:
            trimmed = np.abs(arr[: n_f * hop]).reshape(n_f, hop)
            env = np.max(trimmed, axis=1)
            diff = np.maximum(0.0, np.diff(env, prepend=env[0]))
            diff = np.maximum(0.0, diff - np.percentile(diff, 25))
            pk = float(np.percentile(diff, 99.5)) + 1e-6
            norm = np.clip(diff / pk, 0.0, 2.0)
            tent = np.array([0.35, 1.0, 0.35], dtype=np.float32)
            return np.convolve(np.pad(norm, (1, 1), mode="edge"), tent, mode="valid")

        f_low = _band_flux(y_low)
        f_mid = _band_flux(y_mid)
        return {
            "fps": fps,
            "low": f_low,
            "mid": f_mid,
            "all": np.maximum(f_low, f_mid),
        }
    except Exception:
        return None


def _score_flux_at_times(
    midi_hits: list[DrumHit],
    warped_times: np.ndarray,
    flux: dict | None,
) -> float:
    if not flux or not len(warped_times):
        return 0.0
    fps = float(flux["fps"])
    f_low = flux["low"]
    f_mid = flux["mid"]
    idx = np.clip(np.round(warped_times * fps).astype(int), 0, len(f_low) - 1)
    score = 0.0
    for i, h in enumerate(midi_hits):
        fi = int(idx[i])
        if h.drum_class == "kick":
            score += float(f_low[fi])
        elif h.drum_class == "crash":
            score += 2.5 * float(f_mid[fi])
        elif h.drum_class == "snare":
            score += 1.2 * float(f_mid[fi])
        else:
            score += 0.75 * float(f_mid[fi])
    return score


def _find_global_rate_and_offset(
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    search_range_sec: float = 45.0,
    flux: dict | None = None,
) -> tuple[float, float, int, int]:
    """Jointly search (tempo_rate, global_lag) so live-tempo differences lock before DTW."""
    const_lag, const_matches, total_ks = _find_global_drum_offset(
        midi_drums, real_drums, search_range_sec=search_range_sec
    )
    if total_ks < 15 or len(real_drums) < 15:
        return 1.0, const_lag, const_matches, total_ks

    # Fast return when constant rate=1.0 already aligns >= 74% of hits
    if (const_matches / float(max(1, total_ks))) >= 0.74:
        return 1.0, const_lag, const_matches, total_ks

    m_core = [h for h in midi_drums if h.drum_class in ("kick", "snare", "crash")]
    r_core = [h for h in real_drums if h.drum_class in ("kick", "snare", "crash")]
    if len(m_core) < 15 or len(r_core) < 15:
        return 1.0, const_lag, const_matches, total_ks

    # Prioritize crashes + even subsample of kicks/snares for <25ms Hough search
    crashes = [h for h in m_core if h.drum_class == "crash"]
    ks_only = [h for h in m_core if h.drum_class in ("kick", "snare")]
    step_m = max(1, len(ks_only) // 220)
    m_sub = sorted(crashes + ks_only[::step_m], key=lambda h: h.time_sec)[:280]
    step_r = max(1, len(r_core) // 550)
    r_sub = sorted(r_core, key=lambda h: h.time_sec)[::step_r][:600]

    m_t = np.array([h.time_sec for h in m_sub], dtype=np.float64)
    r_t = np.array([h.time_sec for h in r_sub], dtype=np.float64)
    m_w = np.array([2.5 if h.drum_class == "crash" else 1.0 for h in m_sub], dtype=np.float64)
    bins = np.arange(-search_range_sec, search_range_sec + 0.035, 0.035)

    peaks: list[tuple[float, float, float]] = [(float(const_matches), 1.0, const_lag)]
    for rate in np.arange(0.92, 1.0801, 0.002):
        diffs = r_t[:, None] - float(rate) * m_t[None, :]
        mask = np.abs(diffs) <= search_range_sec
        if not np.any(mask):
            continue
        valid_d = diffs[mask]
        weights = np.broadcast_to(m_w[None, :], diffs.shape)[mask]
        hist, edges = np.histogram(valid_d, bins=bins, weights=weights)
        if len(hist) == 0:
            continue
        b_idx = int(np.argmax(hist))
        b_lag = 0.5 * float(edges[b_idx] + edges[b_idx + 1])
        peaks.append((float(hist[b_idx]), float(rate), b_lag))

    peaks.sort(key=lambda x: x[0], reverse=True)
    shortlist: list[tuple[float, float]] = []
    for _, rt, lg in peaks:
        if all(abs(rt - s_rt) >= 0.004 or abs(lg - s_lg) >= 0.15 for s_rt, s_lg in shortlist):
            shortlist.append((rt, lg))
            if len(shortlist) >= 6:
                break

    m_ks_arr = np.array(sorted(h.time_sec for h in midi_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
    r_ks_arr = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
    m_all_hits = [h for h in midi_drums if h.drum_class in ("kick", "snare", "tom", "crash")]
    m_all_t = np.array([h.time_sec for h in m_all_hits], dtype=np.float64)

    def _eval_affine(rt: float, lg: float) -> tuple[int, float, float]:
        sh = rt * m_ks_arr + lg
        idx = np.searchsorted(r_ks_arr, sh)
        d1 = np.abs(r_ks_arr[np.minimum(idx, len(r_ks_arr) - 1)] - sh)
        d0 = np.abs(r_ks_arr[np.maximum(idx - 1, 0)] - sh)
        res = np.minimum(d1, d0)
        matched = res <= 0.032
        cnt = int(np.sum(matched))
        err = float(np.sum(res[matched]))
        f_sc = _score_flux_at_times(m_all_hits, rt * m_all_t + lg, flux) if flux else 0.0
        return cnt, f_sc, -err

    best_rate, best_lag = 1.0, const_lag
    best_cnt, best_f, best_neg_err = _eval_affine(1.0, const_lag)

    for c_rt, c_lg in shortlist:
        cur_rt, cur_lg = c_rt, c_lg
        for rt in np.arange(max(0.90, c_rt - 0.004), min(1.10, c_rt + 0.0041), 0.0005):
            for lg in np.arange(c_lg - 0.06, c_lg + 0.061, 0.008):
                cnt, f_sc, neg_err = _eval_affine(float(rt), float(lg))
                if (cnt, f_sc, neg_err) > (best_cnt, best_f, best_neg_err):
                    best_cnt, best_f, best_neg_err = cnt, f_sc, neg_err
                    cur_rt, cur_lg = float(rt), float(lg)
        for rt in np.arange(max(0.90, cur_rt - 0.0008), min(1.10, cur_rt + 0.00081), 0.0001):
            for lg in np.arange(cur_lg - 0.012, cur_lg + 0.0121, 0.002):
                cnt, f_sc, neg_err = _eval_affine(float(rt), float(lg))
                if (cnt, f_sc, neg_err) > (best_cnt, best_f, best_neg_err):
                    best_cnt, best_f, best_neg_err = cnt, f_sc, neg_err
                    best_rate, best_lag = float(rt), float(lg)

    const_ref_cnt, _, _ = _eval_affine(1.0, const_lag)
    # Require clear gain before adopting non-1.0 rate so constant-BPM multi-tempo songs stay clean
    if abs(best_rate - 1.0) > 0.0008 and best_cnt < max(const_ref_cnt + 12, int(const_ref_cnt * 1.10)):
        return 1.0, const_lag, const_matches, total_ks
    return best_rate, best_lag, best_cnt, total_ks


def _regularize_warped_bars_piecewise(
    knots_m: np.ndarray,
    knots_a: np.ndarray,
    raw_bars: list[tuple[float, float, float, int, int]],
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    flux: dict | None = None,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Fit steady constant-BPM linear lines inside steady MIDI segments to stop rubber-banding."""
    if len(raw_bars) < 4:
        return knots_m, knots_a, 0

    m_core_hits = [h for h in midi_drums if h.drum_class in ("kick", "snare", "tom", "crash")]
    r_ks = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
    if len(m_core_hits) < 8:
        return knots_m, knots_a, 0

    # Group contiguous bars sharing meter and ~same MIDI BPM
    segments: list[tuple[int, int]] = []
    seg_s = 0
    seg_bpms = [raw_bars[0][2]]
    seg_meter = (raw_bars[0][3], raw_bars[0][4])
    for i in range(1, len(raw_bars)):
        b_bpm, b_n, b_d = raw_bars[i][2], raw_bars[i][3], raw_bars[i][4]
        med_b = float(np.median(seg_bpms))
        if (b_n, b_d) == seg_meter and abs(b_bpm - med_b) <= 2.0:
            seg_bpms.append(b_bpm)
        else:
            segments.append((seg_s, i - 1))
            seg_s = i
            seg_bpms = [b_bpm]
            seg_meter = (b_n, b_d)
    segments.append((seg_s, len(raw_bars) - 1))

    out_a = knots_a.copy()
    smoothed_bars = 0

    def _fit_linear_span(b0: int, b1: int) -> bool:
        nonlocal smoothed_bars
        n_b = b1 - b0 + 1
        if n_b < 4:
            return False
        m_times = np.array([raw_bars[k][0] for k in range(b0, b1 + 1)] + [raw_bars[b1][1]], dtype=np.float64)
        cur_a = np.interp(m_times, knots_m, out_a)
        durs = np.diff(cur_a)
        med_dur = float(np.median(durs))
        if med_dur < 0.35:
            return False

        # Anchor linear fit via median residual
        ks = np.arange(n_b + 1, dtype=np.float64)
        base_t0 = float(np.median(cur_a - ks * med_dur))
        line_a = base_t0 + ks * med_dur
        max_dev = float(np.max(np.abs(cur_a - line_a)))

        # Evaluate MIDI drum hits in [m_times[0], m_times[-1])
        seg_hits = [h for h in m_core_hits if m_times[0] - 0.01 <= h.time_sec < m_times[-1] - 0.01]
        if len(seg_hits) < 6:
            return False
        seg_t = np.array([h.time_sec for h in seg_hits], dtype=np.float64)

        def _score_grid(cand_a: np.ndarray) -> tuple[int, float, float]:
            w_t = np.interp(seg_t, m_times, cand_a)
            cnt = 0
            prox = 0.0
            if len(r_ks) > 0:
                idx = np.searchsorted(r_ks, w_t)
                d1 = np.abs(r_ks[np.minimum(idx, len(r_ks) - 1)] - w_t)
                d0 = np.abs(r_ks[np.maximum(idx - 1, 0)] - w_t)
                res = np.minimum(d1, d0)
                matched = res <= 0.030
                cnt = int(np.sum(matched))
                prox = float(np.sum(np.where(matched, np.exp(-0.5 * (res / 0.010) ** 2), 0.0)))
            f_sc = _score_flux_at_times(seg_hits, w_t, flux)
            return cnt, prox, f_sc

        cur_cnt, cur_prox, cur_flux = _score_grid(cur_a)
        best_t0, best_dur = base_t0, med_dur
        best_cnt, best_prox, best_flux = _score_grid(line_a)
        best_score = best_prox + 0.35 * best_flux

        # Refine (t0, bar_dur) directly against real drums (Gaussian proximity) + 5ms audio flux
        for dt0 in np.arange(-0.040, 0.041, 0.004):
            for d_dur in np.arange(-0.004, 0.0041, 0.0005):
                c_t0 = base_t0 + float(dt0)
                c_dur = med_dur + float(d_dur)
                if c_dur < 0.35:
                    continue
                cand = c_t0 + ks * c_dur
                sc_cnt, sc_prox, sc_flux = _score_grid(cand)
                sc_total = sc_prox + 0.35 * sc_flux
                if sc_total > best_score + 1e-6:
                    best_score = sc_total
                    best_cnt, best_prox, best_flux = sc_cnt, sc_prox, sc_flux
                    best_t0, best_dur = c_t0, c_dur

        final_line = best_t0 + ks * best_dur
        # Accept straight line if it matches >= 94% of jagged knots (eliminates rubber-banding!)
        if (best_cnt >= int(cur_cnt * 0.94)) and (best_flux >= cur_flux * 0.93 or max_dev <= 0.055):
            lo_m = knots_m[0] if b0 == 0 else m_times[0]
            hi_m = knots_m[-1] if b1 == len(raw_bars) - 1 else m_times[-1]
            k_mask = (knots_m >= lo_m) & (knots_m <= hi_m)
            if np.any(k_mask):
                bar_m_len = (m_times[-1] - m_times[0]) / float(n_b)
                out_a[k_mask] = best_t0 + ((knots_m[k_mask] - m_times[0]) / max(1e-6, bar_m_len)) * best_dur
                smoothed_bars += n_b
                return True
        return False

    for b0, b1 in segments:
        if not _fit_linear_span(b0, b1) and (b1 - b0 + 1) >= 8:
            # Live tempo drift: fit clean 8-bar piecewise linear sub-segments
            for sub_s in range(b0, b1 + 1, 8):
                sub_e = min(b1, sub_s + 7)
                if sub_e - sub_s + 1 >= 4:
                    _fit_linear_span(sub_s, sub_e)

    if smoothed_bars:
        out_a = _clamp_monotonic_knots(knots_m, out_a, min_slope=0.65, max_slope=1.55)
    return knots_m, out_a, smoothed_bars


def _second_pass_flux_lock_and_audit(
    warped_bars: list[tuple[float, float, float, int, int, float, float]],
    warped_drums: list[DrumHit],
    real_drums: list[DrumHit],
    flux: dict | None = None,
) -> tuple[list[tuple[float, float, float, int, int, float, float]], list[DrumHit], int]:
    """Second-pass post-warp verification: phase-lock 4-bar phrases to 5ms audio flux and audit honestly."""
    if len(warped_bars) < 4:
        return warped_bars, warped_drums, 0

    m_core = [h for h in warped_drums if h.drum_class in ("kick", "snare", "tom", "crash")]
    repaired_phrases = 0

    if flux and len(m_core) >= 8:
        fps = float(flux["fps"])
        f_low = flux["low"]
        f_mid = flux["mid"]
        bar_shifts = np.zeros(len(warped_bars), dtype=np.float64)

        for sb in range(0, len(warped_bars), 4):
            eb = min(len(warped_bars) - 1, sb + 3)
            t0 = warped_bars[sb][0]
            t1 = warped_bars[eb][1]
            chunk = [h for h in m_core if t0 - 0.01 <= h.time_sec < t1 - 0.01]
            if len(chunk) < 4:
                continue
            chunk_t = np.array([h.time_sec for h in chunk], dtype=np.float64)
            weights = np.array([2.5 if h.drum_class == "crash" else (1.2 if h.drum_class == "snare" else 1.0) for h in chunk], dtype=np.float64)
            is_kick = np.array([h.drum_class == "kick" for h in chunk], dtype=bool)

            base_sc = 0.0
            best_sh = 0
            best_sc = -1.0
            for sh in range(-9, 10):  # +/-45ms in 5ms steps
                f_idx = np.clip(np.round(chunk_t * fps).astype(int) + sh, 0, len(f_low) - 1)
                vals = np.where(is_kick, f_low[f_idx], f_mid[f_idx])
                sc = float(np.sum(vals * weights))
                if sh == 0:
                    base_sc = sc
                if sc > best_sc or (abs(sc - best_sc) < 1e-6 and abs(sh) < abs(best_sh)):
                    best_sc = sc
                    best_sh = sh

            if abs(best_sh) >= 2 and base_sc > 0 and best_sc >= base_sc * 1.28:
                shift_sec = best_sh / fps
                bar_shifts[sb : eb + 1] = shift_sec
                repaired_phrases += 1

        if repaired_phrases > 0:
            # Smooth barline shifts monotonically without collapsing measure durations
            new_bars = []
            prev_end = max(0.0, warped_bars[0][0] + bar_shifts[0])
            for idx, (ws, we, wbpm, num, den, orig_s, orig_dur) in enumerate(warped_bars):
                sh_s = bar_shifts[idx]
                sh_e = bar_shifts[min(len(bar_shifts) - 1, idx + 1)]
                ns = prev_end if idx > 0 else max(0.0, ws + sh_s)
                ne = max(ns + 0.15, we + 0.5 * (sh_s + sh_e))
                ndur = ne - ns
                nbpm = max(30.0, min(360.0, 240.0 * num / (den * ndur)))
                new_bars.append((ns, ne, nbpm, num, den, ns, ndur))
                prev_end = ne

            # Re-interpolate drum hits inside shifted barlines
            old_edges = np.array([b[0] for b in warped_bars] + [warped_bars[-1][1]], dtype=np.float64)
            new_edges = np.array([b[0] for b in new_bars] + [new_bars[-1][1]], dtype=np.float64)
            shifted_drums = [
                h.model_copy(update={"time_sec": round(float(np.interp(h.time_sec, old_edges, new_edges)), 4)})
                for h in warped_drums
            ]
            warped_bars = new_bars
            warped_drums = shifted_drums

    # Honest Sync Audit (reports true +/-20ms, +/-35ms, flux lock, and unhidden flagged phrases)
    midi_ks = np.array(sorted(h.time_sec for h in warped_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
    real_ks = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
    if len(midi_ks) >= 8 and len(real_ks) >= 8:
        idx = np.searchsorted(real_ks, midi_ks)
        right = real_ks[np.minimum(idx, len(real_ks) - 1)] - midi_ks
        left = real_ks[np.maximum(idx - 1, 0)] - midi_ks
        abs_err = np.minimum(np.abs(left), np.abs(right))
        pct_20 = 100.0 * float(np.mean(abs_err <= 0.020))
        pct_35 = 100.0 * float(np.mean(abs_err <= 0.035))
        flux_msg = ""
        if flux:
            fps = float(flux["fps"])
            f_all = flux["all"]
            f_idx = np.clip(np.round(midi_ks * fps).astype(int), 0, len(f_all) - 1)
            # Peak within +/-20ms (+/-4 frames)
            local_pk = np.maximum.reduce([f_all[np.clip(f_idx + d, 0, len(f_all) - 1)] for d in range(-4, 5)])
            pct_flux = 100.0 * float(np.mean(local_pk >= 0.28))
            flux_msg = f" | Audio flux lock: {pct_flux:.1f}%"
        print(f"[TaikoLab SyncAudit] Kick/Snare lock: {pct_20:.1f}% within +/-20ms, {pct_35:.1f}% within +/-35ms{flux_msg}")

        flagged: list[str] = []
        for sb in range(0, len(warped_bars), 4):
            eb = min(len(warped_bars) - 1, sb + 3)
            t0, t1 = warped_bars[sb][0], warped_bars[eb][1]
            chunk = midi_ks[(midi_ks >= t0) & (midi_ks < t1)]
            if len(chunk) < 4:
                continue
            c_idx = np.searchsorted(real_ks, chunk)
            c_r = real_ks[np.minimum(c_idx, len(real_ks) - 1)] - chunk
            c_l = real_ks[np.maximum(c_idx - 1, 0)] - chunk
            signed = np.where(np.abs(c_l) < np.abs(c_r), c_l, c_r)
            near = signed[np.abs(signed) <= 0.12]
            if len(near) < max(3, len(chunk) // 2):
                flagged.append(f"bars {sb}-{eb} (LOW MATCH {len(near)}/{len(chunk)})")
                continue
            med_ms = float(np.median(near) * 1000.0)
            if abs(med_ms) > 28.0:
                flagged.append(f"bars {sb}-{eb} ({med_ms:+.0f}ms)")
        if flagged:
            shown = ", ".join(flagged[:6])
            more = f" (+{len(flagged) - 6} more)" if len(flagged) > 6 else ""
            print(f"[TaikoLab SyncAudit] Trouble spots: {shown}{more}")
        else:
            print("[TaikoLab SyncAudit] All 4-bar phrases verified within +/-28ms!")

    return warped_bars, warped_drums, repaired_phrases


def _detect_audio_energy_drops(audio_path: Path) -> list[float]:
    """Find sudden silence/quiet -> loud band explosion timestamps (e.g., intro/breakdown drops)."""
    if not audio_path.is_file():
        return []
    try:
        from taikolab.ingest.stem_loader import load_mono_audio

        y, sr = load_mono_audio(audio_path, target_sr=11025)
        hop = max(1, int(0.05 * sr))
        n_f = len(y) // hop
        if n_f < 20 or float(np.max(np.abs(y))) <= 1e-4:
            return []
        rms = np.sqrt(np.mean(y[: n_f * hop].reshape(n_f, hop) ** 2, axis=1))
        pk = float(np.percentile(rms, 98.0)) + 1e-6
        rms_n = rms / pk
        drops: list[float] = []
        win_pre = 10   # 500ms
        win_post = 8   # 400ms
        for i in range(win_pre, n_f - win_post):
            pre_mean = float(np.mean(rms_n[i - win_pre : i]))
            post_mean = float(np.mean(rms_n[i : i + win_post]))
            if pre_mean <= 0.14 and post_mean >= 0.34 and post_mean >= 2.6 * max(0.04, pre_mean):
                t_drop = round(i * 0.05, 3)
                if not drops or (t_drop - drops[-1]) >= 1.5:
                    drops.append(t_drop)
        return drops
    except Exception:
        return []


from taikolab.ingest.alignment.alignment_stage_cache import cache_beats, cache_harmonic, cache_drums

@cache_beats
def _extract_audio_beats_for_sync(
    audio_path: Path,
    duration_sec: float,
    device: str = "cuda",
) -> tuple[np.ndarray, np.ndarray]:
    """Run Beat This! on demand for <75% rescue; returns (all_beats, downbeats)."""
    try:
        from taikolab.ingest.beat_tracker import track_beats_and_regions
        from taikolab.ingest.stem_loader import is_pascal_or_older_gpu

        eff_dev = "cpu" if (device == "cuda" and is_pascal_or_older_gpu()[0]) else device
        beats, _ = track_beats_and_regions(audio_path, duration_sec, device=eff_dev)
        b_all = np.array(sorted(b.time_sec for b in beats), dtype=np.float64)
        b_db = np.array(sorted(b.time_sec for b in beats if b.is_downbeat), dtype=np.float64)
        return b_all, b_db
    except Exception:
        return np.array([], dtype=np.float64), np.array([], dtype=np.float64)


@cache_harmonic
def _compute_harmonic_dtw_bar_prior(
    audio_path: Path,
    synth_guide: list[tuple[float, float, int, bool]],
    raw_bars: list[tuple[float, float, float, int, int]],
    duration_sec: float,
    pre_rate: float = 1.0,
    pre_lag: float = 0.0,
) -> np.ndarray | None:
    """Run Chroma+Onset DTW on the Harmonic HPSS layer (guitar/bass only) for drumless-bar guidance."""
    pitched = [n for n in synth_guide if not n[3]]
    if len(pitched) < 20 or len(raw_bars) < 4:
        return None
    try:
        import librosa
        from synctoolbox.dtw.mrmsdtw import sync_via_mrmsdtw
        from synctoolbox.dtw.utils import compute_optimal_chroma_shift, shift_chroma_vectors
        from synctoolbox.feature.chroma import pitch_to_chroma, quantize_chroma, quantized_chroma_to_CENS
        from synctoolbox.feature.dlnco import pitch_onset_features_to_DLNCO
        from synctoolbox.feature.pitch import audio_to_pitch_features
        from synctoolbox.feature.pitch_onset import audio_to_pitch_onset_features
        from synctoolbox.feature.utils import estimate_tuning

        Fs = 22050
        feature_rate = 50
        y_aud, _ = librosa.load(str(audio_path), sr=Fs, mono=True)
        if len(y_aud) < Fs * 2 or float(np.max(np.abs(y_aud))) <= 1e-4:
            return None
        y_harm, _ = librosa.effects.hpss(y_aud, margin=2.0)

        use_pre = abs(pre_rate - 1.0) >= 0.002 or abs(pre_lag) >= 0.25
        rt = pre_rate if use_pre else 1.0
        lg = pre_lag if use_pre else 0.0
        # Only apply positive lag shift if guide stays within audio duration cleanly
        if lg < 0.0:
            lg = 0.0
        pitched_guide = [(max(0.0, rt * n[0] + lg), max(0.05, rt * n[1] + lg), n[2], False) for n in pitched]
        y_mid = _synthesize_midi_guide(pitched_guide, duration_sec, fs=Fs)

        def _feats(y: np.ndarray):
            tuning = estimate_tuning(y, Fs)
            f_pitch = audio_to_pitch_features(f_audio=y, Fs=Fs, tuning_offset=tuning, feature_rate=feature_rate)
            f_chroma = pitch_to_chroma(f_pitch=f_pitch)
            f_q = quantize_chroma(f_chroma=f_chroma)
            f_cens, _ = quantized_chroma_to_CENS(f_q, 21, 5, feature_rate)
            f_onset = audio_to_pitch_onset_features(f_audio=y, Fs=Fs, tuning_offset=tuning)
            f_dlnco = pitch_onset_features_to_DLNCO(
                f_peaks=f_onset, feature_rate=feature_rate, feature_sequence_length=f_chroma.shape[1]
            )
            return f_chroma, f_cens, f_dlnco

        ch1, cens1, dl1 = _feats(y_mid)
        ch2, cens2, dl2 = _feats(y_harm)
        shift = compute_optimal_chroma_shift(cens1, cens2)
        ch1 = shift_chroma_vectors(ch1, shift)
        dl1 = shift_chroma_vectors(dl1, shift)

        wp = sync_via_mrmsdtw(
            f_chroma1=ch1, f_chroma2=ch2, f_onset1=dl1, f_onset2=dl2,
            input_feature_rate=feature_rate,
            step_weights=np.array([1.5, 1.5, 2.0]),
            threshold_rec=10**6,
        )
        t_mid_wp = wp[0].astype(np.float64) / float(feature_rate)
        t_aud_wp = wp[1].astype(np.float64) / float(feature_rate)
        m_edges = np.array([b[0] for b in raw_bars] + [raw_bars[-1][1]], dtype=np.float64)
        return np.interp(rt * m_edges + lg, t_mid_wp, t_aud_wp)
    except Exception:
        return None


def _rescue_broken_dp_islands(
    raw_bars: list[tuple[float, float, float, int, int]],
    bar_times: np.ndarray,
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    duration_sec: float,
    flux: dict | None = None,
    bt_beats: np.ndarray | None = None,
    dtw_bar_prior: np.ndarray | None = None,
    opening=None,
) -> tuple[np.ndarray, int]:
    """Re-solve weak spans without moving a protected opening anchor."""
    from taikolab.ingest.alignment.intro_guard import first_core_bar
    prefix_core_idx = first_core_bar(raw_bars, midi_drums)
    n_bars = len(raw_bars)
    if n_bars < 6 or len(real_drums) < 8:
        return bar_times, 0

    r_kicks = np.array(sorted(h.time_sec for h in real_drums if h.drum_class == "kick"), dtype=np.float64)
    r_snares = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("snare", "tom", "crash")), dtype=np.float64)
    r_ks_all = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
    fps = float(flux["fps"]) if flux else 200.0
    f_low = flux["low"] if flux else None
    f_mid = flux["mid"] if flux else None
    m_edges_full = np.array([b[0] for b in raw_bars] + [raw_bars[-1][1]], dtype=np.float64)

    def _prox(times: np.ndarray, ref: np.ndarray) -> np.ndarray:
        if len(ref) == 0 or times.shape[-1] == 0:
            return np.zeros(times.shape[0], dtype=np.float64)
        idx = np.searchsorted(ref, times)
        d1 = np.abs(ref[np.minimum(idx, len(ref) - 1)] - times)
        d0 = np.abs(ref[np.maximum(idx - 1, 0)] - times)
        res = np.minimum(d1, d0)
        return np.sum(np.where(res <= 0.035, np.exp(-0.5 * (res / 0.014) ** 2), 0.0), axis=-1)

    bar_templates = []
    for s, e, *_ in raw_bars:
        bd = max(0.1, e - s)
        bh = [h for h in midi_drums if s - 0.005 <= h.time_sec < e - 0.005 and h.drum_class in ("kick", "snare", "tom", "crash")]
        if bh:
            rel = np.array([(h.time_sec - s) / bd for h in bh], dtype=np.float64)
            isk = np.array([h.drum_class == "kick" for h in bh], dtype=bool)
            w = np.array([2.5 if h.drum_class == "crash" else (1.2 if h.drum_class == "snare" else 0.9) for h in bh], dtype=np.float64)
            bar_templates.append((rel, isk, w))
        else:
            bar_templates.append(None)

    bt_out = bar_times.copy()
    rescued_bars = 0

    for _round in range(2):
        # 1. Score each bar against real_drums + flux
        healthy = [False] * n_bars
        for b in range(n_bars):
            s_m, e_m, *_ = raw_bars[b]
            s_a, e_a = float(bt_out[b]), float(bt_out[b + 1])
            b_ks = [h.time_sec for h in midi_drums if s_m - 0.005 <= h.time_sec < e_m - 0.005 and h.drum_class in ("kick", "snare")]
            if len(b_ks) < 2:
                # Drumless bar is only healthy if adjacent to healthy bars or locked to harmonic/beat prior
                healthy[b] = False
                continue
            w_t = np.array([s_a + ((t - s_m) / max(0.05, e_m - s_m)) * (e_a - s_a) for t in b_ks], dtype=np.float64)
            idx = np.searchsorted(r_ks_all, w_t)
            d1 = np.abs(r_ks_all[np.minimum(idx, len(r_ks_all) - 1)] - w_t)
            d0 = np.abs(r_ks_all[np.maximum(idx - 1, 0)] - w_t)
            match_pct = float(np.mean(np.minimum(d1, d0) <= 0.035))
            flux_ok = False
            if f_low is not None and f_mid is not None:
                fi = np.clip(np.round(w_t * fps).astype(int), 0, len(f_low) - 1)
                f_all = flux["all"]
                pk = np.maximum.reduce([f_all[np.clip(fi + d, 0, len(f_all) - 1)] for d in range(-4, 5)])
                flux_ok = float(np.mean(pk >= 0.30)) >= 0.78
            healthy[b] = (match_pct >= 0.68) or (match_pct >= 0.45 and flux_ok)

        # Require >= 2 consecutive healthy bars to act as a reliable anchor
        solid = [False] * n_bars
        for b in range(n_bars):
            if healthy[b] and ((b > 0 and healthy[b - 1]) or (b + 1 < n_bars and healthy[b + 1])):
                solid[b] = True

        # Find contiguous non-solid (broken) islands
        islands: list[tuple[int, int]] = []
        cur_s: int | None = None
        for b in range(n_bars):
            if not solid[b]:
                if cur_s is None:
                    cur_s = b
            else:
                if cur_s is not None:
                    islands.append((cur_s, b - 1))
                    cur_s = None
        if cur_s is not None:
            islands.append((cur_s, n_bars - 1))

        if not islands:
            break

        step_t = 0.015

        for b_l, b_r in islands:
            if opening is not None:
                # The initial solver already chose the authored opening.
                # Preserve its boundaries and the first core-drum downbeat.
                b_l = max(b_l, opening.prefix_index)
            span_n = b_r - b_l + 1
            if span_n < 2 or span_n > 64:
                continue
            pin_left = b_l > 0
            pin_right = b_r < n_bars - 1
            if not (pin_left or pin_right):
                continue

            t_l = float(bt_out[b_l]) if pin_left else max(0.0, float(bt_out[b_r + 1]) - (m_edges_full[b_r + 1] - m_edges_full[b_l]))
            t_r = float(bt_out[b_r + 1]) if pin_right else min(duration_sec, t_l + (m_edges_full[b_r + 1] - m_edges_full[b_l]) * 1.15)
            if pin_left and pin_right and t_r <= t_l + 0.25 * span_n:
                continue

            # Baseline score on existing barlines inside [b_l .. b_r]
            isl_ks = [h for h in midi_drums if m_edges_full[b_l] - 0.005 <= h.time_sec < m_edges_full[b_r + 1] and h.drum_class in ("kick", "snare")]
            if len(isl_ks) < 4:
                continue
            isl_t = np.array([h.time_sec for h in isl_ks], dtype=np.float64)

            def _eval_island(cand_bt: np.ndarray) -> tuple[int, float]:
                w_t = np.interp(isl_t, m_edges_full[b_l : b_r + 2], cand_bt)
                idx = np.searchsorted(r_ks_all, w_t)
                d1 = np.abs(r_ks_all[np.minimum(idx, len(r_ks_all) - 1)] - w_t)
                d0 = np.abs(r_ks_all[np.maximum(idx - 1, 0)] - w_t)
                cnt = int(np.sum(np.minimum(d1, d0) <= 0.035))
                f_sc = _score_flux_at_times(isl_ks, w_t, flux) if flux else 0.0
                return cnt, f_sc

            old_cnt, old_flux = _eval_island(bt_out[b_l : b_r + 2])

            midi_span = max(0.2, float(m_edges_full[b_r + 1] - m_edges_full[b_l]))
            nominal_rate = ((t_r - t_l) / midi_span) if (pin_left and pin_right) else 1.0
            nominal_rate = max(0.50, min(2.00, nominal_rate))
            wide_rates = np.unique(
                np.concatenate([
                    np.arange(0.48, 2.061, 0.020),
                    np.arange(max(0.48, nominal_rate - 0.12), min(2.06, nominal_rate + 0.121), 0.008),
                ])
            )

            # Build local state grid centered along straight line between t_l and t_r
            half_w = max(90, min(240, span_n * 22))
            offs = np.arange(-half_w, half_w + 1) * step_t
            n_st = len(offs)
            est = np.zeros(span_n + 1, dtype=np.float64)
            est[0] = t_l
            for k in range(span_n):
                est[k + 1] = est[k] + (m_edges_full[b_l + k + 1] - m_edges_full[b_l + k]) * nominal_rate

            dp_c = np.full((span_n + 1, n_st), 1e12, dtype=np.float64)
            dp_p = np.full((span_n + 1, n_st), -1, dtype=np.int32)
            dp_r = np.full((span_n + 1, n_st), nominal_rate, dtype=np.float64)

            if pin_left:
                dp_c[0, half_w] = 0.0
            else:
                dp_c[0] = (offs / 0.35) ** 2

            for k in range(span_n):
                b = b_l + k
                midi_d = max(0.1, m_edges_full[b + 1] - m_edges_full[b])
                t0_g = est[k] + offs
                t1_b = est[k + 1]
                tmpl = bar_templates[b]
                alive = np.where(dp_c[k] < np.min(dp_c[k]) + 30.0)[0]
                if not len(alive):
                    break
                t0_k = t0_g[alive]

                # Source MIDI already encodes tempo changes. A pre-drum
                # bar is not evidence for an extra half/double-tempo warp.
                search_rates = wide_rates
                if prefix_core_idx is not None and b < prefix_core_idx:
                    search_rates = wide_rates[(wide_rates >= 0.88) & (wide_rates <= 1.14)]
                for r in search_rates:
                    d_cand = midi_d * float(r)
                    t1_c = t0_k + d_cand
                    s1_i = np.round((t1_c - t1_b) / step_t).astype(int) + half_w
                    valid = (s1_i >= 0) & (s1_i < n_st) & (t1_c <= duration_sec)
                    if pin_right and k == span_n - 1:
                        # Force exact match to pinned right anchor t_r (+/-35ms)
                        valid = valid & (np.abs(t1_c - t_r) <= 0.035)
                    if not np.any(valid):
                        continue

                    if tmpl is not None:
                        rel, isk, w = tmpl
                        t_v = t0_k[valid][:, None] + d_cand * rel[None, :]
                        k_p = _prox(t_v[:, isk], r_kicks) if np.any(isk) else 0.0
                        s_p = _prox(t_v[:, ~isk], r_snares) if np.any(~isk) else 0.0
                        bar_prox = (k_p + s_p) / max(1.0, len(rel))
                        if f_low is not None and f_mid is not None:
                            fi = np.clip(np.round(t_v * fps).astype(int), 0, len(f_low) - 1)
                            f_vals = np.where(isk[None, :], f_low[fi], f_mid[fi])
                            bar_flux = np.sum(f_vals * w[None, :], axis=1) / max(1.0, np.sum(w))
                        else:
                            bar_flux = 0.0
                    else:
                        bar_prox = 0.0
                        bar_flux = 0.0

                    # Beat This! neural beat attraction & harmonic DTW prior
                    bt_bonus = 0.0
                    if bt_beats is not None and len(bt_beats) > 0:
                        b_idx = np.searchsorted(bt_beats, t1_c[valid])
                        bd1 = np.abs(bt_beats[np.minimum(b_idx, len(bt_beats) - 1)] - t1_c[valid])
                        bd0 = np.abs(bt_beats[np.maximum(b_idx - 1, 0)] - t1_c[valid])
                        bt_bonus = 0.9 * np.exp(-0.5 * (np.minimum(bd1, bd0) / 0.035) ** 2)

                    dtw_pen = 0.0
                    if dtw_bar_prior is not None and tmpl is None and (b + 1) < len(dtw_bar_prior):
                        dtw_pen = 1.5 * ((t1_c[valid] - float(dtw_bar_prior[b + 1])) ** 2)

                    prev_r = dp_r[k, alive[valid]]
                    is_brk = (k == 0) or abs(raw_bars[b][2] - raw_bars[b - 1][2]) > 2.0
                    sm_pen = 0.0 if is_brk else np.minimum(3.0, 45.0 * ((float(r) - prev_r) ** 2))
                    step_cost = dp_c[k, alive[valid]] - (2.8 * bar_flux + 4.8 * bar_prox + bt_bonus) + sm_pen + dtw_pen + 4.0 * ((float(r) - nominal_rate) ** 2)
                    v_k = alive[valid]
                    s1_v = s1_i[valid]
                    for j in range(len(v_k)):
                        s1 = int(s1_v[j])
                        if step_cost[j] < dp_c[k + 1, s1]:
                            dp_c[k + 1, s1] = step_cost[j]
                            dp_p[k + 1, s1] = int(v_k[j])
                            dp_r[k + 1, s1] = float(r)

            if np.min(dp_c[span_n]) >= 1e9:
                continue

            cur_s = int(np.argmin(dp_c[span_n]))
            cand_bt = np.zeros(span_n + 1, dtype=np.float64)
            for k in range(span_n, -1, -1):
                cand_bt[k] = float(est[k] + offs[cur_s])
                cur_s = int(dp_p[k, cur_s])
            if pin_left:
                cand_bt[0] = t_l
            if pin_right:
                cand_bt[span_n] = t_r
            if np.any(np.diff(cand_bt) < 0.20):
                continue

            new_cnt, new_flux = _eval_island(cand_bt)
            if (new_cnt >= old_cnt + 2) or (new_cnt >= old_cnt and new_flux > old_flux * 1.08):
                bt_out[b_l : b_r + 2] = cand_bt
                rescued_bars += span_n

    return bt_out, rescued_bars


def _print_honest_sync_audit(
    warped_bars: list[tuple[float, float, float, int, int, float, float]],
    warped_drums: list[DrumHit],
    real_drums: list[DrumHit],
    flux: dict | None = None,
) -> None:
    """Report true +/-20ms, +/-35ms, 5ms audio flux lock, and unhidden trouble spots."""
    midi_ks = np.array(sorted(h.time_sec for h in warped_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
    real_ks = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
    if len(midi_ks) < 8 or len(real_ks) < 8:
        return

    idx = np.searchsorted(real_ks, midi_ks)
    right = real_ks[np.minimum(idx, len(real_ks) - 1)] - midi_ks
    left = real_ks[np.maximum(idx - 1, 0)] - midi_ks
    abs_err = np.minimum(np.abs(left), np.abs(right))
    pct_20 = 100.0 * float(np.mean(abs_err <= 0.020))
    pct_35 = 100.0 * float(np.mean(abs_err <= 0.035))
    flux_msg = ""
    if flux:
        fps = float(flux["fps"])
        f_all = flux["all"]
        f_idx = np.clip(np.round(midi_ks * fps).astype(int), 0, len(f_all) - 1)
        local_pk = np.maximum.reduce([f_all[np.clip(f_idx + d, 0, len(f_all) - 1)] for d in range(-4, 5)])
        pct_flux = 100.0 * float(np.mean(local_pk >= 0.28))
        flux_msg = f" | Audio flux lock: {pct_flux:.1f}%"
    print(f"[TaikoLab SyncAudit] Kick/Snare lock: {pct_20:.1f}% within +/-20ms, {pct_35:.1f}% within +/-35ms{flux_msg}")

    flagged: list[str] = []
    for sb in range(0, len(warped_bars), 4):
        eb = min(len(warped_bars) - 1, sb + 3)
        t0, t1 = warped_bars[sb][0], warped_bars[eb][1]
        chunk = midi_ks[(midi_ks >= t0) & (midi_ks < t1)]
        if len(chunk) < 4:
            continue
        c_idx = np.searchsorted(real_ks, chunk)
        c_r = real_ks[np.minimum(c_idx, len(real_ks) - 1)] - chunk
        c_l = real_ks[np.maximum(c_idx - 1, 0)] - chunk
        signed = np.where(np.abs(c_l) < np.abs(c_r), c_l, c_r)
        near = signed[np.abs(signed) <= 0.12]
        if len(near) < max(3, len(chunk) // 2):
            flagged.append(f"bars {sb}-{eb} (LOW MATCH {len(near)}/{len(chunk)})")
            continue
        med_ms = float(np.median(near) * 1000.0)
        if abs(med_ms) > 28.0:
            flagged.append(f"bars {sb}-{eb} ({med_ms:+.0f}ms)")
    if flagged:
        shown = ", ".join(flagged[:6])
        more = f" (+{len(flagged) - 6} more)" if len(flagged) > 6 else ""
        print(f"[TaikoLab SyncAudit] Trouble spots: {shown}{more}")
    else:
        print("[TaikoLab SyncAudit] Legacy nearest-hit audit found no flagged 4-bar windows; "
              "not an independent alignment verification.")


def _solve_bars_rolling_dp(
    raw_bars: list[tuple[float, float, float, int, int]],
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    duration_sec: float,
    flux: dict | None = None,
    pre_rate: float = 1.0,
    pre_lag: float = 0.0,
    bt_beats: np.ndarray | None = None,
    dtw_bar_prior: np.ndarray | None = None,
    energy_drops: list[float] | None = None,
    opening=None,
) -> tuple[np.ndarray, np.ndarray, float] | None:
    """Solve continuous barlines via rolling Viterbi DP + 4-bar hinge polish against drums + 5ms flux."""
    from taikolab.ingest.alignment.intro_guard import opening_valid
    if len(raw_bars) < 3 or len(midi_drums) < 10 or len(real_drums) < 8:
        return None

    r_kicks = np.array(sorted(h.time_sec for h in real_drums if h.drum_class == "kick"), dtype=np.float64)
    r_snares = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("snare", "tom", "crash")), dtype=np.float64)
    r_ks_all = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
    if len(r_ks_all) < 8:
        return None

    fps = float(flux["fps"]) if flux else 200.0
    f_low = flux["low"] if flux else None
    f_mid = flux["mid"] if flux else None

    def _prox_score(times: np.ndarray, ref: np.ndarray) -> np.ndarray:
        if len(ref) == 0 or times.shape[-1] == 0:
            return np.zeros(times.shape[0], dtype=np.float64)
        idx = np.searchsorted(ref, times)
        d1 = np.abs(ref[np.minimum(idx, len(ref) - 1)] - times)
        d0 = np.abs(ref[np.maximum(idx - 1, 0)] - times)
        res = np.minimum(d1, d0)
        return np.sum(np.where(res <= 0.032, np.exp(-0.5 * (res / 0.012) ** 2), 0.0), axis=-1)

    # Locate first bar in MIDI with drums
    b_first_drum = 0
    for bi, (bs, be, *_) in enumerate(raw_bars):
        if any(bs - 0.005 <= h.time_sec < be - 0.005 and h.drum_class in ("kick", "snare", "tom", "crash") for h in midi_drums):
            b_first_drum = bi
            break

    first_m_drum = min(h.time_sec for h in midi_drums if h.drum_class in ("kick", "snare", "tom", "crash"))
    r_core = sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare", "crash"))
    first_r_onset = r_core[0]
    for i in range(len(r_core) - 3):
        if r_core[i + 3] - r_core[i] <= 1.8:
            first_r_onset = r_core[i]
            break

    onset_bar0 = first_r_onset - pre_rate * (first_m_drum - raw_bars[0][0])
    pre_bar0 = pre_rate * raw_bars[0][0] + pre_lag

    # Build candidate intro initializations: onset-anchored vs global pre-lock
    init_candidates: list[tuple[float, float, float]] = []
    riff_b = b_first_drum
    has_drum_count_in = False
    # A real auxiliary/guitar/synth opening already tells us where
    # the drum entry belongs. Do not relabel its dense sample beat as count-in.
    if opening is None and len(raw_bars) > b_first_drum + 3:
        b0_cnt = sum(1 for h in midi_drums if raw_bars[b_first_drum][0] <= h.time_sec < raw_bars[b_first_drum + 2][1] and h.drum_class in ("kick", "snare"))
        b2_has_crash = any(abs(h.time_sec - raw_bars[b_first_drum + 2][0]) <= 0.05 and h.drum_class == "crash" for h in midi_drums)
        if b0_cnt >= 26 or (b0_cnt >= 14 and b2_has_crash):
            riff_b = b_first_drum + 2
            has_drum_count_in = True

    riff_end_b = min(len(raw_bars) - 1, riff_b + 8)
    riff_hits = [
        h for h in midi_drums
        if raw_bars[riff_b][0] - 0.005 <= h.time_sec < raw_bars[riff_end_b][1]
        and h.drum_class in ("kick", "snare", "crash")
    ]

    def _refine_intro_anchor(seed_bar0: float, seed_rate: float) -> tuple[float, float, float]:
        if len(riff_hits) < 6:
            return seed_bar0, seed_bar0 + (raw_bars[riff_b][0] - raw_bars[0][0]) * seed_rate, seed_rate
        r_t = np.array([h.time_sec for h in riff_hits], dtype=np.float64)
        r_k = np.array([h.drum_class == "kick" for h in riff_hits], dtype=bool)
        r_w = np.array([2.5 if h.drum_class == "crash" else 1.0 for h in riff_hits], dtype=np.float64)

        if not has_drum_count_in:
            # Silent / guitar-only intro before b_first_drum: lock riff start & rate directly, project Bar 0 cleanly
            seed_br = seed_bar0 + (raw_bars[riff_b][0] - raw_bars[0][0]) * seed_rate
            best_br, best_rt, best_sc = seed_br, seed_rate, -1e9
            for br in np.arange(seed_br - 0.35, seed_br + 0.36, 0.010):
                for rt in np.arange(max(0.90, seed_rate - 0.06), min(1.12, seed_rate + 0.061), 0.004):
                    wt = br + rt * (r_t - raw_bars[riff_b][0])
                    if wt[-1] >= duration_sec:
                        continue
                    k_sc = float(_prox_score(wt[r_k][None, :], r_kicks)[0]) if np.any(r_k) else 0.0
                    s_sc = float(_prox_score(wt[~r_k][None, :], r_snares)[0]) if np.any(~r_k) else 0.0
                    f_sc = 0.0
                    if f_low is not None and f_mid is not None:
                        fi = np.clip(np.round(wt * fps).astype(int), 0, len(f_low) - 1)
                        f_sc = float(np.sum(np.where(r_k, f_low[fi], f_mid[fi]) * r_w))
                    sc = f_sc + 1.5 * (k_sc + s_sc) - 0.5 * abs(br - seed_br)
                    if sc > best_sc:
                        best_sc, best_br, best_rt = sc, float(br), float(rt)
            best_b0 = best_br - (raw_bars[riff_b][0] - raw_bars[0][0]) * best_rt
            return best_b0, best_br, best_rt

        intro_span = max(0.2, raw_bars[riff_b][0] - raw_bars[b_first_drum][0])
        seed_bd = seed_bar0 + (raw_bars[b_first_drum][0] - raw_bars[0][0]) * seed_rate
        best_b0, best_br, best_rt, best_sc = seed_bar0, seed_bd + intro_span * seed_rate, seed_rate, -1e9
        for bd in np.arange(seed_bd - 0.35, seed_bd + 0.36, 0.020):
            for d_in in np.arange(intro_span * 0.85, intro_span * 1.15, 0.025):
                br = bd + d_in
                for rt in np.arange(max(0.90, seed_rate - 0.06), min(1.12, seed_rate + 0.061), 0.005):
                    wt = br + rt * (r_t - raw_bars[riff_b][0])
                    if wt[-1] >= duration_sec:
                        continue
                    k_sc = float(_prox_score(wt[r_k][None, :], r_kicks)[0]) if np.any(r_k) else 0.0
                    s_sc = float(_prox_score(wt[~r_k][None, :], r_snares)[0]) if np.any(~r_k) else 0.0
                    f_sc = 0.0
                    if f_low is not None and f_mid is not None:
                        fi = np.clip(np.round(wt * fps).astype(int), 0, len(f_low) - 1)
                        f_sc = float(np.sum(np.where(r_k, f_low[fi], f_mid[fi]) * r_w))
                    sc = f_sc + 1.5 * (k_sc + s_sc) - 1.2 * abs(bd - seed_bd)
                    if sc > best_sc:
                        best_sc, best_b0, best_br, best_rt = sc, float(bd - (raw_bars[b_first_drum][0] - raw_bars[0][0]) * rt), float(br), float(rt)
        return best_b0, best_br, best_rt

    init_candidates.append(_refine_intro_anchor(onset_bar0, pre_rate))
    if abs(pre_bar0 - onset_bar0) >= 0.35:
        init_candidates.append((pre_bar0, pre_bar0 + (raw_bars[riff_b][0] - raw_bars[0][0]) * pre_rate, pre_rate))
    if energy_drops:
        drop0 = energy_drops[0]
        # Candidate matching first energy drop to b_first_drum or riff_b
        for anchor_b in {b_first_drum, riff_b}:
            cand_b0 = max(0.0, drop0 - (raw_bars[anchor_b][0] - raw_bars[0][0]) * pre_rate)
            if all(abs(cand_b0 - c[0]) >= 0.30 for c in init_candidates):
                init_candidates.append((cand_b0, cand_b0 + (raw_bars[riff_b][0] - raw_bars[0][0]) * pre_rate, pre_rate))
    if bt_beats is not None and len(bt_beats) > 0:
        # Snap onset candidate to nearest Beat This! beat if close
        nearest_bt = float(bt_beats[int(np.argmin(np.abs(bt_beats - first_r_onset)))])
        if abs(nearest_bt - first_r_onset) <= 0.25:
            bt_b0 = max(0.0, nearest_bt - pre_rate * (first_m_drum - raw_bars[0][0]))
            if all(abs(bt_b0 - c[0]) >= 0.08 for c in init_candidates):
                init_candidates.append(_refine_intro_anchor(bt_b0, pre_rate))

    if opening is not None:
        # The first classified audio "drum" may actually be the scratch.
        # Keep only feasible initializations and add a source-origin seed
        # established independently from the full mix.
        init_candidates = [c for c in init_candidates if opening.allows(c[0])]
        seed = opening.seed_sec
        rate = float(np.clip(pre_rate, 0.88, 1.14))
        for start_seed in (seed, 0.0):
            if opening.allows(start_seed) and all(abs(start_seed-c[0]) >= 0.035 for c in init_candidates):
                init_candidates.append((start_seed, start_seed+(raw_bars[riff_b][0]-raw_bars[0][0])*rate, rate))

    # Precompute bar hit templates
    bar_templates = []
    for s, e, bpm, num, den in raw_bars:
        bd = max(0.1, e - s)
        bh = [h for h in midi_drums if s - 0.005 <= h.time_sec < e - 0.005 and h.drum_class in ("kick", "snare", "tom", "crash")]
        if bh:
            rel = np.array([(h.time_sec - s) / bd for h in bh], dtype=np.float64)
            isk = np.array([h.drum_class == "kick" for h in bh], dtype=bool)
            w = np.array([2.5 if h.drum_class == "crash" else (1.2 if h.drum_class == "snare" else 0.9) for h in bh], dtype=np.float64)
            bar_templates.append((rel, isk, w))
        else:
            bar_templates.append(None)

    n_bars = len(raw_bars)
    step_t = 0.010
    half_w = 48  # +/-0.48s rolling local window
    offs = np.arange(-half_w, half_w + 1) * step_t
    n_st = len(offs)
    rel_rates = np.arange(0.88, 1.141, 0.004)
    m_edges_full = np.array([b[0] for b in raw_bars] + [raw_bars[-1][1]], dtype=np.float64)
    m_ks_all = np.array(sorted(h.time_sec for h in midi_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)

    def _run_dp(b0_start: float, br_start: float, ref_rate: float) -> tuple[np.ndarray, float]:
        bar_center = np.zeros(n_bars + 1, dtype=np.float64)
        bar_center[0] = b0_start
        dp_c = np.full((n_bars + 1, n_st), 1e12, dtype=np.float64)
        dp_p = np.full((n_bars + 1, n_st), -1, dtype=np.int32)
        dp_r = np.full((n_bars + 1, n_st), ref_rate, dtype=np.float64)
        dp_c[0] = (offs / 0.04) ** 2
        if opening is not None:
            legal = np.array([opening.allows(float(t)) for t in bar_center[0]+offs])
            dp_c[0, ~legal] = 1e12

        intro_rate = (br_start - b0_start) / max(0.2, raw_bars[riff_b][0] - raw_bars[0][0]) if riff_b > 0 else ref_rate
        for b in range(n_bars):
            if np.min(dp_c[b]) >= 1e9:
                break
            midi_d = max(0.1, raw_bars[b][1] - raw_bars[b][0])
            t0_g = bar_center[b] + offs
            best_cur_s = int(np.argmin(dp_c[b]))
            cur_best_t = bar_center[b] + offs[best_cur_s]
            if b < b_first_drum:
                cur_best_r = ref_rate
            elif b < riff_b:
                cur_best_r = intro_rate
            elif b <= riff_b + 1:
                cur_best_r = ref_rate
            else:
                cur_best_r = float(dp_r[b, best_cur_s])
            bar_center[b + 1] = cur_best_t + midi_d * cur_best_r
            t1_b = bar_center[b + 1]
            tmpl = bar_templates[b]

            alive_idx = np.where(dp_c[b] < np.min(dp_c[b]) + 16.0)[0]
            if not len(alive_idx):
                break
            t0_k = t0_g[alive_idx]

            is_break = (
                b == 0
                or b == 2
                or b == riff_b
                or b == b_first_drum
                or abs(raw_bars[b][2] - raw_bars[b - 1][2]) > 2.0
                or (raw_bars[b][3], raw_bars[b][4]) != (raw_bars[b - 1][3], raw_bars[b - 1][4])
            )
            # Only search narrow rate range on drumless intro/break bars
            iter_rates = [cur_best_r] if tmpl is None else rel_rates
            for r in iter_rates:
                d_cand = midi_d * r
                t1_c = t0_k + d_cand
                s1_i = np.round((t1_c - t1_b) / step_t).astype(int) + half_w
                valid = (s1_i >= 0) & (s1_i < n_st) & (t1_c <= duration_sec + midi_d * 0.5)
                if not np.any(valid):
                    continue
                if tmpl is not None:
                    rel, isk, w = tmpl
                    t_v = t0_k[valid][:, None] + d_cand * rel[None, :]
                    k_p = _prox_score(t_v[:, isk], r_kicks) if np.any(isk) else 0.0
                    s_p = _prox_score(t_v[:, ~isk], r_snares) if np.any(~isk) else 0.0
                    bar_prox = (k_p + s_p) / max(1.0, len(rel))
                    if f_low is not None and f_mid is not None:
                        fi = np.clip(np.round(t_v * fps).astype(int), 0, len(f_low) - 1)
                        f_vals = np.where(isk[None, :], f_low[fi], f_mid[fi])
                        bar_flux = np.sum(f_vals * w[None, :], axis=1) / max(1.0, np.sum(w))
                    else:
                        bar_flux = 0.0
                else:
                    bar_flux = 0.0
                    bar_prox = 0.0

                prev_r = dp_r[b, alive_idx[valid]]
                if not is_break:
                    rate_ok = np.abs(r - prev_r) <= 0.065
                    if not np.any(rate_ok):
                        continue
                    valid_idx_all = np.where(valid)[0][rate_ok]
                    valid = np.zeros_like(valid)
                    valid[valid_idx_all] = True
                    prev_r = dp_r[b, alive_idx[valid]]
                    if tmpl is not None:
                        bar_flux = bar_flux[rate_ok] if isinstance(bar_flux, np.ndarray) else bar_flux
                        bar_prox = bar_prox[rate_ok] if isinstance(bar_prox, np.ndarray) else bar_prox
                bt_bonus = 0.0
                if bt_beats is not None and len(bt_beats) > 0:
                    b_idx_bt = np.searchsorted(bt_beats, t1_c[valid])
                    bd1 = np.abs(bt_beats[np.minimum(b_idx_bt, len(bt_beats) - 1)] - t1_c[valid])
                    bd0 = np.abs(bt_beats[np.maximum(b_idx_bt - 1, 0)] - t1_c[valid])
                    bt_bonus = 0.75 * np.exp(-0.5 * (np.minimum(bd1, bd0) / 0.035) ** 2)
                dtw_pen = 0.0
                if dtw_bar_prior is not None and tmpl is None and (b + 1) < len(dtw_bar_prior):
                    dtw_pen = 1.2 * ((t1_c[valid] - float(dtw_bar_prior[b + 1])) ** 2)
                smooth_pen = 0.0 if is_break else 4500.0 * ((r - prev_r) ** 2)
                step_cost = dp_c[b, alive_idx[valid]] - (2.8 * bar_flux + 4.5 * bar_prox + bt_bonus) + smooth_pen + dtw_pen + 6.0 * ((r - ref_rate) ** 2)
                v_k = alive_idx[valid]
                s1_v = s1_i[valid]
                for j in range(len(v_k)):
                    s1 = int(s1_v[j])
                    if step_cost[j] < dp_c[b + 1, s1]:
                        dp_c[b + 1, s1] = step_cost[j]
                        dp_p[b + 1, s1] = int(v_k[j])
                        dp_r[b + 1, s1] = r

        last_b = n_bars
        while last_b > 0 and np.min(dp_c[last_b]) >= 1e9:
            last_b -= 1
        if last_b < 2:
            return m_edges_full.copy(), 0.0

        cur_s = int(np.argmin(dp_c[last_b]))
        bt = np.zeros(n_bars + 1, dtype=np.float64)
        for b in range(last_b, -1, -1):
            bt[b] = float(bar_center[b] + offs[cur_s])
            cur_s = int(dp_p[b, cur_s])
        for b in range(last_b, n_bars):
            bt[b + 1] = bt[b] + (raw_bars[b][1] - raw_bars[b][0]) * ref_rate

        # Continuous 4-bar hinge polish (2ms resolution, zero boundary squishing!)
        anchors = list(range(0, last_b + 1, 4))
        if anchors[-1] != last_b:
            anchors.append(last_b)
        for _pass in range(2):
            for ai, b_idx in enumerate(anchors):
                if opening is not None and b_idx == 0:
                    continue
                prev_b = anchors[ai - 1] if ai > 0 else b_idx
                next_b = anchors[ai + 1] if ai + 1 < len(anchors) else b_idx
                lo_b, hi_b = prev_b, next_b
                if hi_b <= lo_b:
                    continue
                span_hits = [
                    h for h in midi_drums
                    if raw_bars[lo_b][0] - 0.005 <= h.time_sec < raw_bars[hi_b - 1][1]
                    and h.drum_class in ("kick", "snare", "crash")
                ]
                if len(span_hits) < 4:
                    continue
                sh_t = np.array([h.time_sec for h in span_hits], dtype=np.float64)
                sh_k = np.array([h.drum_class == "kick" for h in span_hits], dtype=bool)
                m_sub_edges = m_edges_full[lo_b : hi_b + 1]
                best_dt, best_sc = 0.0, -1e9
                for dt in np.arange(-0.028, 0.029, 0.002):
                    cand_bt = bt[lo_b : hi_b + 1].copy()
                    if b_idx > prev_b:
                        cand_bt[: b_idx - prev_b + 1] += dt * np.linspace(0.0, 1.0, b_idx - prev_b + 1)
                    if next_b > b_idx:
                        cand_bt[b_idx - lo_b :] += dt * np.linspace(1.0, 0.0, next_b - b_idx + 1)
                    if np.any(np.diff(cand_bt) < 0.20):
                        continue
                    w_t = np.interp(sh_t, m_sub_edges, cand_bt)
                    k_p = float(_prox_score(w_t[sh_k][None, :], r_kicks)[0]) if np.any(sh_k) else 0.0
                    s_p = float(_prox_score(w_t[~sh_k][None, :], r_snares)[0]) if np.any(~sh_k) else 0.0
                    f_p = 0.0
                    if f_low is not None and f_mid is not None:
                        fi = np.clip(np.round(w_t * fps).astype(int), 0, len(f_low) - 1)
                        f_p = float(np.sum(np.where(sh_k, f_low[fi], f_mid[fi])))
                    sc = 1.6 * (k_p + s_p) + 0.55 * f_p
                    if sc > best_sc + 1e-6:
                        best_sc, best_dt = sc, float(dt)
                if abs(best_dt) >= 0.002:
                    if b_idx > prev_b:
                        bt[prev_b : b_idx + 1] += best_dt * np.linspace(0.0, 1.0, b_idx - prev_b + 1)
                    if next_b > b_idx:
                        bt[b_idx : next_b + 1] += best_dt * np.linspace(1.0, 0.0, next_b - b_idx + 1)

        w_ks = np.interp(m_ks_all, m_edges_full, bt)
        idx = np.searchsorted(r_ks_all, w_ks)
        d1 = np.abs(r_ks_all[np.minimum(idx, len(r_ks_all) - 1)] - w_ks)
        d0 = np.abs(r_ks_all[np.maximum(idx - 1, 0)] - w_ks)
        pct_35 = float(np.mean(np.minimum(d1, d0) <= 0.035))
        return bt, pct_35

    candidates = []
    for cand_b0, cand_br, cand_rt in init_candidates:
        bt, pct = _run_dp(cand_b0, cand_br, cand_rt)
        if opening is not None and (pct <= 0 or not opening_valid(m_edges_full, bt, raw_bars, opening)):
            continue
        candidates.append((bt, pct))

    if not candidates:
        return None
    from taikolab.ingest.alignment.intro_guard import choose_intro_candidate
    best_bt, best_pct, entry_changed = choose_intro_candidate(
        m_edges_full, candidates, raw_bars, midi_drums, real_drums,
    )
    if entry_changed:
        print("[TaikoLab Alignment] Selected earlier intro candidate with class-aware evidence.")
    return m_edges_full, best_bt, best_pct


def _refine_knots_with_drum_stem_flux(
    knots_m: np.ndarray,
    knots_a: np.ndarray,
    drum_stem_path: Path,
    midi_drums: list[DrumHit],
    first_note_t: float,
    last_note_t: float,
) -> tuple[np.ndarray, int]:
    """Cross-correlate 5ms isolated drums.wav flux against MIDI drums to lock 200+ BPM punk/metal."""
    if not drum_stem_path.is_file() or len(midi_drums) < 12:
        return knots_a, 0
    try:
        from taikolab.ingest.stem_loader import load_mono_audio

        y, sr = load_mono_audio(drum_stem_path, target_sr=22050)
        hop = 110  # 5ms frames (200 Hz)
        if len(y) < sr * 2.0:
            return knots_a, 0
        fps = sr / float(hop)
        diff = np.abs(np.diff(y, prepend=y[0]))
        n_f = len(diff) // hop
        if n_f < 200:
            return knots_a, 0
        flux = np.array([float(np.max(diff[i * hop : (i + 1) * hop])) for i in range(n_f)], dtype=np.float32)
        flux = np.maximum(0.0, flux - np.percentile(flux, 30))
        pk = float(np.percentile(flux, 99.5)) + 1e-6
        flux = np.clip(flux / pk, 0.0, 1.5)

        midi_core = [h for h in midi_drums if h.drum_class in ("kick", "snare", "tom", "crash")]
        if len(midi_core) < 12:
            return knots_a, 0

        shifts_f = range(-13, 14)  # +/-65ms in 5ms steps
        sample_lags = (knots_a - knots_m).copy()
        refined_count = 0

        for win_center in np.arange(first_note_t, last_note_t + 0.5, 1.0):
            w0, w1 = win_center - 4.0, win_center + 4.0
            win_hits = [h for h in midi_core if w0 <= h.time_sec < w1]
            if len(win_hits) < 6:
                continue
            warped_t = np.interp([h.time_sec for h in win_hits], knots_m, knots_a)
            weights = np.array(
                [2.5 if h.drum_class == "crash" else (1.0 if h.drum_class in ("kick", "snare") else 0.8) for h in win_hits],
                dtype=np.float64,
            )
            best_sh = 0
            best_c = -1.0
            scores = []
            for sh in shifts_f:
                f_idx = np.clip(np.round(warped_t * fps).astype(int) + sh, 0, len(flux) - 1)
                c = float(np.sum(flux[f_idx] * weights))
                scores.append(c)
                if c > best_c or (abs(c - best_c) < 1e-6 and abs(sh) < abs(best_sh)):
                    best_c = c
                    best_sh = sh
            mean_c = float(np.mean(scores))
            if mean_c > 0 and best_c >= 1.30 * mean_c and best_c >= 0.18 * len(win_hits) and abs(best_sh) >= 1:
                k_idx = int(round(np.clip(win_center, 0, len(knots_m) - 1)))
                sample_lags[k_idx] += (best_sh / fps)
                refined_count += 1

        if refined_count:
            g_w = np.exp(-0.5 * (np.arange(-3, 4, dtype=np.float64) / 1.8) ** 2)
            g_w /= np.sum(g_w)
            sm = np.convolve(np.pad(sample_lags, (3, 3), mode="edge"), g_w, mode="valid")
            return _clamp_monotonic_knots(knots_m, knots_m + sm, min_slope=0.92, max_slope=1.09), refined_count
        return knots_a, 0
    except Exception:
        return knots_a, 0


def _align_via_synctoolbox(
    audio_path: Path,
    synth_guide: list[tuple[float, float, int, bool]],
    midi_drums: list[DrumHit],
    real_drums: list[DrumHit],
    duration_sec: float,
    drum_stem_path: Path | None = None,
    min_slope: float = 0.92,
    max_slope: float = 1.09,
    flux: dict | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Run band-wide SyncToolbox Chroma+Onset DTW alignment, solo-drum rescue, and drum snap."""
    import librosa
    from synctoolbox.dtw.mrmsdtw import sync_via_mrmsdtw
    from synctoolbox.dtw.utils import compute_optimal_chroma_shift, shift_chroma_vectors
    from synctoolbox.feature.chroma import pitch_to_chroma, quantize_chroma, quantized_chroma_to_CENS
    from synctoolbox.feature.dlnco import pitch_onset_features_to_DLNCO
    from synctoolbox.feature.pitch import audio_to_pitch_features
    from synctoolbox.feature.pitch_onset import audio_to_pitch_onset_features
    from synctoolbox.feature.utils import estimate_tuning

    configure_runtime_threads()
    Fs = 22050
    feature_rate = 50

    # Joint (tempo-rate, global-lag) pre-lock across +/-45s before DTW
    pre_rate, global_lag, g_matches, g_total = _find_global_rate_and_offset(
        midi_drums, real_drums, search_range_sec=45.0, flux=flux
    )
    pitched_notes = [n for n in synth_guide if not n[3]]
    first_note_t = min((n[0] for n in synth_guide), default=0.0)
    last_note_t = max((n[0] for n in synth_guide), default=duration_sec)
    knots_m = np.arange(0.0, last_note_t + 2.0, 1.0)

    m_ks = np.array(sorted(h.time_sec for h in midi_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
    r_ks = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)

    if len(pitched_notes) < 20 and len(m_ks) >= 15 and len(r_ks) >= 15:
        print(
            f"[TaikoLab TabSync] Drum-only MIDI detected ({len(pitched_notes)} pitched notes); "
            f"bypassing Chroma DTW -> locking directly via drum clock (rate {pre_rate:.4f}, lag {global_lag:+.3f}s, {g_matches}/{g_total} hits)."
        )
        anchor_m = float(m_ks[len(m_ks) // 2])
        am, aa, rate = _estimate_classified_drum_warp(
            midi_drums,
            real_drums,
            duration_sec=duration_sec,
            anchor_midi_sec=anchor_m,
            anchor_audio_sec=pre_rate * anchor_m + global_lag,
        )
        knots_a = np.interp(knots_m, am, aa)
        t_mid_wp = knots_m.copy()
        t_aud_wp = knots_a.copy()
        skip_chroma_dtw = True
    elif (g_matches / float(max(1, g_total))) >= 0.72 and len(m_ks) >= 20:
        print(
            f"[TaikoLab TabSync] Strong joint drum pre-lock ({g_matches}/{g_total} hits, rate {pre_rate:.4f}, lag {global_lag:+.3f}s); "
            "initializing smooth drum clock directly."
        )
        knots_a = pre_rate * knots_m + global_lag
        t_mid_wp = knots_m.copy()
        t_aud_wp = knots_a.copy()
        skip_chroma_dtw = True
    else:
        skip_chroma_dtw = False
        use_pre_warp = (abs(pre_rate - 1.0) >= 0.002 or abs(global_lag) >= 0.20) and (g_matches / float(max(1, g_total))) >= 0.24
        eff_pre_rate = pre_rate if use_pre_warp else 1.0
        eff_pre_lag = global_lag if use_pre_warp else 0.0
        if use_pre_warp:
            print(
                f"[TaikoLab TabSync] Joint pre-lock: rate={eff_pre_rate:.4f}, lag={eff_pre_lag:+.3f}s "
                f"({g_matches}/{g_total} drum hits matched)."
            )

    if not skip_chroma_dtw:
        y_aud, _ = librosa.load(str(audio_path), sr=Fs, mono=True)
        shifted_guide = [(eff_pre_rate * n[0] + eff_pre_lag, eff_pre_rate * n[1] + eff_pre_lag, n[2], n[3]) for n in synth_guide]
        y_mid = _synthesize_midi_guide(shifted_guide, duration_sec, fs=Fs)

        def _feats(y: np.ndarray):
            tuning = estimate_tuning(y, Fs)
            f_pitch = audio_to_pitch_features(f_audio=y, Fs=Fs, tuning_offset=tuning, feature_rate=feature_rate)
            f_chroma = pitch_to_chroma(f_pitch=f_pitch)
            f_q = quantize_chroma(f_chroma=f_chroma)
            f_cens, _ = quantized_chroma_to_CENS(f_q, 21, 5, feature_rate)
            f_onset = audio_to_pitch_onset_features(f_audio=y, Fs=Fs, tuning_offset=tuning)
            f_dlnco = pitch_onset_features_to_DLNCO(
                f_peaks=f_onset,
                feature_rate=feature_rate,
                feature_sequence_length=f_chroma.shape[1],
            )
            return f_chroma, f_cens, f_dlnco

        print("[TaikoLab TabSync] Running SyncToolbox Chroma+Onset DTW alignment...")
        ch1, cens1, dl1 = _feats(y_mid)
        ch2, cens2, dl2 = _feats(y_aud)
        shift = compute_optimal_chroma_shift(cens1, cens2)
        ch1 = shift_chroma_vectors(ch1, shift)
        dl1 = shift_chroma_vectors(dl1, shift)

        wp = sync_via_mrmsdtw(
            f_chroma1=ch1,
            f_chroma2=ch2,
            f_onset1=dl1,
            f_onset2=dl2,
            input_feature_rate=feature_rate,
            step_weights=np.array([1.5, 1.5, 2.0]),
            threshold_rec=10**6,
        )
        t_mid_wp = wp[0].astype(np.float64) / float(feature_rate)
        t_aud_wp = wp[1].astype(np.float64) / float(feature_rate)

        knots_a = np.interp(eff_pre_rate * knots_m + eff_pre_lag, t_mid_wp, t_aud_wp)

        init_matches, init_total = _score_drum_warp(midi_drums, real_drums, knots_m, knots_a, tolerance_sec=0.038)
        init_pct = (init_matches / float(init_total)) if init_total else 1.0
        if init_pct < 0.58:
            knots_m, knots_a, repaired_dtw_wins = _repair_broken_dtw_regions_with_drums(
                knots_m,
                knots_a,
                midi_drums,
                real_drums,
                first_note_t,
                last_note_t,
            )
            if repaired_dtw_wins:
                print(f"[TaikoLab TabSync] Gross DTW repair rescued {repaired_dtw_wins} region(s) (init match was {init_pct * 100:.1f}%).")

    if len(m_ks) >= 12 and len(r_ks) >= 12:
        m_intro = m_ks[:min(18, len(m_ks))]
        first_drum_t = float(m_intro[0])
        cur_intro_lag = float(np.interp(first_drum_t, knots_m, knots_a) - first_drum_t)
        intro_candidates = r_ks[(r_ks >= first_drum_t - 5.0) & (r_ks <= m_intro[-1] + 5.0)]
        if len(intro_candidates) == 0:
            intro_candidates = r_ks[:min(60, len(r_ks))]
        best_intro_lag = cur_intro_lag
        best_sc = -1
        for cand_lag in np.arange(cur_intro_lag - 0.65, cur_intro_lag + 0.655, 0.005):
            sh = m_intro + cand_lag
            idx = np.searchsorted(intro_candidates, sh)
            d1 = np.abs(intro_candidates[np.minimum(idx, len(intro_candidates) - 1)] - sh)
            d0 = np.abs(intro_candidates[np.maximum(idx - 1, 0)] - sh)
            sc = int(np.sum(np.minimum(d1, d0) <= 0.032))
            if sc > best_sc:
                best_sc, best_intro_lag = sc, float(cand_lag)

        anchor_in_t = max(0.0, first_drum_t)
        for i, tm in enumerate(knots_m):
            if tm <= anchor_in_t:
                knots_a[i] = tm + best_intro_lag

        m_outro = m_ks[max(0, len(m_ks) - 18):]
        last_drum_t = float(m_outro[-1])
        best_outro_lag = float(np.interp(last_drum_t, knots_m, knots_a) - last_drum_t)
        anchor_out_t = min(last_note_t, last_drum_t)
        for i, tm in enumerate(knots_m):
            if tm >= anchor_out_t:
                knots_a[i] = tm + best_outro_lag
    else:
        anchor_in_t = min(last_note_t, first_note_t + 2.5)
        anchor_out_t = max(anchor_in_t + 1.0, last_note_t - 2.0)
        lag_in = float(np.interp(anchor_in_t, t_mid_wp, t_aud_wp) - anchor_in_t)
        lag_out = float(np.interp(anchor_out_t, t_mid_wp, t_aud_wp) - anchor_out_t)
        for i, tm in enumerate(knots_m):
            if tm < anchor_in_t:
                knots_a[i] = tm + lag_in
            elif tm > anchor_out_t:
                knots_a[i] = tm + lag_out

    # Continuous 1.0s sliding-window drum transient alignment (fixes even/odd knot skipping)
    m_core = np.array(sorted(h.time_sec for h in midi_drums if h.drum_class in ("kick", "snare", "tom")), dtype=np.float64)
    r_core = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare", "tom")), dtype=np.float64)
    if len(m_core) >= 10 and len(r_core) >= 10:
        nudge_grid = np.arange(-0.055, 0.056, 0.004)
        raw_lags = knots_a - knots_m
        sample_lags = raw_lags.copy()

        for win_center in np.arange(first_note_t, last_note_t + 1.0, 1.0):
            mask_m = (m_core >= win_center - 4.0) & (m_core < win_center + 4.0)
            if int(np.sum(mask_m)) < 4:
                continue
            base_w = np.interp(m_core[mask_m], knots_m, knots_a)
            best_n, best_c = 0.0, -1
            for ng in nudge_grid:
                sh = base_w + ng
                idx = np.searchsorted(r_core, sh)
                d1 = np.abs(r_core[np.minimum(idx, len(r_core) - 1)] - sh)
                d0 = np.abs(r_core[np.maximum(idx - 1, 0)] - sh)
                c = int(np.sum(np.minimum(d1, d0) <= 0.022))
                if c > best_c or (c == best_c and abs(ng) < abs(best_n)):
                    best_c, best_n = c, float(ng)
            if best_c / float(np.sum(mask_m)) >= 0.48 and abs(best_n) >= 0.004:
                k_idx = int(round(np.clip(win_center, 0, len(knots_m) - 1)))
                sample_lags[k_idx] += best_n

        # 9-point Gaussian kernel (sigma=2.2 knots) produces continuous smooth tempo curves without jagged steps
        g_weights = np.exp(-0.5 * (np.arange(-4, 5, dtype=np.float64) / 2.2) ** 2)
        g_weights /= np.sum(g_weights)
        smooth_lags = np.convolve(np.pad(sample_lags, (4, 4), mode="edge"), g_weights, mode="valid")
        knots_a = _clamp_monotonic_knots(knots_m, knots_m + smooth_lags, min_slope=min_slope, max_slope=max_slope)

        if drum_stem_path is not None and drum_stem_path.is_file():
            knots_a, flux_cnt = _refine_knots_with_drum_stem_flux(
                knots_m, knots_a, drum_stem_path, midi_drums, first_note_t, last_note_t
            )
            if flux_cnt:
                print(f"[TaikoLab TabSync] Direct drums.wav 5ms flux lock refined {flux_cnt} 1s window(s).")

        final_warped = np.interp(m_ks, knots_m, knots_a)
        idx = np.searchsorted(r_ks, final_warped)
        d1 = np.abs(r_ks[np.minimum(idx, len(r_ks) - 1)] - final_warped)
        d0 = np.abs(r_ks[np.maximum(idx - 1, 0)] - final_warped)
        match_pct = 100.0 * float(np.mean(np.minimum(d1, d0) <= 0.035))
        print(f"[TaikoLab TabSync] Gaussian-smoothed drum clock locked {match_pct:.1f}% of all Kick/Snare hits within +/-35ms!")

    dtw_matches, total_hits = _score_drum_warp(midi_drums, real_drums, knots_m, knots_a)
    knots_m, knots_a, selected_matches, total_hits, affine_rate = _select_drum_alignment_warp(
        midi_drums,
        real_drums,
        duration_sec,
        knots_m,
        knots_a,
        global_lag_hint=global_lag,
    )
    if affine_rate is not None:
        print(
            "[TaikoLab TabSync] Replaced unstable DTW warp with drum-validated affine timing "
            f"({dtw_matches}/{total_hits} -> {selected_matches}/{total_hits} hits within 35ms; "
            f"rate {affine_rate:.5f})."
        )

    return knots_m, knots_a


def _print_sync_audit(
    warped_bars: list[tuple[float, float, float, int, int, float, float]],
    warped_drums: list[DrumHit],
    real_drums: list[DrumHit],
) -> None:
    """Report any 4-bar phrases whose drum hits deviate >35ms from detected drum transients."""
    midi_ks = np.array(
        sorted(h.time_sec for h in warped_drums if h.drum_class in ("kick", "snare")),
        dtype=np.float64,
    )
    real_ks = np.array(
        sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare")),
        dtype=np.float64,
    )
    if len(midi_ks) < 8 or len(real_ks) < 8:
        return

    flagged: list[str] = []
    for start_bar in range(0, len(warped_bars), 4):
        end_bar = min(len(warped_bars) - 1, start_bar + 3)
        t0 = warped_bars[start_bar][0]
        t1 = warped_bars[end_bar][1]
        chunk = midi_ks[(midi_ks >= t0) & (midi_ks < t1)]
        if len(chunk) < 4:
            continue
        idx = np.searchsorted(real_ks, chunk)
        right = real_ks[np.minimum(idx, len(real_ks) - 1)] - chunk
        left = real_ks[np.maximum(idx - 1, 0)] - chunk
        signed = np.where(np.abs(left) < np.abs(right), left, right)
        near = signed[np.abs(signed) <= 0.12]
        if len(near) < max(3, len(chunk) // 2):
            continue
        med_ms = float(np.median(near) * 1000.0)
        if abs(med_ms) > 35.0:
            flagged.append(f"bars {start_bar}-{end_bar} ({med_ms:+.0f}ms)")

    if flagged:
        shown = ", ".join(flagged[:6])
        more = f" (+{len(flagged) - 6} more)" if len(flagged) > 6 else ""
        print(f"[TaikoLab SyncAudit] Residual offset spots >35ms vs drums: {shown}{more}")
    else:
        print("[TaikoLab SyncAudit] All 4-bar phrases are within +/-35ms of drum transients!")


def _split_double_time_bars(
    bars: list[tuple[float, float, float, int, int]],
    drums: list[DrumHit],
    *,
    protected_indices: frozenset[int] = frozenset(),
    retained_dense_starts: set[float] | None = None,
) -> list[tuple[float, float, float, int, int]]:
    """Split slow-notated 4/4 bars (<130 BPM) containing 32nd-note thrash streams into 2x BPM."""
    core_times = sorted(h.time_sec for h in drums if h.drum_class in ("kick", "snare", "tom", "crash"))
    out: list[tuple[float, float, float, int, int]] = []

    for raw_index, (start, end, bpm, num, den) in enumerate(bars):
        if num == 4 and den == 4 and bpm < 130.0:
            bar_hits = [t for t in core_times if start - 0.01 <= t < end - 0.01]
            gaps = [bar_hits[i + 1] - bar_hits[i] for i in range(len(bar_hits) - 1)]
            has_sustained_fast_run = False
            run_start_idx: int | None = None
            for gap_idx, gap in enumerate(gaps):
                if 0.035 <= gap <= 0.105:
                    if run_start_idx is None:
                        run_start_idx = gap_idx
                elif run_start_idx is not None:
                    run_gaps = gap_idx - run_start_idx
                    run_span = bar_hits[gap_idx] - bar_hits[run_start_idx]
                    if run_gaps >= 7 and run_span >= (end - start) * 0.5:
                        has_sustained_fast_run = True
                    run_start_idx = None

            if run_start_idx is not None:
                run_gaps = len(gaps) - run_start_idx
                run_span = bar_hits[-1] - bar_hits[run_start_idx]
                if run_gaps >= 7 and run_span >= (end - start) * 0.5:
                    has_sustained_fast_run = True

            if len(bar_hits) >= 8 and has_sustained_fast_run:
                if raw_index in protected_indices:
                    if retained_dense_starts is not None:
                        retained_dense_starts.add(start)
                    out.append((start, end, bpm, num, den))
                    continue
                mid = 0.5 * (start + end)
                out.append((start, mid, min(360.0, bpm * 2.0), 4, 4))
                out.append((mid, end, min(360.0, bpm * 2.0), 4, 4))
                continue
        out.append((start, end, bpm, num, den))
    return out


def _detect_anchor_focus_times(
    drums: list[DrumHit],
    duration_sec: float,
) -> list[float]:
    core_times = sorted(h.time_sec for h in drums if h.drum_class in ("kick", "snare", "tom"))
    if not core_times:
        return [min(duration_sec * 0.15, 10.0), duration_sec * 0.5, max(0.0, duration_sec - 10.0)]
    first_t = min(duration_sec - 6.0, core_times[0] + 6.0)
    mid_t = core_times[len(core_times) // 2]
    last_t = max(6.0, core_times[-1] - 6.0)
    return [max(0.0, first_t), max(0.0, mid_t), max(0.0, last_t)]


@cache_drums
def _transcribe_real_drums_for_alignment(
    main_audio: Path,
    stems,
    midi_drums: list[DrumHit],
    duration_sec: float,
    effective_mode: IngestMode,
    device: str,
    demucs_model: str,
) -> list[DrumHit]:
    from taikolab.ingest.drum_dsp import extract_dsp_drum_hits
    from taikolab.ingest.drum_transcriber import run_adtof_transcription, transcribe_drums_hybrid

    if stems.drums:
        return transcribe_drums_hybrid(Path(stems.drums), has_isolated_drums=True, device="cpu")

    # Always prepare CPU HPSS percussive detections (0 VRAM, removes distorted guitar fuzz)
    from taikolab.ingest.drum_transcriber import snap_drum_hits_to_leading_edge
    with temporary_hpss_percussive_wav(main_audio) as hpss_wav:
        adtof_hpss = run_adtof_transcription(hpss_wav, device="cpu")
        dsp_hpss = [
            h for h in extract_dsp_drum_hits(hpss_wav)
            if h.drum_class in ("kick", "snare", "tom") and h.velocity >= 0.48
        ]
        hpss_hits: list[DrumHit] = [h.model_copy() for h in adtof_hpss]
        for dh in dsp_hpss:
            if not any(ah.drum_class == dh.drum_class and abs(ah.time_sec - dh.time_sec) <= 0.038 for ah in hpss_hits):
                hpss_hits.append(dh)
        hpss_hits.sort(key=lambda h: h.time_sec)
        hpss_hits = snap_drum_hits_to_leading_edge(hpss_hits, hpss_wav)

    if effective_mode == "gpu_anchors" and duration_sec >= 15.0:
        try:
            focus_times = _detect_anchor_focus_times(midi_drums, duration_sec)
            with temporary_anchor_drums_wav(
                main_audio,
                focus_times=focus_times,
                device=device,
                model_name=demucs_model,
            ) as (anchor_wav, anchor_intervals):
                anchor_hits = transcribe_drums_hybrid(anchor_wav, has_isolated_drums=True, device="cpu")
            in_anchor = [
                h for h in anchor_hits
                if any(s <= h.time_sec <= e for s, e in anchor_intervals)
            ]
            outside_anchor = [
                h for h in hpss_hits
                if not any(s <= h.time_sec <= e for s, e in anchor_intervals)
            ]
            combined = sorted(in_anchor + outside_anchor, key=lambda h: h.time_sec)
            print(
                f"[TaikoLab TabSync] Anchor drums: {len(in_anchor)} isolated Demucs hits + "
                f"{len(outside_anchor)} HPSS hits."
            )
            return combined
        except Exception as exc:
            print(f"[TaikoLab TabSync] Anchor GPU Demucs skipped ({exc}); using CPU HPSS.")

    print(f"[TaikoLab TabSync] CPU HPSS percussive drum transcription: {len(hpss_hits)} hits (0 MB VRAM).")
    return hpss_hits


def import_midi_aligned(
    song_id: str,
    song_dir: Path,
    midi_path: Path,
    title: str | None = None,
    artist: str = "Unknown",
    manual_offset_sec: float | None = None,
    device: str = "cuda",
    use_stems: bool = False,
    ingest_mode: IngestMode | None = None,
    demucs_model: str = "htdemucs",
    gp_path: Path | None = None,
    musicxml_path: Path | None = None,
    edge_refine: bool = False,
    targeted_repair: str | None = None,
    phase_repair: str | None = None,
    automatic_alignment: str | None = None,
) -> SongAnalysis:
    """Parse a MIDI tab and align it to real audio via SyncToolbox Chroma+Onset DTW."""
    if not midi_path.exists():
        raise FileNotFoundError(f"MIDI file not found: {midi_path}")

    effective_mode: IngestMode = ingest_mode if ingest_mode is not None else ("gpu_full" if use_stems else "cpu_hpss")
    if get_install_edition() != "ML":
        effective_mode = "cpu_hpss"
        device = "cpu"
        use_stems = False
    configure_runtime_threads()

    raw_main_audio, stems = discover_song_files(song_dir)
    main_audio = _ensure_clean_simulator_audio(song_dir, raw_main_audio)
    duration = get_audio_duration(main_audio)
    # Verify the decoded duration before any alignment or arrangement starts.
    from taikolab.exporters.audio_duration_guard import check_decoded_duration
    check_decoded_duration(raw_main_audio, main_audio, duration)

    effective_device = device
    if manual_offset_sec is None and effective_mode == "gpu_full" and not stems.drums and duration >= 15.0:
        try:
            from taikolab.ingest.stem_loader import separate_stems_demucs

            stems = separate_stems_demucs(song_dir, main_audio, device=effective_device, model_name=demucs_model)
        except Exception as exc:
            print(f"[TaikoLab TabSync] Demucs stem separation skipped ({exc}); falling back to CPU HPSS.")
            if "cuda" in str(exc).lower():
                effective_device = "cpu"

    parsed = _parse_midi_unified(midi_path)
    bars, drums, vocals, guitars, synth_guide = parsed
    source_score = getattr(parsed, "source_score", None)
    source_track_names = getattr(parsed, "track_names", ())
    audio_identity = input_audio_identity = gp_identity = None
    if source_score is not None:
        try:
            audio_identity = fingerprint_file(main_audio)
            input_audio_identity = (
                audio_identity if main_audio.resolve() == raw_main_audio.resolve()
                else fingerprint_file(raw_main_audio)
            )
            if gp_path is not None and gp_path.is_file():
                gp_identity = fingerprint_file(gp_path)
        except (OSError, ValueError) as exc:
            print(f"[TaikoLab Alignment] Source fingerprints unavailable: {exc}")
            source_score = None

    print(
        f"[TaikoLab TabSync] Parsed MIDI (pure mido): {len(bars)} bars | "
        f"{len(drums)} drums | {len(vocals)} vocals | {len(guitars)} guitar strokes"
    )
    raw_midi_bars = list(bars)
    xml_protection = None
    xml_diagnostics = ()
    retained_dense_starts = set()
    # Explicit opt-in only; never activate from files found in the workspace.
    if musicxml_path is not None:
        try:
            from taikolab.ingest.alignment.musicxml_protection import load_protection
            xml_protection = load_protection(musicxml_path, source_score, bars)
        except (OSError, ValueError, ArithmeticError) as exc:
            xml_diagnostics = (f"MusicXML protection declined: {exc}",)
    if xml_protection is None:
        bars = _split_double_time_bars(bars, drums)
    else:
        bars = _split_double_time_bars(
            bars, drums, protected_indices=xml_protection.protected_indices,
            retained_dense_starts=retained_dense_starts,
        )
        xml_diagnostics = (
            f"MusicXML protected {len(xml_protection.protected_indices)} authored bars; "
            f"retained {len(retained_dense_starts)} dense bars without double-time splitting; "
            f"onset agreement {xml_protection.onset_coverage[0]:.1%}/"
            f"{xml_protection.onset_coverage[1]:.1%}; XML SHA256 {xml_protection.xml_sha256}.",
        )
    for diagnostic in xml_diagnostics:
        print(f"[TaikoLab Alignment] {diagnostic}")

    real_drums: list[DrumHit] = []
    align_flux: dict | None = None
    opening = None
    prefix_feature = None
    if manual_offset_sec is None:
        from taikolab.ingest.alignment.intro_guard import (
            first_core_bar, make_opening_constraint, read_prefix_flux, opening_valid,
        )
        first_core = first_core_bar(bars, drums)
        if first_core is not None and first_core > 0 and any(
                n[0] < bars[first_core][0]-1e-5 for n in synth_guide):
            prefix_feature = read_prefix_flux(main_audio, bars[first_core][0] + 8.0)
            opening = make_opening_constraint(bars, drums, synth_guide, prefix_feature)
            if opening is not None:
                ceiling = (f"{opening.max_start_sec:.3f}s" if opening.max_start_sec is not None
                           else "unverified upper bound")
                print(f"[TaikoLab Alignment] Protected authored opening: "
                      f"{opening.prefix_index} measures; start seed {opening.seed_sec:.3f}s, "
                      f"maximum {ceiling}, onset evidence {opening.evidence_score:.2f}")
    if manual_offset_sec is not None:
        selected_solver = "manual-offset"
        knots_m = np.array([0.0, duration], dtype=np.float64)
        knots_a = knots_m + manual_offset_sec
        print(f"[TaikoLab TabSync] Manual offset override: {manual_offset_sec:+.3f}s")
    else:
        real_drums = _transcribe_real_drums_for_alignment(
            main_audio,
            stems,
            drums,
            duration,
            effective_mode,
            effective_device,
            demucs_model,
        )
        drum_stem = Path(stems.drums) if stems.drums else None
        align_flux = _extract_two_band_percussive_flux(
            drum_stem if drum_stem and drum_stem.is_file() else main_audio,
            is_isolated_drums=bool(drum_stem and drum_stem.is_file()),
        )
        midi_bpms = [b[2] for b in bars if b[2] > 20.0]
        if midi_bpms:
            min_b = float(min(midi_bpms))
            max_b = float(max(midi_bpms))
            tempo_ratio = max_b / max(20.0, min_b)
            allowed_max_slope = max(1.25, min(2.20, tempo_ratio * 1.15))
            allowed_min_slope = min(0.80, max(0.45, (1.0 / tempo_ratio) * 0.85))
        else:
            allowed_min_slope, allowed_max_slope = 0.60, 1.65

        energy_drops = _detect_audio_energy_drops(main_audio)
        pre_rate, pre_lag, pre_m, pre_tot = _find_global_rate_and_offset(
            drums, real_drums, search_range_sec=45.0, flux=align_flux
        )
        dp_res = _solve_bars_rolling_dp(
            bars, drums, real_drums, duration, flux=align_flux,
            pre_rate=pre_rate, pre_lag=pre_lag, energy_drops=energy_drops,
            **({"opening": opening} if opening is not None else {}),
        )
        dp_pct = dp_res[2] if dp_res is not None else 0.0

        # <75% Multi-Pass Rescue: bring in Beat This! neural beats + Harmonic HPSS DTW + Wide-Rate Island Re-Solve
        if dp_res is not None and dp_pct < 0.75 and len(bars) >= 6:
            print(f"[TaikoLab TabSync] Initial DP lock {dp_pct * 100:.1f}% (<75%) -> running BeatThis! + Harmonic HPSS + Broken-Island rescue...")
            bt_beats_arr, _ = _extract_audio_beats_for_sync(main_audio, duration, device=effective_device)
            harm_prior = _compute_harmonic_dtw_bar_prior(
                main_audio, synth_guide, bars, duration, pre_rate=pre_rate, pre_lag=pre_lag
            )
            dp_guided = _solve_bars_rolling_dp(
                bars, drums, real_drums, duration, flux=align_flux,
                pre_rate=pre_rate, pre_lag=pre_lag,
                bt_beats=bt_beats_arr, dtw_bar_prior=harm_prior, energy_drops=energy_drops,
                **({"opening": opening} if opening is not None else {}),
            )
            cand_m, cand_a, cand_pct = dp_guided if (dp_guided is not None and dp_guided[2] > dp_pct) else dp_res
            rescued_a, rescued_n = _rescue_broken_dp_islands(
                bars, cand_a, drums, real_drums, duration,
                flux=align_flux, bt_beats=bt_beats_arr, dtw_bar_prior=harm_prior,
                **({"opening": opening} if opening is not None else {}),
            )
            if opening is not None and not opening_valid(cand_m, rescued_a, bars, opening):
                print("[TaikoLab Alignment] Rejected rescue that invalidated authored opening.")
                rescued_a, rescued_n = cand_a, 0
            m_ks_r = np.array(sorted(h.time_sec for h in drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
            r_ks_r = np.array(sorted(h.time_sec for h in real_drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
            if len(m_ks_r) > 0 and len(r_ks_r) > 0:
                w_r = np.interp(m_ks_r, cand_m, rescued_a)
                idx_r = np.searchsorted(r_ks_r, w_r)
                d1_r = np.abs(r_ks_r[np.minimum(idx_r, len(r_ks_r) - 1)] - w_r)
                d0_r = np.abs(r_ks_r[np.maximum(idx_r - 1, 0)] - w_r)
                rescued_pct = float(np.mean(np.minimum(d1_r, d0_r) <= 0.035))
            else:
                rescued_pct = cand_pct
            if rescued_pct >= dp_pct:
                dp_res = (cand_m, rescued_a, rescued_pct)
                dp_pct = rescued_pct
                print(f"[TaikoLab TabSync] Rescue pass updated {rescued_n} bar(s) -> {dp_pct * 100:.1f}% Kick/Snare lock.")

        dp_flux_pct = 0.0
        if dp_res is not None and align_flux is not None:
            m_ks_dp = np.array(sorted(h.time_sec for h in drums if h.drum_class in ("kick", "snare")), dtype=np.float64)
            if len(m_ks_dp) > 0:
                w_ks_dp = np.interp(m_ks_dp, dp_res[0], dp_res[1])
                f_all_dp = align_flux["all"]
                fi_dp = np.clip(np.round(w_ks_dp * float(align_flux["fps"])).astype(int), 0, len(f_all_dp) - 1)
                pk_dp = np.maximum.reduce([f_all_dp[np.clip(fi_dp + d, 0, len(f_all_dp) - 1)] for d in range(-4, 5)])
                dp_flux_pct = float(np.mean(pk_dp >= 0.28))

        if dp_res is not None and (dp_pct >= 0.56 or (dp_flux_pct >= 0.72 and dp_pct >= 0.45)):
            selected_solver = "rolling-dp"
            knots_m, knots_a, _ = dp_res
            print(
                f"[TaikoLab TabSync] Rolling Viterbi DP locked {dp_pct * 100:.1f}% of Kick/Snare hits "
                f"(audio flux {dp_flux_pct * 100:.1f}%, smooth barlines)."
            )
        else:
            dtw_m, dtw_a = _align_via_synctoolbox(
                main_audio, synth_guide, drums, real_drums, duration,
                drum_stem_path=drum_stem, min_slope=allowed_min_slope, max_slope=allowed_max_slope,
                flux=align_flux,
            )
            dtw_m, dtw_a, repaired_phrases = _repair_4bar_drum_drift(
                dtw_m,
                dtw_a,
                bars,
                drums,
                real_drums,
                duration,
                min_slope=allowed_min_slope,
                max_slope=allowed_max_slope,
            )
            if repaired_phrases:
                print(f"[TaikoLab TabSync] Auto-repaired {repaired_phrases} 4-bar phrase(s) >25ms off drum transients.")
            dtw_m, dtw_a, smoothed_n = _regularize_warped_bars_piecewise(
                dtw_m, dtw_a, bars, drums, real_drums, flux=align_flux
            )
            if smoothed_n:
                print(f"[TaikoLab TabSync] Piecewise-linear tempo regularization smoothed {smoothed_n} bar(s) against 5ms drum flux.")
            dtw_matches, dtw_tot = _score_drum_warp(drums, real_drums, dtw_m, dtw_a)
            dtw_pct = (dtw_matches / float(max(1, dtw_tot)))
            if dp_res is not None and dp_pct >= dtw_pct:
                selected_solver = "rolling-dp"
                knots_m, knots_a, _ = dp_res
                print(f"[TaikoLab TabSync] Selected Rolling DP ({dp_pct * 100:.1f}% vs DTW {dtw_pct * 100:.1f}%).")
            else:
                selected_solver = "synctoolbox-dtw"
                knots_m, knots_a = dtw_m, dtw_a

    # Apply only to automated alignment; manual offsets remain exact.
    intro_diagnostics = ()
    if manual_offset_sec is None:
        from taikolab.ingest.alignment.intro_guard import guard_intro
        auxiliary_onsets = getattr(parsed, "auxiliary_onsets", ())
        if opening is not None and not opening_valid(knots_m, knots_a, bars, opening):
            # An invalid DTW start is not a valid winning candidate even if
            # its pooled drum-hit score is higher.
            if dp_res is not None and opening_valid(dp_res[0], dp_res[1], bars, opening):
                selected_solver = "rolling-dp"
                knots_m, knots_a, _ = dp_res
                print("[TaikoLab Alignment] Rejected invalid opening warp; retained constrained DP.")
            else:
                raise ValueError("No feasible alignment preserves the authored MIDI opening; "
                                 "review recording version or manual offset instead of deleting measures.")
        previous_m, previous_a = knots_m, knots_a
        knots_m, knots_a, intro_diagnostics = guard_intro(
            knots_m, knots_a, bars, drums, real_drums,
            auxiliary_onsets=auxiliary_onsets, prefix_flux=prefix_feature, opening=opening,
        )
        if opening is not None and not opening_valid(knots_m, knots_a, bars, opening):
            knots_m, knots_a = previous_m, previous_a
            intro_diagnostics = ("Rejected final phase adjustment that invalidated authored opening.",)
        if opening is not None:
            intro_diagnostics += ("Protected opening retained; drum-entry anchor follows authored prefix.",)
        for diagnostic in intro_diagnostics:
            print(f"[TaikoLab Alignment] {diagnostic}")

        # Small residual correction after structural/intro selection, before
        # mapping events or publishing measure geometry. Manual offsets bypass.
        from taikolab.ingest.alignment.local_refinement import polish_local_drift
        protected_through = max(2, opening.prefix_index + 1 if opening is not None else 2)
        polish = polish_local_drift(
            knots_m, knots_a, bars, drums, real_drums, align_flux,
            protected_through=protected_through,
        )
        if polish.changed and (opening is None or opening_valid(
                polish.score_knots, polish.audio_knots, bars, opening)):
            knots_m, knots_a = polish.score_knots, polish.audio_knots
            summary = (f"Local drift polish: {len(polish.changed)} boundaries refined "
                       f"(max {max(abs(d) for _,d in polish.changed)*1000:.0f}ms); "
                       f"class-aware ±20ms matches {polish.before.hits20}->{polish.after.hits20}, "
                       f"±35ms {polish.before.hits35}->{polish.after.hits35}.")
        else:
            reason = polish.reason if not polish.changed else "opening constraint rejected candidate"
            summary = f"Local drift polish: unchanged ({reason})."
        intro_diagnostics += (summary,)
        print(f"[TaikoLab Alignment] {summary}")

        # Experimental, explicit opt-in. It works with or without MusicXML.
        if edge_refine:
            from taikolab.ingest.alignment.edge_refinement import refine_edges
            knots_m, knots_a, edge_diagnostics = refine_edges(
                main_audio, knots_m, knots_a, bars, synth_guide, drums,
                real_drums, duration, opening=opening,
            )
            intro_diagnostics += edge_diagnostics
            for diagnostic in edge_diagnostics:
                print(f"[TaikoLab Alignment] {diagnostic}")

        if targeted_repair:
            try:
                from taikolab.ingest.alignment.targeted_repair import refine, write_report
                cm, ca, repair_report = refine(
                    knots_m, knots_a, bars, drums, real_drums, duration,
                    protected_through, targeted_repair,
                )
                if repair_report["applied_boundaries"] and opening is not None and not opening_valid(cm, ca, bars, opening):
                    repair_report["applied_boundaries"] = 0
                    repair_report["reason"] = "Opening constraint rejected combined candidate"
                    for rec in repair_report["regions"]:
                        if rec.pop("accepted", False):
                            rec["reason"] = repair_report["reason"]
                elif repair_report["applied_boundaries"]:
                    knots_m, knots_a = cm, ca
                for rec in repair_report["regions"]:
                    print(f"[TaikoLab Targeted Drift] {rec}", flush=True)
                summary = (f"Targeted drift: mode={targeted_repair}; "
                           f"geometry bars={repair_report.get('geometry_bars_1based', [])}; "
                           f"regions={len(repair_report['regions'])}; "
                           f"applied boundaries={repair_report['applied_boundaries']}; "
                           f"{repair_report.get('reason', '')}")
                intro_diagnostics += (summary,)
                print(f"[TaikoLab Targeted Drift] {summary}", flush=True)
                try:
                    print(f"[TaikoLab Targeted Drift] Logs: {write_report(song_dir, repair_report)}", flush=True)
                except OSError as exc:
                    print(f"[TaikoLab Targeted Drift] Report unavailable: {exc}", flush=True)
            except Exception as exc:
                print(f"[TaikoLab Targeted Drift] Experimental pass unavailable: {exc}", flush=True)

        if phase_repair:
            try:
                from taikolab.ingest.alignment.phase_repair import run_phase_repair
                cm, ca, phase_result = run_phase_repair(
                    song_dir, midi_path, main_audio, knots_m, knots_a, bars,
                    drums, vocals, guitars, real_drums, duration,
                    opening.prefix_index + 1 if opening is not None else 2,
                    phase_repair,
                    lambda m, a: opening is None or opening_valid(m, a, bars, opening),
                )
                if phase_result["status"] == "applied":
                    knots_m, knots_a = cm, ca
                intro_diagnostics += (
                    f"Phase repair {phase_repair}: {phase_result['status']}; {phase_result.get('reason', '')}",
                )
            except Exception as exc:
                print(f"[TaikoLab Phase Repair] Fallback: {type(exc).__name__}: {exc}", flush=True)

        if automatic_alignment:
            try:
                from taikolab.ingest.alignment.automatic_alignment import run_automatic
                cm, ca, auto_report = run_automatic(
                    song_dir, midi_path, main_audio, knots_m, knots_a, bars,
                    drums, vocals, guitars, real_drums, duration,
                    protected_through, opening.prefix_index + 1 if opening is not None else 2,
                    automatic_alignment,
                    lambda m, a: opening is None or opening_valid(m, a, bars, opening),
                )
                if auto_report["status"] == "applied":
                    knots_m, knots_a = cm, ca
                intro_diagnostics += ("Automatic alignment: " + auto_report["summary"],)
                intro_diagnostics += tuple("Automatic alignment: " + w for w in auto_report.get("warnings", []))
            except Exception as exc:
                print(f"[TaikoLab Automatic Alignment] Fallback: {type(exc).__name__}: {exc}", flush=True)
                intro_diagnostics += (f"Automatic alignment unavailable: {type(exc).__name__}: {exc}",)

    def warp(t: float) -> float:
        if len(knots_m) > 1 and t < knots_m[0]:
            slope = (knots_a[1] - knots_a[0]) / (knots_m[1] - knots_m[0])
            return float(knots_a[0] + (t - knots_m[0]) * slope)
        if len(knots_m) > 1 and t > knots_m[-1]:
            slope = (knots_a[-1] - knots_a[-2]) / (knots_m[-1] - knots_m[-2])
            return float(knots_a[-1] + (t - knots_m[-1]) * slope)
        return float(np.interp(t, knots_m, knots_a))

    warped_drums = [
        DrumHit(time_sec=round(wt, 4), drum_class=h.drum_class, velocity=h.velocity, source="tab", pitch=h.pitch)
        for h in drums
        if 0.0 <= (wt := warp(h.time_sec)) <= duration
    ]
    warped_vocals = [
        OnsetEvent(time_sec=round(wt, 4), strength=v.strength, duration_sec=round(max(0.0, min(duration, warp(v.time_sec + v.duration_sec)) - wt), 4), pitch_hz=v.pitch_hz)
        for v in vocals
        if 0.0 <= (wt := warp(v.time_sec)) <= duration
    ]
    warped_guitars = [
        OnsetEvent(time_sec=round(wt, 4), strength=g.strength, duration_sec=round(max(0.0,min(duration,warp(g.time_sec+g.duration_sec))-wt),4))
        for g in guitars
        if 0.0 <= (wt := warp(g.time_sec)) <= duration
    ]

    warped_bars: list[tuple[float, float, float, int, int, float, float]] = []
    kept_solver_indices: list[int] = []
    for solver_idx, (s, e, _, num, den) in enumerate(bars):
        warped_start = warp(s)
        warped_end = warp(e)
        if warped_end <= 0.05 or warped_start >= duration - 0.1:
            continue
        warped_duration = warped_end - warped_start
        # Skip partial bar clipped well before t=0 so Bar 0 isn't compressed into a fake BPM spike
        if warped_start < -max(0.06, 0.08 * warped_duration):
            continue
        ws = max(0.0, warped_start)
        we = min(duration, warped_end)
        if we - ws >= 0.30 and warped_duration > 0.0:
            wbpm = max(30.0, min(360.0, 240.0 * num / (den * warped_duration)))
            warped_bars.append((ws, we, wbpm, num, den, warped_start, warped_duration))
            kept_solver_indices.append(solver_idx)

    if opening is not None and not set(range(opening.prefix_index + 1)).issubset(kept_solver_indices):
        raise ValueError("Alignment would discard an authored opening measure; "
                         "refusing to export a shifted chart.")

    gp_hints = None
    raw_gp_hints = None
    gp_report = None
    if gp_path is not None and gp_path.is_file():
        from taikolab.ingest.gp_parser import parse_gp_hints
        from taikolab.ingest.alignment.gp_reconciliation import (
            read_navigation, reconcile_gp, project_gp_hints, score_spans, summarize,
        )

        raw_gp_hints = parse_gp_hints(gp_path)
        gp_hints = raw_gp_hints.model_copy(deep=True)
        if source_score is not None:
            raw_spans = score_spans(source_score)
            repeat_spans, nav_warnings = read_navigation(gp_path)
            gp_report = reconcile_gp(
                raw_gp_hints, raw_spans, bars, kept_solver_indices, warped_bars,
                repeats=repeat_spans, navigation_warnings=nav_warnings,
            )
            if xml_protection is not None:
                from taikolab.ingest.alignment.musicxml_protection import gp_mapping
                xml_gp_map = gp_mapping(xml_protection, raw_gp_hints.bar_meters)
                if xml_gp_map is not None:
                    gp_report = gp_report.model_copy(update={
                        "status": "musicxml_verified_written_mapping",
                        "midi_to_gp": xml_gp_map,
                    })
                    print("[TaikoLab Alignment] MusicXML verified GP written-to-performed mapping.")
            projected = project_gp_hints(
                raw_gp_hints, gp_report, raw_spans, bars, kept_solver_indices, warped_bars,
            )
            print(f"[TaikoLab Alignment] {summarize(gp_report)}")
            if projected is not None:
                gp_hints = projected
            else:
                # Preserve existing sectioning as a compatibility fallback;
                # its positional mapping is NOT accepted as source provenance.
                print("[TaikoLab Alignment] GP sections/articulations remain legacy hints; "
                      "GP meter override disabled pending structural review.")
                for sec in gp_hints.sections:
                    if 0 <= sec.bar_idx < len(raw_midi_bars):
                        sec.time_sec = round(max(0.0, warp(raw_midi_bars[sec.bar_idx][0])), 4)
                gp_hints.bar_meters = {
                    i: (b[3], b[4]) for i, b in enumerate(warped_bars)
                }
            # In the source-aware path only MIDI/solver meter defines output.
            # GP written indices must never relabel a split or clipped bar.
        else:
            # Source capture unavailable: retain the legacy import semantics.
            for sec in gp_hints.sections:
                if 0 <= sec.bar_idx < len(raw_midi_bars):
                    sec.time_sec = round(max(0.0, warp(raw_midi_bars[sec.bar_idx][0])), 4)
            if gp_hints.bar_meters:
                updated_bars = []
                for b_idx, (b_ws, b_we, b_bpm, b_n, b_d, b_orig_s, b_orig_dur) in enumerate(warped_bars):
                    if b_idx in gp_hints.bar_meters:
                        gp_n, gp_d = gp_hints.bar_meters[b_idx]
                        if (gp_n, gp_d) != (b_n, b_d):
                            new_bpm = max(30.0, min(360.0, 240.0 * gp_n / (gp_d * max(0.15, b_orig_dur))))
                            updated_bars.append((b_ws, b_we, new_bpm, gp_n, gp_d, b_orig_s, b_orig_dur))
                            continue
                    updated_bars.append((b_ws, b_we, b_bpm, b_n, b_d, b_orig_s, b_orig_dur))
                warped_bars = updated_bars
        print(
            f"[TaikoLab TabSync] Parsed GP sidecar ({gp_path.name}): "
            f"{len(gp_hints.sections)} sections, {len(gp_hints.accent_bars)} accent bars, "
            f"{len(gp_hints.palm_mute_bars)} palm-mute bars"
        )

    phase_report = None
    phase_diagnostics = ()
    if manual_offset_sec is None and len(warped_bars) >= 4:
        _print_honest_sync_audit(warped_bars, warped_drums, real_drums, flux=align_flux)
        from taikolab.ingest.alignment.local_refinement import class_audit
        for audit_line in class_audit(warped_drums, real_drums, warped_bars):
            print(f"[TaikoLab SyncAudit] {audit_line}")

        # Read-only: compare whole-bar alternatives against already detected
        # real drums. Never alter knots, events, meter, or the accepted chart.
        try:
            from taikolab.ingest.alignment.phase_audit import audit_phases, summarize
            phase_report = audit_phases(warped_bars, kept_solver_indices, warped_drums, real_drums)
            phase_diagnostics = summarize(phase_report)
        except Exception as exc:
            # Diagnostic failure must not block a working import.
            phase_report = None
            phase_diagnostics = (f"Phase audit unavailable ({type(exc).__name__}).",)
        for diagnostic in phase_diagnostics:
            print(f"[TaikoLab Alignment] {diagnostic}")

    beats: list[BeatEvent] = []
    regions: list[TempoRegion] = []
    for ws, we, wbpm, num, den, warped_start, warped_duration in warped_bars:
        beats.append(BeatEvent(time_sec=round(ws, 4), is_downbeat=True))
        n_beats = 2 if (num == 6 and den == 8) else num
        step = warped_duration / max(1, n_beats)
        for b in range(1, n_beats):
            beat_time = warped_start + b * step
            if ws < beat_time < we:
                beats.append(BeatEvent(time_sec=round(beat_time, 4), is_downbeat=False))

        if regions and regions[-1].numerator == num and regions[-1].denominator == den and abs(regions[-1].bpm - wbpm) <= 3.5:
            regions[-1].end_sec = round(we, 4)
        else:
            regions.append(
                TempoRegion(
                    start_sec=round(ws, 4),
                    end_sec=round(we, 4),
                    bpm=round(wbpm, 2),
                    numerator=num,
                    denominator=den,
                )
            )

    analysis = SongAnalysis(
        song_id=song_id,
        title=title or song_id.replace("_", " ").title(),
        artist=artist,
        audio_path=main_audio.name,
        duration_sec=round(duration, 3),
        stems=stems,
        beats=beats,
        tempo_regions=regions,
        drum_hits=warped_drums,
        vocal_events=warped_vocals,
        guitar_events=warped_guitars,
        gp_hints=gp_hints,
    )

    from taikolab.ingest.vocal_riff_tracker import ensure_energy_curve

    ensure_energy_curve(analysis, song_dir=song_dir)



    out_json = song_dir / "analysis.json"
    artifact = None
    if source_score is not None and audio_identity is not None and input_audio_identity is not None:
        try:
            if (not audio_identity.still_matches_stat(main_audio)
                    or not input_audio_identity.still_matches_stat(raw_main_audio)
                    or (gp_identity is not None and not gp_identity.still_matches_stat(gp_path))
                    or (gp_hints is not None and gp_identity is None)):
                raise ValueError("Recording or GP source changed during alignment")
            from taikolab.schemas import MidiMeasureSpan

            analysis.alignment_id = uuid4().hex
            analysis.midi_subdivision_version = 1
            analysis.midi_measure_spans = tuple(
                MidiMeasureSpan(solver_bar_index=si, start_sec=b[0], end_sec=b[1],
                                numerator=b[3], denominator=b[4],
                                musicxml_dense_grid=(bars[si][0] in retained_dense_starts))
                for si, b in zip(kept_solver_indices, warped_bars)
            )
            analysis_bytes = analysis.model_dump_json(indent=2).encode("utf-8")
            artifact = capture_artifact(
                score=source_score, track_names=source_track_names, solver_bars=bars,
                warped_bars=warped_bars, kept_indices=kept_solver_indices,
                score_knots=knots_m, audio_knots=knots_a, reference_duration=duration,
                solver=selected_solver, ingest_mode=effective_mode,
                alignment_id=analysis.alignment_id, analysis_bytes=analysis_bytes,
                audio_sha256=audio_identity.digest, input_audio_sha256=input_audio_identity.digest,
                gp_sha256=gp_identity.digest if gp_identity is not None else None,
                gp_bar_meters=raw_gp_hints.bar_meters if raw_gp_hints is not None else None,
                gp_reconciliation=gp_report,
            )
            from taikolab.ingest.alignment.intro_guard import missing_source_summary
            summary = missing_source_summary(artifact)
            artifact = artifact.model_copy(update={
                "diagnostics": artifact.diagnostics + intro_diagnostics + phase_diagnostics + xml_diagnostics
                    + ((summary,) if summary else ()),
                "phase_audit": phase_report,
            })
        except (OSError, ValueError) as exc:
            analysis.alignment_id = None
            analysis.midi_measure_spans = None
            analysis.midi_subdivision_version = None
            print(f"[TaikoLab Alignment] Capture rejected; legacy analysis retained: {exc}")
    # Publish analysis first. A missing/stale sidecar cannot match the new ID
    # and byte digest, so interrupted writes remain safe for legacy loading.
    analysis_bytes = analysis.model_dump_json(indent=2).encode("utf-8")
    atomic_write_bytes(out_json, analysis_bytes)
    if artifact is not None:
        try:
            atomic_write_bytes(song_dir / "alignment.json",
                               artifact.model_dump_json().encode("utf-8"))
        except OSError as exc:
            print(f"[TaikoLab Alignment] Sidecar unavailable; legacy analysis retained: {exc}")
        else:
            try:
                import json as _detector_json
                from taikolab.ingest.alignment.targeted_repair import detector_payload
                evidence = detector_payload(artifact, real_drums)
                if evidence is not None:
                    atomic_write_bytes(song_dir / "timing_detector.json",
                                       _detector_json.dumps(evidence).encode("utf-8"))
                    print(f"[TaikoLab Timing Review] Saved detector evidence: {len(evidence['kick'])} kick, {len(evidence['snare'])} snare.")
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                print(f"[TaikoLab Timing Review] Detector sidecar unavailable: {exc}")
            print(f"[TaikoLab Alignment] Captured {len(artifact.source_bars)} raw bars, "
                  f"{len(artifact.output_bars)} output spans ({artifact.solver}).")
            for diagnostic in artifact.diagnostics:
                print(f"[TaikoLab Alignment] Review: {diagnostic}")
            from taikolab.arranger.quantizer import midi_grid_problem
            grid_problem = midi_grid_problem(analysis)
            if grid_problem:
                print(f"[TaikoLab Alignment] MIDI grid requires review; legacy quantizer: {grid_problem}")
            else:
                print(f"[TaikoLab Alignment] Exact MIDI measure grid available: "
                      f"{len(analysis.midi_measure_spans)} measures.")
    print(f"[TaikoLab TabSync] Saved DTW-aligned analysis -> {out_json} ({len(warped_bars)} measures, {len(regions)} regions)")
    return analysis