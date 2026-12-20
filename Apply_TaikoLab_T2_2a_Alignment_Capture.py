"""TaikoLab T2.2a — guarded alignment capture patch. Run from repo root."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

BRANCH = "feat/midi-alignment-refinement"
GUARDS = {
    "src/taikolab/ingest/alignment/score_map.py": "2cb41f40bb6f9b9bc083ff1d6dd885ab0d7c5325",
    "src/taikolab/ingest/alignment/matching.py": "c3c4ed2c791c2ea4e9f49a9838fd3702dd8ebfae",
    "src/taikolab/ingest/gp_parser.py": "9f4a6cf2c6ca908582312a45609d6e839061f99f",
    "pyproject.toml": "7f8b0c0863967e30043ad868dde3b963656f5694",
    "tests/test_tab_sync.py": "ab40cdd2affdb503cac4471b839b64eb21d2604d",
}

REPLACEMENTS = {'src/taikolab/schemas.py': ('650a580eca3b0bc9effd52aa1b6ecc505d93898c',
                             '6456ae67ebf6174f3ffeeed6b0d6d8455f1ac02d',
                             [(122,
                               122,
                               '',
                               '    # Optional binding to an independently versioned, local alignment '
                               'sidecar.\n'
                               '    alignment_id: str | None = None\n')]),
 'src/taikolab/ingest/tab_sync.py': ('0adb352d224f842b04fa90992c5a0d042342bd30',
                                     '7ea2a6f0409c6b339258651f6247180d8dce7c8c',
                                     [(9, 9, '', 'from hashlib import sha256\nfrom io import BytesIO\n'),
                                      (11, 11, '', 'from uuid import uuid4\n'),
                                      (17,
                                       17,
                                       '',
                                       'from taikolab.ingest.alignment.artifact import (\n'
                                       '    atomic_write_bytes, capture_artifact, fingerprint_file,\n'
                                       ')\n'
                                       'from taikolab.ingest.alignment.score_map import build_score_map\n'),
                                      (214,
                                       214,
                                       '',
                                       'class _MidiParseResult(tuple):\n'
                                       '    """Five legacy return values plus raw metadata from the very '
                                       'same MIDI bytes."""\n'
                                       '\n'
                                       '    def __new__(cls, values, source_score, track_names):\n'
                                       '        result = super().__new__(cls, values)\n'
                                       '        result.source_score = source_score\n'
                                       '        result.track_names = track_names\n'
                                       '        return result\n'
                                       '\n'
                                       '\n'),
                                      (224,
                                       225,
                                       '    mid = mido.MidiFile(str(midi_path))\n',
                                       '    midi_bytes = midi_path.read_bytes()\n'
                                       '    mid = mido.MidiFile(file=BytesIO(midi_bytes))\n'
                                       '    source_score = None\n'
                                       '    try:\n'
                                       '        source_score = build_score_map(mid, '
                                       'source_sha256=sha256(midi_bytes).hexdigest())\n'
                                       '    except ValueError as exc:\n'
                                       '        # Strict source geometry may reject a legacy-compatible '
                                       'MIDI.\n'
                                       '        # Keep the existing import behavior, without inventing '
                                       'provenance.\n'
                                       '        print(f"[TaikoLab Alignment] Raw score capture unavailable: '
                                       '{exc}")\n'
                                       '    track_names = tuple(tr.name or "" for tr in mid.tracks)\n'),
                                      (330,
                                       331,
                                       '    return bars, drums, vocals, guitars, synth_guide\n',
                                       '    return _MidiParseResult(\n'
                                       '        (bars, drums, vocals, guitars, synth_guide), source_score, '
                                       'track_names,\n'
                                       '    )\n'),
                                      (2872,
                                       2873,
                                       '    bars, drums, vocals, guitars, synth_guide = '
                                       '_parse_midi_unified(midi_path)\n',
                                       '    parsed = _parse_midi_unified(midi_path)\n'
                                       '    bars, drums, vocals, guitars, synth_guide = parsed\n'
                                       '    source_score = getattr(parsed, "source_score", None)\n'
                                       '    source_track_names = getattr(parsed, "track_names", ())\n'
                                       '    audio_identity = input_audio_identity = gp_identity = None\n'
                                       '    if source_score is not None:\n'
                                       '        try:\n'
                                       '            audio_identity = fingerprint_file(main_audio)\n'
                                       '            input_audio_identity = (\n'
                                       '                audio_identity if main_audio.resolve() == '
                                       'raw_main_audio.resolve()\n'
                                       '                else fingerprint_file(raw_main_audio)\n'
                                       '            )\n'
                                       '            if gp_path is not None and gp_path.is_file():\n'
                                       '                gp_identity = fingerprint_file(gp_path)\n'
                                       '        except (OSError, ValueError) as exc:\n'
                                       '            print(f"[TaikoLab Alignment] Source fingerprints '
                                       'unavailable: {exc}")\n'
                                       '            source_score = None\n'
                                       '\n'),
                                      (2883, 2883, '', '        selected_solver = "manual-offset"\n'),
                                      (2964, 2964, '', '            selected_solver = "rolling-dp"\n'),
                                      (2995, 2995, '', '                selected_solver = "rolling-dp"\n'),
                                      (2998,
                                       2998,
                                       '',
                                       '                selected_solver = "synctoolbox-dtw"\n'),
                                      (3026,
                                       3027,
                                       '    for s, e, _, num, den in bars:\n',
                                       '    kept_solver_indices: list[int] = []\n'
                                       '    for solver_idx, (s, e, _, num, den) in enumerate(bars):\n'),
                                      (3040,
                                       3040,
                                       '',
                                       '            kept_solver_indices.append(solver_idx)\n'),
                                      (3115,
                                       3116,
                                       '    out_json.write_text(analysis.model_dump_json(indent=2), '
                                       'encoding="utf-8")\n',
                                       '    artifact = None\n'
                                       '    if source_score is not None and audio_identity is not None and '
                                       'input_audio_identity is not None:\n'
                                       '        try:\n'
                                       '            if (not audio_identity.still_matches_stat(main_audio)\n'
                                       '                    or not '
                                       'input_audio_identity.still_matches_stat(raw_main_audio)\n'
                                       '                    or (gp_identity is not None and not '
                                       'gp_identity.still_matches_stat(gp_path))\n'
                                       '                    or (gp_hints is not None and gp_identity is '
                                       'None)):\n'
                                       '                raise ValueError("Recording or GP source changed '
                                       'during alignment")\n'
                                       '            analysis.alignment_id = uuid4().hex\n'
                                       '            analysis_bytes = '
                                       'analysis.model_dump_json(indent=2).encode("utf-8")\n'
                                       '            artifact = capture_artifact(\n'
                                       '                score=source_score, track_names=source_track_names, '
                                       'solver_bars=bars,\n'
                                       '                warped_bars=warped_bars, '
                                       'kept_indices=kept_solver_indices,\n'
                                       '                score_knots=knots_m, audio_knots=knots_a, '
                                       'reference_duration=duration,\n'
                                       '                solver=selected_solver, ingest_mode=effective_mode,\n'
                                       '                alignment_id=analysis.alignment_id, '
                                       'analysis_bytes=analysis_bytes,\n'
                                       '                audio_sha256=audio_identity.digest, '
                                       'input_audio_sha256=input_audio_identity.digest,\n'
                                       '                gp_sha256=gp_identity.digest if gp_identity is not '
                                       'None else None,\n'
                                       '                gp_bar_meters=gp_hints.bar_meters if gp_hints is not '
                                       'None else None,\n'
                                       '            )\n'
                                       '        except (OSError, ValueError) as exc:\n'
                                       '            analysis.alignment_id = None\n'
                                       '            print(f"[TaikoLab Alignment] Capture rejected; legacy '
                                       'analysis retained: {exc}")\n'
                                       '    # Publish analysis first. A missing/stale sidecar cannot match '
                                       'the new ID\n'
                                       '    # and byte digest, so interrupted writes remain safe for legacy '
                                       'loading.\n'
                                       '    analysis_bytes = '
                                       'analysis.model_dump_json(indent=2).encode("utf-8")\n'
                                       '    atomic_write_bytes(out_json, analysis_bytes)\n'
                                       '    if artifact is not None:\n'
                                       '        try:\n'
                                       '            atomic_write_bytes(song_dir / "alignment.json",\n'
                                       '                               '
                                       'artifact.model_dump_json().encode("utf-8"))\n'
                                       '        except OSError as exc:\n'
                                       '            print(f"[TaikoLab Alignment] Sidecar unavailable; legacy '
                                       'analysis retained: {exc}")\n'
                                       '        else:\n'
                                       '            print(f"[TaikoLab Alignment] Captured '
                                       '{len(artifact.source_bars)} raw bars, "\n'
                                       '                  f"{len(artifact.output_bars)} output spans '
                                       '({artifact.solver}).")\n'
                                       '            for diagnostic in artifact.diagnostics:\n'
                                       '                print(f"[TaikoLab Alignment] Review: '
                                       '{diagnostic}")\n')]),
 'TODO.md': ('818ffb494854ade60d786ccd8cb620773cf5974f',
             '1ad88825208d69b8e2751eb988e2ce4b85cf7d91',
             [(25,
               26,
               '- [ ] T2.1: pure immutable source-note/bar map and sparse class-aware one-to-one matcher. '
               'Validate synthetic fixtures and the real mido round trip; do not change production alignment '
               'selection.\n',
               '- [x] T2.1: pure immutable source-note/bar map and sparse class-aware one-to-one matcher; '
               'local Windows focused tests 16 passed, full suite 320 passed / 1 skipped. Production solver '
               'unchanged.\n'
               '- [ ] T2.2a: capture raw MIDI identity from the same parsed bytes, the selected legacy warp, '
               'file fingerprints and explicit kept/split/clipped output lineage in versioned local '
               'alignment.json. Bind to analysis ID and byte digest; fail open to legacy analysis on '
               'unavailable/stale capture. Diagnostic only: no pin/quantizer behavior change until '
               'validated. GP structure reconciliation and authoritative grid remain T2.2b.\n')])}

NEW_FILES = {'src/taikolab/ingest/alignment/artifact.py': '"""Versioned, read-only capture of the legacy import\'s '
                                              'selected timing map.\n'
                                              '\n'
                                              'The sidecar is diagnostic until the MIDI quantizer and pin '
                                              'repair explicitly\n'
                                              'adopt it. Binding to analysis bytes and audio content '
                                              'prevents stale use.\n'
                                              'No confidence or ground-truth accuracy is implied by a '
                                              'captured warp.\n'
                                              '"""\n'
                                              'from __future__ import annotations\n'
                                              '\n'
                                              'from bisect import bisect_right\n'
                                              'from dataclasses import dataclass\n'
                                              'from fractions import Fraction\n'
                                              'from hashlib import sha256\n'
                                              'import json\n'
                                              'import os\n'
                                              'from pathlib import Path\n'
                                              'import tempfile\n'
                                              'from typing import Literal, Sequence\n'
                                              '\n'
                                              'from pydantic import BaseModel, ConfigDict, Field, '
                                              'model_validator\n'
                                              '\n'
                                              'from .score_map import ScoreMap\n'
                                              '\n'
                                              '\n'
                                              'class _Record(BaseModel):\n'
                                              '    model_config = ConfigDict(frozen=True, extra="forbid", '
                                              'allow_inf_nan=False)\n'
                                              '\n'
                                              '\n'
                                              'class SourceBarRecord(_Record):\n'
                                              '    bar_id: int = Field(ge=0)\n'
                                              '    start_tick: str\n'
                                              '    end_tick: str\n'
                                              '    nominal_end_tick: str\n'
                                              '    numerator: int = Field(gt=0)\n'
                                              '    denominator: int = Field(gt=0)\n'
                                              '    start_sec: float\n'
                                              '    end_sec: float\n'
                                              '    partial: bool\n'
                                              '\n'
                                              '\n'
                                              'class SourceEventRecord(_Record):\n'
                                              '    track_index: int = Field(ge=0)\n'
                                              '    message_index: int = Field(ge=0)\n'
                                              '    channel: int = Field(ge=0, le=15)\n'
                                              '    pitch: int = Field(ge=0, le=127)\n'
                                              '    velocity: int = Field(gt=0, le=127)\n'
                                              '    tick: int = Field(ge=0)\n'
                                              '    bar_id: int = Field(ge=0)\n'
                                              '    bar_fraction: str\n'
                                              '\n'
                                              '\n'
                                              'class TempoRecord(_Record):\n'
                                              '    tick: int = Field(ge=0)\n'
                                              '    microseconds_per_quarter: int = Field(gt=0)\n'
                                              '    elapsed_microseconds: str\n'
                                              '\n'
                                              '\n'
                                              'class OutputBarRecord(_Record):\n'
                                              '    output_index: int = Field(ge=0)\n'
                                              '    solver_bar_index: int = Field(ge=0)\n'
                                              '    source_start_sec: float\n'
                                              '    source_end_sec: float\n'
                                              '    source_bar_ids: tuple[int, ...]\n'
                                              '    lineage: Literal["contained", "padded", "crosses", '
                                              '"unmapped"]\n'
                                              '    full_audio_start_sec: float\n'
                                              '    full_audio_end_sec: float\n'
                                              '    audio_start_sec: float = Field(ge=0)\n'
                                              '    audio_end_sec: float = Field(gt=0)\n'
                                              '    numerator: int = Field(gt=0)\n'
                                              '    denominator: int = Field(gt=0)\n'
                                              '    bpm: float = Field(gt=0)\n'
                                              '\n'
                                              '    @model_validator(mode="after")\n'
                                              '    def check_ranges(self) -> OutputBarRecord:\n'
                                              '        if (self.source_end_sec <= self.source_start_sec\n'
                                              '                or self.full_audio_end_sec <= '
                                              'self.full_audio_start_sec\n'
                                              '                or self.audio_end_sec <= '
                                              'self.audio_start_sec\n'
                                              '                or self.audio_start_sec < '
                                              'self.full_audio_start_sec - 1e-8\n'
                                              '                or self.audio_end_sec > '
                                              'self.full_audio_end_sec + 1e-8):\n'
                                              '            raise ValueError("Invalid captured measure '
                                              'span")\n'
                                              '        if self.lineage in ("contained", "padded") and '
                                              'len(self.source_bar_ids) != 1:\n'
                                              '            raise ValueError("Expected one raw source bar")\n'
                                              '        if self.lineage == "crosses" and '
                                              'len(self.source_bar_ids) < 2:\n'
                                              '            raise ValueError("Crossing span must overlap '
                                              'multiple raw source bars")\n'
                                              '        if self.lineage == "unmapped" and '
                                              'self.source_bar_ids:\n'
                                              '            raise ValueError("Unmapped span cannot have '
                                              'source bar IDs")\n'
                                              '        return self\n'
                                              '\n'
                                              '\n'
                                              'class AlignmentArtifact(_Record):\n'
                                              '    schema_version: Literal[1] = 1\n'
                                              '    alignment_id: str = Field(min_length=1)\n'
                                              '    analysis_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")\n'
                                              '    midi_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")\n'
                                              '    audio_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")\n'
                                              '    input_audio_sha256: str = '
                                              'Field(pattern=r"^[0-9a-f]{64}$")\n'
                                              '    gp_sha256: str | None = Field(default=None, '
                                              'pattern=r"^[0-9a-f]{64}$")\n'
                                              '    reference_duration_sec: float = Field(gt=0)\n'
                                              '    solver: Literal["manual-offset", "rolling-dp", '
                                              '"synctoolbox-dtw"]\n'
                                              '    ingest_mode: str\n'
                                              '    ticks_per_quarter: int = Field(gt=0)\n'
                                              '    source_end_tick: int = Field(ge=0)\n'
                                              '    track_names: tuple[str, ...]\n'
                                              '    source_bars: tuple[SourceBarRecord, ...]\n'
                                              '    source_events: tuple[SourceEventRecord, ...]\n'
                                              '    source_tempos: tuple[TempoRecord, ...]\n'
                                              '    score_knots_sec: tuple[float, ...]\n'
                                              '    audio_knots_sec: tuple[float, ...]\n'
                                              '    output_bars: tuple[OutputBarRecord, ...]\n'
                                              '    diagnostics: tuple[str, ...] = ()\n'
                                              '\n'
                                              '    @model_validator(mode="after")\n'
                                              '    def check_geometry(self) -> AlignmentArtifact:\n'
                                              '        m, a = self.score_knots_sec, self.audio_knots_sec\n'
                                              '        if len(m) != len(a) or len(m) < 2:\n'
                                              '            raise ValueError("Alignment requires paired warp '
                                              'knots")\n'
                                              '        if any(y <= x for xs in (m, a) for x, y in zip(xs, '
                                              'xs[1:])):\n'
                                              '            raise ValueError("Alignment warp must be strictly '
                                              'monotonic")\n'
                                              '        if [b.bar_id for b in self.source_bars] != '
                                              'list(range(len(self.source_bars))):\n'
                                              '            raise ValueError("Invalid source bar IDs")\n'
                                              '        previous_end = Fraction(0)\n'
                                              '        for b in self.source_bars:\n'
                                              '            start, end, nominal = map(Fraction, '
                                              '(b.start_tick, b.end_tick, b.nominal_end_tick))\n'
                                              '            if start != previous_end or not start < end <= '
                                              'nominal:\n'
                                              '                raise ValueError("Invalid raw score bar '
                                              'geometry")\n'
                                              '            if b.partial != (end != nominal) or b.end_sec <= '
                                              'b.start_sec:\n'
                                              '                raise ValueError("Invalid raw score bar '
                                              'timing")\n'
                                              '            previous_end = end\n'
                                              '        if previous_end != self.source_end_tick:\n'
                                              '            raise ValueError("Raw score bars do not cover the '
                                              'source")\n'
                                              '        tempos = [p.tick for p in self.source_tempos]\n'
                                              '        if not tempos or tempos[0] != 0 or any(y <= x for x, '
                                              'y in zip(tempos, tempos[1:])):\n'
                                              '            raise ValueError("Invalid source tempo map")\n'
                                              '        ids = set()\n'
                                              '        for e in self.source_events:\n'
                                              '            id_ = (e.track_index, e.message_index)\n'
                                              '            if (id_ in ids or e.bar_id >= '
                                              'len(self.source_bars)\n'
                                              '                    or e.track_index >= '
                                              'len(self.track_names)):\n'
                                              '                raise ValueError("Invalid source event '
                                              'identity")\n'
                                              '            raw = self.source_bars[e.bar_id]\n'
                                              '            start, end = Fraction(raw.start_tick), '
                                              'Fraction(raw.end_tick)\n'
                                              '            if not start <= e.tick < end or '
                                              'Fraction(e.bar_fraction) != (e.tick - start) / (end - '
                                              'start):\n'
                                              '                raise ValueError("Invalid source event '
                                              'membership")\n'
                                              '            ids.add(id_)\n'
                                              '        if [b.output_index for b in self.output_bars] != '
                                              'list(range(len(self.output_bars))):\n'
                                              '            raise ValueError("Invalid output measure '
                                              'indices")\n'
                                              '        if any(y.solver_bar_index <= x.solver_bar_index\n'
                                              '               or y.audio_start_sec < x.audio_end_sec - 1e-8\n'
                                              '               for x, y in zip(self.output_bars, '
                                              'self.output_bars[1:])):\n'
                                              '            raise ValueError("Overlapping or unordered output '
                                              'measures")\n'
                                              '        if any(b.audio_end_sec > self.reference_duration_sec '
                                              '+ 1e-8\n'
                                              '               or any(i < 0 or i >= len(self.source_bars) for '
                                              'i in b.source_bar_ids)\n'
                                              '               for b in self.output_bars):\n'
                                              '            raise ValueError("Output measure exceeds '
                                              'source/reference geometry")\n'
                                              '        return self\n'
                                              '\n'
                                              '\n'
                                              '@dataclass(frozen=True)\n'
                                              'class FileIdentity:\n'
                                              '    digest: str\n'
                                              '    size: int\n'
                                              '    mtime_ns: int\n'
                                              '\n'
                                              '    def still_matches_stat(self, path: Path) -> bool:\n'
                                              '        st = path.stat()\n'
                                              '        return (st.st_size, st.st_mtime_ns) == (self.size, '
                                              'self.mtime_ns)\n'
                                              '\n'
                                              '\n'
                                              'def fingerprint_file(path: Path) -> FileIdentity:\n'
                                              '    st = path.stat()\n'
                                              '    digest = sha256()\n'
                                              '    with path.open("rb") as stream:\n'
                                              '        while chunk := stream.read(1024 * 1024):\n'
                                              '            digest.update(chunk)\n'
                                              '    result = FileIdentity(digest.hexdigest(), st.st_size, '
                                              'st.st_mtime_ns)\n'
                                              '    if not result.still_matches_stat(path):\n'
                                              '        raise ValueError("File changed during '
                                              'fingerprinting")\n'
                                              '    return result\n'
                                              '\n'
                                              '\n'
                                              'def capture_artifact(\n'
                                              '    *,\n'
                                              '    score: ScoreMap,\n'
                                              '    track_names: Sequence[str],\n'
                                              '    solver_bars: Sequence[tuple[float, float, float, int, '
                                              'int]],\n'
                                              '    warped_bars: Sequence[tuple[float, float, float, int, '
                                              'int, float, float]],\n'
                                              '    kept_indices: Sequence[int],\n'
                                              '    score_knots: Sequence[float],\n'
                                              '    audio_knots: Sequence[float],\n'
                                              '    reference_duration: float,\n'
                                              '    solver: Literal["manual-offset", "rolling-dp", '
                                              '"synctoolbox-dtw"],\n'
                                              '    ingest_mode: str,\n'
                                              '    alignment_id: str,\n'
                                              '    analysis_bytes: bytes,\n'
                                              '    audio_sha256: str,\n'
                                              '    input_audio_sha256: str,\n'
                                              '    gp_sha256: str | None = None,\n'
                                              '    gp_bar_meters: dict[int, tuple[int, int]] | None = None,\n'
                                              ') -> AlignmentArtifact:\n'
                                              '    """Describe what the existing solver actually retained; '
                                              'do not fix it here."""\n'
                                              '    if score.source_sha256 is None:\n'
                                              '        raise ValueError("Source score must have a real MIDI '
                                              'fingerprint")\n'
                                              '    if len(warped_bars) != len(kept_indices):\n'
                                              '        raise ValueError("Missing exact solver-to-output '
                                              'lineage")\n'
                                              '    source_bars = tuple(SourceBarRecord(\n'
                                              '        bar_id=b.bar_id, start_tick=str(b.start_tick), '
                                              'end_tick=str(b.end_tick),\n'
                                              '        nominal_end_tick=str(b.nominal_end_tick), '
                                              'numerator=b.numerator,\n'
                                              '        denominator=b.denominator, '
                                              'start_sec=score.seconds_at(b.start_tick),\n'
                                              '        end_sec=score.seconds_at(b.end_tick), '
                                              'partial=b.is_partial,\n'
                                              '    ) for b in score.bars)\n'
                                              '    source_events = tuple(SourceEventRecord(\n'
                                              '        track_index=e.track_index, '
                                              'message_index=e.message_index,\n'
                                              '        channel=e.channel, pitch=e.pitch, '
                                              'velocity=e.velocity, tick=e.tick,\n'
                                              '        bar_id=e.bar_id, bar_fraction=str(e.bar_fraction),\n'
                                              '    ) for e in score.events)\n'
                                              '    source_tempos = tuple(TempoRecord(\n'
                                              '        tick=p.tick, '
                                              'microseconds_per_quarter=p.microseconds_per_quarter,\n'
                                              '        elapsed_microseconds=str(p.elapsed_microseconds),\n'
                                              '    ) for p in score.tempo_points)\n'
                                              '\n'
                                              '    eps = 1e-7\n'
                                              '    raw_ends = [b.end_sec for b in source_bars]\n'
                                              '    outputs = []\n'
                                              '    for oi, (si, wb) in enumerate(zip(kept_indices, '
                                              'warped_bars)):\n'
                                              '        if not 0 <= si < len(solver_bars):\n'
                                              '            raise ValueError("Invalid solver bar index")\n'
                                              '        s, e, _, _, _ = solver_bars[si]\n'
                                              '        ws, we, bpm, n, d, full_start, full_duration = wb\n'
                                              '        overlaps = []\n'
                                              '        i = bisect_right(raw_ends, s + eps)\n'
                                              '        while i < len(source_bars) and '
                                              'source_bars[i].start_sec < e - eps:\n'
                                              '            overlaps.append(i)\n'
                                              '            i += 1\n'
                                              '        if not overlaps:\n'
                                              '            lineage = "unmapped"\n'
                                              '        elif len(overlaps) > 1:\n'
                                              '            lineage = "crosses"\n'
                                              '        else:\n'
                                              '            raw = source_bars[overlaps[0]]\n'
                                              '            lineage = ("contained" if s >= raw.start_sec - '
                                              'eps and e <= raw.end_sec + eps\n'
                                              '                       else "padded")\n'
                                              '        outputs.append(OutputBarRecord(\n'
                                              '            output_index=oi, solver_bar_index=si, '
                                              'source_start_sec=s,\n'
                                              '            source_end_sec=e, source_bar_ids=tuple(overlaps), '
                                              'lineage=lineage,\n'
                                              '            full_audio_start_sec=full_start, '
                                              'full_audio_end_sec=full_start + full_duration,\n'
                                              '            audio_start_sec=ws, audio_end_sec=we, '
                                              'numerator=n, denominator=d, bpm=bpm,\n'
                                              '        ))\n'
                                              '    diagnostics = []\n'
                                              '    if not outputs:\n'
                                              '        diagnostics.append("no_output_measures")\n'
                                              '    if any(b.lineage != "contained" for b in outputs):\n'
                                              '        '
                                              'diagnostics.append("legacy_output_geometry_differs_from_source")\n'
                                              '    if gp_bar_meters:\n'
                                              '        if set(gp_bar_meters) != '
                                              'set(range(len(source_bars))):\n'
                                              '            '
                                              'diagnostics.append("gp_raw_bar_count_or_indices_differ")\n'
                                              '        if any(i < len(source_bars) and meter !=\n'
                                              '               (source_bars[i].numerator, '
                                              'source_bars[i].denominator)\n'
                                              '               for i, meter in gp_bar_meters.items() if i >= '
                                              '0):\n'
                                              '            diagnostics.append("gp_raw_meter_disagreement")\n'
                                              '        if any(b.source_bar_ids != (b.output_index,) for b in '
                                              'outputs):\n'
                                              '            '
                                              'diagnostics.append("legacy_gp_output_indices_not_raw_ids")\n'
                                              '    elif gp_sha256 is not None:\n'
                                              '        diagnostics.append("gp_meter_hints_unavailable")\n'
                                              '    return AlignmentArtifact(\n'
                                              '        alignment_id=alignment_id, '
                                              'analysis_sha256=sha256(analysis_bytes).hexdigest(),\n'
                                              '        midi_sha256=score.source_sha256, '
                                              'audio_sha256=audio_sha256,\n'
                                              '        input_audio_sha256=input_audio_sha256, '
                                              'gp_sha256=gp_sha256,\n'
                                              '        reference_duration_sec=reference_duration, '
                                              'solver=solver, ingest_mode=ingest_mode,\n'
                                              '        ticks_per_quarter=score.ticks_per_quarter, '
                                              'source_end_tick=score.end_tick,\n'
                                              '        track_names=tuple(track_names), '
                                              'source_bars=source_bars, source_events=source_events,\n'
                                              '        source_tempos=source_tempos, '
                                              'score_knots_sec=tuple(map(float, score_knots)),\n'
                                              '        audio_knots_sec=tuple(map(float, audio_knots)), '
                                              'output_bars=tuple(outputs),\n'
                                              '        diagnostics=tuple(diagnostics),\n'
                                              '    )\n'
                                              '\n'
                                              '\n'
                                              'def atomic_write_bytes(path: Path, data: bytes) -> None:\n'
                                              '    fd, name = tempfile.mkstemp(prefix=f".{path.name}-", '
                                              'suffix=".tmp", dir=path.parent)\n'
                                              '    try:\n'
                                              '        with os.fdopen(fd, "wb") as stream:\n'
                                              '            stream.write(data)\n'
                                              '        os.replace(name, path)\n'
                                              '    finally:\n'
                                              '        if os.path.exists(name):\n'
                                              '            os.unlink(name)\n'
                                              '\n'
                                              '\n'
                                              'def load_alignment_artifact(song_dir: Path, *, verify_audio: '
                                              'bool = True) -> AlignmentArtifact | None:\n'
                                              '    """Return valid bound capture or None; never synthesize '
                                              'source identities."""\n'
                                              '    try:\n'
                                              '        data = (song_dir / "analysis.json").read_bytes()\n'
                                              '        header = json.loads(data)\n'
                                              '        if not header.get("alignment_id"):\n'
                                              '            return None\n'
                                              '        artifact = '
                                              'AlignmentArtifact.model_validate_json((song_dir / '
                                              '"alignment.json").read_bytes())\n'
                                              '        if (artifact.alignment_id != header["alignment_id"]\n'
                                              '                or artifact.analysis_sha256 != '
                                              'sha256(data).hexdigest()):\n'
                                              '            return None\n'
                                              '        if verify_audio:\n'
                                              '            name = header["audio_path"]\n'
                                              '            if Path(name).name != name or not '
                                              'isinstance(name, str):\n'
                                              '                return None\n'
                                              '            if fingerprint_file(song_dir / name).digest != '
                                              'artifact.audio_sha256:\n'
                                              '                return None\n'
                                              '        return artifact\n'
                                              '    except (OSError, ValueError, TypeError, AttributeError, '
                                              'KeyError, ZeroDivisionError):\n'
                                              '        return None\n',
 'tests/test_alignment_artifact.py': 'import hashlib\n'
                                     'import json\n'
                                     'from pathlib import Path\n'
                                     'import tempfile\n'
                                     'from types import SimpleNamespace as NS\n'
                                     'import unittest\n'
                                     '\n'
                                     'from taikolab.ingest.alignment.artifact import (\n'
                                     '    AlignmentArtifact, atomic_write_bytes, capture_artifact,\n'
                                     '    fingerprint_file, load_alignment_artifact,\n'
                                     ')\n'
                                     'from taikolab.ingest.alignment.score_map import build_score_map\n'
                                     'from taikolab.schemas import SongAnalysis\n'
                                     '\n'
                                     '\n'
                                     'def _fixture():\n'
                                     '    # Meter 4/4, 120 BPM, two complete bars and a short terminal bar.\n'
                                     '    score = build_score_map(NS(ticks_per_beat=480, type=1, tracks=[[\n'
                                     '        NS(type="note_on", time=240, channel=9, note=36, '
                                     'velocity=90),\n'
                                     '        NS(type="note_on", time=1800, channel=9, note=38, '
                                     'velocity=90),\n'
                                     '        NS(type="note_on", time=1920, channel=9, note=36, '
                                     'velocity=90),\n'
                                     '        NS(type="end_of_track", time=360),\n'
                                     '    ]]), source_sha256="a" * 64)\n'
                                     '    payload = dict(\n'
                                     '        score=score, track_names=("Drums",),\n'
                                     '        # First original bar split into two; last bar padded by legacy '
                                     'parser.\n'
                                     '        solver_bars=[(0, 1, 240, 4, 4), (1, 2, 240, 4, 4),\n'
                                     '                     (2, 4, 120, 4, 4), (4, 6, 120, 4, 4)],\n'
                                     '        # First solver span clipped out; retained last span clipped at '
                                     'audio duration.\n'
                                     '        kept_indices=[1, 2, 3],\n'
                                     '        warped_bars=[(0, 1, 240, 4, 4, 0, 1),\n'
                                     '                     (1, 3, 120, 4, 4, 1, 2),\n'
                                     '                     (3, 3.5, 120, 4, 4, 3, 2)],\n'
                                     '        score_knots=[0, 6], audio_knots=[-1, 5],\n'
                                     '        reference_duration=3.5, solver="manual-offset", '
                                     'ingest_mode="cpu_hpss",\n'
                                     '        alignment_id="fixture", '
                                     'analysis_bytes=b\'{"alignment_id":"fixture","audio_path":"mix.wav"}\',\n'
                                     '        audio_sha256=hashlib.sha256(b"audio").hexdigest(),\n'
                                     '        input_audio_sha256="b" * 64, gp_sha256="c" * 64,\n'
                                     '        gp_bar_meters={0: (4, 4), 1: (6, 8)},\n'
                                     '    )\n'
                                     '    return payload\n'
                                     '\n'
                                     '\n'
                                     'class AlignmentArtifactTests(unittest.TestCase):\n'
                                     '    def test_preserve_exact_raw_and_kept_lineage(self):\n'
                                     '        a = capture_artifact(**_fixture())\n'
                                     '        self.assertEqual([b.source_bar_ids for b in a.output_bars], '
                                     '[(0,), (1,), (2,)])\n'
                                     '        self.assertEqual([b.solver_bar_index for b in a.output_bars], '
                                     '[1, 2, 3])\n'
                                     '        self.assertEqual(a.output_bars[-1].lineage, "padded")\n'
                                     '        self.assertEqual(a.output_bars[-1].full_audio_end_sec, 5)\n'
                                     '        self.assertEqual(a.output_bars[-1].audio_end_sec, 3.5)\n'
                                     '        self.assertEqual(a.source_events[0].bar_fraction, "1/8")\n'
                                     '        self.assertEqual(a.source_events[-1].bar_id, 2)\n'
                                     '        self.assertEqual(a.source_bars[-1].end_tick, "4320")\n'
                                     '        self.assertIn("gp_raw_bar_count_or_indices_differ", '
                                     'a.diagnostics)\n'
                                     '        self.assertIn("gp_raw_meter_disagreement", a.diagnostics)\n'
                                     '        self.assertNotIn("legacy_gp_output_indices_not_raw_ids", '
                                     'a.diagnostics)\n'
                                     '        '
                                     'self.assertEqual(AlignmentArtifact.model_validate_json(a.model_dump_json()), '
                                     'a)\n'
                                     '\n'
                                     '    def '
                                     'test_split_lineage_repeats_original_id_and_flags_gp_index_shift(self):\n'
                                     '        p = _fixture()\n'
                                     '        p.update(kept_indices=[0, 1, 2, 3],\n'
                                     '                 score_knots=[0, 6], audio_knots=[0, 6],\n'
                                     '                 reference_duration=6,\n'
                                     '                 warped_bars=[(0, 1, 240, 4, 4, 0, 1),\n'
                                     '                              (1, 2, 240, 4, 4, 1, 1),\n'
                                     '                              (2, 4, 120, 4, 4, 2, 2),\n'
                                     '                              (4, 6, 120, 4, 4, 4, 2)])\n'
                                     '        a = capture_artifact(**p)\n'
                                     '        self.assertEqual([b.source_bar_ids for b in a.output_bars], '
                                     '[(0,), (0,), (1,), (2,)])\n'
                                     '        self.assertIn("legacy_gp_output_indices_not_raw_ids", '
                                     'a.diagnostics)\n'
                                     '\n'
                                     '    def test_crossing_legacy_bar_explicitly_marked(self):\n'
                                     '        p = _fixture()\n'
                                     '        p.update(solver_bars=[(0, 3, 80, 4, 4)],\n'
                                     '                 kept_indices=[0], warped_bars=[(0, 2, 80, 4, 4, -1, '
                                     '3)])\n'
                                     '        a = capture_artifact(**p)\n'
                                     '        self.assertEqual(a.output_bars[0].source_bar_ids, (0, 1))\n'
                                     '        self.assertEqual(a.output_bars[0].lineage, "crosses")\n'
                                     '\n'
                                     '    def test_nonmonotonic_warp_rejected(self):\n'
                                     '        for k in [[0, 0], [1, 0], [0, float("nan")]]:\n'
                                     '            p = _fixture()\n'
                                     '            p["audio_knots"] = k\n'
                                     '            with self.assertRaises(ValueError):\n'
                                     '                capture_artifact(**p)\n'
                                     '\n'
                                     '    def test_binding_rejects_stale_analysis_or_audio(self):\n'
                                     '        with tempfile.TemporaryDirectory() as d:\n'
                                     '            root = Path(d)\n'
                                     '            p = _fixture()\n'
                                     '            a = capture_artifact(**p)\n'
                                     '            atomic_write_bytes(root / "analysis.json", '
                                     'p["analysis_bytes"])\n'
                                     '            atomic_write_bytes(root / "alignment.json", '
                                     'a.model_dump_json().encode())\n'
                                     '            atomic_write_bytes(root / "mix.wav", b"audio")\n'
                                     '            self.assertEqual(load_alignment_artifact(root), a)\n'
                                     '            self.assertEqual(fingerprint_file(root / '
                                     '"mix.wav").digest, a.audio_sha256)\n'
                                     '            (root / "mix.wav").write_bytes(b"other")  # same size '
                                     'replacement\n'
                                     '            self.assertIsNone(load_alignment_artifact(root))\n'
                                     '            (root / "mix.wav").write_bytes(b"audio")\n'
                                     '            (root / "analysis.json").write_bytes(p["analysis_bytes"] + '
                                     'b" ")\n'
                                     '            self.assertIsNone(load_alignment_artifact(root))\n'
                                     '            (root / "analysis.json").write_bytes(p["analysis_bytes"])\n'
                                     '            (root / '
                                     '"alignment.json").write_text(\'{"schema_version":2}\')\n'
                                     '            self.assertIsNone(load_alignment_artifact(root))\n'
                                     '\n'
                                     '    def test_legacy_analysis_does_not_require_sidecar(self):\n'
                                     '        analysis = SongAnalysis(song_id="old", title="Old", '
                                     'audio_path="mix.wav", duration_sec=2)\n'
                                     '        self.assertIsNone(analysis.alignment_id)\n'
                                     '        with tempfile.TemporaryDirectory() as d:\n'
                                     '            root = Path(d)\n'
                                     '            (root / '
                                     '"analysis.json").write_text(analysis.model_dump_json())\n'
                                     '            self.assertIsNone(load_alignment_artifact(root))\n',
 'tests/test_alignment_artifact_ingest.py': '"""Real mido import integration; mock only expensive '
                                            'audio-analysis components."""\n'
                                            'from hashlib import sha256\n'
                                            'from pathlib import Path\n'
                                            'import tempfile\n'
                                            'import unittest\n'
                                            'from unittest.mock import patch\n'
                                            'import wave\n'
                                            '\n'
                                            'from taikolab.ingest.alignment.artifact import '
                                            'load_alignment_artifact\n'
                                            '\n'
                                            '\n'
                                            'class AlignmentArtifactIngestTests(unittest.TestCase):\n'
                                            '    def '
                                            'test_manual_import_captures_same_midi_and_recording_without_retiming(self):\n'
                                            '        import mido\n'
                                            '        from taikolab.ingest import tab_sync\n'
                                            '        from taikolab.schemas import StemPaths\n'
                                            '\n'
                                            '        with tempfile.TemporaryDirectory() as d:\n'
                                            '            root = Path(d)\n'
                                            '            audio = root / "mix.wav"\n'
                                            '            with wave.open(str(audio), "wb") as f:\n'
                                            '                f.setnchannels(1)\n'
                                            '                f.setsampwidth(2)\n'
                                            '                f.setframerate(8000)\n'
                                            '                f.writeframes(b"\\0\\0" * 40000)\n'
                                            '            midi_path = root / "score.mid"\n'
                                            '            mid = mido.MidiFile(ticks_per_beat=480)\n'
                                            '            tr = mid.add_track("Drums")\n'
                                            '            tr.extend([\n'
                                            '                mido.MetaMessage("set_tempo", tempo=500000, '
                                            'time=0),\n'
                                            '                mido.Message("note_on", channel=9, note=36, '
                                            'velocity=90, time=240),\n'
                                            '                mido.Message("note_off", channel=9, note=36, '
                                            'time=120),\n'
                                            '                mido.Message("note_on", channel=9, note=38, '
                                            'velocity=90, time=1800),\n'
                                            '                mido.Message("note_off", channel=9, note=38, '
                                            'time=120),\n'
                                            '                mido.MetaMessage("end_of_track", time=1560),\n'
                                            '            ])\n'
                                            '            mid.save(midi_path)\n'
                                            '            with patch.object(tab_sync, "discover_song_files", '
                                            'return_value=(audio, StemPaths())), \\\n'
                                            '                 patch.object(tab_sync, '
                                            '"_ensure_clean_simulator_audio", return_value=audio), \\\n'
                                            '                 patch.object(tab_sync, "get_audio_duration", '
                                            'return_value=5.0), \\\n'
                                            '                 patch.object(tab_sync, '
                                            '"configure_runtime_threads"), \\\n'
                                            '                 '
                                            'patch("taikolab.ingest.vocal_riff_tracker.ensure_energy_curve"):\n'
                                            '                analysis = tab_sync.import_midi_aligned(\n'
                                            '                    "fixture", root, midi_path, '
                                            'manual_offset_sec=0.25, device="cpu",\n'
                                            '                )\n'
                                            '            artifact = load_alignment_artifact(root)\n'
                                            '            self.assertIsNotNone(artifact)\n'
                                            '            self.assertEqual(artifact.alignment_id, '
                                            'analysis.alignment_id)\n'
                                            '            self.assertEqual(artifact.midi_sha256, '
                                            'sha256(midi_path.read_bytes()).hexdigest())\n'
                                            '            self.assertEqual(artifact.audio_sha256, '
                                            'sha256(audio.read_bytes()).hexdigest())\n'
                                            '            self.assertEqual(artifact.solver, "manual-offset")\n'
                                            '            '
                                            'self.assertEqual(artifact.source_events[0].bar_fraction, '
                                            '"1/8")\n'
                                            '            self.assertEqual([h.time_sec for h in '
                                            'analysis.drum_hits], [0.5, 2.5])\n'
                                            '            self.assertEqual([b.time_sec for b in '
                                            'analysis.beats if b.is_downbeat], [0.25, 2.25])\n'
                                            '            self.assertEqual([b.source_bar_ids for b in '
                                            'artifact.output_bars], [(0,), (1,)])\n'
                                            '            self.assertEqual([b.audio_start_sec for b in '
                                            'artifact.output_bars], [0.25, 2.25])\n'
                                            '            '
                                            'self.assertEqual(artifact.output_bars[-1].audio_end_sec, '
                                            '4.25)\n'}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, encoding="utf-8").stdout.strip()


def canonical(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def checked_path(root: Path, relative: str) -> Path:
    path = root / relative
    if not path.resolve().is_relative_to(root):
        raise RuntimeError(f"Unsafe path: {relative}")
    for parent in [path, *path.parents]:
        if parent == root:
            break
        if parent.is_symlink():
            raise RuntimeError(f"Refusing symlink: {parent}")
    return path


def atomic_replace(path: Path, contents: bytes) -> None:
    fd, name = tempfile.mkstemp(prefix=".taikolab-t22-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(contents)
        shutil.copymode(path, name)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def apply(check_only: bool) -> None:
    root = Path.cwd().resolve()
    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        raise RuntimeError("Run from the TaikoLab repository root")
    if git("branch", "--show-current") != BRANCH:
        raise RuntimeError(f"Switch to {BRANCH} first")
    for relative, expected in GUARDS.items():
        source = checked_path(root, relative)
        if not source.is_file() or blob_sha(canonical(source.read_bytes())) != expected:
            raise RuntimeError(f"Source checkpoint mismatch: {relative}; no changes made")

    new_files: dict[Path, bytes] = {}
    changed_files: dict[Path, tuple[bytes, bytes]] = {}
    for relative, (old_sha, new_sha, edits) in REPLACEMENTS.items():
        path = checked_path(root, relative)
        original = path.read_bytes()
        norm = canonical(original)
        seen = blob_sha(norm)
        if seen == new_sha:
            continue
        if seen != old_sha:
            raise RuntimeError(f"Unexpected source version: {relative}; no changes made")
        lines = norm.decode("utf-8").splitlines(keepends=True)
        for start, end, before, after in reversed(edits):
            if "".join(lines[start:end]) != before:
                raise RuntimeError(f"Patch landmark mismatch: {relative}")
            lines[start:end] = after.splitlines(keepends=True)
        replacement = "".join(lines)
        payload = replacement.encode("utf-8")
        if blob_sha(payload) != new_sha:
            raise RuntimeError(f"Generated replacement hash mismatch: {relative}")
        if path.suffix == ".py":
            compile(replacement, relative, "exec")
        if b"\r\n" in original:
            payload = payload.replace(b"\n", b"\r\n")
        changed_files[path] = (original, payload)

    for relative, content in NEW_FILES.items():
        path = checked_path(root, relative)
        payload = content.encode("utf-8")
        compile(content, relative, "exec")
        if path.exists():
            if not path.is_file() or canonical(path.read_bytes()) != payload:
                raise RuntimeError(f"Existing file differs: {relative}; no changes made")
        else:
            new_files[path] = payload

    if not changed_files and not new_files:
        print("T2.2a already applied; no changes made.")
        return
    print(f"Validated: {len(new_files)} new files, {len(changed_files)} updates")
    if check_only:
        print("Check only: no files changed.")
        return

    backup_base = checked_path(root, ".taikolab_patch_backup")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    backup = backup_base / f"T2_2a-alignment-capture-{stamp}"
    backup.mkdir(parents=True, exist_ok=False)
    for path in changed_files:
        dest = backup / path.relative_to(root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
    manifest = {
        "branch": BRANCH,
        "head": git("rev-parse", "HEAD"),
        "new_files": [p.relative_to(root).as_posix() for p in new_files],
        "backed_up_files": [p.relative_to(root).as_posix() for p in changed_files],
    }
    (backup / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                          encoding="utf-8")
    created: list[Path] = []
    updated: list[Path] = []
    try:
        for path, payload in new_files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                created.append(path)
                stream.write(payload)
        for path, (original, payload) in changed_files.items():
            if path.read_bytes() != original:
                raise RuntimeError(f"File changed during application: {path}")
            atomic_replace(path, payload)
            updated.append(path)
        for path, payload in new_files.items():
            if path.read_bytes() != payload:
                raise RuntimeError(f"Post-write verification failed: {path}")
        for path, (_, payload) in changed_files.items():
            if path.read_bytes() != payload:
                raise RuntimeError(f"Post-write verification failed: {path}")
    except BaseException:
        for path in reversed(updated):
            atomic_replace(path, changed_files[path][0])
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    print("T2.2a applied. Selected warp and source geometry now captured on new MIDI imports.")
    print("Solver selection, pin repair and quantizer unchanged. No dependency changes.")
    print(f"Backup/manifest: {backup.relative_to(root)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate without writing")
    args = parser.parse_args()
    try:
        apply(args.check)
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"Patch stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
