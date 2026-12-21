"""Conservative GP written-bar -> MIDI performed-bar -> output reconciliation.

Meter equality is structural evidence, not proof of recording identity.
Unsupported navigation or mismatched sequences are never guessed.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

from pydantic import BaseModel, ConfigDict
from taikolab.schemas import GpHints


class GpReconciliation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: str
    gp_count: int
    midi_count: int
    output_count: int
    gp_meters: tuple[tuple[int, int], ...] = ()
    # Entries are written GP bar indices in performed MIDI order.
    midi_to_gp: tuple[int | None, ...] = ()
    # One entry per output span; None means no unambiguous ownership.
    output_to_midi: tuple[int | None, ...] = ()
    positional_meter_conflicts: tuple[int, ...] = ()
    split_midi_bars: tuple[int, ...] = ()
    omitted_midi_bars: tuple[int, ...] = ()
    unsafe_output_bars: tuple[int, ...] = ()
    output_meter_conflicts: tuple[int, ...] = ()
    warnings: tuple[str, ...] = ()


def read_navigation(path: Path) -> tuple[tuple[tuple[int, int, int], ...], tuple[str, ...]]:
    """Only simple explicit GPIF repeats are understood. No implicit starts,
    nested repeats, alternate endings, DC/DS/coda or ambiguous counts."""
    try:
        with zipfile.ZipFile(path) as z:
            info = z.getinfo("Content/score.gpif")
            if info.file_size > 32 * 1024 * 1024:
                return (), ("gp_xml_too_large",)
            root = ET.fromstring(z.read(info))
    except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile, ET.ParseError):
        return (), ("gp_navigation_unavailable",)
    spans = []
    pending = None
    for idx, bar in enumerate(root.findall("./MasterBars/MasterBar")):
        if any(el.tag in {"AlternateEndings", "AlternateEnding", "Directions", "Direction"}
               and (len(el) or (el.text or "").strip() or el.attrib) for el in bar.iter()):
            return (), ("gp_complex_navigation",)
        repeat = bar.find("Repeat")
        if repeat is None:
            continue
        start, end = repeat.get("start", "false").lower(), repeat.get("end", "false").lower()
        if start not in ("true", "false") or end not in ("true", "false"):
            return (), ("gp_unknown_repeat_encoding",)
        if start == "true":
            if pending is not None:
                return (), ("gp_nested_repeat",)
            pending = idx
        if end == "true":
            try:
                count = int(repeat.get("count", ""))
            except ValueError:
                return (), ("gp_unknown_repeat_count",)
            if pending is None or not 2 <= count <= 16:
                return (), ("gp_ambiguous_repeat",)
            spans.append((pending, idx, count))
            pending = None
        elif start != "true":
            return (), ("gp_unknown_repeat_encoding",)
    if pending is not None:
        return (), ("gp_unclosed_repeat",)
    return tuple(spans), ()


def reconcile_gp(
    hints: GpHints, source_bars, solver_bars, kept_indices, warped_bars, *,
    repeats: tuple[tuple[int, int, int], ...] = (),
    navigation_warnings: tuple[str, ...] = (),
) -> GpReconciliation:
    """Source bars expose start_sec/end_sec/numerator/denominator.
    Never resolve a count mismatch by stretching a meter sequence."""
    raw = tuple(source_bars)
    n = len(raw)
    gp = hints.bar_meters
    dense = sorted(gp) == list(range(len(gp)))
    gm = tuple(gp[i] for i in sorted(gp))
    mm = tuple((b.numerator, b.denominator) for b in raw)
    conflicts = tuple(i for i, (g, m) in enumerate(zip(gm, mm)) if g != m) if dense else ()
    warnings = list(navigation_warnings)
    candidates = []
    if dense and gm and all(a > 0 and b > 0 for a, b in gm) and not warnings:
        literal = tuple(range(len(gm)))
        if gm == mm:
            candidates.append(("linear_meter_match", literal))
        if repeats:
            seq = []
            cursor = 0
            valid = True
            for start, end, count in repeats:
                if not cursor <= start <= end < len(gm) or not 2 <= count <= 16:
                    valid = False
                    break
                seq.extend(range(cursor, start))
                seq.extend(list(range(start, end + 1)) * count)
                cursor = end + 1
                if len(seq) > n:
                    valid = False
                    break
            if valid:
                seq.extend(range(cursor, len(gm)))
                if len(seq) == n and tuple(gm[i] for i in seq) == mm:
                    candidates.append(("expanded_repeat_meter_match", tuple(seq)))
    if not dense:
        warnings.append("gp_sparse_indices")
    if len(candidates) == 1:
        status, mapping = candidates[0]
    else:
        status = "ambiguous" if len(candidates) > 1 or warnings else "meter_or_count_mismatch"
        mapping = ()
    # Terminal/other partial bars are not inferred to represent pickups.
    if any(getattr(b, "partial", False) for b in raw):
        warnings.append("midi_partial_bars")
    eps = 1e-7
    ends = [b.end_sec for b in raw]
    owners, unsafe = [], []
    for oi, (si, wb) in enumerate(zip(kept_indices, warped_bars)):
        s, e = solver_bars[si][:2]
        j = bisect_right(ends, s + eps)
        # Only a contained, un-clipped solver span has unambiguous ownership.
        ws, we, _, _, _, full_s, full_d = wb
        if (j < n and s >= raw[j].start_sec - eps and e <= raw[j].end_sec + eps
                and e > s and abs(ws-full_s) <= eps and abs(we-(full_s+full_d)) <= eps):
            owners.append(j)
        else:
            owners.append(None)
            unsafe.append(oi)
    counts = Counter(i for i in owners if i is not None)
    output_conflicts = tuple(i for i, owner in enumerate(owners)
                             if owner is not None and tuple(warped_bars[i][3:5]) != mm[owner])
    return GpReconciliation(
        status=status, gp_count=len(gp), midi_count=n, output_count=len(warped_bars),
        gp_meters=gm, midi_to_gp=mapping, output_to_midi=tuple(owners),
        positional_meter_conflicts=conflicts,
        split_midi_bars=tuple(i for i in sorted(counts) if counts[i] > 1),
        omitted_midi_bars=tuple(i for i in range(n) if i not in counts),
        unsafe_output_bars=tuple(unsafe), output_meter_conflicts=output_conflicts,
        warnings=tuple(warnings),
    )


def project_gp_hints(hints: GpHints, report: GpReconciliation, source_bars,
                     solver_bars, kept_indices, warped_bars) -> GpHints | None:
    """Project flags onto all safe split spans. A section marker is assigned
    only to a retained exact raw downbeat, never to a clipped/split midpoint.
    Keep unresolved mappings diagnostic-only."""
    if not report.midi_to_gp:
        return None
    markers = {}
    for section in hints.sections:
        markers.setdefault(section.bar_idx, []).append(section)
    flags = {key: set(getattr(hints, key)) for key in
             ("accent_bars", "tremolo_bars", "palm_mute_bars")}
    projected = {key: [] for key in flags}
    sections = []
    for oi, raw_id in enumerate(report.output_to_midi):
        if raw_id is None:
            continue
        gi = report.midi_to_gp[raw_id]
        if gi is None:
            continue
        for key, indices in flags.items():
            if gi in indices:
                projected[key].append(oi)
        source_start = solver_bars[kept_indices[oi]][0]
        # A one-bar repeat does not create a new identical section for every play.
        repeated_single = (report.status == "musicxml_verified_written_mapping"
                           and raw_id > 0 and report.midi_to_gp[raw_id-1] == gi)
        if not repeated_single and abs(source_start - source_bars[raw_id].start_sec) <= 1e-7:
            for marker in markers.get(gi, ()):
                sections.append(marker.model_copy(update={
                    "bar_idx": oi, "time_sec": round(warped_bars[oi][0], 4),
                }))
    return hints.model_copy(update={
        **projected, "sections": sections,
        "bar_meters": {i: (b[3], b[4]) for i, b in enumerate(warped_bars)},
    })


def score_spans(score):
    from types import SimpleNamespace
    return tuple(SimpleNamespace(
        start_sec=score.seconds_at(b.start_tick), end_sec=score.seconds_at(b.end_tick),
        numerator=b.numerator, denominator=b.denominator, partial=b.is_partial,
    ) for b in score.bars)


def summarize(report: GpReconciliation) -> str:
    return (f"GP reconciliation: {report.status}; GP/MIDI/output "
            f"{report.gp_count}/{report.midi_count}/{report.output_count}; "
            f"{len(report.positional_meter_conflicts)} positional meter conflicts, "
            f"{len(report.split_midi_bars)} split, {len(report.omitted_midi_bars)} "
            f"without safe output, {len(report.unsafe_output_bars)} unsafe output spans, "
            f"{len(report.output_meter_conflicts)} output meter conflicts"
            + (f"; {', '.join(report.warnings)}" if report.warnings else ""))


def audit_workspace(folder: Path) -> GpReconciliation:
    """Read existing capture without audio decoding or writes. Verify GP
    fingerprint and analysis bytes; audio identity is not needed for this
    purely structural inspection."""
    from .artifact import load_alignment_artifact, fingerprint_file
    from taikolab.ingest.gp_parser import parse_gp_hints
    artifact = load_alignment_artifact(folder, verify_audio=False)
    if artifact is None:
        # Report why the structural audit refused rather than implying the
        # MIDI file itself is bad. Do not bypass binding or repair anything.
        import json
        from hashlib import sha256
        from .artifact import AlignmentArtifact
        analysis_file = folder / "analysis.json"
        sidecar = folder / "alignment.json"
        if not analysis_file.is_file():
            raise ValueError("analysis.json missing")
        if not sidecar.is_file():
            raise ValueError("alignment.json missing")
        payload = analysis_file.read_bytes()
        try:
            header = json.loads(payload)
        except (ValueError, UnicodeError) as exc:
            raise ValueError("analysis.json unreadable") from exc
        if not isinstance(header, dict) or not header.get("alignment_id"):
            raise ValueError("analysis has no captured alignment ID")
        try:
            captured = AlignmentArtifact.model_validate_json(sidecar.read_bytes())
        except ValueError as exc:
            raise ValueError("alignment sidecar schema or geometry invalid") from exc
        if captured.alignment_id != header["alignment_id"]:
            raise ValueError("analysis and sidecar alignment IDs differ")
        if captured.analysis_sha256 != sha256(payload).hexdigest():
            raise ValueError("analysis bytes changed since capture; sidecar stale")
        raise ValueError("No valid analysis-bound alignment artifact")
    matches = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".gp"
               and fingerprint_file(p).digest == artifact.gp_sha256]
    if len(matches) != 1:
        raise ValueError("No unique GP matching the captured fingerprint")
    gp = matches[0]
    repeats, warnings = read_navigation(gp)
    hints = parse_gp_hints(gp)
    # Reconstruct only retained solver spans; raw IDs and geometry are exact.
    solver = [(b.source_start_sec, b.source_end_sec) for b in artifact.output_bars]
    warped = [(b.audio_start_sec, b.audio_end_sec, b.bpm, b.numerator, b.denominator,
               b.full_audio_start_sec, b.full_audio_end_sec-b.full_audio_start_sec)
              for b in artifact.output_bars]
    return reconcile_gp(hints, artifact.source_bars, solver, range(len(solver)), warped,
                        repeats=repeats, navigation_warnings=warnings)


def main():
    parser = argparse.ArgumentParser(description="Read-only GP/MIDI structure audit")
    parser.add_argument("folders", type=Path, nargs="+")
    args = parser.parse_args()
    failures = 0
    for folder in args.folders:
        try:
            report = audit_workspace(folder)
            print(f"{folder.name}: {summarize(report)}")
            for label, indices in (("meter conflicts (positional)", report.positional_meter_conflicts),
                                   ("split MIDI bars", report.split_midi_bars),
                                   ("MIDI bars without safe output", report.omitted_midi_bars),
                                   ("unsafe output spans", report.unsafe_output_bars),
                                   ("output meter conflicts", report.output_meter_conflicts)):
                if indices:
                    print(f"  {label} (1-based): " + ", ".join(str(i+1) for i in indices))
        except (OSError, ValueError) as exc:
            print(f"{folder.name}: unavailable: {exc}")
            failures += 1
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
