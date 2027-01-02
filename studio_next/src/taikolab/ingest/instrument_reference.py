"""Project individual MIDI tracks onto the captured, aligned audio timeline."""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict, deque
from fractions import Fraction
import hashlib
import io
import json
import math
from pathlib import Path

from taikolab.ingest.midi_tracks import inventory, apply_role_overrides, MAX_MIDI_BYTES

MAX_ATTACKS = 250_000


def piecewise_warp(score, audio):
    if (len(score) != len(audio) or len(score) < 2
            or any(not math.isfinite(v) for v in (*score, *audio))
            or any(b <= a for a, b in zip(score, score[1:]))
            or any(b < a for a, b in zip(audio, audio[1:]))):
        raise ValueError("Captured alignment timing map is invalid.")
    def warp(t):
        i = max(0, min(len(score)-2, bisect_right(score, t)-1))
        return audio[i] + (t-score[i]) * (audio[i+1]-audio[i]) / (score[i+1]-score[i])
    return warp


def source_clock(tempos, ppq):
    if ppq <= 0 or not tempos:
        raise ValueError("Captured source tempo map is unavailable.")
    segments = [(int(t["tick"]), float(Fraction(str(t["elapsed_microseconds"]))),
                 int(t["microseconds_per_quarter"])) for t in tempos]
    ticks = [t[0] for t in segments]
    if ticks[0] != 0 or any(b <= a for a,b in zip(ticks,ticks[1:])) or any(t[2] <= 0 for t in segments):
        raise ValueError("Captured source tempo map is invalid.")
    def to_sec(tick):
        i = max(0, bisect_right(ticks,tick)-1)
        start, elapsed, tempo = segments[i]
        return (elapsed + (tick-start)*tempo/ppq)/1e6
    return to_sec


def build_references(mid, sidecar, digest, duration, *, role_overrides=None, expected_sha256=None):
    if mid.type == 2:
        raise ValueError("Independent MIDI track timelines (format 2) are unsupported.")
    if digest != sidecar.get("midi_sha256"):
        raise ValueError("Staged MIDI does not match captured alignment.")
    if mid.ticks_per_beat != sidecar.get("ticks_per_quarter"):
        raise ValueError("MIDI tick resolution differs from captured alignment.")
    summary = apply_role_overrides(inventory(mid, digest), role_overrides, expected_sha256)
    if summary["note_count"] > MAX_ATTACKS:
        raise ValueError("Too many MIDI attacks for the reference viewer.")
    warp = piecewise_warp(sidecar["score_knots_sec"],sidecar["audio_knots_sec"])
    to_sec = source_clock(sidecar["source_tempos"],mid.ticks_per_beat)
    rows = {row["id"]: {**row,"events":[]} for row in summary["tracks"]}
    for i, track in enumerate(mid.tracks):
        tick = 0
        pending = defaultdict(deque)
        attacks = defaultdict(dict)
        for msg in track:
            tick += msg.time
            if msg.type not in ("note_on","note_off"):
                continue
            key = (msg.channel,msg.note)
            if msg.type == "note_on" and msg.velocity > 0:
                start = warp(to_sec(tick))
                # Store onset even if a matching note-off is missing: no fabricated duration.
                event = {"time_sec":round(start,5),"duration_sec":0.0,"velocity":msg.velocity,"pitch":msg.note}
                pending[key].append(event)
                if 0 <= start <= duration:
                    attacks[msg.channel].setdefault(tick,[]).append(event)
            elif pending[key]:
                event = pending[key].popleft()
                end = min(duration,warp(to_sec(tick)))
                event["duration_sec"] = round(max(0,end-event["time_sec"]),5)
        for channel, groups in attacks.items():
            row = rows[f"t{i}:ch{channel}"]
            if row["role"] in ("drums","percussion"):
                row["events"] = [dict(event,duration_sec=0.0) for group in groups.values() for event in group]
            else:
                # Simultaneous pitches form one visual attack. Retain pitch/count metadata.
                row["events"] = [
                    {"time_sec": group[0]["time_sec"],"duration_sec":max(e["duration_sec"] for e in group),
                     "velocity":max(e["velocity"] for e in group),"pitch":group[0]["pitch"],
                     "chord_size":len(group)}
                    for group in groups.values()
                ]
    return {"status":"aligned","tracks":list(rows.values()),"sha256":digest}


def load_references(folder, *, role_overrides=None, expected_sha256=None):
    folder = Path(folder)
    alignment = folder/"alignment.json"
    midi = next((folder/n for n in ("input.mid","input.midi") if (folder/n).is_file()),None)
    if not alignment.is_file() or midi is None:
        raise ValueError("No captured alignment and staged MIDI. Full rebuild required for individual references.")
    analysis = json.loads((folder/"analysis.json").read_text(encoding="utf-8"))
    sidecar = json.loads(alignment.read_text(encoding="utf-8"))
    if not analysis.get("alignment_id") or analysis["alignment_id"] != sidecar.get("alignment_id"):
        raise ValueError("Captured alignment does not belong to this analysis. Full rebuild required.")
    duration = float(analysis["duration_sec"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid analysis duration.")
    with midi.open("rb") as stream:
        data = stream.read(MAX_MIDI_BYTES+1)
    if len(data) > MAX_MIDI_BYTES:
        raise ValueError("Staged MIDI exceeds scan limit.")
    digest = hashlib.sha256(data).hexdigest()
    if digest != sidecar.get("midi_sha256"):
        raise ValueError("Staged MIDI does not match captured alignment.")
    import mido
    mid = mido.MidiFile(file=io.BytesIO(data))
    return build_references(mid,sidecar,digest,duration,role_overrides=role_overrides,expected_sha256=expected_sha256)
