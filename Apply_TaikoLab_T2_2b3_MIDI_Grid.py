"""T2.2b3: authoritative retained MIDI measure grid. Run from TaikoLab root.
Usage: python Apply_TaikoLab_T2_2b3_MIDI_Grid.py [--dry-run]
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

EDITS = {'src/taikolab/schemas.py': [('class SongAnalysis(BaseModel):', 'class MidiMeasureSpan(BaseModel):\n    """One retained MIDI solver span, in decoded audio coordinates.\n\n    This is the accepted output geometry, not an assertion that the source\n    recording or original MIDI arrangement is correct.\n    """\n    solver_bar_index: int = Field(ge=0)\n    start_sec: float = Field(ge=0.0, allow_inf_nan=False)\n    end_sec: float = Field(gt=0.0, allow_inf_nan=False)\n    numerator: int = Field(ge=1, le=32)\n    denominator: int = Field(ge=1, le=32)\n\n    @model_validator(mode="after")\n    def _validate_span(self) -> MidiMeasureSpan:\n        if self.end_sec <= self.start_sec:\n            raise ValueError("MIDI measure must have positive duration")\n        return self\n\n\nclass SongAnalysis(BaseModel):'), ('    alignment_id: str | None = None', '    alignment_id: str | None = None\n    # Exact retained MIDI output spans, published with the analysis itself.\n    # Old projects intentionally retain their pre-existing quantizer path.\n    midi_measure_spans: tuple[MidiMeasureSpan, ...] | None = None')], 'src/taikolab/arranger/quantizer.py': [('def _build_unwarped_measure_slots(\n', 'def midi_grid_problem(analysis: SongAnalysis) -> str | None:\n    """Validate the inline grid against current analysis timing and meters.\n\n    An old analysis or an edited analysis with conflicting downbeats/regions\n    must not silently reuse stale geometry. Gaps require structural review;\n    never fill one with a fictitious measure.\n    """\n    spans = analysis.midi_measure_spans\n    if not spans or not analysis.alignment_id:\n        return "no captured MIDI measure grid"\n    if any(b.solver_bar_index <= a.solver_bar_index\n           for a, b in zip(spans, spans[1:])):\n        return "unordered solver measure identities"\n    if any(abs(b.start_sec - a.end_sec) > 1e-6\n           for a, b in zip(spans, spans[1:])):\n        return "gap or overlap between retained MIDI measures"\n    if spans[-1].end_sec > analysis.duration_sec + 0.00051:\n        return "MIDI measure extends beyond decoded audio"\n    downbeats = sorted(b.time_sec for b in analysis.beats if b.is_downbeat)\n    if len(downbeats) != len(spans) or any(\n            abs(t - b.start_sec) > 0.000051 for t, b in zip(downbeats, spans)):\n        return "MIDI grid differs from analysis downbeats"\n    regions = sorted(analysis.tempo_regions, key=lambda r: r.start_sec)\n    ri = 0\n    for b in spans:\n        while ri + 1 < len(regions) and regions[ri+1].start_sec <= b.start_sec + 0.000051:\n            ri += 1\n        if not regions:\n            return "MIDI grid has no tempo regions"\n        r = regions[ri]\n        if (r.start_sec > b.start_sec + 0.000051\n                or r.end_sec < b.end_sec - 0.000051\n                or (r.numerator, r.denominator) != (b.numerator, b.denominator)):\n            return "MIDI grid differs from analysis meter regions"\n        bpm = 240.0 * b.numerator / (b.denominator * (b.end_sec-b.start_sec))\n        if not 20.0 < bpm < 500.0:\n            return "MIDI measure duration not representable at its meter"\n    return None\n\n\ndef _build_captured_midi_slots(\n    analysis: SongAnalysis, overrides: SongOverrides | None,\n) -> list[MeasureSlot]:\n    if midi_grid_problem(analysis) is not None:\n        return []\n    # Explicit user tempo anchors and custom taps retain the existing priority.\n    if overrides and (overrides.tempo_anchors or len(overrides.custom_downbeats) >= 2):\n        return []\n    slots = []\n    for i, b in enumerate(analysis.midi_measure_spans or ()):\n        duration = b.end_sec-b.start_sec\n        section = _active_section_at(b.start_sec + min(0.02, duration/2), overrides)\n        if section is not None and (section.numerator is not None or section.denominator is not None\n                                    or section.bpm is not None or section.bpm_multiplier != 1.0):\n            bpm, num, den = _resolve_meter_and_bpm(\n                b.start_sec + min(0.02, duration/2), duration, b.numerator, b.denominator, overrides,\n            )\n        else:\n            # Do not round or clamp BPM; encoded meter/BPM must reproduce\n            # the exact accepted measure duration in the TJA exporter.\n            num, den = b.numerator, b.denominator\n            bpm = 240.0 * num / (den * duration)\n        slots.append(MeasureSlot(i, b.start_sec, b.end_sec, bpm, num, den,\n                                 choose_grid_size(num, den, bpm)))\n    return slots\n\n\ndef _build_unwarped_measure_slots(\n'), ('    beats = sorted(analysis.beats, key=lambda b: b.time_sec)\n    has_explicit_anchors = bool(overrides and overrides.tempo_anchors)', '    captured_slots = _build_captured_midi_slots(analysis, overrides)\n    if captured_slots:\n        return captured_slots\n\n    beats = sorted(analysis.beats, key=lambda b: b.time_sec)\n    has_explicit_anchors = bool(overrides and overrides.tempo_anchors)')], 'src/taikolab/ingest/tab_sync.py': [('            analysis.alignment_id = uuid4().hex\n            analysis_bytes = analysis.model_dump_json(indent=2).encode("utf-8")', '            from taikolab.schemas import MidiMeasureSpan\n\n            analysis.alignment_id = uuid4().hex\n            analysis.midi_measure_spans = tuple(\n                MidiMeasureSpan(solver_bar_index=si, start_sec=b[0], end_sec=b[1],\n                                numerator=b[3], denominator=b[4])\n                for si, b in zip(kept_solver_indices, warped_bars)\n            )\n            analysis_bytes = analysis.model_dump_json(indent=2).encode("utf-8")'), ('            analysis.alignment_id = None\n            print(f"[TaikoLab Alignment] Capture rejected; legacy analysis retained: {exc}")', '            analysis.alignment_id = None\n            analysis.midi_measure_spans = None\n            print(f"[TaikoLab Alignment] Capture rejected; legacy analysis retained: {exc}")'), ('            for diagnostic in artifact.diagnostics:\n                print(f"[TaikoLab Alignment] Review: {diagnostic}")', '            for diagnostic in artifact.diagnostics:\n                print(f"[TaikoLab Alignment] Review: {diagnostic}")\n            from taikolab.arranger.quantizer import midi_grid_problem\n            grid_problem = midi_grid_problem(analysis)\n            if grid_problem:\n                print(f"[TaikoLab Alignment] MIDI grid requires review; legacy quantizer: {grid_problem}")\n            else:\n                print(f"[TaikoLab Alignment] Exact MIDI measure grid available: "\n                      f"{len(analysis.midi_measure_spans)} measures.")')], 'src/taikolab/ingest/alignment/gp_reconciliation.py': [('    if artifact is None:\n        raise ValueError("No valid analysis-bound alignment artifact")', '    if artifact is None:\n        # Report why the structural audit refused rather than implying the\n        # MIDI file itself is bad. Do not bypass binding or repair anything.\n        import json\n        from hashlib import sha256\n        from .artifact import AlignmentArtifact\n        analysis_file = folder / "analysis.json"\n        sidecar = folder / "alignment.json"\n        if not analysis_file.is_file():\n            raise ValueError("analysis.json missing")\n        if not sidecar.is_file():\n            raise ValueError("alignment.json missing")\n        payload = analysis_file.read_bytes()\n        try:\n            header = json.loads(payload)\n        except (ValueError, UnicodeError) as exc:\n            raise ValueError("analysis.json unreadable") from exc\n        if not isinstance(header, dict) or not header.get("alignment_id"):\n            raise ValueError("analysis has no captured alignment ID")\n        try:\n            captured = AlignmentArtifact.model_validate_json(sidecar.read_bytes())\n        except ValueError as exc:\n            raise ValueError("alignment sidecar schema or geometry invalid") from exc\n        if captured.alignment_id != header["alignment_id"]:\n            raise ValueError("analysis and sidecar alignment IDs differ")\n        if captured.analysis_sha256 != sha256(payload).hexdigest():\n            raise ValueError("analysis bytes changed since capture; sidecar stale")\n        raise ValueError("No valid analysis-bound alignment artifact")')]}
NEW = {'tests/test_alignment_midi_grid_ingest.py': '"""Small real MIDI -> analysis -> quantizer regression; no model processing."""\nfrom pathlib import Path\nimport tempfile\nimport unittest\nfrom unittest.mock import patch\nimport wave\n\nfrom taikolab.arranger.quantizer import build_measure_slots, midi_grid_problem\nfrom taikolab.ingest.alignment.artifact import load_alignment_artifact\nfrom taikolab.schemas import StemPaths\n\n\nclass MidiGridImportTests(unittest.TestCase):\n    def test_real_midi_preserves_9_8_2_4_and_4_4(self):\n        import mido\n        from taikolab.ingest import tab_sync\n\n        with tempfile.TemporaryDirectory() as d:\n            root=Path(d)\n            audio=root/"mix.wav"\n            with wave.open(str(audio),"wb") as stream:\n                stream.setnchannels(1)\n                stream.setsampwidth(2)\n                stream.setframerate(8000)\n                stream.writeframes(b"\\0\\0"*48000)\n            midi=root/"score.mid"\n            mf=mido.MidiFile(ticks_per_beat=480)\n            tr=mf.add_track("Drums")\n            tr.append(mido.MetaMessage("set_tempo",tempo=500000,time=0))\n            previous_tail=0\n            for n,den,ticks in [(9,8,2160),(2,4,960),(4,4,1920)]:\n                tr.append(mido.MetaMessage("time_signature",numerator=n,denominator=den,time=previous_tail))\n                tr.append(mido.Message("note_on",channel=9,note=36,velocity=90,time=0))\n                tr.append(mido.Message("note_off",channel=9,note=36,time=120))\n                previous_tail=ticks-120\n            tr.append(mido.MetaMessage("end_of_track",time=previous_tail))\n            mf.save(midi)\n            with patch.object(tab_sync,"discover_song_files",return_value=(audio,StemPaths())), \\\n                 patch.object(tab_sync,"_ensure_clean_simulator_audio",return_value=audio), \\\n                 patch.object(tab_sync,"get_audio_duration",return_value=6.0), \\\n                 patch.object(tab_sync,"configure_runtime_threads"), \\\n                 patch("taikolab.ingest.vocal_riff_tracker.ensure_energy_curve"):\n                analysis=tab_sync.import_midi_aligned(\n                    "odd",root,midi,manual_offset_sec=0.25,device="cpu")\n            self.assertIsNone(midi_grid_problem(analysis))\n            artifact=load_alignment_artifact(root)\n            self.assertIsNotNone(artifact)\n            slots=build_measure_slots(analysis)\n            self.assertEqual([(s.numerator,s.denominator) for s in slots],[(9,8),(2,4),(4,4)])\n            self.assertEqual([s.start_sec for s in slots],[0.25,2.5,3.5])\n            self.assertAlmostEqual(slots[-1].end_sec,5.5)\n            for s,b in zip(slots,artifact.output_bars):\n                self.assertEqual((s.start_sec,s.end_sec),(b.audio_start_sec,b.audio_end_sec))\n', 'tests/test_alignment_midi_grid.py': 'import unittest\n\nfrom taikolab.arranger.quantizer import (\n    build_base_and_warped_slots, build_measure_slots, midi_grid_problem,\n    slots_to_empty_measures, time_to_measure_slot,\n)\nfrom taikolab.schemas import (\n    BeatEvent, DownbeatMarker, MidiMeasureSpan, SongAnalysis, SongOverrides,\n    TempoRegion,\n)\n\n\ndef fixture():\n    # Nine beat markers would previously trigger heuristic split. A 2/4\n    # measure at 267 BPM is shorter than the generic minimum, and the final\n    # bar is deliberately a different length from its predecessor.\n    spans = [(0.17,2.42,9,8),(2.42,2.87,2,4),(2.87,4.03,4,4),\n             (4.03,5.84,5,4)]\n    beats, regions, grid = [], [], []\n    for i,(s,e,n,d) in enumerate(spans):\n        grid.append(MidiMeasureSpan(solver_bar_index=i,start_sec=s,end_sec=e,\n                                    numerator=n,denominator=d))\n        beats.extend(BeatEvent(time_sec=round(s+k*(e-s)/n,4),is_downbeat=k==0)\n                     for k in range(n))\n        regions.append(TempoRegion(start_sec=s,end_sec=e,bpm=240*n/(d*(e-s)),\n                                   numerator=n,denominator=d))\n    return SongAnalysis(song_id="odd",title="Odd",audio_path="mix.wav",duration_sec=6.5,\n                        alignment_id="fixture",midi_measure_spans=tuple(grid),\n                        beats=beats,tempo_regions=regions)\n\n\nclass MidiGridTests(unittest.TestCase):\n    def test_odd_meter_and_short_measures_are_not_split_or_dropped(self):\n        a=fixture()\n        self.assertIsNone(midi_grid_problem(a))\n        slots=build_measure_slots(a)\n        self.assertEqual(len(slots),4)\n        self.assertEqual([(s.numerator,s.denominator) for s in slots],\n                         [(9,8),(2,4),(4,4),(5,4)])\n        for s,b in zip(slots,a.midi_measure_spans):\n            self.assertEqual((s.start_sec,s.end_sec),(b.start_sec,b.end_sec))\n            self.assertAlmostEqual(240*s.numerator/(s.denominator*s.bpm),\n                                   s.end_sec-s.start_sec,places=8)\n        empty=slots_to_empty_measures(slots)\n        self.assertEqual(len(empty),4)\n        self.assertEqual(time_to_measure_slot(2.42,slots),(1,0))\n\n    def test_manual_barlines_change_warped_not_base_and_preserve_meters(self):\n        a=fixture()\n        ov=SongOverrides(song_id="odd",barline_times=[0.17,2.4,2.9,4.03,5.84])\n        base,warped=build_base_and_warped_slots(a,ov)\n        self.assertEqual([s.start_sec for s in base],[b.start_sec for b in a.midi_measure_spans])\n        self.assertEqual([s.start_sec for s in warped],ov.barline_times[:-1])\n        self.assertEqual([(s.numerator,s.denominator) for s in base],\n                         [(s.numerator,s.denominator) for s in warped])\n\n    def test_custom_taps_keep_priority(self):\n        a=fixture()\n        ov=SongOverrides(song_id="odd",custom_downbeats=[\n            DownbeatMarker(time_sec=0.2),DownbeatMarker(time_sec=1.2),\n            DownbeatMarker(time_sec=2.2)])\n        slots=build_measure_slots(a,ov)\n        self.assertEqual(slots[0].start_sec,0.2)\n        self.assertEqual(slots[1].start_sec,1.2)\n\n    def test_stale_grid_and_legacy_identical_fallback(self):\n        a=fixture()\n        a.beats[0].time_sec=0.2\n        self.assertIn("downbeats",midi_grid_problem(a))\n        expected=build_measure_slots(a.model_copy(update={"midi_measure_spans":None}))\n        self.assertEqual(build_measure_slots(a),expected)\n\n    def test_gap_and_conflicting_meter_rejected(self):\n        a=fixture()\n        a.midi_measure_spans=(a.midi_measure_spans[0].model_copy(update={"end_sec":2.4}),\n                              *a.midi_measure_spans[1:])\n        self.assertIn("gap",midi_grid_problem(a))\n        a=fixture()\n        a.tempo_regions[0].numerator=4\n        self.assertIn("meter",midi_grid_problem(a))\n\n    def test_analysis_json_roundtrip_preserves_geometry(self):\n        a=fixture()\n        b=SongAnalysis.model_validate_json(a.model_dump_json())\n        self.assertEqual(build_measure_slots(a),build_measure_slots(b))\n        self.assertIsNone(midi_grid_problem(b))\n'}
TODO_NOTE = '\n- [ ] T2.2b3: persist accepted MIDI output spans in analysis, validate against downbeats/meter regions, bypass heuristic splitting/filtering/end extrapolation when valid. Explicit user overrides and legacy projects retain precedence. Structural audit now explains stale binding. No raw subdivision or solver changes yet. Validate odd-meter real-song regression and full suite before marking complete.\n'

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
    if not (root/"src/taikolab/ingest/alignment/gp_reconciliation.py").is_file():
        raise SystemExit("Run from TaikoLab root after T2.2b2.")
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
        if "T2.2b3: persist accepted MIDI output spans" not in before:
            plan[todo] = (previous, encode_like(before.rstrip()+"\n"+TODO_NOTE, previous))
    for path, (_, data) in plan.items():
        if path.suffix == ".py":
            compile(normalized(data), str(path), "exec")
    if not plan:
        print("T2.2b3 already applied.")
        return
    print(f"Validated {len(plan)} file(s). No requirements or existing song files changed.")
    if args.dry_run:
        return
    backup = root/".taikolab_patch_backup"/("T2_2b3-midi-grid-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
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
    print(f"T2.2b3 applied. Backup: {backup.relative_to(root)}")
    print("Run focused tests, then full pytest. Fresh MIDI imports use the validated grid; existing charts remain unchanged.")

if __name__ == "__main__":
    main()
