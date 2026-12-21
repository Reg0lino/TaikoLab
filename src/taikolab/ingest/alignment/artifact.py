"""Versioned, read-only capture of the legacy import's selected timing map.

The sidecar is diagnostic until the MIDI quantizer and pin repair explicitly
adopt it. Binding to analysis bytes and audio content prevents stale use.
No confidence or ground-truth accuracy is implied by a captured warp.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from typing import Literal, Sequence

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .score_map import ScoreMap
from .gp_reconciliation import GpReconciliation
from .phase_audit import PhaseAudit


class _Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class SourceBarRecord(_Record):
    bar_id: int = Field(ge=0)
    start_tick: str
    end_tick: str
    nominal_end_tick: str
    numerator: int = Field(gt=0)
    denominator: int = Field(gt=0)
    start_sec: float
    end_sec: float
    partial: bool


class SourceEventRecord(_Record):
    track_index: int = Field(ge=0)
    message_index: int = Field(ge=0)
    channel: int = Field(ge=0, le=15)
    pitch: int = Field(ge=0, le=127)
    velocity: int = Field(gt=0, le=127)
    tick: int = Field(ge=0)
    bar_id: int = Field(ge=0)
    bar_fraction: str


class TempoRecord(_Record):
    tick: int = Field(ge=0)
    microseconds_per_quarter: int = Field(gt=0)
    elapsed_microseconds: str


class OutputBarRecord(_Record):
    output_index: int = Field(ge=0)
    solver_bar_index: int = Field(ge=0)
    source_start_sec: float
    source_end_sec: float
    source_bar_ids: tuple[int, ...]
    lineage: Literal["contained", "padded", "crosses", "unmapped"]
    full_audio_start_sec: float
    full_audio_end_sec: float
    audio_start_sec: float = Field(ge=0)
    audio_end_sec: float = Field(gt=0)
    numerator: int = Field(gt=0)
    denominator: int = Field(gt=0)
    bpm: float = Field(gt=0)

    @model_validator(mode="after")
    def check_ranges(self) -> OutputBarRecord:
        if (self.source_end_sec <= self.source_start_sec
                or self.full_audio_end_sec <= self.full_audio_start_sec
                or self.audio_end_sec <= self.audio_start_sec
                or self.audio_start_sec < self.full_audio_start_sec - 1e-8
                or self.audio_end_sec > self.full_audio_end_sec + 1e-8):
            raise ValueError("Invalid captured measure span")
        if self.lineage in ("contained", "padded") and len(self.source_bar_ids) != 1:
            raise ValueError("Expected one raw source bar")
        if self.lineage == "crosses" and len(self.source_bar_ids) < 2:
            raise ValueError("Crossing span must overlap multiple raw source bars")
        if self.lineage == "unmapped" and self.source_bar_ids:
            raise ValueError("Unmapped span cannot have source bar IDs")
        return self


class AlignmentArtifact(_Record):
    schema_version: Literal[1] = 1
    alignment_id: str = Field(min_length=1)
    analysis_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    midi_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    audio_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_audio_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    gp_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    reference_duration_sec: float = Field(gt=0)
    solver: Literal["manual-offset", "rolling-dp", "synctoolbox-dtw"]
    ingest_mode: str
    ticks_per_quarter: int = Field(gt=0)
    source_end_tick: int = Field(ge=0)
    track_names: tuple[str, ...]
    source_bars: tuple[SourceBarRecord, ...]
    source_events: tuple[SourceEventRecord, ...]
    source_tempos: tuple[TempoRecord, ...]
    score_knots_sec: tuple[float, ...]
    audio_knots_sec: tuple[float, ...]
    output_bars: tuple[OutputBarRecord, ...]
    diagnostics: tuple[str, ...] = ()
    gp_reconciliation: GpReconciliation | None = None
    # Optional, non-authoritative evidence; old sidecars load with None.
    phase_audit: PhaseAudit | None = None

    @model_validator(mode="after")
    def check_geometry(self) -> AlignmentArtifact:
        m, a = self.score_knots_sec, self.audio_knots_sec
        if len(m) != len(a) or len(m) < 2:
            raise ValueError("Alignment requires paired warp knots")
        if any(y <= x for xs in (m, a) for x, y in zip(xs, xs[1:])):
            raise ValueError("Alignment warp must be strictly monotonic")
        if [b.bar_id for b in self.source_bars] != list(range(len(self.source_bars))):
            raise ValueError("Invalid source bar IDs")
        previous_end = Fraction(0)
        for b in self.source_bars:
            start, end, nominal = map(Fraction, (b.start_tick, b.end_tick, b.nominal_end_tick))
            if start != previous_end or not start < end <= nominal:
                raise ValueError("Invalid raw score bar geometry")
            if b.partial != (end != nominal) or b.end_sec <= b.start_sec:
                raise ValueError("Invalid raw score bar timing")
            previous_end = end
        if previous_end != self.source_end_tick:
            raise ValueError("Raw score bars do not cover the source")
        tempos = [p.tick for p in self.source_tempos]
        if not tempos or tempos[0] != 0 or any(y <= x for x, y in zip(tempos, tempos[1:])):
            raise ValueError("Invalid source tempo map")
        ids = set()
        for e in self.source_events:
            id_ = (e.track_index, e.message_index)
            if (id_ in ids or e.bar_id >= len(self.source_bars)
                    or e.track_index >= len(self.track_names)):
                raise ValueError("Invalid source event identity")
            raw = self.source_bars[e.bar_id]
            start, end = Fraction(raw.start_tick), Fraction(raw.end_tick)
            if not start <= e.tick < end or Fraction(e.bar_fraction) != (e.tick - start) / (end - start):
                raise ValueError("Invalid source event membership")
            ids.add(id_)
        if [b.output_index for b in self.output_bars] != list(range(len(self.output_bars))):
            raise ValueError("Invalid output measure indices")
        if any(y.solver_bar_index <= x.solver_bar_index
               or y.audio_start_sec < x.audio_end_sec - 1e-8
               for x, y in zip(self.output_bars, self.output_bars[1:])):
            raise ValueError("Overlapping or unordered output measures")
        if any(b.audio_end_sec > self.reference_duration_sec + 1e-8
               or any(i < 0 or i >= len(self.source_bars) for i in b.source_bar_ids)
               for b in self.output_bars):
            raise ValueError("Output measure exceeds source/reference geometry")
        return self


@dataclass(frozen=True)
class FileIdentity:
    digest: str
    size: int
    mtime_ns: int

    def still_matches_stat(self, path: Path) -> bool:
        st = path.stat()
        return (st.st_size, st.st_mtime_ns) == (self.size, self.mtime_ns)


def fingerprint_file(path: Path) -> FileIdentity:
    st = path.stat()
    digest = sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    result = FileIdentity(digest.hexdigest(), st.st_size, st.st_mtime_ns)
    if not result.still_matches_stat(path):
        raise ValueError("File changed during fingerprinting")
    return result


def capture_artifact(
    *,
    score: ScoreMap,
    track_names: Sequence[str],
    solver_bars: Sequence[tuple[float, float, float, int, int]],
    warped_bars: Sequence[tuple[float, float, float, int, int, float, float]],
    kept_indices: Sequence[int],
    score_knots: Sequence[float],
    audio_knots: Sequence[float],
    reference_duration: float,
    solver: Literal["manual-offset", "rolling-dp", "synctoolbox-dtw"],
    ingest_mode: str,
    alignment_id: str,
    analysis_bytes: bytes,
    audio_sha256: str,
    input_audio_sha256: str,
    gp_sha256: str | None = None,
    gp_bar_meters: dict[int, tuple[int, int]] | None = None,
    gp_reconciliation: GpReconciliation | None = None,
) -> AlignmentArtifact:
    """Describe what the existing solver actually retained; do not fix it here."""
    if score.source_sha256 is None:
        raise ValueError("Source score must have a real MIDI fingerprint")
    if len(warped_bars) != len(kept_indices):
        raise ValueError("Missing exact solver-to-output lineage")
    source_bars = tuple(SourceBarRecord(
        bar_id=b.bar_id, start_tick=str(b.start_tick), end_tick=str(b.end_tick),
        nominal_end_tick=str(b.nominal_end_tick), numerator=b.numerator,
        denominator=b.denominator, start_sec=score.seconds_at(b.start_tick),
        end_sec=score.seconds_at(b.end_tick), partial=b.is_partial,
    ) for b in score.bars)
    source_events = tuple(SourceEventRecord(
        track_index=e.track_index, message_index=e.message_index,
        channel=e.channel, pitch=e.pitch, velocity=e.velocity, tick=e.tick,
        bar_id=e.bar_id, bar_fraction=str(e.bar_fraction),
    ) for e in score.events)
    source_tempos = tuple(TempoRecord(
        tick=p.tick, microseconds_per_quarter=p.microseconds_per_quarter,
        elapsed_microseconds=str(p.elapsed_microseconds),
    ) for p in score.tempo_points)

    eps = 1e-7
    raw_ends = [b.end_sec for b in source_bars]
    outputs = []
    for oi, (si, wb) in enumerate(zip(kept_indices, warped_bars)):
        if not 0 <= si < len(solver_bars):
            raise ValueError("Invalid solver bar index")
        s, e, _, _, _ = solver_bars[si]
        ws, we, bpm, n, d, full_start, full_duration = wb
        overlaps = []
        i = bisect_right(raw_ends, s + eps)
        while i < len(source_bars) and source_bars[i].start_sec < e - eps:
            overlaps.append(i)
            i += 1
        if not overlaps:
            lineage = "unmapped"
        elif len(overlaps) > 1:
            lineage = "crosses"
        else:
            raw = source_bars[overlaps[0]]
            lineage = ("contained" if s >= raw.start_sec - eps and e <= raw.end_sec + eps
                       else "padded")
        outputs.append(OutputBarRecord(
            output_index=oi, solver_bar_index=si, source_start_sec=s,
            source_end_sec=e, source_bar_ids=tuple(overlaps), lineage=lineage,
            full_audio_start_sec=full_start, full_audio_end_sec=full_start + full_duration,
            audio_start_sec=ws, audio_end_sec=we, numerator=n, denominator=d, bpm=bpm,
        ))
    diagnostics = []
    if not outputs:
        diagnostics.append("no_output_measures")
    if any(b.lineage != "contained" for b in outputs):
        diagnostics.append("legacy_output_geometry_differs_from_source")
    if gp_bar_meters:
        if set(gp_bar_meters) != set(range(len(source_bars))):
            diagnostics.append("gp_raw_bar_count_or_indices_differ")
        if any(i < len(source_bars) and meter !=
               (source_bars[i].numerator, source_bars[i].denominator)
               for i, meter in gp_bar_meters.items() if i >= 0):
            diagnostics.append("gp_raw_meter_disagreement")
        if any(b.source_bar_ids != (b.output_index,) for b in outputs):
            diagnostics.append("legacy_gp_output_indices_not_raw_ids")
    elif gp_sha256 is not None:
        diagnostics.append("gp_meter_hints_unavailable")
    return AlignmentArtifact(
        alignment_id=alignment_id, analysis_sha256=sha256(analysis_bytes).hexdigest(),
        midi_sha256=score.source_sha256, audio_sha256=audio_sha256,
        input_audio_sha256=input_audio_sha256, gp_sha256=gp_sha256,
        reference_duration_sec=reference_duration, solver=solver, ingest_mode=ingest_mode,
        ticks_per_quarter=score.ticks_per_quarter, source_end_tick=score.end_tick,
        track_names=tuple(track_names), source_bars=source_bars, source_events=source_events,
        source_tempos=source_tempos, score_knots_sec=tuple(map(float, score_knots)),
        audio_knots_sec=tuple(map(float, audio_knots)), output_bars=tuple(outputs),
        diagnostics=tuple(diagnostics), gp_reconciliation=gp_reconciliation,
    )


def atomic_write_bytes(path: Path, data: bytes) -> None:
    fd, name = tempfile.mkstemp(prefix=f".{path.name}-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def load_alignment_artifact(song_dir: Path, *, verify_audio: bool = True) -> AlignmentArtifact | None:
    """Return valid bound capture or None; never synthesize source identities."""
    try:
        data = (song_dir / "analysis.json").read_bytes()
        header = json.loads(data)
        if not header.get("alignment_id"):
            return None
        artifact = AlignmentArtifact.model_validate_json((song_dir / "alignment.json").read_bytes())
        if (artifact.alignment_id != header["alignment_id"]
                or artifact.analysis_sha256 != sha256(data).hexdigest()):
            return None
        if verify_audio:
            name = header["audio_path"]
            if Path(name).name != name or not isinstance(name, str):
                return None
            if fingerprint_file(song_dir / name).digest != artifact.audio_sha256:
                return None
        return artifact
    except (OSError, ValueError, TypeError, AttributeError, KeyError, ZeroDivisionError):
        return None
