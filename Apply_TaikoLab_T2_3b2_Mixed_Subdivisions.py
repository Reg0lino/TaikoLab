"""T2.3b2: MIDI-supported mixed subdivisions. Run from TaikoLab root.
Usage: python Apply_TaikoLab_T2_3b2_Mixed_Subdivisions.py [--dry-run]
No dependencies, network, song workspace writes or Git operations.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

EDITS = {'src/taikolab/schemas.py': [('    midi_measure_spans: tuple[MidiMeasureSpan, ...] | None = None\n', '    midi_measure_spans: tuple[MidiMeasureSpan, ...] | None = None\n    # Opt in on fresh imports; preserve saved chart slot identities.\n    midi_subdivision_version: Literal[1] | None = None\n')], 'src/taikolab/ingest/tab_sync.py': [('            analysis.alignment_id = uuid4().hex\n', '            analysis.alignment_id = uuid4().hex\n            analysis.midi_subdivision_version = 1\n'), ('            analysis.midi_measure_spans = None\n', '            analysis.midi_measure_spans = None\n            analysis.midi_subdivision_version = None\n')], 'src/taikolab/arranger/quantizer.py': [('    grid_size: int\n\n\ndef choose_grid_size', '    grid_size: int\n    midi_triplet_evidence: bool = False\n\n\ndef choose_grid_size'), ('    _detect_triplet_grids(base, analysis)\n    warped =', '    straight_grids = [slot.grid_size for slot in base]\n    _detect_triplet_grids(base, analysis)\n    if analysis.midi_subdivision_version == 1:\n        from taikolab.arranger.midi_subdivisions import apply_midi_subdivisions\n        apply_midi_subdivisions(base, analysis, straight_grids)\n    warped ='), ('def _apply_section_shifts_to_slots(\n    slots: list[MeasureSlot],\n    overrides: SongOverrides | None,\n) -> list[MeasureSlot]:\n    if not slots or not overrides:\n        return slots\n    if not any(abs(sec.offset_shift_ms) > 0.01 for sec in overrides.sections):\n        return slots\n\n    shifts = []\n    for slot in slots:\n        mid = 0.5 * (slot.start_sec + slot.end_sec)\n        sec = _active_section_at(mid, overrides)\n        shifts.append((sec.offset_shift_ms / 1000.0) if sec and abs(sec.offset_shift_ms) > 0.01 else 0.0)\n\n    barlines = [max(0.0, slots[0].start_sec + shifts[0])]\n    for i in range(1, len(slots)):\n        shift = shifts[i] if abs(shifts[i]) > 0.01 else shifts[i - 1]\n        barlines.append(max(barlines[-1] + 0.12, slots[i].start_sec + shift))\n    barlines.append(max(barlines[-1] + 0.12, slots[-1].end_sec + shifts[-1]))\n\n    out: list[MeasureSlot] = []\n    for i, slot in enumerate(slots):\n        start = barlines[i]\n        end = barlines[i + 1]\n        dur = max(0.12, end - start)\n        bpm = max(25.0, min(480.0, 240.0 * slot.numerator / (slot.denominator * dur)))\n        out.append(\n            MeasureSlot(\n                measure_idx=slot.measure_idx,\n                start_sec=start,\n                end_sec=end,\n                bpm=bpm,\n                numerator=slot.numerator,\n                denominator=slot.denominator,\n                grid_size=slot.grid_size,\n            )\n        )\n    return out\n', 'def _apply_section_shifts_to_slots(\n    slots: list[MeasureSlot],\n    overrides: SongOverrides | None,\n) -> list[MeasureSlot]:\n    if not slots or not overrides:\n        return slots\n    if not any(abs(sec.offset_shift_ms) > 0.01 for sec in overrides.sections):\n        return slots\n\n    shifts = []\n    for slot in slots:\n        mid = 0.5 * (slot.start_sec + slot.end_sec)\n        sec = _active_section_at(mid, overrides)\n        shifts.append((sec.offset_shift_ms / 1000.0) if sec and abs(sec.offset_shift_ms) > 0.01 else 0.0)\n\n    barlines = [max(0.0, slots[0].start_sec + shifts[0])]\n    for i in range(1, len(slots)):\n        shift = shifts[i] if abs(shifts[i]) > 0.01 else shifts[i - 1]\n        barlines.append(max(barlines[-1] + 0.12, slots[i].start_sec + shift))\n    barlines.append(max(barlines[-1] + 0.12, slots[-1].end_sec + shifts[-1]))\n\n    out: list[MeasureSlot] = []\n    for i, slot in enumerate(slots):\n        start = barlines[i]\n        end = barlines[i + 1]\n        dur = max(0.12, end - start)\n        bpm = max(25.0, min(480.0, 240.0 * slot.numerator / (slot.denominator * dur)))\n        out.append(\n            MeasureSlot(\n                measure_idx=slot.measure_idx,\n                start_sec=start,\n                end_sec=end,\n                bpm=bpm,\n                numerator=slot.numerator,\n                denominator=slot.denominator,\n                grid_size=slot.grid_size,\n                midi_triplet_evidence=slot.midi_triplet_evidence,\n            )\n        )\n    return out\n'), ('def _apply_barline_times_to_slots(\n    slots: list[MeasureSlot],\n    overrides: SongOverrides | None,\n) -> list[MeasureSlot]:\n    if not slots or not overrides or len(overrides.barline_times) < 2:\n        return slots\n    times = overrides.barline_times\n    if len(times) != len(slots) + 1:\n        if not (overrides.trim_end_sec is not None and len(times) <= len(slots) + 1):\n            return slots\n    limit = len(times) - 1\n    for i in range(limit):\n        if times[i + 1] - times[i] < 0.12:\n            return slots\n    out: list[MeasureSlot] = []\n    for i, slot in enumerate(slots):\n        if i >= limit:\n            out.append(slot)\n            continue\n        start = float(times[i])\n        end = float(times[i + 1])\n        dur = end - start\n        bpm = max(25.0, min(480.0, 240.0 * slot.numerator / (slot.denominator * dur)))\n        out.append(\n            MeasureSlot(\n                measure_idx=slot.measure_idx,\n                start_sec=start,\n                end_sec=end,\n                bpm=bpm,\n                numerator=slot.numerator,\n                denominator=slot.denominator,\n                grid_size=slot.grid_size,\n            )\n        )\n    return out\n', 'def _apply_barline_times_to_slots(\n    slots: list[MeasureSlot],\n    overrides: SongOverrides | None,\n) -> list[MeasureSlot]:\n    if not slots or not overrides or len(overrides.barline_times) < 2:\n        return slots\n    times = overrides.barline_times\n    if len(times) != len(slots) + 1:\n        if not (overrides.trim_end_sec is not None and len(times) <= len(slots) + 1):\n            return slots\n    limit = len(times) - 1\n    for i in range(limit):\n        if times[i + 1] - times[i] < 0.12:\n            return slots\n    out: list[MeasureSlot] = []\n    for i, slot in enumerate(slots):\n        if i >= limit:\n            out.append(slot)\n            continue\n        start = float(times[i])\n        end = float(times[i + 1])\n        dur = end - start\n        bpm = max(25.0, min(480.0, 240.0 * slot.numerator / (slot.denominator * dur)))\n        out.append(\n            MeasureSlot(\n                measure_idx=slot.measure_idx,\n                start_sec=start,\n                end_sec=end,\n                bpm=bpm,\n                numerator=slot.numerator,\n                denominator=slot.denominator,\n                grid_size=slot.grid_size,\n                midi_triplet_evidence=slot.midi_triplet_evidence,\n            )\n        )\n    return out\n')], 'src/taikolab/arranger/difficulty.py': [('    measures = apply_groove_triples(measures, drum_cands, plans, effective_rule_diff)\n', '    protected_fills = {i for i, slot in enumerate(source_slots) if slot.midi_triplet_evidence}\n    if protected_fills:\n        measures = apply_groove_triples(measures, drum_cands, plans, effective_rule_diff,\n                                        protected_bars=protected_fills)\n    else:\n        measures = apply_groove_triples(measures, drum_cands, plans, effective_rule_diff)\n')], 'src/taikolab/arranger/groove_triples.py': [('    difficulty: DifficultyLevel,\n) -> list[ChartMeasure]:\n    """Inject Hori-playtested', '    difficulty: DifficultyLevel,\n    *,\n    protected_bars: set[int] | None = None,\n) -> list[ChartMeasure]:\n    """Inject Hori-playtested'), ('    phrase_touched: set[int] = set()\n\n    # 1. Multi-bar', '    # Authored MIDI fills are not synthetic groove-pattern targets.\n    phrase_touched: set[int] = set(protected_bars or ())\n\n    # 1. Multi-bar'), ('        if (plans[i].groove_triple_style in ("full_phrases", "hybrid", "universal"))\n', '        if i not in phrase_touched\n        and (plans[i].groove_triple_style in ("full_phrases", "hybrid", "universal"))\n')]}
NEW = {'src/taikolab/arranger/midi_subdivisions.py': '"""Beat-relative MIDI subdivision evidence, independent of tempo and meter changes."""\nfrom bisect import bisect_left\nfrom math import lcm\n\n\ndef mixed_midi_grid(slot, straight_grid: int, times: list[float]) -> int | None:\n    """Return a grid preserving both straight and ternary timings, or no change.\n\n    Require two distinct, well-supported ternary positions, not two voices in\n    one chord. Compare in quarter-note units, including the finer binary\n    lattice so fast straight fills cannot masquerade as triplets.\n    """\n    duration = slot.end_sec - slot.start_sec\n    quarters = slot.numerator * 4 / slot.denominator\n    if duration <= 0 or quarters <= 0:\n        return None\n    # Six subdivisions per quarter: includes eighth and sixteenth triplets.\n    ternary = quarters * 6\n    binary = quarters * 8\n    if not ternary.is_integer() or not binary.is_integer():\n        return None\n    ternary, binary = int(ternary), int(binary)\n    if min(ternary, binary, straight_grid) < 1:\n        return None\n\n    def error(relative, grid):\n        return abs(relative - round(relative * grid) / grid) * quarters\n\n    triplet_positions = set()\n    fine_binary_positions = set()\n    for time in times:\n        relative = (time - slot.start_sec) / duration\n        if not 0 <= relative < 1:\n            continue\n        tri_error = error(relative, ternary)\n        straight_error = error(relative, straight_grid)\n        binary_error = error(relative, binary)\n        competing_error = min(straight_error, binary_error)\n        if (tri_error <= .022 and competing_error >= .026\n                and tri_error <= .45 * competing_error):\n            pos = round(relative * ternary)\n            if 0 < pos < ternary:\n                triplet_positions.add(pos)\n        if (binary_error <= .018 and straight_error >= .035\n                and tri_error >= .026):\n            fine_binary_positions.add(round(relative * binary))\n\n    if len(triplet_positions) < 2:\n        return None\n    # Retain baseline straight precision; optionally retain evidenced 32nds.\n    grid = lcm(straight_grid, ternary)\n    if fine_binary_positions:\n        grid = lcm(grid, binary)\n    return grid if grid <= 192 else None\n\n\ndef apply_midi_subdivisions(slots, analysis, straight_grids):\n    """Only authored, already aligned MIDI drums vote; audio noise does not."""\n    times = sorted(h.time_sec for h in analysis.drum_hits\n                   if h.source == "tab" and h.drum_class != "unknown")\n    for slot, straight in zip(slots, straight_grids):\n        left = bisect_left(times, slot.start_sec)\n        right = bisect_left(times, slot.end_sec, lo=left)\n        grid = mixed_midi_grid(slot, straight, times[left:right])\n        if grid is not None:\n            slot.grid_size = grid\n            slot.midi_triplet_evidence = True\n', 'tests/test_midi_subdivisions.py': 'import pytest\n\nfrom taikolab.arranger.quantizer import (\n    MeasureSlot, build_base_and_warped_slots, time_to_measure_slot,\n    slots_to_empty_measures,\n)\nfrom taikolab.arranger.midi_subdivisions import mixed_midi_grid\nfrom taikolab.schemas import BeatEvent, DrumHit, MidiMeasureSpan, SongAnalysis, TempoRegion\n\n\ndef analysis_for(positions, bpm=205, meter=(4, 4), version=1, source="tab"):\n    num, den = meter\n    duration = 240 * num / (den * bpm)\n    return SongAnalysis(\n        song_id="synthetic", title="Synthetic", audio_path="test.wav", duration_sec=duration,\n        alignment_id="synthetic", midi_subdivision_version=version,\n        midi_measure_spans=(MidiMeasureSpan(solver_bar_index=0, start_sec=0,\n                            end_sec=duration, numerator=num, denominator=den),),\n        beats=[BeatEvent(time_sec=0, is_downbeat=True)],\n        tempo_regions=[TempoRegion(start_sec=0, end_sec=duration, bpm=bpm,\n                                   numerator=num, denominator=den)],\n        drum_hits=[DrumHit(time_sec=p*duration, drum_class="snare", source=source)\n                   for p in positions],\n    )\n\n\n@pytest.mark.parametrize("bpm", [135, 205, 260, 300])\n@pytest.mark.parametrize("positions", [\n    [0, 1/12, 2/12, 3/12, 1/2, 3/4],\n    [0, 1/16, 2/16, 3/16, 1/2, 3/4, 10/12, 11/12],\n    [i/12 for i in range(12)],\n])\ndef test_triplets_preserve_authored_locations_and_44_meter(bpm, positions):\n    a = analysis_for(positions, bpm)\n    base, warped = build_base_and_warped_slots(a)\n    s = warped[0]\n    assert len(base) == len(warped) == 1\n    assert (s.numerator, s.denominator, s.grid_size) == (4, 4, 48)\n    assert s.midi_triplet_evidence\n    assert s.start_sec == 0 and s.end_sec == a.duration_sec\n    assert s.bpm == pytest.approx(bpm)\n    assert len(slots_to_empty_measures(warped)[0].notes) == 48\n    for hit in a.drum_hits:\n        idx, pos = time_to_measure_slot(hit.time_sec, warped)\n        assert idx == 0\n        assert pos / s.grid_size * s.end_sec == pytest.approx(hit.time_sec)\n\n\ndef test_mixed_32nd_and_sixteenth_triplet():\n    a = analysis_for([0, 1/32, 3/32, 1/24, 5/24, 1/2])\n    _, slots = build_base_and_warped_slots(a)\n    assert slots[0].grid_size == 96\n    for hit in a.drum_hits:\n        _, p = time_to_measure_slot(hit.time_sec, slots)\n        assert p/96*slots[0].end_sec == pytest.approx(hit.time_sec)\n\n\n@pytest.mark.parametrize("meter,straight,ternary,expected", [\n    ((3, 4), 12, 18, 36), ((5, 4), 20, 30, 60),\n    ((6, 8), 12, 18, 36), ((9, 8), 18, 27, 54),\n])\ndef test_odd_and_compound_meters(meter, straight, ternary, expected):\n    slot = MeasureSlot(0, 0, 1, 180, *meter, straight)\n    assert mixed_midi_grid(slot, straight, [0, 1/ternary, 2/ternary]) == expected\n\n\ndef test_straight_32nds_and_single_chord_do_not_vote_triplets():\n    slot = MeasureSlot(0, 0, 1, 240, 4, 4, 16)\n    assert mixed_midi_grid(slot, 16, [i/32 for i in range(32)]) is None\n    assert mixed_midi_grid(slot, 16, [0, 1/12, 1/12 + .0001, 1/4]) is None\n\n\n@pytest.mark.parametrize("version,source", [(None, "tab"), (1, "adtof")])\ndef test_legacy_and_audio_only_keep_existing_fast_grid(version, source):\n    a = analysis_for([0, 1/12, 2/12, 3/12], version=version, source=source)\n    _, slots = build_base_and_warped_slots(a)\n    assert slots[0].grid_size == 16\n    assert not slots[0].midi_triplet_evidence\n'}
TODO_NOTE = '\n- [ ] T2.3b2: MIDI-supported mixed subdivisions; beat-relative evidence in fresh MIDI imports, require distinct ternary positions, retain compatible straight/ternary grids without meter or barline changes. Real-song validation: Anthem Part Two, straight and triplet fills.\n'

def normalized(data):
    return data.decode("utf-8-sig").replace("\r\n", "\n")

def encode_like(text, old):
    if old and b"\r\n" in old:
        text = text.replace("\n", "\r\n")
    return (b"\xef\xbb\xbf" if old and old.startswith(b"\xef\xbb\xbf") else b"") + text.encode("utf-8")

def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix="."+path.name+".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    root = Path.cwd()
    if not (root/"src/taikolab/arranger/quantizer.py").is_file():
        raise SystemExit("Run from TaikoLab root.")
    plan = {}
    for name, pairs in EDITS.items():
        path = root/name
        previous = path.read_bytes()
        updated = normalized(previous)
        for before, after in pairs:
            if updated.count(after) == 1:
                continue
            if updated.count(before) != 1:
                raise SystemExit(f"Unexpected source at {name}: {before[:80]!r}. Nothing written.")
            updated = updated.replace(before, after, 1)
        if updated != normalized(previous):
            plan[path] = (previous, encode_like(updated, previous))
    for name, contents in NEW.items():
        path = root/name
        if path.exists():
            if normalized(path.read_bytes()) != contents:
                raise SystemExit(f"Refusing to overwrite different existing {name}. Nothing written.")
        else:
            plan[path] = (None, contents.encode("utf-8"))
    todo = root/"TODO.md"
    if todo.is_file():
        previous = todo.read_bytes()
        before = normalized(previous)
        if "T2.3b2: MIDI-supported mixed subdivisions" not in before:
            plan[todo] = (previous, encode_like(before.rstrip()+"\n"+TODO_NOTE, previous))
    for path, (_, data) in plan.items():
        if path.suffix == ".py":
            compile(normalized(data), str(path), "exec")
    if not plan:
        print("T2.3b2 already applied.")
        return
    print(f"Validated {len(plan)} file(s). No requirements or existing song files changed.")
    if args.dry_run:
        return
    backup = root/".taikolab_patch_backup"/("T2_3b2-mixed-subdivisions-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    manifest = {}
    for path, (old, new) in plan.items():
        rel = path.relative_to(root)
        if old is not None:
            target = backup/"original"/rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(old)
        manifest[rel.as_posix()] = {"before": None if old is None else sha256(old).hexdigest(),
                                  "after": sha256(new).hexdigest()}
    backup.mkdir(parents=True, exist_ok=True)
    (backup/"manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    changed = []
    try:
        for path, (old,new) in plan.items():
            current = path.read_bytes() if path.exists() else None
            if current != old:
                raise RuntimeError(f"{path} changed during update")
            atomic(path, new)
            changed.append(path)
    except BaseException:
        for path in reversed(changed):
            old, new = plan[path]
            if path.exists() and path.read_bytes() == new:
                if old is None:
                    path.unlink()
                else:
                    atomic(path, old)
        raise
    print(f"T2.3b2 applied. Backup: {backup.relative_to(root)}")
    print("Run focused tests, then full pytest. Rebuild one regression song only when ready.")

if __name__ == "__main__":
    main()
