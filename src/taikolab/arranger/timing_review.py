"""Read-only timing review. Uses existing flux onset proxies, not ground truth."""
from __future__ import annotations

from .guided_alignment import audio_evidence, source_templates, raw_templates, _class_peaks, _unique_matches
from .alignment_anchors import verify_chart


def review_windows(times, templates, peaks, offset, duration):
    """Four-bar windows on the accepted chart; compare local shifts only."""
    n=len(templates)
    rows=[]
    for first in range(0,n,4):
        end=min(n,first+4)
        counts,matched=_unique_matches(times,templates,first,end,offset,peaks)
        total=sum(counts.values())
        base=sum(matched.values())
        a,b=times[first]+offset,times[end]+offset
        row={"first":first,"last":end-1,"start_sec":round(a,5),"end_sec":round(b,5),
             "expected":total,"matched":base,"recall":round(base/total,3) if total else None,
             "alternative_ms":None,"alternative_matches":None}
        if total<12:
            row["status"]="low_evidence"
        else:
            # We compare each candidate against the same source window.
            # Out-of-audio candidates are not considered; no whole-bar jumps.
            scores=[(base,0)]
            for shift in (-160,-120,-80,-40,40,80,120,160):
                delta=shift/1000
                if a+delta<0 or b+delta>duration+.001:continue
                _,candidate=_unique_matches(times,templates,first,end,offset+delta,peaks)
                scores.append((sum(candidate.values()),shift))
            best,shift=max(scores,key=lambda x:(x[0],-abs(x[1])))
            if shift and best-base>=3 and (best-base)/total>=.15:
                row.update(status="offset_candidate",alternative_ms=shift,alternative_matches=best)
            elif base/total<.60:
                row["status"]="weak"
            elif base/total<.75:
                row["status"]="review"
            else:
                row["status"]="supported"
        rows.append(row)
    return rows


def legacy_review_grid(analysis, overrides, chart):
    """Reconstruct the arranger's legacy base slots for review only.
    Never create source IDs, edit the chart, or enable source-numbered anchors.
    """
    from bisect import bisect_left
    from math import isfinite
    from .quantizer import build_base_and_warped_slots
    if not chart.courses or not chart.courses[0].measures:
        raise ValueError("No chart grid is available.")
    first=chart.courses[0].measures
    if len(first)>1200:
        raise ValueError("Timing review supports up to 1200 chart bars.")
    if any(m.measure_idx!=i or not isfinite(m.start_sec) or not isfinite(m.end_sec)
           or m.end_sec<=m.start_sec for i,m in enumerate(first)):
        raise ValueError("Timing review requires a valid numbered chart grid.")
    if any(abs(a.end_sec-b.start_sec)>.001 for a,b in zip(first,first[1:])):
        raise ValueError("Timing review requires a contiguous numbered grid.")
    # Chart measures are display coordinates, not verified source IDs.
    def same_grid(a,b,tol=.001):
        return ((a.measure_idx,a.numerator,a.denominator)==(b.measure_idx,b.numerator,b.denominator)
                and abs(a.start_sec-b.start_sec)<=tol and abs(a.end_sec-b.end_sec)<=tol)
    if any(len(c.measures)!=len(first) or any(not same_grid(m,f) for m,f in zip(c.measures,first))
           for c in chart.courses):
        return first,None,"Difficulties do not share identical timing. No source correspondence assumed."
    try:
        base,warped=build_base_and_warped_slots(analysis,overrides)
    except (ValueError,ArithmeticError,IndexError) as exc:
        return first,None,"Could not reconstruct legacy source geometry: "+str(exc)
    if len(base)!=len(warped) or len(first)>len(base) or (len(first)!=len(base) and overrides.trim_end_sec is None):
        return first,None,"Reconstructed measure count differs from the current chart."
    for i,m in enumerate(first):
        w=warped[i]
        end=min(w.end_sec,overrides.trim_end_sec) if overrides.trim_end_sec is not None else w.end_sec
        if (m.numerator,m.denominator)!=(w.numerator,w.denominator) or abs(m.start_sec-w.start_sec)>.025 or abs(m.end_sec-end)>.025:
            return first,None,"Reconstructed grid differs at highway #"+str(i)+"."
    # Explicitly use the same unwarped source slots as the arranger; not
    # the edited chart timestamps or generated notes.
    hits=sorted((h.time_sec,int(h.drum_class=="snare")) for h in analysis.drum_hits
                if h.source=="tab" and h.drum_class in ("kick","snare"))
    ht=[h[0] for h in hits]
    templates=[]
    for b in base[:len(first)]:
        a,z=b.start_sec,b.end_sec
        if not isfinite(a) or not isfinite(z) or z<=a or a<-.001 or z>analysis.duration_sec+.025:
            templates.append((max(.001,z-a) if isfinite(z-a) else .001,[]))
            continue
        l,r=bisect_left(ht,a),bisect_left(ht,z)
        events=sorted(set((round((t-a)/(z-a),5),k) for t,k in hits[l:r]))
        templates.append((z-a,events))
    note="Legacy workspace: captured MIDI bar identities unavailable. Reconstructed source phases are approximate; no numbered MIDI anchoring."
    if not hits:note+=" No cached tab kick/snare events; windows will have low evidence."
    return first,templates,note


def unverified_review(first,overrides,note):
    offset=(overrides.global_offset_ms or 0)/1000
    rows=[]
    for i in range(0,len(first),4):
        end=min(i+4,len(first))-1
        rows.append({"first":i,"last":end,"start_sec":round(first[i].start_sec+offset,5),
                     "end_sec":round(first[end].end_sec+offset,5),"expected":0,"matched":0,
                     "recall":None,"alternative_ms":None,"alternative_matches":None,
                     "status":"unverified"})
    return {"windows":rows,"source":"legacy chart grid — navigation only","note":note+
            " No matching source phases; timing scores and numbered MIDI pins are disabled. No edits.",
            "tolerance_ms":35,"can_pin":False,"method":"Unverified grid navigation; not an audio alignment assessment."}


def timing_review(analysis, overrides, chart, audio_path, folder):
    from .quantizer import midi_grid_problem
    legacy=midi_grid_problem(analysis)=="no captured MIDI measure grid"
    if legacy:
        first,templates,note=legacy_review_grid(analysis,overrides,chart)
        if templates is None:return unverified_review(first,overrides,note)
    else:
        mapping,first=verify_chart(analysis,overrides,chart)
    if len(first)>1200:
        raise ValueError("Timing review supports up to 1200 chart bars.")
    if any(abs(a.end_sec-b.start_sec)>.001 for a,b in zip(first,first[1:])):
        raise ValueError("Timing review requires a contiguous numbered grid.")
    times=[m.start_sec for m in first]+[first[-1].end_sec]
    if legacy:
        source="legacy reconstructed tab phases"
    else:
        source="verified raw MIDI"
        note=""
        try:
            templates=raw_templates(analysis,mapping,len(first),folder)
        except (OSError,ValueError) as exc:
            templates=source_templates(analysis,mapping,len(first))
            source="captured aligned MIDI phases"
            note="Raw MIDI reconstruction unavailable; using captured aligned phases. "+str(exc)
    # A free bar or partially trimmed bar is not valid timing evidence.
    for i,m in enumerate(first):
        if m.free_timing or (i==len(first)-1 and overrides.trim_end_sec is not None):
            templates[i]=(templates[i][0],[])
    stat=audio_path.stat()
    t,bands,duration=audio_evidence(audio_path)
    current=audio_path.stat()
    if (stat.st_size,stat.st_mtime_ns)!=(current.st_size,current.st_mtime_ns):
        raise ValueError("Source audio changed during review; run again.")
    if abs(analysis.duration_sec-duration)>max(1.,analysis.duration_sec*.01):
        raise ValueError("Decoded audio duration differs from cached analysis. Verify the recording.")
    offset=(overrides.global_offset_ms or 0)/1000
    rows=review_windows(times,templates,_class_peaks(t,bands),offset,duration)
    return {"windows":rows,"source":source,"note":note,"tolerance_ms":35,"can_pin":not legacy,
            "method":"Class-band flux peak proxy; review by ear. Not independent ground truth."}
