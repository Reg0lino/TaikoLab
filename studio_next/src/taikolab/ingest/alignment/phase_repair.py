"""Opt-in, pre-capture phase verification using existing local audio features.

No new model or source download. A phase candidate cannot change bar identities,
remove events, or bypass the importer's authored-opening guard.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import json
import numpy as np

from .targeted_repair import detector_times, score

MODES=("phase_compare","phase_guarded","phase_seeded","phase_seeded_compare")


def warp(x,km,ka):
    x=np.asarray(x,dtype=float)
    y=np.interp(x,km,ka)
    return np.where(x<km[0],ka[0]+(x-km[0])*(ka[1]-ka[0])/(km[1]-km[0]),
                    np.where(x>km[-1],ka[-1]+(x-km[-1])*(ka[-1]-ka[-2])/(km[-1]-km[-2]),y))


def duration_check(midi_duration,audio_duration):
    delta=audio_duration-midi_duration
    limit=max(12.,audio_duration*.12)
    return {"midi_sec":round(midi_duration,3),"audio_sec":round(audio_duration,3),
            "difference_sec":round(delta,3),"difference_pct":round(100*delta/max(audio_duration,.001),2),
            "status":"duration_mismatch_review" if abs(delta)>limit else "duration_compatible",
            "note":"Duration alone does not identify a recording; tempo differences and silence can also cause mismatch."}


def retained(g,duration):
    start=g[:-1];end=g[1:];d=end-start
    return (end>.05)&(start<duration-.1)&(start>=-np.maximum(.06,.08*d))&(
        np.minimum(duration,end)-np.maximum(0.,start)>=.30)&(d>0)


def candidate_map(km,ka,src,offsets):
    # Add source bar knots and retain the original within-bar interpolation.
    merged=np.unique(np.r_[km,src])
    corr=np.interp(merged,src,offsets)
    return merged,warp(merged,km,ka)+corr


def detector_audit(drums, observed, km,ka,cm,ca, src):
    # Independent modality from the soft flux proxy used in candidate search.
    # Each source attack participates once per class in the whole-song audit.
    kinds=("kick","snare")
    values=[np.asarray(sorted({float(h.time_sec) for h in drums if h.drum_class==k}),dtype=float) for k in kinds]
    expected=sum(map(len,values))
    if expected<40 or min(map(len,values))<10 or min(map(len,observed))<10:
        return {"expected":expected,"status":"insufficient_detector_evidence"}
    before=score([warp(v,km,ka) for v in values],observed)
    after=score([warp(v,cm,ca) for v in values],observed)
    bad=windows=0
    for a in range(0,len(src)-1,4):
        z=min(len(src)-1,a+4)
        v=[x[(x>=src[a])&(x<src[z])] for x in values]
        n=sum(map(len,v))
        if n<12:continue
        windows+=1
        b=score([warp(x,km,ka) for x in v],observed)[0]
        c=score([warp(x,cm,ca) for x in v],observed)[0]
        bad+=int(b-c>=max(3,.20*n))
    return {"status":"ok","expected":expected,"before35":before[0],"after35":after[0],
            "before20":before[1],"after20":after[1],"gain35":round((after[0]-before[0])/expected,4),
            "gain20":round((after[1]-before[1])/expected,4),"review_windows":windows,"degraded_windows":bad}


def proxy_guard(summary,offsets,detail,opening_bars):
    h=summary.get("holdout_proxy",{}).get("harmonic",{})
    p=summary.get("holdout_proxy",{}).get("percussion",{})
    if summary.get("fine_status")!="ok" or summary.get("search_radius_touched"):
        return "Search did not complete within its bounded corridor"
    if min(h.get("bars",0),p.get("bars",0))<12 or min(h.get("samples",0),p.get("samples",0))<40:
        return "Insufficient cross-modal evidence"
    if h["gain"]<.045 or p["gain"]<.02:
        return "Both modalities must improve; recording mismatch or phase ambiguity remains possible"
    if any(x["substantially_degraded_bars"]>max(2,x["bars"]*.15) for x in (h,p)):
        return "Too many substantially degraded bars"
    median=float(np.median(offsets))
    if abs(median)<.16 or np.mean(np.sign(median)*offsets>=.12)<.60:
        return "No coherent song-wide phase movement"
    first=[r["harmonic"] for r in detail[:max(1,opening_bars)] if "harmonic" in r]
    if first and np.mean([b-a for a,b,_ in first])<-.03:
        return "Opening harmonic evidence regressed"
    if abs(offsets[0])>.12 and len(first)<2:
        return "Opening has insufficient pitched evidence for a phase movement"
    return ""


def geometry_guard(src,old,new,duration,events,km,ka,cm,ca):
    if np.any(np.diff(ca)<=0):return "Non-monotonic map"
    d=np.diff(old);e=np.diff(new)
    if np.any(e/d<.82) or np.any(e/d>1.18):return "Candidate changes local bar durations too much"
    if not np.array_equal(retained(old,duration),retained(new,duration)):
        return "Candidate changes retained source bar identities"
    # Reject shortening/clipping even when the number of retained bars matches.
    if np.any((old>=0)&(new<0)) or np.any((old<=duration)&(new>duration)):
        return "Candidate moves an in-recording source boundary outside audio"
    for seq in events:
        times=np.asarray([h.time_sec for h in seq],dtype=float)
        before=warp(times,km,ka);after=warp(times,cm,ca)
        if np.any((before>=0)&(before<=duration)&((after<0)|(after>duration))):
            return "Candidate would discard a source event"
    return ""


def run_phase_repair(song_dir,midi_path,audio_path,knots_m,knots_a,bars,drums,vocals,guitars,real_drums,
                     duration,opening_bars,mode,opening_check):
    from . import alignment_research_features as feats
    from . import alignment_research_solver as solver

    km=np.asarray(knots_m,dtype=float);ka=np.asarray(knots_a,dtype=float)
    root=Path(song_dir).parent.parent/"logs"/"alignment-research"
    seeded=mode in ("phase_seeded","phase_seeded_compare")
    run=root/(datetime.now().strftime("%Y%m%d_%H%M%S_%f")+("_13G" if seeded else "_13F"))
    run.mkdir(parents=True,exist_ok=False)
    report={"mode":mode,"status":"fallback","methods":{}}
    result=(km,ka)
    with (run/"summary.txt").open("w",encoding="utf-8") as log_file:
        def log(msg):
            line=("[TaikoLab Phase Seeded] " if seeded else "[TaikoLab Phase Repair] ")+str(msg)
            print(line,flush=True)
            log_file.write(line+"\n");log_file.flush()
        try:
            midi_hash=feats.sha(midi_path)
            source,hits,info=feats.midi_data(midi_path)
            if feats.sha(midi_path)!=midi_hash:raise ValueError("MIDI changed during phase check")
            report["compatibility"]=duration_check(info["duration_sec"],duration)
            report["midi_sha256"]=midi_hash
            log("Recording compatibility: "+json.dumps(report["compatibility"]))
            if report["compatibility"]["status"]!="duration_compatible":
                log("WARNING: MIDI and recording duration differ materially; verify version or tempo.")
            starts=np.asarray([b[0] for b in bars],dtype=float)
            ends=np.asarray([b[1] for b in bars],dtype=float)
            if len(bars)<16 or np.any(ends<=starts) or np.any(abs(ends[:-1]-starts[1:])>.0001):
                raise ValueError("Insufficient or non-contiguous authored grid")
            if len(km)<2 or np.any(np.diff(km)<=0) or np.any(np.diff(ka)<=0):
                raise ValueError("Non-monotonic baseline")
            src=np.r_[starts,ends[-1]]
            original=warp(src,km,ka)
            # Compare full, unclipped spans only. Preserve excluded edge geometry.
            eligible=np.flatnonzero((original[:-1]>=0)&(original[1:]<=duration)&(np.diff(original)>=.30))
            if not len(eligible):raise ValueError("No full baseline bars")
            a,z=int(eligible[0]),int(eligible[-1])+1
            if len(eligible)!=z-a or a>1 or len(bars)-z>2 or len(eligible)<.90*len(bars):
                raise ValueError("Inadequate contiguous full-bar coverage")
            rows=np.column_stack((np.arange(a,z),src[a:z],src[a+1:z+1],original[a:z],original[a+1:z+1]))
            grid=original[a:z+1]
            ac,flux,actual_duration,audio_hash=feats.audio_features(audio_path,root/"cache",log)
            if abs(actual_duration-duration)>max(.10,duration*.001):
                raise ValueError("Decoded audio duration changed")
            report["audio_sha256"]=audio_hash
            report["verified_bars_1based"]=[a+1,z]
            features=solver.features(source,hits,rows)
            # Three-second corridor covers half/whole bars at most rock tempos.
            # Wider or structurally different arrangements are report-only warnings.
            radius=3.
            out=solver.multiscale(grid,features,ac,flux,duration,radius,("combined","percussion"),log)
            summaries,_=solver.summarize(grid,rows,out,features,ac,flux,radius)
            observed=detector_times(real_drums)
            if seeded:
                from .phase_seeded import refine_seed
                report["seeded_fits"]={}
                for seed_name,path in list(out.items()):
                    seed_offsets=np.asarray(path["offsets"],dtype=float)
                    _,seed_detail=solver.assess(grid,features,seed_offsets,ac,flux)
                    # Class matching is deliberately NOT a precondition here:
                    # a coherent coarse seed may still need accurate drum timing.
                    reason=proxy_guard(summaries[seed_name],seed_offsets,seed_detail,max(8,opening_bars-a))
                    if reason:
                        report["seeded_fits"][seed_name]={"status":"skipped","reason":reason}
                        log(seed_name+" narrow fit skipped: "+reason)
                        continue
                    sm,sa=candidate_map(km,ka,src[a:z+1],seed_offsets)
                    seed_grid=warp(src[a:z+1],sm,sa)
                    seed_audit=detector_audit(drums,observed,km,ka,sm,sa,src)
                    delta,fit=refine_seed(src[a:z+1],grid,seed_grid,sm,sa,bars[a:z],drums,observed,warp,
                                          lock_first=a>0,lock_last=z<len(bars))
                    fit["seed_class_detector"]=seed_audit
                    report["seeded_fits"][seed_name]=fit
                    log(seed_name+" narrow detector fit: "+json.dumps(fit))
                    if fit["status"]!="refined":continue
                    refined_name=seed_name+"_seeded"
                    refined_path={**path,"offsets":seed_offsets+delta}
                    refined_summary,_=solver.summarize(grid,rows,{refined_name:refined_path},features,ac,flux,radius)
                    out[refined_name]=refined_path
                    summaries.update(refined_summary)
            candidates=[]
            for name,path in out.items():
                offsets=np.asarray(path["offsets"],dtype=float)
                summary=summaries[name]
                _,detail=solver.assess(grid,features,offsets,ac,flux)
                rec={"summary":summary,"guard_rejections":[]}
                report["methods"][name]=rec
                # Retain the complete original warp; only add the bounded correction.
                cm,ca=candidate_map(km,ka,src[a:z+1],offsets)
                corrected=warp(src,cm,ca)
                reject=rec["guard_rejections"]
                r=proxy_guard(summary,offsets,detail,max(8,opening_bars-a))
                if r:reject.append(r)
                r=geometry_guard(src,original,corrected,duration,(drums,vocals,guitars),km,ka,cm,ca)
                if r:reject.append(r)
                # Solver scores linear bar phases. Don't trust that model if original
                # intra-bar warp differs materially from those linear phases.
                interior=(km>=src[a])&(km<=src[z])
                if interior.any() and np.max(np.abs(ka[interior]-np.interp(km[interior],src[a:z+1],grid)))>.04:
                    reject.append("Baseline intra-bar warp differs from feature model")
                audit=detector_audit(drums,observed,km,ka,cm,ca,src)
                rec["class_detector"]=audit
                if audit["status"]!="ok":reject.append("Insufficient class detector evidence")
                elif (audit["gain35"]<-.025 or audit["gain20"]<-.04 or
                      audit["degraded_windows"]>max(2,audit["review_windows"]*.15)):
                    reject.append("Class-aware detector regressed")
                if not opening_check(cm,ca):reject.append("Authored opening constraint rejected candidate")
                if report["compatibility"]["status"]!="duration_compatible":reject.append("Recording duration compatibility requires review")
                rec["eligible"]=not reject
                rec["offsets_ms"]=[round(float(x)*1000,1) for x in offsets]
                h=summary["holdout_proxy"].get("harmonic",{}).get("gain",0)
                p=summary["holdout_proxy"].get("percussion",{}).get("gain",0)
                log(name+": "+json.dumps({k:v for k,v in summary.items() if k!="four_bar_windows"}))
                log(name+" detector="+json.dumps(audit)+"; "+("eligible" if not reject else "; ".join(reject)))
                if not reject:
                    merit=.6*h+.4*p
                    if seeded:
                        # Rank only candidates that already pass every existing
                        # guard. Prefer independently corroborated exact timing.
                        merit+=.50*audit["gain20"]+.30*audit["gain35"]
                    candidates.append((merit,name,cm,ca))
            if feats.sha(midi_path)!=midi_hash or feats.sha(audio_path)!=audio_hash:
                raise ValueError("Inputs changed during phase check")
            if candidates:
                _,name,cm,ca=max(candidates,key=lambda x:x[0])
                report["selected"]=name
                if mode in ("phase_guarded","phase_seeded"):
                    result=(cm,ca);report["status"]="applied"
                    report["reason"]=("Phase-seeded narrow fit passed all cross-modal, detector, geometry and opening guards"
                                      if name.endswith("_seeded") else
                                      "Coherent cross-modal improvement; class detector, source geometry and opening guarded")
                else:
                    report["status"]="comparison_only";report["reason"]="Eligible candidate, grid unchanged by request"
            else:
                report["status"]="comparison_only" if mode in ("phase_compare","phase_seeded_compare") else "fallback"
                report["reason"]="No candidate passed all guards; verify recording/phase if unresolved"
                if seeded:report["reason"]+=" after coarse and narrow detector comparisons"
                if any(abs(v["summary"].get("median_shift_ms",0))>=160 for v in report["methods"].values()):
                    log("WARNING: coherent phase alternatives exist, but automated repair was not sufficiently supported.")
        except Exception as exc:
            report.update(status="fallback",reason=f"{type(exc).__name__}: {exc}")
            result=(km,ka)
        log("RESULT="+report["status"]+" | "+report.get("reason",""))
        (run/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
        log("Logs: "+str(run))
    return *result,report
