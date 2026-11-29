"""Hybrid Drum Transcription: ADTOF-pytorch + 3-Band DSP fusion."""

from __future__ import annotations

import inspect
import tempfile
from pathlib import Path

import pretty_midi

from taikolab.ingest.drum_dsp import extract_dsp_drum_hits
from taikolab.ingest.stem_loader import ensure_wav_path
from taikolab.schemas import DrumClass, DrumHit

# Standard General MIDI drum pitch mapping used by ADTOF
_GM_DRUM_MAP: dict[int, DrumClass] = {
    35: "kick",
    36: "kick",
    37: "snare",
    38: "snare",
    39: "snare",
    40: "snare",
    42: "hihat",
    44: "hihat",
    46: "hihat",
    41: "tom",
    43: "tom",
    45: "tom",
    47: "tom",
    48: "tom",
    50: "tom",
    49: "crash",
    52: "crash",
    55: "crash",
    57: "crash",
    51: "ride",
    53: "ride",
    59: "ride",
}


def run_adtof_transcription(drums_path: Path, device: str = "cpu") -> list[DrumHit]:
    """Run ADTOF-pytorch on a drum stem or mix and return DrumHit events."""
    import torch
    from adtof_pytorch import transcribe_to_midi

    chosen_device = device if (device == "cuda" and torch.cuda.is_available()) else "cpu"

    with ensure_wav_path(drums_path) as wav_path:
        with tempfile.NamedTemporaryFile(suffix=".mid", delete=False) as tmp_mid:
            mid_path = Path(tmp_mid.name)
        try:
            sig = inspect.signature(transcribe_to_midi)
            kwargs: dict = {}
            if "device" in sig.parameters:
                kwargs["device"] = chosen_device
            try:
                transcribe_to_midi(str(wav_path), str(mid_path), **kwargs)
            except RuntimeError as exc:
                if chosen_device == "cuda" and "cuda" in str(exc).lower() and "device" in sig.parameters:
                    print(f"[TaikoLab ADTOF] CUDA error ({exc}); retrying on CPU...")
                    kwargs["device"] = "cpu"
                    transcribe_to_midi(str(wav_path), str(mid_path), **kwargs)
                else:
                    raise
            pm = pretty_midi.PrettyMIDI(str(mid_path))
        finally:
            mid_path.unlink(missing_ok=True)

    hits: list[DrumHit] = []
    for inst in pm.instruments:
        for note in inst.notes:
            d_cls = _GM_DRUM_MAP.get(int(note.pitch), "unknown")
            vel = max(0.1, min(1.0, float(note.velocity) / 127.0))
            hits.append(
                DrumHit(
                    time_sec=round(float(note.start), 4),
                    drum_class=d_cls,
                    velocity=round(vel, 3),
                    source="adtof",
                    pitch=int(note.pitch),
                )
            )
    hits.sort(key=lambda h: h.time_sec)
    return hits


def transcribe_drums_hybrid(
    drums_path: Path,
    has_isolated_drums: bool = True,
    device: str = "cuda",
) -> list[DrumHit]:
    """Combine ADTOF classifications with 3-band DSP transients to fix missed double-kicks/slams."""
    adtof_hits = run_adtof_transcription(drums_path, device=device)

    # Only run raw DSP peak rescue on clean drum stems (avoids guitar bleed false positives)
    if not has_isolated_drums:
        return adtof_hits

    dsp_hits = extract_dsp_drum_hits(drums_path)
    merged: list[DrumHit] = [h.model_copy() for h in adtof_hits]

    # Rescue missed DSP kicks/snares/toms/crashes on isolated drum stems (including softer fills)
    for dh in dsp_hits:
        if dh.velocity < 0.36:
            continue
        matched = False
        for ah in merged:
            if ah.drum_class == dh.drum_class and abs(ah.time_sec - dh.time_sec) <= 0.038:
                ah.velocity = round(max(ah.velocity, dh.velocity), 3)
                ah.source = "hybrid"
                matched = True
                break
        if not matched and dh.drum_class in ("kick", "snare", "tom", "crash"):
            min_rescue_vel = 0.52 if dh.drum_class == "crash" else 0.40
            if dh.velocity >= min_rescue_vel:
                merged.append(dh)

    merged.sort(key=lambda h: h.time_sec)
    return snap_drum_hits_to_leading_edge(merged, drums_path)

def snap_drum_hits_to_leading_edge(
    hits: list[DrumHit],
    audio_path: Path,
    max_pull_sec: float = 0.032,
) -> list[DrumHit]:
    """Pull ADTOF/DSP peak timestamps back to the sharp leading-edge waveform attack."""
    if not hits or not audio_path.is_file():
        return hits
    try:
        import numpy as np
        from taikolab.ingest.stem_loader import load_mono_audio

        y, sr = load_mono_audio(audio_path, target_sr=22050)
        if len(y) < int(sr * 0.25):
            return hits

        hop = 110  # ~5ms per frame
        win = 220  # 10ms overlapping window bridges 60-90Hz kick half-cycles
        abs_y = np.abs(y)
        n_frames = max(1, len(abs_y) // hop)
        half_w = win // 2
        env = np.array(
            [float(np.max(abs_y[max(0, i * hop - half_w) : min(len(abs_y), i * hop + half_w)])) for i in range(n_frames)],
            dtype=np.float32,
        )
        if len(env) < 4:
            return hits

        out: list[DrumHit] = []
        max_pull_frames = max(1, int(round(max_pull_sec * sr / hop)))
        for h in hits:
            if h.drum_class not in ("kick", "snare", "tom", "crash"):
                out.append(h)
                continue
            center_f = int(round(h.time_sec * sr / hop))
            lo_f = max(0, center_f - max_pull_frames - 1)
            hi_f = min(len(env) - 1, center_f + 2)
            if hi_f <= lo_f:
                out.append(h)
                continue

            seg = env[lo_f : hi_f + 1]
            pk_rel = int(np.argmax(seg))
            pk_val = float(seg[pk_rel])
            if pk_val <= 1e-5:
                out.append(h)
                continue

            pre_seg = seg[: max(1, pk_rel)]
            floor_val = float(np.min(pre_seg))
            thresh = floor_val + 0.12 * max(0.0, pk_val - floor_val)

            # Find earliest point in leading ramp where envelope stays above threshold
            attack_rel = pk_rel
            for r in range(pk_rel, -1, -1):
                if float(seg[r]) >= thresh:
                    attack_rel = r
                else:
                    break

            t_attack = ((lo_f + attack_rel) * hop) / float(sr)
            pull = h.time_sec - t_attack
            if 0.004 <= pull <= max_pull_sec:
                h = h.model_copy(update={"time_sec": round(max(0.0, t_attack), 4)})
            out.append(h)

        out.sort(key=lambda item: item.time_sec)
        return out
    except Exception:
        return hits
