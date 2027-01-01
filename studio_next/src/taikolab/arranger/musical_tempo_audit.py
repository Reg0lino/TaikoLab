"""Read-only musical pulse audit of cached aligned drum and Guitar Pro evidence.

Source measures and timestamps are immutable. A recommendation is not an edit.
Only regular 4/4 windows are scored in this first version; odd/compound meter
and incomplete/ambiguous evidence retain source geometry for future review.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from statistics import median


@dataclass(frozen=True)
class Bar:
    start: float
    end: float
    numerator: int
    denominator: int
    source_id: int

    @property
    def bpm(self):
        return 60 * (4 * self.numerator / self.denominator) / (self.end - self.start)


def _bars(data):
    spans = data.get("midi_measure_spans") or []
    if not spans:
        return []
    result = []
    for i, span in enumerate(spans):
        b = Bar(float(span["start_sec"]), float(span["end_sec"]),
                int(span["numerator"]), int(span["denominator"]),
                int(span.get("solver_bar_index", i)))
        if not all(math.isfinite(t) for t in (b.start, b.end)) or b.end <= b.start or b.numerator <= 0 or b.denominator <= 0:
            raise ValueError(f"Invalid cached span {i+1}")
        if result and b.start < result[-1].end - .001:
            raise ValueError(f"Overlapping measure spans at output bar {i+1}")
        result.append(b)
    return result


def _fallback_bars(data):
    # Use the application's existing read-only quantizer, not a new grid.
    from taikolab.schemas import SongAnalysis
    from taikolab.arranger.quantizer import build_measure_slots
    slots = build_measure_slots(SongAnalysis.model_validate(data), None)
    return [Bar(s.start_sec, s.end_sec, s.numerator, s.denominator, i)
            for i, s in enumerate(slots)]


def _groups(bars, events):
    starts = [b.start for b in bars]
    rows = [[] for _ in bars]
    for event in events:
        t = float(event["time_sec"])
        if not math.isfinite(t):
            continue
        i = bisect_right(starts, t) - 1
        if i >= 0 and t < bars[i].end:
            frac = (t - bars[i].start) / (bars[i].end - bars[i].start)
            rows[i].append((frac, event))
    return rows


def _gp_markers(data, bars):
    """Time-located markers are section hints, not proof of GP/MIDI reconciliation."""
    hints = data.get("gp_hints") or {}
    starts = [b.start for b in bars]
    accepted, unresolved = [], []
    for m in hints.get("sections") or []:
        label = str(m.get("label") or "Unlabelled")
        t = m.get("time_sec")
        if t is None or not math.isfinite(float(t)) or not starts:
            unresolved.append({"label": label, "gp_bar": m.get("bar_idx"), "reason": "no aligned timestamp"})
            continue
        i = min(range(len(starts)), key=lambda j: abs(starts[j] - float(t)))
        error = abs(starts[i] - float(t))
        if error > .10:
            unresolved.append({"label": label, "gp_bar": m.get("bar_idx"), "reason": "not near retained barline", "error_ms": round(1000*error, 1)})
            continue
        accepted.append({"bar": i+1, "source_bar": bars[i].source_id+1,
                         "label": label, "role": str(m.get("role") or "unknown"),
                         "time_sec": round(starts[i], 4), "error_ms": round(1000*error, 1)})
    accepted.sort(key=lambda x: x["bar"])
    # Avoid duplicate markers at one bar masquerading as repeated sections.
    unique=[]
    for marker in accepted:
        if unique and unique[-1]["bar"]==marker["bar"]:
            if marker["label"]!=unique[-1]["label"]:
                unresolved.append(dict(marker, reason="conflicting labels on one barline"))
            continue
        unique.append(marker)
    return unique, unresolved


def _section_key(label):
    # Verse 1 / Verse 2 can be compared; do not mix verse and pre-chorus.
    return re.sub(r"\s*\d+\s*$", "", label.strip().casefold()).strip()


def _windows(bars, markers, window_size):
    boundaries = {m["bar"]-1 for m in markers}
    i = 0
    while i < len(bars):
        j = i + 1
        while j < len(bars) and j-i < window_size:
            a, b = bars[j-1], bars[j]
            if (j in boundaries or (b.numerator,b.denominator) != (a.numerator,a.denominator)
                    or abs(b.start-a.end) > .10
                    or abs(b.bpm/a.bpm-1) > .10
                    or abs(b.bpm/bars[i].bpm-1) > .15):
                break
            j += 1
        # Preserve a constant phase reference beginning at section/window boundary.
        yield i,j
        i = j


def _pulse_score(events, factor, length):
    """Compare conventional alternating kick/snare quarter-beat grids.

    A match uses actual fractional positions, not nearest output chart cells.
    Snare precision and coverage penalize both excessive and missing backbeats.
    Kick coverage supplies supporting evidence without penalizing syncopated kicks.
    """
    expected = math.floor(length*factor + 1e-6)
    wanted_s = set(range(1, expected, 2))
    wanted_k = set(range(0, expected, 2))
    snare = [q*factor for q, c in events if c == "snare"]
    kick = [q*factor for q, c in events if c == "kick"]

    def match(seq, targets):
        # One event per beat; redundant hits cannot inflate coverage.
        return {round(t) for t in seq if abs(t-round(t)) <= .16 and round(t) in targets}

    s, k = match(snare, wanted_s), match(kick, wanted_k)
    sp = len(s)/len(snare) if snare else 0
    sr = len(s)/len(wanted_s) if wanted_s else 0
    f1 = 2*sp*sr/(sp+sr) if sp+sr else 0
    kr = len(k)/len(wanted_k) if wanted_k else 0
    return {"factor": factor, "score": round(.8*f1+.2*kr, 4),
            "snare_f1": round(f1,4), "snare_precision": round(sp,4),
            "snare_coverage": round(sr,4), "kick_coverage": round(kr,4),
            "snare_matches": len(s), "snare_count": len(snare)}


def _interpret(bars, rows, first, end, prefer_tab):
    group = bars[first:end]
    bpm = median(b.bpm for b in group)
    ev = []
    counts = Counter()
    signature = []
    for i in range(first,end):
        classes = [(frac, h["drum_class"]) for frac,h in rows[i]
                   if not prefer_tab or h.get("source") == "tab"]
        counts.update(c for _,c in classes)
        # 32nd-note bins for comparison only, never chart quantization.
        sig = {(min(31,round(frac*32)),c) for frac,c in classes if c in ("kick","snare","tom")}
        signature.append(sorted(sig))
        ev.extend((4*(i-first)+4*frac, c) for frac,c in classes)
    times = sorted(q for q,c in ev if c=="snare")
    intervals = [b-a for a,b in zip(times,times[1:]) if b-a>.03]
    snare_gap = median(intervals)*60/bpm*1000 if intervals else None
    similarities = []
    for a,b in zip(signature, signature[1:]):
        aa,bb=set(map(tuple,a)),set(map(tuple,b))
        if aa or bb: similarities.append(len(aa&bb)/len(aa|bb))
    result = {"first_bar":first+1,"last_bar":end,"source_bpm":round(bpm,2),
              "meter":f"{group[0].numerator}/{group[0].denominator}",
              "start_sec":round(group[0].start,4),"end_sec":round(group[-1].end,4),
              "class_counts":dict(counts),
              "core_onset_repeat_similarity":round(sum(similarities)/len(similarities),3) if similarities else None,
              "median_snare_interval_ms":round(snare_gap,1) if snare_gap is not None and result_meter4(group) else None,
              "selected_factor":1.0,"musical_bpm":round(bpm,2),"candidates":[]}
    if not result_meter4(group):
        result["status"]="unsupported_meter"
        return result
    if end-first < 4 or counts["snare"] < 6 or counts["kick"] < 4:
        result["status"]="insufficient_evidence"
        return result
    scores = [_pulse_score(ev,f,4*(end-first)) for f in (.5,1,2)]
    for candidate in scores:
        candidate["bpm"]=round(bpm*candidate["factor"],2)
    result["candidates"]=scores
    # All hypotheses remain visible. Only plausible alternate pulse rates can
    # become recommendations; original never rejected merely because fast.
    eligible=[s for s in scores if s["factor"]==1 or 65 <= s["bpm"] <= 280]
    ranked=sorted(eligible,key=lambda s:(s["score"],s["factor"]==1),reverse=True)
    best=ranked[0]
    margin=best["score"]-ranked[1]["score"] if len(ranked)>1 else 0
    result["score_margin"]=round(margin,4)
    supported=(best["snare_matches"]>=6 and best["snare_f1"]>=.73
               and best["kick_coverage"]>=.40 and margin>=.18)
    result["status"]="ambiguous"
    if supported:
        result["status"]="source_supported" if best["factor"]==1 else "alternate_pulse_supported"
        result["selected_factor"]=best["factor"]
        result["musical_bpm"]=best["bpm"]
    return result


def result_meter4(bars):
    return all((b.numerator,b.denominator)==(4,4) for b in bars)


def audit(data, bars=None, window_size=8, gp_present=False):
    if window_size<4 or window_size>32:
        raise ValueError("window size must be 4–32 bars")
    if bars is None:
        bars=_bars(data)
    if not bars:
        raise ValueError("No accepted geometry; use workspace runner for quantizer fallback")
    markers, unresolved=_gp_markers(data,bars)
    hits=data.get("drum_hits") or []
    # Prefer source-authored events when cached; do not mix audio detection
    # with authored hits and inflate the pulse score.
    prefer_tab=any(h.get("source")=="tab" for h in hits)
    rows=_groups(bars,hits)
    results=[]
    for first,end in _windows(bars,markers,window_size):
        row=_interpret(bars,rows,first,end,prefer_tab)
        preceding=[m for m in markers if m["bar"]<=first+1]
        row["gp_section"]=preceding[-1]["label"] if preceding else None
        results.append(row)
    repeated=defaultdict(list)
    for m in markers:
        repeated[_section_key(m["label"])].append(m["bar"])
    return {"version":1,"song_id":data.get("song_id"),"bars":len(bars),
            "scope":"cached aligned onset evidence; backbeat pulse hypotheses, not verified score meter or audio pulse",
            "source":"tab" if prefer_tab else "mixed_cached_drums",
            "gp_file_present":gp_present,"gp_marker_context":markers,
            "gp_unresolved_markers":unresolved,
            "repeat_label_candidates":{k:v for k,v in repeated.items() if len(v)>1},
            "warnings":([] if gp_present else ["input.gp missing; GP context may be incomplete"])
                        +([] if markers else ["No timestamp-located GP markers; no GP section boundaries applied"])
                        +([] if prefer_tab else ["No authored tab hits; results are weaker audio-derived evidence"]),
            "status_counts":dict(Counter(w["status"] for w in results)),
            "windows":results}


def run_workspace(workspace, window_size=8):
    data=json.loads((workspace/"analysis.json").read_text(encoding="utf-8-sig"))
    bars=_bars(data)
    geometry="retained_midi"
    if not bars:
        bars=_fallback_bars(data)
        geometry="legacy_quantizer"
    report=audit(data,bars,window_size,(workspace/"input.gp").is_file())
    report["geometry"]=geometry
    if geometry!="retained_midi":
        report["warnings"].append("Legacy quantizer geometry: no retained MIDI measure spans")
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspaces",nargs="+",type=Path)
    parser.add_argument("--window-bars",type=int,default=8)
    args=parser.parse_args()
    failed=False
    for workspace in args.workspaces:
        try:
            r=run_workspace(workspace,args.window_bars)
        except (ValueError,OSError) as exc:
            print(f"{workspace}: {exc}")
            failed=True
            continue
        out=workspace/"musical_tempo_audit.json"
        out.write_text(json.dumps(r,indent=2,ensure_ascii=False),encoding="utf-8")
        print(f"\n{workspace.name}: {r['geometry']} | {r['bars']} bars | {r['source']} | GP {len(r['gp_marker_context'])} usable / {len(r['gp_unresolved_markers'])} unresolved")
        print("Statuses:",r["status_counts"],"| GP repeated labels:",r["repeat_label_candidates"])
        for w in r["windows"]:
            scores=" ".join(f"{c['factor']:g}x={c['score']:.2f}" for c in w["candidates"])
            print(f"  {w['first_bar']:3}-{w['last_bar']:3} {w['gp_section'] or '-':16} {w['source_bpm']:6.1f} -> {w['musical_bpm']:6.1f} | {w['status']:25} {scores}")
        for warning in r["warnings"]:print("  REVIEW:",warning)
        print("Saved",out,"(analysis and chart unchanged)")
    if failed: raise SystemExit(1)


if __name__=="__main__":
    main()
