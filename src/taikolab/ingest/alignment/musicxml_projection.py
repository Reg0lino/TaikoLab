"""MX3a: project verified written identities onto a captured output grid.

Read-only shadow audit. A valid score map never proves audio synchronization.
No chart, sidecar, audio, or importer mutation.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from fractions import Fraction as F
from pathlib import Path
import json

from .musicxml_score import read_musicxml
from .musicxml_reconciliation import reconcile


def _ratio(a, b):
    return round(a / b, 4) if b else None


def onset_evidence(score, midi, mapping):
    """Compare distinct attack positions independently of drum pitch.

    Same-position/pitch duplicates are collapsed exactly as in MX2.
    Only isolated unmatched pitch pairs are counted as possible substitutions.
    Never learn a remapping from these counts automatically.
    """
    xml = [defaultdict(set) for _ in score.parts[0].measures]
    unknown = 0
    for p in score.parts:
        for b in p.measures:
            for n in b.notes:
                if n.percussion and not n.grace and not n.tie_stop:
                    if n.pitch is None:
                        unknown += 1
                    else:
                        xml[b.index][n.offset * midi.ticks_per_quarter].add(n.pitch)
    mid = [defaultdict(set) for _ in midi.bars]
    for n in midi.events:
        if n.channel == 9:
            mid[n.bar_id][n.tick - midi.bars[n.bar_id].start_tick].add(n.pitch)
    x_total = m_total = matched = x_hits = m_hits = hit_matches = same_pitch = 0
    substitutions = Counter()
    for i, wi in enumerate(mapping):
        if wi is None:
            continue
        x, m = xml[wi-1], mid[i]
        x_total += len(x)
        m_total += len(m)
        x_hits += sum(map(len, x.values()))
        m_hits += sum(map(len, m.values()))
        xs, ms = sorted(x), sorted(m)
        a = b = 0
        while a < len(xs) and b < len(ms):
            xp, mp = xs[a], ms[b]
            if xp < mp - 1:
                a += 1
            elif mp < xp - 1:
                b += 1
            else:
                matched += 1
                hit_matches += min(len(x[xp]), len(m[mp]))
                same_pitch += len(x[xp] & m[mp])
                only_x, only_m = x[xp] - m[mp], m[mp] - x[xp]
                if len(only_x) == len(only_m) == 1:
                    substitutions[(next(iter(only_x)), next(iter(only_m)))] += 1
                a += 1
                b += 1
    return {"xml_onsets": x_total, "midi_onsets": m_total, "matched_onsets": matched,
            "xml_onset_coverage": _ratio(matched, x_total),
            "midi_onset_coverage": _ratio(matched, m_total),
            "xml_pitch_agnostic_hit_coverage": _ratio(hit_matches, x_hits),
            "midi_pitch_agnostic_hit_coverage": _ratio(hit_matches, m_hits),
            "same_pitch_hits_at_paired_onsets": same_pitch,
            "unknown_written_pitches": unknown,
            "likely_pitch_substitutions": [
                {"xml_pitch": x, "midi_pitch": m, "count": n}
                for (x,m),n in substitutions.most_common(12)]}


def project_geometry(score, midi, mapping, artifact, gp_sections=()):
    """Classify exact, split, crossing, clipped and omitted output geometry.

    All returned identifiers are 1-based for humans. Only a single complete,
    unclipped, same-meter span is eligible for projection of authored metadata.
    """
    if artifact.midi_sha256 != midi.source_sha256:
        raise ValueError("Captured alignment and MIDI fingerprints differ")
    if len(artifact.source_bars) != len(midi.bars) or len(mapping) != len(midi.bars):
        raise ValueError("Source map length differs from captured alignment")
    if artifact.ticks_per_quarter != midi.ticks_per_quarter:
        raise ValueError("Source PPQ differs from captured alignment")
    for a,m in zip(artifact.source_bars,midi.bars):
        if (F(a.start_tick), F(a.end_tick), a.numerator, a.denominator) != (
                m.start_tick,m.end_tick,m.numerator,m.denominator):
            raise ValueError("Captured source geometry differs from MIDI")
    eps = 1e-7
    by_source = defaultdict(list)
    for b in artifact.output_bars:
        for raw in b.source_bar_ids:
            by_source[raw].append(b)
    events = Counter(n.bar_id for n in midi.events)
    rows, omissions, split, unsafe, exact, conflicts = [], [], [], [], [], []
    unmapped_output = []
    for b in artifact.output_bars:
        if not b.source_bar_ids or all(mapping[i] is None for i in b.source_bar_ids):
            unmapped_output.append(b.output_index+1)
    markers = defaultdict(list)
    for s in gp_sections:
        markers[s.bar_idx+1].append(s.label)
    projections, unresolved_markers = [], []
    tuplet_output = []
    compound_output = []
    for i, wi in enumerate(mapping):
        if wi is None:
            continue
        raw = artifact.source_bars[i]
        spans = by_source[i]
        row = {"midi_bar": i+1,"xml_bar": wi,
               "output_bars":[b.output_index+1 for b in spans],"raw_note_ons":events[i]}
        for b in spans:
            if tuple(b.source_bar_ids) == (i,) and (b.numerator,b.denominator)!=(raw.numerator,raw.denominator):
                conflicts.append({"midi_bar":i+1,"output_bar":b.output_index+1,
                                  "source_meter":[raw.numerator,raw.denominator],
                                  "output_meter":[b.numerator,b.denominator]})
        if not spans:
            status = "omitted"
            omissions.append(row)
        elif len(spans) > 1:
            status = "split_or_shared"
            split.append(row)
        else:
            b = spans[0]
            full = (b.lineage == "contained" and tuple(b.source_bar_ids) == (i,)
                    and abs(b.source_start_sec-raw.start_sec) <= eps
                    and abs(b.source_end_sec-raw.end_sec) <= eps
                    and abs(b.audio_start_sec-b.full_audio_start_sec) <= eps
                    and abs(b.audio_end_sec-b.full_audio_end_sec) <= eps)
            same_meter = (b.numerator,b.denominator)==(raw.numerator,raw.denominator)
            if full and same_meter:
                status = "exact"
                exact.append(row)
                notes = [n for p in score.parts for n in p.measures[wi-1].notes]
                if any(n.tuplet for n in notes):
                    tuplet_output.append(b.output_index+1)
                meters = [p.measures[wi-1].beat_groups for p in score.parts]
                if meters and all(g == meters[0] for g in meters) and len(meters[0]) > 1:
                    compound_output.append({"output_bar":b.output_index+1,"groups":meters[0]})
                for label in markers[wi]:
                    projections.append({"label":label,"midi_bar":i+1,"xml_bar":wi,
                                        "output_bar":b.output_index+1,"audio_sec":round(b.audio_start_sec,4)})
            else:
                status = "unsafe_geometry"
                unsafe.append(row)
        if status != "exact":
            for label in markers[wi]:
                unresolved_markers.append({"label":label,"midi_bar":i+1,"xml_bar":wi,"reason":status})
        rows.append(dict(row,status=status))
    return {"status":"captured_geometry_reviewed","authored_bars":len(rows),
            "output_count":len(artifact.output_bars),"exact_count":len(exact),
            "omitted_count":len(omissions),"omitted_with_notes":sum(bool(r["raw_note_ons"]) for r in omissions),
            "omitted":omissions[:24],"split_or_shared_count":len(split),"split_or_shared":split[:24],
            "unsafe_count":len(unsafe),"unsafe":unsafe[:24],
            "output_meter_conflict_count":len(conflicts),"output_meter_conflicts":conflicts[:24],
            "unmapped_output_bars":unmapped_output,
            "tuplet_output_bars":tuplet_output,"additive_group_output_bars":compound_output,
            "gp_section_candidates":projections,"gp_sections_unresolved":unresolved_markers,
            "bars":rows}


def audit_workspace(folder, xml_path, midi_path=None, gp_path=None):
    from .score_map import read_score_map
    from .artifact import load_alignment_artifact, fingerprint_file
    from taikolab.ingest.gp_parser import parse_gp_hints
    xml = read_musicxml(xml_path)
    midi = read_score_map(midi_path or folder/"input.mid")
    gp_path = gp_path or folder/"input.gp"
    hints = parse_gp_hints(gp_path) if gp_path.is_file() else None
    rec = reconcile(xml,midi,hints.bar_meters if hints else None)
    report = {"workspace":str(folder),"xml":str(xml_path),"diagnostic_only":True,
              "reconciliation_status":rec["status"],"warnings":list(rec["warnings"])}
    if not rec["midi_to_xml"]:
        report["reason"] = rec.get("reason","Unresolved geometry")
        return report
    report["drums"] = {k:v for k,v in rec["drums"].items() if k!="bars"}
    report["onsets"] = onset_evidence(xml,midi,rec["midi_to_xml"])
    artifact = load_alignment_artifact(folder,verify_audio=False)
    if artifact is None:
        report["projection"] = {"status":"unavailable","reason":"No valid analysis-bound alignment capture"}
        return report
    sections = ()
    if (hints and rec.get("gp_written_meter_match") and artifact.gp_sha256
            and fingerprint_file(gp_path).digest==artifact.gp_sha256):
        sections = hints.sections
    else:
        report["warnings"].append("GP marker projection unavailable or GP fingerprint mismatch")
    try:
        report["projection"] = project_geometry(xml,midi,rec["midi_to_xml"],artifact,sections)
    except ValueError as exc:
        report["projection"] = {"status":"unavailable","reason":str(exc)}
    return report


def summarize(r):
    lines = [r["reconciliation_status"]]
    if "onsets" in r:
        o,d = r["onsets"],r["drums"]
        def pct(v): return "n/a" if v is None else f"{v:.1%}"
        lines.append(f"  pitch+timing XML/MIDI: {pct(d['xml_coverage'])}/{pct(d['midi_coverage'])}")
        lines.append(f"  onset-only XML/MIDI: {pct(o['xml_onset_coverage'])}/{pct(o['midi_onset_coverage'])}; "
                     f"pitch-agnostic hit count {pct(o['xml_pitch_agnostic_hit_coverage'])}/{pct(o['midi_pitch_agnostic_hit_coverage'])}")
        lines.append(f"  possible pitch substitutions: {o['likely_pitch_substitutions'][:6]}")
    p = r.get("projection",{})
    if p.get("status")=="captured_geometry_reviewed":
        lines.append(f"  authored/output/exact: {p['authored_bars']}/{p['output_count']}/{p['exact_count']}; "
                     f"omitted {p['omitted_count']} ({p['omitted_with_notes']} with notes), "
                     f"split/shared {p['split_or_shared_count']}, unsafe {p['unsafe_count']}, meter conflicts {p['output_meter_conflict_count']}")
        for key in ("omitted","split_or_shared","unsafe","output_meter_conflicts"):
            if p[key]:
                lines.append(f"  {key} MIDI bars: {[b['midi_bar'] for b in p[key]]}")
        lines.append(f"  GP marker candidates {len(p['gp_section_candidates'])}; unresolved {len(p['gp_sections_unresolved'])}; "
                     f"tuplet output bars {len(p['tuplet_output_bars'])}; additive groups {len(p['additive_group_output_bars'])}")
    elif p:
        lines.append("  output capture unavailable: "+p["reason"])
    if r.get("reason"):
        lines.append("  "+r["reason"])
    if r["warnings"]:
        lines.append(f"  warnings: {r['warnings']}")
    return "\n".join(lines)


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspace",type=Path)
    ap.add_argument("--xml",required=True,type=Path)
    ap.add_argument("--midi",type=Path)
    ap.add_argument("--gp",type=Path)
    ap.add_argument("--json",action="store_true")
    args=ap.parse_args(argv)
    try:
        r=audit_workspace(args.workspace,args.xml,args.midi,args.gp)
    except (ValueError,OSError,EOFError,ArithmeticError) as exc:
        print("Audit unavailable: "+str(exc))
        return 1
    print(json.dumps(r,indent=2) if args.json else summarize(r))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
