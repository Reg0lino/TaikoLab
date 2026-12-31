"""Build-only experimental grid layer. Retains source alignment provenance.
The original analysis/artifact remains unchanged; accepted grid uses normal overrides.
"""
from __future__ import annotations
from datetime import datetime
import csv
import json
from pathlib import Path
import numpy as np
from . import alignment_research_features as feats
from . import alignment_research_solver as solver

MODES=('legacy','adaptive','combined','harmonic','percussion','compare')


def acceptance(summary, offsets):
    if summary['fine_status']!='ok':return False,'fine solver did not complete'
    if summary['search_radius_touched']:return False,'search radius reached'
    if float(np.max(np.abs(offsets)))<=.12:return False,'captured grid already close; preserved'
    supported=[v for v in summary['holdout_proxy'].values() if v['bars']>=8 and v['samples']>=24]
    if not supported:return False,'insufficient withheld feature evidence'
    if max(v['gain'] for v in supported)<.045:return False,'insufficient overall withheld-feature improvement'
    if any(v['gain']<-.025 or v['substantially_degraded_bars']>max(2,v['bars']*.20) for v in supported):
        return False,'conflicting or degraded withheld evidence'
    return True,'substantial improvement in withheld proxy; experimental, verify by ear'


def fresh_overrides(ov):
    # Do not reinterpret saved hand edits, user timing offsets, explicit sections or meter changes.
    keys=('barline_times','alignment_anchors','custom_downbeats','tempo_anchors','sections','note_edits',
          'meter_pair_starts','meter_pair_singletons','trim_end_sec','audio_fade_duration_sec')
    return not any(getattr(ov,k,None) for k in keys) and abs(ov.global_offset_ms or 0.)<.001


def apply_grid(analysis, ov, rows, candidate):
    from taikolab.arranger.quantizer import build_base_and_warped_slots
    from taikolab.arranger.section_builder import auto_build_sections
    base,warped=build_base_and_warped_slots(analysis,ov)
    spans=analysis.midi_measure_spans or []
    if len(base)!=len(spans) or len(warped)!=len(spans):raise ValueError('chart slot count differs from captured source')
    if any(abs(s.start_sec-b.start_sec)>.001 or abs(s.end_sec-b.end_sec)>.001 or (s.numerator,s.denominator)!=(b.numerator,b.denominator) for s,b in zip(base,spans)):
        raise ValueError('chart grid differs from captured source geometry')
    if any(abs(x.end_sec-y.start_sec)>.001 for x,y in zip(base,base[1:])):raise ValueError('non-contiguous captured grid')
    start=int(rows[0,0]);end=int(rows[-1,0])+1
    if start>2 or len(base)-end>2 or end-start!=len(rows):raise ValueError('unverified interior or excessive missing edge bars')
    grid=np.r_[[b.start_sec for b in base],base[-1].end_sec]
    if len(candidate)!=end-start+1:raise ValueError('candidate length mismatch')
    delta=np.interp(np.arange(len(grid)),np.arange(start,end+1),candidate)
    new=grid+delta
    if new[0]<-1e-8 or new[-1]>analysis.duration_sec+.001 or np.any(np.diff(new)<.12):raise ValueError('candidate exceeds decoded audio or minimum measure duration')
    for i,b in enumerate(base):
        bpm=240*b.numerator/b.denominator/(new[i+1]-new[i])
        if not 25<=bpm<=480:raise ValueError('candidate produces unsupported measure BPM')
    result=ov.model_copy(deep=True)
    # Build section identity in captured coordinates, then map its bounds to the proposed grid.
    auto=ov.auto_section_on_build if ov.auto_section_on_build is not None else bool(analysis.gp_hints and analysis.gp_hints.sections)
    if auto:
        sections=auto_build_sections(analysis,base,ov)
        for sec in sections:
            a,z=sec.start_sec,sec.end_sec
            if a>0: sec.start_sec=float(np.interp(a,grid,new))
            if z<analysis.duration_sec-.001:sec.end_sec=float(np.interp(z,grid,new))
        result.sections=sections
    result.barline_times=new.tolist()
    result.global_offset_ms=0.0  # absolute decoded-audio coordinates; no second shift
    result=type(ov).model_validate(result.model_dump())
    _,final=build_base_and_warped_slots(analysis,result)
    if len(final)!=len(base) or any(abs(b.start_sec-new[i])>.001 or abs(b.end_sec-new[i+1])>.001 for i,b in enumerate(final)):
        raise ValueError('arranger did not honor proposed grid')
    return result


def run_pipeline_alignment(folder,root,mode):
    if mode=='legacy':return
    from .local_alignment import MODES as LOCAL_MODES, run_local
    if mode in LOCAL_MODES:return run_local(folder,root,mode)
    if mode not in MODES:raise ValueError('Unknown alignment mode')
    from taikolab.schemas import SongAnalysis,SongOverrides
    base=Path(root)/'logs'/'alignment-research';run=base/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'_13D4');run.mkdir(parents=True)
    folder=Path(folder); result={'workspace':folder.name,'requested_mode':mode,'status':'fallback'}
    with (run/'summary.txt').open('w',encoding='utf-8') as f:
        def log(msg):
            line='[TaikoLab Experimental Alignment] '+str(msg);print(line,flush=True);f.write(line+'\n');f.flush()
        log(f'Mode={mode}; source alignment preserved; log folder {run}')
        try:
            analysis_path=folder/'analysis.json'; ov_path=folder/'overrides.json'
            ad=feats.read_json(analysis_path);analysis=SongAnalysis.model_validate(ad)
            ov=SongOverrides.model_validate(feats.read_json(ov_path)) if ov_path.is_file() else SongOverrides(song_id=analysis.song_id,title=analysis.title,artist=analysis.artist)
            original_ov=feats.sha(ov_path) if ov_path.is_file() else None
            if mode!='compare' and not fresh_overrides(ov):raise ValueError('existing edits or explicit timing rules; use a fresh full build')
            midi=next((folder/n for n in ('input.mid','input.midi') if (folder/n).is_file()),None)
            if midi is None:raise ValueError('staged MIDI missing')
            digest=feats.sha(midi);source,hits,info=feats.midi_data(midi)
            if feats.sha(midi)!=digest:raise ValueError('staged MIDI changed')
            rows,total=feats.verified_mapping(folder,ad,digest);rows=solver.contiguous_run(rows,total)
            grid=np.r_[rows[:,3],rows[-1,4]]
            audio=folder/'audio_clean.wav'
            if not audio.is_file():raise ValueError('decoded audio_clean.wav missing')
            ac,flux,duration,audio_hash=feats.audio_features(audio,base/'cache',log)
            if abs(duration-analysis.duration_sec)>max(.10,analysis.duration_sec*.001):raise ValueError('audio duration mismatch')
            if grid[0]<-.001 or grid[-1]>duration+.025:raise ValueError('captured grid outside decoded audio')
            bars=solver.features(source,hits,rows)
            modes=solver.MODES if mode=='compare' else (mode,)
            out=solver.multiscale(grid,bars,ac,flux,duration,20.,modes,log)
            summary,csvrows=solver.summarize(grid,rows,out,bars,ac,flux,20.)
            result.update(midi_sha256=digest,audio_sha256=audio_hash,alignment_id=analysis.alignment_id,
                verified_bars=len(rows),total_bars=total,methods=summary)
            with (run/'barlines.csv').open('w',newline='',encoding='utf-8') as cf:
                writer=csv.DictWriter(cf,fieldnames=list(csvrows[0]));writer.writeheader();writer.writerows(csvrows)
            for name,data in summary.items():
                log(name+': '+json.dumps({k:v for k,v in data.items() if k!='four_bar_windows'},separators=(',',':')))
                if name=='adaptive':
                    weights=out[name]['harmonic_weights_by_four_bar_group'];data['harmonic_weights_by_four_bar_group']=weights
                    log(f'Adaptive harmonic weighting: min={min(weights):.2f}, mean={np.mean(weights):.2f}, max={max(weights):.2f}')
            if mode=='compare':result.update(status='comparison_only',reason='no chart change requested')
            else:
                offsets=out[mode]['offsets'];ok,reason=acceptance(summary[mode],offsets)
                result['reason']=reason
                if ok:
                    candidate=apply_grid(analysis,ov,rows,offsets)
                    if (feats.sha(ov_path) if ov_path.is_file() else None)!=original_ov:raise ValueError('overrides changed during experimental alignment')
                    # Save only after validation. Existing analysis and raw artifact remain intact.
                    tmp=ov_path.with_suffix('.alignment-tmp');tmp.write_text(candidate.model_dump_json(indent=2),encoding='utf-8');tmp.replace(ov_path)
                    result['status']='applied_grid';result['applied_barlines']=len(candidate.barline_times)
                else:result['status']='fallback'
        except Exception as e:
            result.update(status='fallback',reason=f'{type(e).__name__}: {e}')
        log(f"RESULT={result['status']} | {result.get('reason','')}")
        (run/'report.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
        log(f'Logs: {run}')
    return result
