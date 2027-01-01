"""Non-destructive audio rendering for chart tail trims."""

from __future__ import annotations

import hashlib
import math
import os
import tempfile
from pathlib import Path


class AudioEditError(ValueError):
    """Raised when an audio trim or fade cannot be rendered."""


def render_tail_audio(
    source_path: Path,
    trim_end_sec: float,
    fade_duration_sec: float | None = None,
    output_dir: Path | None = None,
) -> Path:
    if not math.isfinite(trim_end_sec) or trim_end_sec <= 0.0:
        raise AudioEditError("The audio cutoff must be a positive time.")
    if fade_duration_sec is not None and (
        not math.isfinite(fade_duration_sec) or fade_duration_sec <= 0.0
    ):
        raise AudioEditError("The audio fade duration must be positive.")
    if not source_path.is_file():
        raise AudioEditError(f"Audio file not found: {source_path}")

    try:
        import numpy as np
        import soundfile as sf
    except ImportError as exc:
        raise AudioEditError(
            "Audio trimming requires the optional audio dependencies. Install TaikoLab with its audio extra."
        ) from exc

    try:
        audio, sample_rate = sf.read(source_path, dtype="float32", always_2d=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise AudioEditError(f"Could not decode audio file: {source_path}") from exc
    if sample_rate <= 0 or audio.shape[0] == 0:
        raise AudioEditError(f"Audio file has no usable samples: {source_path}")

    original_frame_count = audio.shape[0]
    frame_count = min(original_frame_count, max(1, round(trim_end_sec * sample_rate)))
    audio = audio[:frame_count]
    if fade_duration_sec is not None:
        fade_frames = min(frame_count, max(1, round(fade_duration_sec * sample_rate)))
        fade = np.linspace(1.0, 0.0, fade_frames, endpoint=True, dtype=np.float32)
        audio[-fade_frames:] *= fade[:, None]
    elif frame_count == original_frame_count:
        return source_path

    try:
        stat = source_path.stat()
    except OSError as exc:
        raise AudioEditError(f"Could not inspect audio file: {source_path}") from exc

    identity = (
        f"{source_path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|"
        f"{trim_end_sec:.6f}|{fade_duration_sec!r}"
    )
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    destination_dir = output_dir or source_path.parent
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f".taikolab-edit-{digest}.wav"
    if destination.is_file():
        return destination

    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=destination_dir,
            prefix=".taikolab-audio-",
            suffix=".tmp.wav",
            delete=False,
        ) as temp_file:
            temp_path = Path(temp_file.name)
        sf.write(temp_path, audio, sample_rate, subtype="PCM_16")
        os.replace(temp_path, destination)
    except (OSError, RuntimeError, ValueError) as exc:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise AudioEditError(f"Could not write trimmed audio beside {destination_dir}.") from exc

    return destination
