"""Read-only MusicXML / raw MIDI / GP comparison. No audio or chart writes."""
from __future__ import annotations

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from bisect import bisect_right
from fractions import Fraction as F
import json
from pathlib import Path

from .musicxml_score import XmlScore, read_musicxml

_LIMIT = 24


def _indices(values):
    values = list(values)
    return {"count": len(values), "bars": [i + 1 for i in values[:_LIMIT]]}


def _drum_comparison(score, midi, tolerance_ticks=1):
    # Deduplicate simultaneous identical pitches; some exports layer tracks.
    # This is evidence only: a channel-10 hit need not be the same drum take.
    xml = defaultdict(set)
    unknown = grace = tied = 0
    for part in score.parts:
        for bar in part.measures:
            for n in bar.notes:
                if not n.percussion:
                    continue
                if n.grace:
                    grace += 1
                elif n.tie_stop:
                    tied += 1
                elif n.pitch is None:
                    unknown += 1
                else:
                    xml[n.pitch].add((bar.start + n.offset) * midi.ticks_per_quarter)
    mid = defaultdict(set)
    for e in midi.events:
        if e.channel == 9:
            mid[e.pitch].add(e.tick)
    nx, nm = sum(map(len, xml.values())), sum(map(len, mid.values()))
    matches = 0
    for pitch, positions in xml.items():
        target = sorted(mid[pitch])
        j = 0
        for pos in sorted(positions):
            j = bisect_left(target, pos - tolerance_ticks, lo=j)
            if j < len(target) and abs(target[j] - pos) <= tolerance_ticks:
                matches += 1
                j += 1
    return {"xml_known_hits": nx, "midi_channel_10_hits": nm,
            "unknown_xml_drum_pitch": unknown, "xml_grace_hits": grace,
            "xml_tie_continuations": tied, "matched_hits": matches,
            "xml_coverage": round(matches / nx, 4) if nx and nm else None,
            "midi_coverage": round(matches / nm, 4) if nx and nm else None,
            "tolerance_ticks": tolerance_ticks,
            "xml_pitches": sorted(xml), "midi_pitches": sorted(p for p in mid if mid[p])}


def compare_musicxml(score: XmlScore, midi, gp_meters=None):
    """Compare literal written geometry; never claim recording identity."""
    # The longest written part is a deterministic display reference only.
    ref = max(score.parts, key=lambda p: len(p.measures))
    bars = ref.measures
    other_conflicts = set()
    count_conflicts = []
    warnings = list(score.warnings)
    geometry_warnings = defaultdict(set)
    navigation = set()
    tempo = defaultdict(set)
    markers = defaultdict(set)
    tuplets = Counter()
    tuplet_bars = set()
    fermatas = set()
    for part in score.parts:
        if len(part.measures) != len(bars):
            count_conflicts.append(part.id)
        for b, r in zip(part.measures, bars):
            if (b.meter, b.start, b.duration) != (r.meter, r.start, r.duration):
                other_conflicts.add(b.index)
        for b in part.measures:
            for warning in b.warnings:
                geometry_warnings[warning].add(b.index)
            if b.navigation:
                navigation.add(b.index)
            if b.fermatas:
                fermatas.add(b.index)
            for offset, bpm in b.tempos:
                tempo[b.start + offset].add(bpm)
            markers[b.index].update(b.markers)
            for n in b.notes:
                if n.tuplet:
                    tuplets[f"{n.tuplet[0]}:{n.tuplet[1]}"] += 1
                    tuplet_bars.add(b.index)

    meter_conflicts, start_conflicts, duration_conflicts = [], [], []
    tpq = midi.ticks_per_quarter
    for x, m in zip(bars, midi.bars):
        if x.meter != (m.numerator, m.denominator):
            meter_conflicts.append(x.index)
        if abs(x.start * tpq - m.start_tick) > 1:
            start_conflicts.append(x.index)
        if abs(x.duration * tpq - (m.end_tick - m.start_tick)) > 1:
            duration_conflicts.append(x.index)

    midi_empty_tail = []
    occupied = {e.bar_id for e in midi.events}
    for m in reversed(midi.bars):
        if m.bar_id in occupied:
            break
        midi_empty_tail.append(m.bar_id)
    midi_empty_tail.reverse()
    fatal_geometry = {"empty_geometry", "overfull_measure", "mid_measure_meter_change",
                      "conflicting_staff_meters", "missing_or_unsupported_meter", "unsupported_meter"}
    geometry_uncertain = bool(other_conflicts or count_conflicts or
                              fatal_geometry.intersection(geometry_warnings))
    literal_match = (len(bars) == len(midi.bars) and not meter_conflicts
                     and not start_conflicts and not duration_conflicts)
    status = ("geometry_uncertain" if geometry_uncertain else
              "navigation_unresolved" if navigation else
              "literal_geometry_match" if literal_match else "literal_geometry_mismatch")
    gp = None
    if gp_meters:
        dense = sorted(gp_meters) == list(range(len(gp_meters)))
        gp = {"count": len(gp_meters), "dense_indices": dense,
              "positional_meter_conflicts": _indices(i for i,b in enumerate(bars)
                  if i in gp_meters and tuple(gp_meters[i]) != b.meter),
              "literal_count_match": len(gp_meters) == len(bars)}
    tempo_conflicts = [str(p) for p, values in sorted(tempo.items()) if len(values) > 1]
    tempo_deviations = []
    midi_tempos = getattr(midi, "tempo_points", ())
    midi_ticks = [p.tick for p in midi_tempos]
    for pos, values in sorted(tempo.items()):
        if len(values) != 1 or not midi_ticks or pos * tpq > midi.end_tick:
            continue
        # Nearest tick allows ordinary PPQ rounding at tempo boundaries.
        tick = round(pos * tpq)
        j = bisect_right(midi_ticks, tick) - 1
        if j < 0:
            continue
        bpm = float(next(iter(values)))
        midi_bpm = 60_000_000 / midi_tempos[j].microseconds_per_quarter
        if abs(bpm - midi_bpm) > max(.1, bpm * .001):
            tempo_deviations.append({"quarter": str(pos), "xml_bpm": round(bpm, 3),
                                     "midi_bpm": round(midi_bpm, 3)})
    return {
        "schema_version": 1, "status": status, "diagnostic_only": True,
        "xml_sha256": score.source_sha256, "midi_sha256": midi.source_sha256,
        "title": score.title, "reference_part": ref.id,
        "parts": [{"id": p.id, "name": p.name, "measures": len(p.measures)}
                  for p in score.parts],
        "xml_measures": len(bars), "midi_measures": len(midi.bars),
        "xml_meter_counts": dict(Counter(f"{b.meter[0]}/{b.meter[1]}" if b.meter else "unknown" for b in bars)),
        "xml_partial_bars": _indices(b.index for b in bars if b.nominal_duration is not None
                                    and b.duration < b.nominal_duration),
        "xml_implicit_bars": _indices(b.index for b in bars if b.implicit),
        "midi_partial_bars": _indices(b.bar_id for b in midi.bars if b.is_partial),
        "midi_empty_tail_bars": _indices(midi_empty_tail),
        "part_count_conflicts": count_conflicts, "part_geometry_conflicts": _indices(sorted(other_conflicts)),
        "midi_meter_conflicts": _indices(meter_conflicts),
        "midi_start_conflicts": _indices(start_conflicts),
        "midi_duration_conflicts": _indices(duration_conflicts),
        "navigation_bars": _indices(sorted(navigation)),
        "fermata_bars": _indices(sorted(fermatas)),
        "tuplet_note_counts": dict(tuplets), "tuplet_bars": _indices(sorted(tuplet_bars)),
        "tempo_positions": len(tempo),
        "conflicting_tempo_positions": tempo_conflicts[:_LIMIT],
        "tempo_deviation_count": len(tempo_deviations), "tempo_deviations": tempo_deviations[:_LIMIT],
        "rehearsal_markers": [{"bar": i + 1, "labels": sorted(labels)} for i,labels in sorted(markers.items()) if labels],
        "geometry_warnings": {w: _indices(sorted(ids)) for w, ids in sorted(geometry_warnings.items())},
        "warnings": warnings, "gp": gp,
        "drums": _drum_comparison(score, midi),
        # Full positional evidence in JSON only; not a resolved mapping.
        "xml_bar_geometry": [{"bar": b.index+1, "number": b.number,
                              "start_q": str(b.start), "length_q": str(b.duration),
                              "meter": b.meter, "groups": b.beat_groups,
                              "implicit": b.implicit} for b in bars],
        "midi_bar_geometry": [{"bar": b.bar_id+1, "start_q": str(F(b.start_tick)/tpq),
                               "length_q": str(F(b.end_tick-b.start_tick)/tpq),
                               "meter": [b.numerator,b.denominator]} for b in midi.bars],
    }


def audit_files(xml: Path, midi: Path, gp: Path | None = None):
    from .score_map import read_score_map
    score = read_musicxml(xml)
    midi_score = read_score_map(midi)
    gp_meters = None
    if gp is not None:
        from taikolab.ingest.gp_parser import parse_gp_hints
        gp_meters = parse_gp_hints(gp).bar_meters
    report = compare_musicxml(score, midi_score, gp_meters)
    if gp is not None and not gp_meters:
        report["warnings"].append("gp_meter_data_unavailable")
    return report


def _one(folder: Path, suffixes, required=True):
    found = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in suffixes)
    if len(found) > 1 or (required and not found):
        raise ValueError(f"Expected one {', '.join(sorted(suffixes))} file in {folder}; found {len(found)}")
    return found[0] if found else None


def summarize(r):
    d = r["drums"]
    def ratio(x):
        return "unavailable" if x is None else f"{x:.1%}"
    gp = r["gp"]
    lines = [f"{r['status']}: XML/MIDI/GP bars {r['xml_measures']}/{r['midi_measures']}/{gp['count'] if gp else 'n/a'}",
             f"  meters {r['xml_meter_counts']}; tuplets {r['tuplet_note_counts']}; tempo positions {r['tempo_positions']}",
             f"  drum onset+pitch overlap: XML {ratio(d['xml_coverage'])}, MIDI {ratio(d['midi_coverage'])}; "
             f"{d['matched_hits']} matches, {d['unknown_xml_drum_pitch']} unknown XML pitches"]
    for key in ("xml_partial_bars", "xml_implicit_bars", "midi_partial_bars", "midi_empty_tail_bars",
                "part_geometry_conflicts", "midi_meter_conflicts", "midi_start_conflicts",
                "midi_duration_conflicts", "navigation_bars", "fermata_bars", "tuplet_bars"):
        if r[key]["count"]:
            lines.append(f"  {key}: {r[key]['count']} (first bars: {r[key]['bars']})")
    for key in ("part_count_conflicts", "conflicting_tempo_positions", "warnings"):
        if r[key]:
            lines.append(f"  {key}: {r[key]}")
    for key, value in r["geometry_warnings"].items():
        lines.append(f"  {key}: {value['count']} (first bars: {value['bars']})")
    if r["tempo_deviation_count"]:
        lines.append(f"  XML/MIDI tempo deviations: {r['tempo_deviation_count']} (first: {r['tempo_deviations'][:3]})")
    if gp:
        lines.append(f"  GP positional meter conflicts: {gp['positional_meter_conflicts']}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="*", type=Path)
    parser.add_argument("--xml", type=Path)
    parser.add_argument("--midi", type=Path)
    parser.add_argument("--gp", type=Path)
    parser.add_argument("--json", action="store_true", help="Print reports as JSON to stdout")
    args = parser.parse_args(argv)
    if args.folders and any((args.xml, args.midi, args.gp)):
        parser.error("Use folders OR explicit --xml --midi [--gp]")
    if not args.folders and not (args.xml and args.midi):
        parser.error("Supply folders or explicit --xml and --midi")
    reports = []
    for folder in args.folders or [None]:
        try:
            if folder is None:
                x, m, g = args.xml, args.midi, args.gp
            else:
                x = _one(folder, {".xml", ".musicxml", ".mxl"})
                m = _one(folder, {".mid", ".midi"})
                g = _one(folder, {".gp", ".gp3", ".gp4", ".gp5", ".gpx"}, False)
            reports.append({"input": str(folder or x), **audit_files(x, m, g)})
        except (ValueError, OSError, EOFError, ArithmeticError) as exc:
            reports.append({"input": str(folder or args.xml), "error": str(exc)})
    if args.json:
        print(json.dumps(reports, indent=2))
    else:
        for report in reports:
            print(report["input"] + ": " + (report["error"] if "error" in report else summarize(report)))
    return int(any("error" in r for r in reports))


if __name__ == "__main__":
    raise SystemExit(main())
