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


def source_geometry_flags(times, templates, measures):
    """Compare current bar stretch to neighbouring source-relative stretch.
    Raw MIDI's written tempo changes are divided out, not treated as errors.
    """
    from statistics import median
    ratios = []
    for i, (duration, _) in enumerate(templates):
        m = measures[i]
        ratios.append((times[i+1]-times[i])/duration
                      if duration > .05 and not m.free_timing else None)
    flags = {}
    for i, ratio in enumerate(ratios):
        if ratio is None:
            continue
        neighbours = [r for j, r in enumerate(ratios[max(0,i-5):i+6],max(0,i-5))
                      if j!=i and r is not None]
        if len(neighbours)<3:
            continue
        relative = ratio / median(neighbours)
        if relative < .72 or relative > 1.35:
            flags[i] = {"bar":i,"relative":round(relative,3),
                        "bpm":round(240*measures[i].numerator/measures[i].denominator/
                                    (times[i+1]-times[i]),1),
                        "source_bpm":round(240*measures[i].numerator/measures[i].denominator/
                                           templates[i][0],1)}
    return flags


def captured_phase_windows(analysis, mapping, times, offset, audio_path, folder):
    """Use the original detector audit only for its exact audio and unchanged windows.
    Never assume cached results describe a moved grid or a different recording.
    """
    from hashlib import sha256
    from taikolab.ingest.alignment.artifact import load_alignment_artifact
    artifact = load_alignment_artifact(folder)
    if artifact is None or artifact.alignment_id != analysis.alignment_id:
        return {}, "No matching captured detector audit."
    report = getattr(artifact,"phase_audit",None)
    if report is None:
        return {}, "No captured detector audit."
    # Captured phase data may be a frozen mapping, dataclass, or schema object.
    # Use exactly the same JSON serialization as the alignment artifact writer.
    # The artifact loader above has already verified its identity.
    try:
        import json
        serial = json.loads(artifact.model_dump_json())
        report = serial.get("phase_audit")
        if isinstance(report,str):
            report = json.loads(report)
    except (AttributeError, TypeError, ValueError):
        if hasattr(report,"model_dump"):
            report = report.model_dump()
        elif hasattr(report,"items"):
            report = dict(report)
    if not isinstance(report,dict) or not isinstance(report.get("windows"),list):
        return {}, "Unsupported captured detector audit."
    if not all(isinstance(r,dict) for r in report["windows"]):
        return {}, "Invalid captured detector window data."
    spans = analysis.midi_measure_spans
    outputs = artifact.output_bars
    if (len(outputs)!=len(spans) or any(
        abs(b.audio_start_sec-s.start_sec)>.002 or abs(b.audio_end_sec-s.end_sec)>.002
        or (b.numerator,b.denominator)!=(s.numerator,s.denominator)
        for b,s in zip(outputs,spans))):
        return {}, "Captured detector audit uses a different source grid."
    # Current chart numbering must still correspond directly to source output.
    if len(mapping)<len(times)-1 or any(list(g)!=[i] for i,g in enumerate(mapping[:len(times)-1])):
        return {}, "Meter pairing/reindexing prevents reuse of captured detector windows."
    if abs(offset)>.005:
        return {}, "Global offset changed; captured detector windows not reused."
    digest=sha256()
    with audio_path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            digest.update(chunk)
    if digest.hexdigest()!=artifact.audio_sha256:
        return {}, "Audio differs from captured detector audit."
    windows={}
    for row in report.get("windows",[]):
        a,b=row.get("start"),row.get("end")
        if not isinstance(a,int) or not isinstance(b,int) or not 0<=a<b<len(times):
            continue
        if any(abs(times[i]-spans[i].start_sec)>.005 or
               abs(times[i+1]-spans[i].end_sec)>.005 for i in range(a,b)):
            continue
        windows[(a,b)]=row
    return windows,f"Captured detector evidence reused in {len(windows)} unchanged windows."


def combine_review_evidence(rows, captured, flags, primary_detector=False):
    """Retain actual detector evidence; permissive flux cannot veto a weak audit."""
    from collections import Counter
    for row in rows:
        a,b=row["first"],row["last"]+1
        row["flux_recall"]=row["recall"]
        row["flux_alternative_ms"]=row["alternative_ms"]
        row["evidence"]="flux proxy"
        row["detail"]=""
        phase=captured.get((a,b))
        if primary_detector:
            row["flux_recall"]=None
            row["flux_alternative_ms"]=None
            row["evidence"]="saved class detector"
            row["detector_status"]=row["status"]
            row["detail"]="Current grid scored using verified saved detector; verify by ear. "
            if phase is not None:
                row["captured_status"]=phase.get("status")
                if phase.get("status")=="alternative":
                    row["status"]="phase_candidate"
                    row["detail"]+=f"Whole-bar alternative {phase.get('shift',0):+d} bars (review only). "
                elif phase.get("status") in ("ambiguous","unsearchable") and row["status"]=="supported":
                    row["status"]="review"
                    row["detail"]+="Captured whole-bar phase ambiguous. "
        if not primary_detector and phase is None and row["status"]=="supported":
            row["status"]="proxy_only"
            row["detail"]="High flux recall alone does not verify drum alignment. "
        if not primary_detector and phase is not None:
            status=phase.get("status")
            baseline=phase.get("baseline")
            row["captured_status"]=status
            row["evidence"]="captured class detector"
            row["detail"]="Captured detector: "+str(status)+". "
            if baseline and baseline.get("expected",0)>0:
                total=int(baseline["expected"])
                matched=int(baseline["matched35"])
                observed=int(baseline.get("observed",0))
                row.update(expected=total,matched=matched,recall=round(matched/total,3))
                row["detail"]+=f"Matched {matched}/{total} MIDI hits; {observed} detected attacks. "
            else:
                row.update(expected=0,matched=0,recall=None)
            # Flux offsets and class detector counts are separate measurements.
            row["alternative_ms"]=None
            row["alternative_matches"]=None
            if status=="alternative":
                row["status"]="phase_candidate"
                row["detail"]+=f"Whole-bar alternative {phase.get('shift',0):+d} bars (review only). "
            elif status=="weak":
                row["status"]="weak"
            elif status in ("ambiguous","unsearchable"):
                row["status"]="review"
                row["detail"]+="Phase not independently confirmed. "
            elif status=="low_evidence":
                row["status"]="low_evidence"
            elif status=="supported":
                if row["flux_alternative_ms"] is not None:
                    row["status"]="offset_candidate"
                elif row["recall"] is not None and row["recall"]<.60:
                    row["status"]="weak"
                elif row["recall"] is not None and row["recall"]<.75:
                    row["status"]="review"
                else:
                    row["status"]="supported"
            else:
                row["status"]="unverified"
            if row["flux_recall"] is not None:
                row["detail"]+=f"Separate flux proxy recall {row['flux_recall']:.0%}. "
            if row["flux_alternative_ms"] is not None:
                row["detail"]+=f"Flux offset candidate {row['flux_alternative_ms']:+d}ms. "
        row["geometry"]=[flags[i] for i in range(a,b) if i in flags]
        if row["geometry"]:
            row["status"]="geometry"
            row["detail"]+="Source-relative bar stretch: "+", ".join(
                f"#{g['bar']} {g['relative']:.2f}x ({g['bpm']:.0f} BPM; source {g['source_bpm']:.0f})"
                for g in row["geometry"])+"."
    return dict(Counter(row["status"] for row in rows))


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
    detector=None
    if not legacy and source=="verified raw MIDI":
        from taikolab.ingest.alignment.targeted_repair import load_detector
        detector,detector_note=load_detector(folder,analysis,audio_path)
        note=(note+" "+detector_note).strip()
    if detector is None:
        t,bands,duration=audio_evidence(audio_path)
        peaks=_class_peaks(t,bands)
    else:
        peaks=detector
        duration=analysis.duration_sec
    current=audio_path.stat()
    if (stat.st_size,stat.st_mtime_ns)!=(current.st_size,current.st_mtime_ns):
        raise ValueError("Source audio changed during review; run again.")
    if abs(analysis.duration_sec-duration)>max(1.,analysis.duration_sec*.01):
        raise ValueError("Decoded audio duration differs from cached analysis. Verify the recording.")
    offset=(overrides.global_offset_ms or 0)/1000
    rows=review_windows(times,templates,peaks,offset,duration)
    captured = {}
    # Cache only original detector results, after exact score/audio identity checks.
    if not legacy and source=="verified raw MIDI":
        flags = source_geometry_flags(times,templates,first)
        if overrides.trim_end_sec is not None:flags.pop(len(first)-1,None)
        try:
            captured,capture_note=captured_phase_windows(analysis,mapping,times,offset,audio_path,folder)
        except (OSError,ValueError,TypeError,AttributeError,IndexError) as exc:
            capture_note="Captured detector audit unavailable: "+str(exc)
        captured={key:val for key,val in captured.items()
                  if not any(first[i].free_timing for i in range(*key))
                  and not (overrides.trim_end_sec is not None and key[1]==len(first))}
        note=(note+" "+capture_note).strip()
    else:
        flags={}
    stats=combine_review_evidence(rows,captured,flags,primary_detector=detector is not None)
    detector_windows=len(rows) if detector is not None else 0
    print(f"[TaikoLab Timing Review] {stats}; saved detector={detector_windows}/{len(rows)}; captured={len(captured)}/{len(rows)}; "
          f"geometry bars={sorted(flags)}; no edits.")
    if flags:
        print("[TaikoLab Timing Review] Source-relative bar geometry: "+str(list(flags.values())))
    return {"windows":rows,"source":source,"note":note,"tolerance_ms":35,"can_pin":not legacy,
            "status_counts":stats,"captured_windows":len(captured),"detector_windows":detector_windows,"geometry_bars":sorted(flags),
            "method":("Verified saved class detector on current grid; raw source geometry. " if detector is not None else
                      "Captured class-aware detector audit where valid; fresh flux proxy and raw source geometry. ")
                     +"No score proves alignment. Verify by ear."}
