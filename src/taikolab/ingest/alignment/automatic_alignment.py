"""Conservative orchestration of validated alignment stages before event warping.

No second transcription, no modification of existing workspaces by this module,
and no inference based solely on the overall drum-lock percentage.
"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
import json
import numpy as np

from . import targeted_repair as targeted
from .phase_repair import run_phase_repair, warp, retained, detector_audit

MODES=("automatic","automatic_compare")

def _stage_guard(src,oldmap,newmap,duration,events,observed,opening_check,*,local=False):
    km,ka=oldmap;nm,na=newmap
    if len(nm)<2 or not np.isfinite(nm).all() or not np.isfinite(na).all() or np.any(np.diff(nm)<=0) or np.any(np.diff(na)<=0):
        return "Non-monotonic or invalid candidate",{}
    old=warp(src,km,ka);new=warp(src,nm,na)
    if not np.array_equal(retained(old,duration),retained(new,duration)):
        return "Retained source bar identities changed",{}
    if np.any((old>=0)&(new<0)) or np.any((old<=duration)&(new>duration)):
        return "Candidate moves source boundary outside audio",{}
    for seq in events:
        t=np.asarray([h.time_sec for h in seq],dtype=float)
        a=warp(t,km,ka);b=warp(t,nm,na)
        if np.any((a>=0)&(a<=duration)&((b<0)|(b>duration))):
            return "Candidate would discard a source event",{}
    if not opening_check(nm,na):return "Authored opening constraint",{}
    _,_,ob=targeted.geometry(src,old)
    _,_,nb=targeted.geometry(src,new)
    if np.any(nb & ~ob):return "New source-relative geometry anomaly",{}
    audit=detector_audit(events[0],observed,km,ka,nm,na,src)
    if audit["status"]!="ok":return "Insufficient independent class detector evidence",audit
    # Regional repairs must not materially erode wider fit. Phase stage
    # already enforces the cross-modal and class-aware thresholds of 13G.
    if local and (audit["gain35"]<-.01 or audit["gain20"]<-.02 or
                  audit["degraded_windows"]>max(2,audit["review_windows"]*.10)):
        return "Overall detector coverage regressed",audit
    return "",audit

def _phase_warning(report):
    if report.get("compatibility",{}).get("status")=="duration_mismatch_review":
        return "Recording duration mismatch: verify source recording and authored tempo"
    if not report.get("methods"):
        return "Phase verification unavailable: "+report.get("reason","no report")
    for rec in report["methods"].values():
        s=rec.get("summary",{});h=s.get("holdout_proxy",{}).get("harmonic",{});p=s.get("holdout_proxy",{}).get("percussion",{})
        if abs(s.get("median_shift_ms",0))>=160 and h.get("gain",0)>=.045 and p.get("gain",0)>=.02:
            return "Coherent alternate phase found but not accepted; verify timing by ear"
    return ""

def run_automatic(song_dir,midi_path,audio_path,knots_m,knots_a,bars,drums,vocals,guitars,real_drums,
                  duration,protected_through,opening_bars,mode,opening_check):
    original=(np.asarray(knots_m,dtype=float),np.asarray(knots_a,dtype=float))
    current=original
    report={"mode":mode,"status":"preserved","stages":[],"warnings":[]}
    root=Path(song_dir).parent.parent/"logs"/"alignment-research"
    folder=root/(datetime.now().strftime("%Y%m%d_%H%M%S_%f")+"_13H")
    folder.mkdir(parents=True,exist_ok=False)
    with (folder/"summary.txt").open("w",encoding="utf-8") as f:
        def log(msg):
            line="[TaikoLab Automatic Alignment] "+str(msg)
            print(line,flush=True);f.write(line+"\n");f.flush()
        compare=mode=="automatic_compare"
        log("Mode="+mode+"; geometry -> phase-seeded -> residual repair if appropriate.")
        if compare:log("COMPARE ONLY: downstream candidate stages may report provisional applications; final grid remains unchanged.")
        try:
            if len(bars)<5:raise ValueError("Too few bars for automatic verification")
            src=np.r_[[b[0] for b in bars],bars[-1][1]].astype(float)
            if np.any(np.diff(src)<=0) or any(abs(x[1]-y[0])>.0001 for x,y in zip(bars,bars[1:])):
                raise ValueError("Non-contiguous source geometry")
            observed=targeted.detector_times(real_drums)
            events=(drums,vocals,guitars)

            def local_stage(label,repair_mode):
                nonlocal current
                row={"stage":label,"status":"unchanged"}
                report["stages"].append(row)
                try:
                    cm,ca,r=targeted.refine(*current,bars,drums,real_drums,duration,protected_through,repair_mode)
                    row["details"]=r
                    if r.get("applied_boundaries",0):
                        reason,audit=_stage_guard(src,current,(cm,ca),duration,events,observed,opening_check,local=True)
                        row["detector"]=audit
                        if reason:
                            row.update(status="rejected",reason=reason)
                        else:
                            current=(cm,ca);row["status"]="accepted"
                    else:row["reason"]=r.get("reason","No supported local change")
                except Exception as exc:
                    row.update(status="unavailable",reason=f"{type(exc).__name__}: {exc}")
                    report["warnings"].append(label+" verification unavailable")
                log(f"{label}: {row['status']}; proposed boundaries={row.get('details',{}).get('applied_boundaries',0)}; {row.get('reason','')}")

            local_stage("geometry","targeted_geometry")
            phase={"stage":"phase_seeded","status":"unchanged"}
            report["stages"].append(phase)
            try:
                # Always evaluate phase, even when drum-lock percentage is high.
                # Cached features and the existing detector are reused.
                cm,ca,r=run_phase_repair(song_dir,midi_path,audio_path,*current,bars,drums,vocals,guitars,real_drums,
                                        duration,opening_bars,"phase_seeded",opening_check)
                phase["details"]=r
                if r.get("status")=="applied":
                    reason,audit=_stage_guard(src,current,(cm,ca),duration,events,observed,opening_check)
                    phase["detector"]=audit
                    if reason:phase.update(status="rejected",reason=reason)
                    else:
                        current=(cm,ca);phase.update(status="accepted",reason=r.get("reason",""))
                else:phase["reason"]=r.get("reason","No supported phase movement")
                if phase["status"]!="accepted":
                    warning=_phase_warning(r)
                    if warning:report["warnings"].append(warning)
            except Exception as exc:
                phase.update(status="unavailable",reason=f"{type(exc).__name__}: {exc}")
                report["warnings"].append("Phase verification unavailable")
            log("phase_seeded: "+phase["status"]+"; "+phase.get("reason",""))

            # The successful 13G fit already includes narrow detector
            # refinement. Don't let another, wider local search overwrite it.
            # Unchanged phase paths may still benefit from localized repair.
            if phase["status"]=="accepted":
                report["stages"].append({"stage":"residual","status":"skipped",
                                         "reason":"Accepted phase includes narrow detector refinement; preserve it"})
                log("residual: skipped; preserving accepted phase-seeded fit")
            else:
                local_stage("residual","targeted_drift")

            before=warp(src,*original);after=warp(src,*current)
            changed=int(np.sum(np.abs(after-before)>.001))
            _,_,flags=targeted.geometry(src,after)
            geometry=[int(x)+1 for x in np.flatnonzero(flags)]
            audit=detector_audit(drums,observed,*original,*current,src)
            report.update(changed_boundaries=changed,max_shift_ms=round(float(np.max(abs(after-before)))*1000,1),
                          geometry_bars_1based=geometry,detector=audit)
            if geometry:report["warnings"].append("Source-relative geometry remains at bars "+str(geometry))
            if audit["status"]!="ok":report["warnings"].append("Insufficient class detector evidence; verify by ear")
            # Protect previously good overall class alignment across stacked
            # steps, not only each individual acceptance decision.
            if changed and (audit["status"]!="ok" or audit.get("gain35",0)<-.025 or audit.get("gain20",0)<-.04):
                report["warnings"].append("Combined result failed final detector guard; baseline restored")
                report["rejected_candidate"]={"changed_boundaries":changed,"max_shift_ms":report["max_shift_ms"],"detector":audit}
                current=original;report["status"]="fallback";report["changed_boundaries"]=0
                report["max_shift_ms"]=0.0
                report["detector"]=detector_audit(drums,observed,*original,*original,src)
                report["geometry_bars_1based"]=[int(x)+1 for x in np.flatnonzero(targeted.geometry(src,before)[2])]
            elif compare:
                report["status"]="comparison_only"
            elif changed:
                report["status"]="applied"
            else:report["status"]="preserved"
            if compare:current=original
            report["review_recommended"]=bool(report["warnings"])
        except Exception as exc:
            report.update(status="fallback",reason=f"{type(exc).__name__}: {exc}",review_recommended=True,changed_boundaries=0)
            current=original
        for warning in report["warnings"]:log("WARNING: "+warning)
        summary=(f"RESULT={report['status']}; proposed/accepted boundaries={report.get('changed_boundaries',0)}; "
                 f"review recommended={report.get('review_recommended',True)}; "
                 f"detector={json.dumps(report.get('detector',{}))}")
        report["summary"]=summary
        log(summary)
        log("Logs: "+str(folder))
        (folder/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    return *current,report
