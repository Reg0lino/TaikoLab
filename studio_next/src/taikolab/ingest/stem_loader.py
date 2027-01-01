"""Audio and existing stem discovery, safe WAV loading, and CPU HPSS."""

from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import numpy as np
import soundfile as sf

from taikolab.schemas import StemPaths

AUDIO_EXTS = (".wav", ".ogg", ".flac", ".mp3")


def configure_runtime_threads(max_threads: int | None = None) -> int:
    """Cap CPU threads so ADTOF/HPSS/SyncToolbox keep Windows UI & audio responsive."""
    import torch

    if max_threads is None:
        cores = os.cpu_count() or 4
        max_threads = min(6, max(2, cores // 2))
    torch.set_num_threads(max_threads)
    return max_threads


def discover_song_files(song_dir: Path) -> tuple[Path, StemPaths]:
    """Locate main mix audio and existing supplied stems inside a song workspace."""
    if not song_dir.exists():
        raise FileNotFoundError(f"Song directory does not exist: {song_dir}")

    audio_files = sorted(
        [p for p in song_dir.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS]
    )
    stems_sub = song_dir / "stems"
    if stems_sub.exists():
        audio_files.extend(
            sorted(p for p in stems_sub.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS)
        )
    if not audio_files:
        raise FileNotFoundError(
            f"No audio files (.wav/.ogg/.flac/.mp3) found in {song_dir}. "
            "Drop your audio or FL Studio stems there first."
        )

    stems = StemPaths()
    non_stem_candidates: list[Path] = []

    for p in audio_files:
        low = p.stem.lower()
        if "drum" in low and stems.drums is None:
            stems.drums = str(p)
        elif "vocal" in low and stems.vocals is None:
            stems.vocals = str(p)
        elif "bass" in low and stems.bass is None:
            stems.bass = str(p)
        elif any(k in low for k in ("instrument", "guitar", "other", "music")) and stems.instruments is None:
            stems.instruments = str(p)
        else:
            non_stem_candidates.append(p)

    main_audio: Path | None = None
    for preferred_name in ("audio", "mix", "full", "song"):
        for cand in non_stem_candidates:
            if cand.stem.lower() == preferred_name:
                main_audio = cand
                break
        if main_audio:
            break

    if main_audio is None and non_stem_candidates:
        priority = {".ogg": 0, ".wav": 1, ".flac": 2, ".mp3": 3}
        non_stem_candidates.sort(key=lambda p: priority.get(p.suffix.lower(), 9))
        main_audio = non_stem_candidates[0]

    if main_audio is None:
        main_audio = build_mix_from_stems(song_dir, stems)

    return main_audio, stems


def load_mono_audio(path: Path, target_sr: int | None = None) -> tuple[np.ndarray, int]:
    """Load any supported audio file as mono float32 without requiring external ffmpeg."""
    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    mono = np.mean(data, axis=1).astype(np.float32)
    if target_sr is not None and sr != target_sr:
        import librosa

        mono = librosa.resample(mono, orig_sr=sr, target_sr=target_sr).astype(np.float32)
        sr = target_sr
    return mono, sr


def get_audio_duration(path: Path) -> float:
    info = sf.info(str(path))
    return float(info.duration)


def build_mix_from_stems(song_dir: Path, stems: StemPaths) -> Path:
    """Sum available FL Studio stems into audio_mix.wav so OpenTaiko has one WAVE file."""
    stem_list = [Path(p) for p in (stems.drums, stems.vocals, stems.bass, stems.instruments) if p]
    if not stem_list:
        raise FileNotFoundError(f"Cannot build mix: no stems found in {song_dir}")

    mix_data = None
    mix_sr = 44100
    for sp in stem_list:
        audio, sr = sf.read(str(sp), dtype="float32", always_2d=True)
        if mix_data is None:
            mix_data = audio
            mix_sr = sr
        else:
            if len(audio) > len(mix_data):
                pad = np.zeros((len(audio) - len(mix_data), mix_data.shape[1]), dtype=np.float32)
                mix_data = np.vstack([mix_data, pad])
            mix_data[: len(audio)] += audio[:, : mix_data.shape[1]]

    peak = float(np.max(np.abs(mix_data))) if mix_data is not None else 1.0
    if peak > 0.98:
        mix_data = mix_data * (0.95 / peak)

    out_path = song_dir / "audio_mix.wav"
    sf.write(str(out_path), mix_data, mix_sr, subtype="PCM_16")
    return out_path


@contextmanager
def ensure_wav_path(audio_path: Path) -> Iterator[Path]:
    """Yield a readable PCM WAV path (converting .mp3/.ogg temporarily if needed)."""
    if audio_path.suffix.lower() == ".wav":
        yield audio_path
        return

    data, sr = sf.read(str(audio_path), dtype="float32", always_2d=True)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        sf.write(str(tmp_path), data, sr, subtype="PCM_16")
        yield tmp_path
    finally:
        tmp_path.unlink(missing_ok=True)


@contextmanager
def temporary_hpss_split_wavs(audio_path: Path, margin: float = 2.2) -> Iterator[tuple[Path, Path]]:
    """Create temporary CPU HPSS (percussive_wav, harmonic_wav) outside song_dir (0 MB VRAM)."""
    import librosa

    configure_runtime_threads()
    y, sr = load_mono_audio(audio_path, target_sr=44100)
    if len(y) > sr * 0.25 and float(np.max(np.abs(y))) > 1e-5:
        y_harm, y_perc = librosa.effects.hpss(y, margin=margin)
    else:
        y_harm, y_perc = y, y

    def _norm(arr: np.ndarray) -> np.ndarray:
        pk = float(np.max(np.abs(arr))) if len(arr) else 0.0
        return (arr * (0.95 / pk) if pk > 0.98 else arr).astype(np.float32)

    with (
        tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_p,
        tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp_h,
    ):
        p_path = Path(tmp_p.name)
        h_path = Path(tmp_h.name)
    try:
        sf.write(str(p_path), _norm(y_perc), sr, subtype="PCM_16")
        sf.write(str(h_path), _norm(y_harm), sr, subtype="PCM_16")
        yield p_path, h_path
    finally:
        p_path.unlink(missing_ok=True)
        h_path.unlink(missing_ok=True)


@contextmanager
def temporary_hpss_percussive_wav(audio_path: Path, margin: float = 2.2) -> Iterator[Path]:
    """Create a temporary CPU HPSS percussive WAV outside song_dir (0 MB VRAM)."""
    import librosa

    configure_runtime_threads()
    y, sr = load_mono_audio(audio_path, target_sr=44100)
    if len(y) > sr * 0.25 and float(np.max(np.abs(y))) > 1e-5:
        _, y_perc = librosa.effects.hpss(y, margin=margin)
    else:
        y_perc = y
    peak = float(np.max(np.abs(y_perc))) if len(y_perc) else 0.0
    if peak > 0.98:
        y_perc = y_perc * (0.95 / peak)

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        sf.write(str(tmp_path), y_perc.astype(np.float32), sr, subtype="PCM_16")
        yield tmp_path
    finally:
        tmp_path.unlink(missing_ok=True)
