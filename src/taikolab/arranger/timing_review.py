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


def timing_review(analysis, overrides, chart, audio_path, folder):
    mapping,first=verify_chart(analysis,overrides,chart)
    if len(first)>1200:
        raise ValueError("Timing review supports up to 1200 chart bars.")
    if any(abs(a.end_sec-b.start_sec)>.001 for a,b in zip(first,first[1:])):
        raise ValueError("Timing review requires a contiguous numbered grid.")
    times=[m.start_sec for m in first]+[first[-1].end_sec]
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
    return {"windows":rows,"source":source,"note":note,"tolerance_ms":35,
            "method":"Class-band flux peak proxy; review by ear. Not independent ground truth."}
