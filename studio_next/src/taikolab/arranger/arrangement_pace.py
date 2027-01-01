"""Conservative fast-grid arrangement-pulse planner (shadow audit).

This is NOT tempo detection or a time warp. Source barlines and events stay
immutable. Two short source measures can form one logical phrasing measure.
Source events outside the coarser pattern lattice remain in the original grid.
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from taikolab.arranger.musical_tempo_audit import (
    _bars, _fallback_bars, _gp_markers, _groups, _windows, result_meter4,
)

CORE = {"kick","snare","tom","crash"}
FAST_BPM = 250.0
MIN_SECTION_BARS = 8
MIN_EIGHTH_FIT = .70


def _groove_evidence(rows, start, end, prefer_tab):
    """Bar-balanced source eighth-lattice evidence; dense fills cannot vote
    more just because they contain many more hits than ordinary groove bars."""
    scores=[]
    repeated=[]
    signatures=[]
    counts=[]
    for i in range(start,end):
        hits=[(frac,h["drum_class"]) for frac,h in rows[i]
              if h["drum_class"] in CORE and (not prefer_tab or h.get("source")=="tab")]
        # Collapse near-simultaneous multi-instrument attacks for occupancy.
        cells={min(31,max(0,round(frac*32))) for frac,_ in hits}
        sig={(min(15,max(0,round(frac*16))),cls) for frac,cls in hits
             if cls in ("kick","snare")}
        signatures.append(sig)
        counts.append(len(cells))
        if len(cells)>=3:
            scores.append(sum(c%4==0 for c in cells)/len(cells))
    for a,b in zip(signatures,signatures[1:]):
        if a and b: repeated.append(len(a&b)/len(a|b))
    return {"eligible_bars":len(scores),
            "eighth_fit_median":round(median(scores),3) if scores else None,
            "repeat_similarity_median":round(median(repeated),3) if repeated else None,
            "median_core_onsets":median(counts) if counts else 0,
            "core_onsets":sum(counts)}


def _pairable(a,b):
    return ((a.numerator,a.denominator)==(4,4)==(b.numerator,b.denominator)
            and abs(a.end-b.start)<=.005 and abs(a.bpm/b.bpm-1)<=.05
            and min(a.bpm,b.bpm)>=FAST_BPM)


def _unit(bars, first, end, reason):
    group=bars[first:end]
    # Per-source piecewise boundaries are intentional. Do not replace this
    # with an affine map over the combined span: live tempo drift is real.
    return {"first_bar":first+1,"last_bar":end,"source_bar_ids":[b.source_id+1 for b in group],
            "factor":.5 if end-first==2 else 1.0,
            "arrangement_bpm":round(240/(group[-1].end-group[0].start),2) if end-first==2 else round(group[0].bpm,2),
            "source_boundaries_sec":[group[0].start]+[b.end for b in group],
            "source_starts_sec":[b.start for b in group],
            "reason":reason}


def plan(data, bars=None, gp_present=False):
    if bars is None: bars=_bars(data)
    if not bars: raise ValueError("No geometry")
    markers, unresolved=_gp_markers(data,bars)
    hits=data.get("drum_hits") or []
    prefer_tab=any(h.get("source")=="tab" for h in hits)
    rows=_groups(bars,hits)
    regions=[]
    units=[]
    for first,end in _windows(bars,markers,max(8,len(bars))):
        group=bars[first:end]
        preceding=[m for m in markers if m["bar"]<=first+1]
        marker=preceding[-1] if preceding else None
        feature=_groove_evidence(rows,first,end,prefer_tab)
        bpm=median(b.bpm for b in group)
        # Pairing stops at the recognized form boundary and at meter/tempo
        # discontinuities. Require GP form context and evidence, not tempo alone.
        reason="native_pace"
        if not result_meter4(group): reason="non_4_4"
        elif min(b.bpm for b in group)<FAST_BPM: reason="native_pace"
        elif not gp_present or not marker: reason="missing_gp_context"
        elif not prefer_tab: reason="no_authored_drum_evidence"
        elif end-first<MIN_SECTION_BARS: reason="short_region"
        elif feature["eligible_bars"]<max(4,(end-first+1)//2): reason="sparse_evidence"
        elif (feature["eighth_fit_median"] or 0)<MIN_EIGHTH_FIT: reason="dense_or_mixed_subdivision"
        else: reason="fast_grid_pairing_candidate"
        # Never shift phase to recover an incompatible pair. Keep pair boundaries
        # aligned with the beginning of this region, even if one pair is skipped.
        paired=0
        i=first
        while i<end:
            if reason=="fast_grid_pairing_candidate" and i+1<end:
                if _pairable(bars[i],bars[i+1]):
                    units.append(_unit(bars,i,i+2,reason));paired+=1
                else:
                    units.extend(_unit(bars,j,j+1,"incompatible_pair") for j in (i,i+1))
                i+=2
            else:
                units.append(_unit(bars,i,i+1,"unpaired_tail" if reason=="fast_grid_pairing_candidate" else reason))
                i+=1
        regions.append({"first_bar":first+1,"last_bar":end,
                        "gp_section":marker["label"] if marker else None,
                        "source_bpm":round(bpm,2),
                        "native_16th_ms":round(15000/bpm,1),
                        "candidate_16th_ms":round(30000/bpm,1) if paired else round(15000/bpm,1),
                        "arrangement_bpm":round(bpm/2,2) if paired else round(bpm,2),
                        "paired_units":paired,"native_units":end-first-2*paired,
                        "decision":reason,**feature})
    return {"version":1,"song_id":data.get("song_id"),"source_bars":len(bars),
            "logical_units":len(units),"paired_units":sum(u["factor"]==.5 for u in units),
            "gp_markers":len(markers),"unresolved_gp_markers":unresolved,
            "policy":"Shadow proposal only; fast grid arrangement pace is not a claim about actual BPM. No score/audio/notes modified.",
            "pace_threshold_bpm":FAST_BPM,"regions":regions,"units":units}


def run_workspace(workspace):
    data=json.loads((workspace/"analysis.json").read_text(encoding="utf-8-sig"))
    bars=_bars(data)
    if not bars:
        # Do not pair legacy fallback grids until geometry is re-ingested:
        # they may contain unverified synthetic measure boundaries.
        bars=_fallback_bars(data)
        result=plan(data,bars,False)
        result["geometry"]="legacy_quantizer_unpaired"
        return result
    result=plan(data,bars,(workspace/"input.gp").is_file())
    result["geometry"]="retained_midi"
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("workspaces",nargs="+",type=Path)
    args=ap.parse_args()
    failed=False
    for w in args.workspaces:
        try:
            r=run_workspace(w)
        except (OSError,ValueError) as exc:
            print(w,exc);failed=True;continue
        out=w/"arrangement_pace_audit.json"
        out.write_text(json.dumps(r,indent=2,ensure_ascii=False),encoding="utf-8")
        print(f"\n{w.name}: {r['source_bars']} source bars -> {r['logical_units']} logical units | {r['paired_units']} pairs | GP {r['gp_markers']}")
        for x in r["regions"]:
            print(f"  {x['first_bar']:3}-{x['last_bar']:3} {x['gp_section'] or '-':15} "
                  f"{x['source_bpm']:6.1f} -> {x['arrangement_bpm']:6.1f} | pairs {x['paired_units']:2} | "
                  f"8th fit {x['eighth_fit_median']} | repeated {x['repeat_similarity_median']} | {x['decision']}")
        print("Saved",out,"(proposal only)")
    if failed: raise SystemExit(1)


if __name__=="__main__":
    main()
