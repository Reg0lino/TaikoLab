"""MX2: diagnostic written-to-performed mapping for explicit simple repeats.

No audio, no edits, no automatic correction. Only a fully verified literal
or explicitly expanded sequence can produce a candidate MIDI->XML map.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left
from collections import defaultdict
from fractions import Fraction as F
import json
from pathlib import Path

from .musicxml_score import read_musicxml
from .musicxml_audit import _one

MAX_REPEAT = 32
MAX_PERFORMED_BARS = 20000
BAD_GEOMETRY = {"empty_geometry", "overfull_measure", "mid_measure_meter_change",
                "conflicting_staff_meters", "missing_or_unsupported_meter", "unsupported_meter"}


def performed_order(score):
    """Return (written indices in performed order, explicit repeat spans).

    Allow agreeing navigation or a single annotated part. Reject alternate
    endings, jumps, nested/implicit/unclosed repeats and contradictory parts.
    'times' denotes total plays, not extra repeats.
    """
    bars = score.parts[0].measures
    if not bars or len(bars) > MAX_PERFORMED_BARS:
        raise ValueError("Unsupported written measure count")
    geometry = [(b.meter, b.start, b.duration) for b in bars]
    navigation = None
    for part in score.parts:
        if [(b.meter, b.start, b.duration) for b in part.measures] != geometry:
            raise ValueError("Part geometry disagrees")
        if any(BAD_GEOMETRY.intersection(b.warnings) or b.meter is None
               or b.duration <= 0 for b in part.measures):
            raise ValueError("Unresolved measure geometry")
        nav = tuple(b.navigation for b in part.measures)
        if any(nav):
            if navigation is not None and nav != navigation:
                raise ValueError("Part navigation disagrees")
            navigation = nav
    pending = None
    repeats = []
    order = []
    cursor = 0
    for i, tokens in enumerate(navigation or ((),) * len(bars)):
        for token in tokens:
            if token == "repeat:forward:default":
                if pending is not None:
                    raise ValueError("Nested or duplicate repeat start")
                pending = i
            elif token.startswith("repeat:backward:"):
                raw = token.rsplit(":", 1)[-1]
                try:
                    count = 2 if raw == "default" else int(raw)
                except ValueError as exc:
                    raise ValueError("Unknown repeat count") from exc
                if pending is None or not cursor <= pending <= i or not 2 <= count <= MAX_REPEAT:
                    raise ValueError("Ambiguous or excessive repeat")
                order.extend(range(cursor, pending))
                span = i - pending + 1
                if len(order) + span * count > MAX_PERFORMED_BARS:
                    raise ValueError("Expanded score too large")
                order.extend(list(range(pending, i + 1)) * count)
                repeats.append((pending, i, count))
                pending = None
                cursor = i + 1
            else:
                raise ValueError("Unsupported navigation: " + token)
    if pending is not None:
        raise ValueError("Unclosed repeat")
    order.extend(range(cursor, len(bars)))
    if len(order) > MAX_PERFORMED_BARS:
        raise ValueError("Expanded score too large")
    return tuple(order), tuple(repeats)


def _pitch_matches(source, target, tolerance):
    """Monotone one-to-one matches within each pitch; simultaneous duplicates
    are collapsed upstream. Tolerance is measured in original MIDI ticks."""
    matched = 0
    for pitch, positions in source.items():
        right = sorted(target.get(pitch, ()))
        j = 0
        for pos in sorted(positions):
            j = bisect_left(right, pos - tolerance, lo=j)
            if j < len(right) and abs(right[j] - pos) <= tolerance:
                matched += 1
                j += 1
    return matched


def _ratio(n, d):
    return round(n/d, 4) if d else None


def drum_evidence(score, midi, order):
    tpq = midi.ticks_per_quarter
    written = [defaultdict(set) for _ in score.parts[0].measures]
    unknown = [0] * len(written)
    for part in score.parts:
        for b in part.measures:
            for n in b.notes:
                if n.percussion and not n.grace and not n.tie_stop:
                    if n.pitch is None:
                        unknown[b.index] += 1
                    else:
                        written[b.index][n.pitch].add(n.offset * tpq)
    performed = [defaultdict(set) for _ in midi.bars]
    for e in midi.events:
        if e.channel == 9:
            performed[e.bar_id][e.pitch].add(e.tick - midi.bars[e.bar_id].start_tick)
    total_x = total_m = exact = near = 0
    uncertain = []
    details = []
    # Strict exporter-rounding agreement and separate coarse diagnostic
    # (1/48 quarter), never used to accept geometry or alter note timing.
    loose = max(F(1), F(tpq, 48))
    for i, wi in enumerate(order):
        x, m = written[wi], performed[i]
        nx, nm = sum(map(len, x.values())), sum(map(len, m.values()))
        hit = _pitch_matches(x, m, 1)
        close = _pitch_matches(x, m, loose)
        total_x += nx
        total_m += nm
        exact += hit
        near += close
        row = {"midi_bar": i+1, "xml_bar": wi+1, "xml_hits": nx, "midi_hits": nm,
               "unknown_xml_hits": unknown[wi], "matched": hit, "near_matched": close}
        details.append(row)
        if max(nx, nm) and (hit < .8 * max(nx, nm) or unknown[wi]):
            uncertain.append(row)
    return {"xml_hits": total_x, "midi_hits": total_m, "matched": exact,
            "unknown_xml_hits": sum(unknown[i] for i in order),
            "xml_coverage": _ratio(exact, total_x), "midi_coverage": _ratio(exact, total_m),
            "near_xml_coverage": _ratio(near, total_x), "near_midi_coverage": _ratio(near, total_m),
            "strict_tolerance_ticks": 1, "near_tolerance_ticks": str(loose),
            "low_agreement_bar_count": len(uncertain), "low_agreement_bars": uncertain[:24],
            "bars": details}


def reconcile(score, midi, gp_meters=None):
    bars = score.parts[0].measures
    report = {"schema_version": 1, "diagnostic_only": True,
              "xml_sha256": score.source_sha256, "midi_sha256": midi.source_sha256,
              "written_count": len(bars), "midi_count": len(midi.bars),
              "warnings": list(score.warnings), "midi_to_xml": [], "repeat_spans": []}
    if gp_meters is not None:
        report["gp_written_meter_match"] = (
            len(gp_meters) == len(bars) and
            all(tuple(gp_meters.get(i, ())) == b.meter for i, b in enumerate(bars)))
    try:
        order, repeats = performed_order(score)
    except ValueError as exc:
        return {**report, "status": "unresolved_navigation_or_geometry", "reason": str(exc)}
    report["performed_count"] = len(order)
    report["repeat_spans"] = [{"start_bar": a+1, "end_bar": b+1, "total_plays": c}
                              for a,b,c in repeats]
    # A strictly monotone cumulative quarter clock. Never stretch a score
    # measure to fit MIDI; tolerate at most one tick of PPQ rounding.
    position = F(0)
    conflicts = []
    tpq = midi.ticks_per_quarter
    for i, wi in enumerate(order[:len(midi.bars)]):
        x, m = bars[wi], midi.bars[i]
        expected_start = position * tpq
        position += x.duration
        expected_end = position * tpq
        if (x.meter != (m.numerator, m.denominator) or
                abs(expected_start - m.start_tick) > 1 or abs(expected_end - m.end_tick) > 1):
            conflicts.append({"midi_bar": i+1, "xml_bar": wi+1, "xml_meter": x.meter,
                              "midi_meter": [m.numerator, m.denominator],
                              "xml_start_q": str(expected_start/tpq),
                              "midi_start_q": str(F(m.start_tick)/tpq),
                              "xml_length_q": str(x.duration),
                              "midi_length_q": str(F(m.end_tick-m.start_tick)/tpq)})
    tail = midi.bars[len(order):]
    occupied = {e.bar_id for e in midi.events}
    tail_has_notes = any(b.bar_id in occupied for b in tail)
    report["geometry_conflict_count"] = len(conflicts)
    report["geometry_conflicts"] = conflicts[:24]
    report["unmapped_midi_tail"] = [b.bar_id+1 for b in tail]
    report["unmapped_tail_has_notes"] = tail_has_notes
    if len(order) > len(midi.bars) or conflicts or tail_has_notes:
        return {**report, "status": "performed_geometry_mismatch",
                "reason": "Count, meter, geometry, or nonempty trailing MIDI bars disagree"}
    report["midi_to_xml"] = [i+1 for i in order] + [None] * len(tail)
    report["drums"] = drum_evidence(score, midi, order)
    report["status"] = "expanded_geometry_match" if repeats else "literal_geometry_match"
    if tail:
        report["warnings"].append("unmatched_empty_midi_tail_not_mapped")
    # Geometry match is not a recording match, and no production caller uses it.
    return report


def audit_files(xml, midi, gp=None):
    from .score_map import read_score_map
    gp_meters = None
    if gp is not None:
        from taikolab.ingest.gp_parser import parse_gp_hints
        gp_meters = parse_gp_hints(gp).bar_meters
    return reconcile(read_musicxml(xml), read_score_map(midi), gp_meters)


def summarize(r):
    lines = [f"{r['status']}: written/performed/MIDI {r['written_count']}/{r.get('performed_count','?')}/{r['midi_count']}"]
    if r["repeat_spans"]:
        lines.append(f"  repeats: {r['repeat_spans']}")
    if "gp_written_meter_match" in r:
        lines.append(f"  GP written meter match: {r['gp_written_meter_match']}")
    if r.get("geometry_conflict_count"):
        lines.append(f"  geometry conflicts: {r['geometry_conflict_count']}; first: {r['geometry_conflicts'][:3]}")
    if r.get("unmapped_midi_tail"):
        lines.append(f"  unmapped MIDI tail (1-based): {r['unmapped_midi_tail']}; contains notes: {r['unmapped_tail_has_notes']}")
    if r.get("reason"):
        lines.append("  " + r["reason"])
    if "drums" in r:
        d = r["drums"]
        def fmt(v): return f"{v:.1%}" if v is not None else "n/a"
        lines.append(f"  drum overlap after mapping: XML {fmt(d['xml_coverage'])}, MIDI {fmt(d['midi_coverage'])}; {d['matched']} matches")
        lines.append(f"  near overlap: XML {fmt(d['near_xml_coverage'])}, MIDI {fmt(d['near_midi_coverage'])}; unknown XML hits {d['unknown_xml_hits']}")
        lines.append(f"  low-agreement bars: {d['low_agreement_bar_count']}; first MIDI bars: {[b['midi_bar'] for b in d['low_agreement_bars']]}")
        lines.append(f"  first MIDI->XML bar IDs: {r['midi_to_xml'][:16]}")
    if r["warnings"]:
        lines.append(f"  warnings: {r['warnings']}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="*", type=Path)
    parser.add_argument("--xml", type=Path)
    parser.add_argument("--midi", type=Path)
    parser.add_argument("--gp", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.folders and any((args.xml, args.midi, args.gp)):
        parser.error("Use folders OR explicit --xml --midi [--gp]")
    if not args.folders and not (args.xml and args.midi):
        parser.error("Supply folders or explicit --xml and --midi")
    reports = []
    for folder in args.folders or [None]:
        path = str(folder or args.xml)
        try:
            if folder is None:
                x,m,g = args.xml,args.midi,args.gp
            else:
                x = _one(folder,{".xml",".musicxml",".mxl"})
                m = _one(folder,{".mid",".midi"})
                g = _one(folder,{".gp",".gp3",".gp4",".gp5",".gpx"},False)
            reports.append({"input":path,**audit_files(x,m,g)})
        except (OSError, ValueError, EOFError, ArithmeticError) as exc:
            reports.append({"input":path,"error":str(exc)})
    if args.json:
        print(json.dumps(reports,indent=2))
    else:
        for r in reports:
            print(r["input"] + ": " + (r["error"] if "error" in r else summarize(r)))
    return int(any("error" in r for r in reports))


if __name__ == "__main__":
    raise SystemExit(main())
