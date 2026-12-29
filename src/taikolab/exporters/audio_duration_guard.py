"""Read-only duration probes and explicit post-chart fades."""
from __future__ import annotations

import math
import re
from pathlib import Path


def probe_audio(path: Path):
    """Metadata only; do not decode or re-encode audio just to measure it."""
    try:
        import soundfile as sf
        info=sf.info(str(path))
        if info.frames>0 and info.samplerate>0:
            return {"seconds":info.frames/info.samplerate,"frames":info.frames,
                    "sample_rate":info.samplerate,"format":info.format}
    except (ImportError,OSError,RuntimeError,ValueError):
        pass
    # PCM fallback, including lightweight installations.
    import wave
    try:
        with wave.open(str(path),"rb") as f:
            if f.getnframes()>0 and f.getframerate()>0:
                return {"seconds":f.getnframes()/f.getframerate(),"frames":f.getnframes(),
                        "sample_rate":f.getframerate(),"format":"WAV"}
    except (OSError,ValueError,EOFError,wave.Error):
        return None
    return None


def check_decoded_duration(original: Path, decoded: Path, analysis_duration=None):
    """Lossless input durations are reliable; compressed metadata can be wrong."""
    src,dst=probe_audio(original),probe_audio(decoded)
    if dst is None:
        raise ValueError(f"Decoded audio duration unavailable: {decoded.name}")
    original_text=f"{src['seconds']:.3f}s" if src else "unknown"
    analysis_text=f"{analysis_duration:.3f}s" if analysis_duration is not None else "not measured"
    print(f"[TaikoLab Audio Duration] original={original.name} {original_text}; "
          f"decoded={decoded.name} {dst['seconds']:.3f}s; analysis={analysis_text}.")
    if src and original.resolve()!=decoded.resolve():
        delta=dst["seconds"]-src["seconds"]
        if abs(delta)>.250:
            message=f"Decoded duration differs from original metadata by {delta:+.3f}s."
            if original.suffix.lower() in (".wav",".flac",".aif",".aiff"):
                raise ValueError(message+" Lossless recording check failed; verify source and cached audio.")
            print("[TaikoLab Audio Duration] WARNING: "+message+
                  " Compressed/VBR metadata can be inaccurate; verify source by ear.")
    if analysis_duration is not None and abs(dst["seconds"]-analysis_duration)>.250:
        print("[TaikoLab Audio Duration] WARNING: cached analysis duration differs from decoded audio; "
              "check the source recording and alignment.")
    return dst["seconds"]


def workspace_full_duration(folder: Path, decoded: Path, analysis_duration=None):
    """Prefer the staged original, never an arbitrary external file or stem."""
    candidates=[folder/f"audio{ext}" for ext in (".flac",".mp3",".wav",".ogg",".m4a",".aac",".aiff")]
    alternatives=[f for f in candidates if f.is_file() and f.resolve()!=decoded.resolve()]
    original=alternatives[0] if decoded.name.lower()=="audio_clean.wav" and len(alternatives)==1 else decoded
    seconds=check_decoded_duration(original,decoded,analysis_duration)
    original_available=decoded.name.lower()!="audio_clean.wav" or original.resolve()!=decoded.resolve()
    src=probe_audio(original) if original_available else None
    if not original_available:
        print("[TaikoLab Audio Duration] Staged original unavailable or ambiguous; decoded duration verified independently.")
    return {"original_name":original.name if original_available else None,"original_sec":round(src["seconds"],3) if src else None,
            "decoded_sec":round(seconds,3),"analysis_sec":analysis_duration}


def verify_export_duration(source, staged, preroll_sec):
    """Fail before publication if the actual exported recording is shortened."""
    src,dst=probe_audio(source),probe_audio(staged)
    if dst is None:
        raise ValueError("Staged simulator WAV duration unavailable; export not published.")
    # Ensure the declared last PCM frame exists, not merely a plausible header.
    import wave
    try:
        with wave.open(str(staged),"rb") as f:
            f.setpos(f.getnframes()-1)
            if len(f.readframes(1))!=f.getsampwidth()*f.getnchannels():
                raise ValueError("Staged simulator audio ends before its declared last frame.")
    except (wave.Error,EOFError):
        import soundfile as sf
        with sf.SoundFile(str(staged)) as f:
            f.seek(f.frames-1)
            if len(f.read(1))!=1:
                raise ValueError("Staged simulator audio ends before its declared last frame.")
    if src is None:
        print("[TaikoLab Audio Duration] WARNING: source duration unknown; preceding decoder check unavailable.")
        return dst["seconds"]
    expected=src["seconds"]+preroll_sec
    delta=dst["seconds"]-expected
    print(f"[TaikoLab Audio Duration] export source={src['seconds']:.3f}s; "
          f"preroll={preroll_sec:.3f}s; staged WAV={dst['seconds']:.3f}s; delta={delta:+.3f}s.")
    # For PCM/lossless source, exact duration should survive resampling/copy.
    lossless=source.suffix.lower() in (".wav",".flac",".aiff",".aif")
    if lossless and abs(delta)>.005:
        raise ValueError(f"Simulator audio duration differs by {delta:+.3f}s; previous output retained.")
    if not lossless and abs(delta)>.250:
        print("[TaikoLab Audio Duration] WARNING: compressed source metadata differs from export; verify by ear.")
    return dst["seconds"]


def generated_playback_tail(text, audio_seconds, *, label="workspace", margin=1.0):
    """Deprecated compatibility helper. Automatic padding is disabled."""
    return text, []


def post_chart_fade_window(source, cutoff_sec, requested_sec):
    """Fade starts at the musical cutoff, never before it."""
    cutoff_sec = float(cutoff_sec)
    requested_sec = float(requested_sec)
    if not math.isfinite(cutoff_sec) or cutoff_sec < 0 or not math.isfinite(requested_sec) or not 0 < requested_sec <= 30:
        raise ValueError("Invalid chart cutoff or fade duration.")
    info = probe_audio(Path(source))
    if not info:
        raise ValueError("Cannot verify source audio duration for the post-chart fade.")
    end = min(float(info["seconds"]), cutoff_sec + requested_sec)
    return end, max(0.0, end - cutoff_sec)
