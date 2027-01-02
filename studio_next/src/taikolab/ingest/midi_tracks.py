"""Read-only local MIDI inventory. No timing analysis or chart mutation."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path

MAX_MIDI_BYTES = 64 * 1024 * 1024


def classify_track(name, channel, programs):
    """Instrument label and GM program hints; preserve independent track IDs."""
    import re
    text = re.sub(r"[^a-z0-9]+", " ", str(name).casefold()).strip()
    roles = {
        "percussion": r"\b(shaker|tambourine|claps?|cowbell|triangle|cabasa|maracas?|turntables?|scratch|sfx|percussion|hand percussion|aux percussion)\b",
        "drums": r"\b(drums?|drumkit|drum set|drum kit|kick|snare|cymbals?|hi hat|toms?)\b",
        "vocals": r"\b(vocals?|vox|voices?|choir|singing|singer|backing voc|lead voc|lyrics?)\b",
        "bass": r"\b(bass guitar|electric bass|acoustic bass|bass|upright bass|double bass|slap bass)\b",
        "keys": r"\b(synths?|synthesizers?|synthesisers?|keyboards?|keys|pianos?|organ|rhodes|moog|clavinet|electric piano|wurlitzer|harpsichord|celesta)\b",
        "guitar": r"\b(guitars?|gtr|gtar|talk box|talkbox|distorted guitar|acoustic gtr|electric gtr)\b",
    }
    if channel == 9:
        explicit_aux=r"\b(shaker|tambourine|claps?|cowbell|triangle|cabasa|maracas?|turntables?|scratch|sfx|hand percussion|aux percussion)\b"
        if re.search(explicit_aux,text):return "percussion"
        if re.search(roles["drums"],text):return "drums"
        return "percussion" if re.search(roles["percussion"],text) else "drums"
    # Prefer the instrument description at the end of Songsterr's pipe-delimited
    # label; musician names/model names may also contain instrument words.
    parts = [re.sub(r"[^a-z0-9]+"," ",p.casefold()).strip() for p in str(name).split("|")]
    for part in reversed(parts):
        for role, pattern in roles.items():
            if re.search(pattern,part):
                return role
    if programs:
        if all(32 <= p <= 39 for p in programs):return "bass"
        if all(24 <= p <= 31 for p in programs):return "guitar"
        if all(52 <= p <= 54 for p in programs):return "vocals"
        if all(1 <= p <= 7 or 16 <= p <= 23 or 80 <= p <= 103 for p in programs):return "keys"
    return "other"


def inventory(mid, sha256):
    # Program state is per track/channel for this inventory, not shared across
    # tracks: preserve even ambiguous files rather than merge by guessed role.
    rows = []
    for index, track in enumerate(mid.tracks):
        name = str(track.name or "").strip()
        by_channel = {}
        current_program = {}
        for msg in track:
            if msg.type == "program_change":
                current_program[msg.channel] = int(msg.program)
            elif msg.type == "note_on" and msg.velocity > 0:
                ch = msg.channel
                row = by_channel.setdefault(ch, {"note_count": 0, "programs": set()})
                row["note_count"] += 1
                if ch in current_program:
                    row["programs"].add(current_program[ch])
        for ch, row in sorted(by_channel.items()):
            programs = sorted(row["programs"])
            role = classify_track(name, ch, programs)
            rows.append({
                "id": f"t{index}:ch{ch}",
                "track_index": index, "channel": ch + 1,
                "name": name or f"Track {index + 1}",
                "role": role,
                "programs": programs,
                "note_count": row["note_count"],
            })
    return {
        "sha256": sha256, "midi_type": mid.type,
        "ticks_per_beat": mid.ticks_per_beat,
        "track_count": len(mid.tracks), "tracks": rows,
        "note_count": sum(row["note_count"] for row in rows),
        "warnings": ["Format 2 has independent track timelines; scan only."] if mid.type == 2 else [],
    }


def apply_role_overrides(summary, overrides, expected_sha256):
    """Reclassify verified track/channel identities without altering the MIDI."""
    if not overrides:
        return summary
    from taikolab.source_intent import SourceRole
    from typing import get_args
    if summary["sha256"] != expected_sha256:
        raise ValueError("Instrument assignments belong to another MIDI fingerprint. Reset or rescan assignments.")
    roles = set(get_args(SourceRole))
    ids = [row["id"] for row in summary["tracks"]]
    if len(set(ids)) != len(ids) or not set(overrides) <= set(ids):
        raise ValueError("Instrument assignments contain unavailable or ambiguous track IDs.")
    if any(role not in roles for role in overrides.values()):
        raise ValueError("Unknown instrument assignment.")
    return {**summary, "tracks": [
        {**row, "detected_role": row["role"], "role": overrides[row["id"]]}
        if row["id"] in overrides else row for row in summary["tracks"]
    ]}


def scan_midi(path):
    import mido
    path = Path(path)
    if path.suffix.lower() not in (".mid", ".midi") or not path.is_file():
        raise ValueError("Select an existing .mid or .midi file.")
    with path.open("rb") as stream:
        data = stream.read(MAX_MIDI_BYTES + 1)
    if len(data) > MAX_MIDI_BYTES:
        raise ValueError("MIDI exceeds the 64 MB scan limit.")
    mid = mido.MidiFile(file=io.BytesIO(data))
    return inventory(mid, hashlib.sha256(data).hexdigest())
