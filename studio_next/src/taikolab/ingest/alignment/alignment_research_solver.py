"""TaikoLab 13D3: continuous coarse-to-fine time-warp research, read-only.
Requires TaikoLab_Alignment_Research_01.py beside this file. No new packages.
Outputs aggregate comparison and proposed barline CSV, never applies changes.
"""
from __future__ import annotations
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import sys
import time
import numpy as np
from . import alignment_research_features as r1

VERSION='13D3-r1'
MODES=('harmonic','percussion','combined','adaptive')
DT=r1.DT


def contiguous_run(rows, total):
    cuts=[0]+[i for i in range(1,len(rows)) if rows[i,0]!=rows[i-1,0]+1 or
        abs(rows[i,1]-rows[i-1,2])>.025 or abs(rows[i,3]-rows[i-1,4])>.025]+[len(rows)]
    result=max((rows[a:b] for a,b in zip(cuts,cuts[1:])),key=len)
    if len(result)<4 or len(result)/total<.80:
        raise ValueError('No contiguous verified source mapping covering at least 80% of the captured chart')
    return result


def features(source,hits,rows):
    """Use exact source-to-output phase mapping; hold out every third feature sample."""
    bars=[]
    for _,r0,r1_,a0,a1 in rows:
        idx=np.arange(max(0,int(np.ceil(r0/DT))),min(source.shape[1],int(np.ceil(r1_/DT))),3)
        idx=idx[np.linalg.norm(source[:,idx],axis=0)>.5]
        x=a0+(idx*DT-r0)/(r1_-r0)*(a1-a0)
        y=hits[(hits[:,0]>=r0)&(hits[:,0]<r1_)]
        h=a0+(y[:,0]-r0)/(r1_-r0)*(a1-a0)
        bars.append(dict(x=x,ref=source[:,idx],h=h,k=y[:,1].astype(int),
                    cx=np.arange(len(x))%3==2,px=np.arange(len(h))%3==2))
    return bars


def join(bars):
    return {k:np.concatenate([b[k] for b in bars],axis=1 if k=='ref' else 0) for k in bars[0]}


def scores(b, start, end, left, right, ac, flux, heldout=None):
    """Score linear timing warps between boundaries; exact same samples per candidate."""
    left=np.atleast_1d(left); right=np.atleast_1d(right)
    values=[]
    for key,maskkey in [('x','cx'),('h','px')]:
        mask=np.ones(len(b[key]),dtype=bool) if heldout is None else (b[maskkey]==heldout)
        x=b[key][mask]; n=len(x)
        # Sparse single events cannot vote as strongly as a full bar of evidence.
        if n < (3 if key=='x' else 2):
            values.append((None,n)); continue
        phase=np.clip((x-start)/max(end-start,1e-8),0,1)
        out=np.empty(len(left),dtype=np.float32)
        # Limit temporary arrays on long songs.
        chunk=max(1,min(256,150000//n))
        for i in range(0,len(left),chunk):
            l=left[i:i+chunk,None]; rr=right[i:i+chunk,None]
            t=x+l+(rr-l)*phase
            idx=np.rint(t/DT).astype(int)
            limit=ac.shape[1] if key=='x' else flux.shape[1]
            valid=(idx>=0)&(idx<limit)
            idx=np.clip(idx,0,limit-1)
            if key=='x':
                score=np.einsum('cpn,cn->pn',ac[:,idx],b['ref'][:,mask],optimize=True)
            else:
                score=flux[b['k'][mask][None,:],idx]
            out[i:i+chunk]=np.mean(np.where(valid,score,0),axis=1)
        values.append((out,n))
    return values


def adaptive_weight(c,p,l,r,nc,np_):
    """Discriminability proxy on separated offset hypotheses, training data only."""
    if c is None:return 0.
    if p is None:return 1.
    mid=(l+r)*.5
    def reliability(v,n):
        i=int(np.argmax(v)); far=np.abs(mid-mid[i])>=.24
        margin=max(0.,float(v[i]-np.max(v[far]))) if far.any() else 0.
        contrast=max(0.,float(np.percentile(v,90)-np.median(v)))
        return (.018+margin+.13*contrast)*min(1.,n/24.)
    a,b=reliability(c,nc),reliability(p,np_)
    return float(np.clip(a/max(a+b,1e-8),.20,.80))


def mix(c,p,mode,weight=.60):
    if mode=='harmonic':return c
    if mode=='percussion':return p
    if c is None:return p
    if p is None:return c
    return weight*c+(1-weight)*p if mode=='adaptive' else .60*c+.40*p


def solve(grid, bars, groups, candidates, ac, flux, duration, modes, *, step, progress=None, adaptive_weights=None, weights_out=None):
    """Viterbi over continuous boundary offsets, scoring linear inter-boundary warps.
    Coarse grouping prevents a locally repetitive bar from deciding song position.
    """
    X=[np.asarray(c,dtype=float) for c in candidates]
    prev={m:np.where((grid[groups[0]]+X[0]>=-.001)&(grid[groups[0]]+X[0]<=duration+.001),0.,-np.inf) for m in modes}
    backs={m:[] for m in modes}
    for j,(a,z) in enumerate(zip(groups,groups[1:])):
        start,end=grid[a],grid[z]; dur=end-start
        # Allow gradual drift and tempo changes, not arbitrary measure jumps.
        cap=max(step+.00001,min(.75,dur*.18))
        old,new=X[j],X[j+1]
        li,ri=np.where((np.abs(old[:,None]-new[None,:])<=cap+1e-8)&
            (start+old[:,None]>=-.001)&(end+new[None,:]<=duration+.001)&
            (dur+new[None,:]-old[:,None]>=max(.10,dur*.65)))
        if not len(li): raise ValueError(f'No legal warp transition at segment {j+1}')
        l,r=old[li],new[ri]
        b=join(bars[a:z]); (c,nc),(p,np_)=scores(b,start,end,l,r,ac,flux,False)
        weight_adaptive=(adaptive_weights[j] if adaptive_weights is not None else adaptive_weight(c,p,l,r,nc,np_)) if 'adaptive' in modes else .60
        if weights_out is not None:weights_out.append(weight_adaptive)
        shift=np.abs(r-l)
        # Weight by duration (not by number of dense notes), with explicit mild zero-grid prior.
        weight=max(.15,dur)
        drift_penalty=.045*shift/cap
        prior=.012*np.minimum(np.abs((l+r)/2)/.50,1.)
        for mode in modes:
            v=mix(c,p,mode,weight_adaptive)
            if v is None:
                # Lack of musical evidence must not create timing motion. Permit exact
                # continuation only (one lattice step in fine corridors).
                v=np.zeros_like(l); admissible=shift<=step*.51+1e-8
            else: admissible=np.ones(len(l),dtype=bool)
            val=np.where(admissible,prev[mode][li]+weight*(v-drift_penalty-prior),-np.inf)
            best=np.full(len(new),-np.inf); np.maximum.at(best,ri,val)
            pred=np.full(len(new),-1,dtype=int)
            good=np.isfinite(val)&(val==best[ri]); pred[ri[good]]=li[good]
            if not np.isfinite(best).any():raise ValueError(f'{mode}: no supported continuous path at segment {j+1}')
            prev[mode]=best; backs[mode].append(pred)
        if progress and ((j+1)%40==0 or j+1==len(groups)-1):progress(f'Warp segments {j+1}/{len(groups)-1}')
    paths={}
    for mode in modes:
        k=int(np.argmax(prev[mode])); out=[X[-1][k]]
        for j in range(len(backs[mode])-1,-1,-1):
            k=int(backs[mode][j][k]); out.append(X[j][k])
        paths[mode]=np.asarray(out[::-1])
    return paths


def multiscale(grid,bars,ac,flux,duration,radius,modes,log):
    # Coarse unrestricted offset search; fine per-measure search around continuous path.
    gs=list(range(0,len(bars),4))+[len(bars)]
    step=.12; offsets=np.arange(-int(radius/step),int(radius/step)+1)*step
    log(f'Coarse continuous search: {len(gs)-1} groups, {len(offsets)} offsets, {radius:g}s radius')
    weights=[]
    paths=solve(grid,bars,gs,[offsets]*len(gs),ac,flux,duration,modes,step=step,progress=log,weights_out=weights)
    out={}
    for mode,coarse in paths.items():
        seed=np.interp(grid,grid[gs],coarse)
        log(f'{mode}: fine per-measure search around continuous coarse path')
        fine=[]
        for s in seed:
            center=int(round(s/DT)); lattice=np.arange(center-16,center+17)*DT
            fine.append(lattice[np.abs(lattice)<=radius+1e-8])
        fine_weights=[weights[min(len(weights)-1,i//4)] for i in range(len(bars))]
        try:
            refined=solve(grid,bars,list(range(len(grid))),fine,ac,flux,duration,[mode],step=DT,progress=None,adaptive_weights=fine_weights)[mode]
            out[mode]={'offsets':refined,'coarse_offsets':seed,'fine_status':'ok'}
        except ValueError as exc:
            if np.any(np.diff(grid+seed)<=0):raise
            out[mode]={'offsets':seed,'coarse_offsets':seed,'fine_status':'coarse_only: '+str(exc)}
    if 'adaptive' in out:out['adaptive']['harmonic_weights_by_four_bar_group']=weights
    return out


def assess(grid,bars,offsets,ac,flux):
    stats={}
    detail=[]
    for i,b in enumerate(bars):
        # All-sample scores and separate interleaved holdout scores, not ground truth.
        base=scores(b,grid[i],grid[i+1],[0.],[0.],ac,flux,True)
        alt=scores(b,grid[i],grid[i+1],[offsets[i]],[offsets[i+1]],ac,flux,True)
        row={}
        for name,(v,n),(w,_) in zip(('harmonic','percussion'),base,alt):
            if v is not None and w is not None:row[name]=(float(v[0]),float(w[0]),n)
        detail.append(row)
    for name in ('harmonic','percussion'):
        v=[r[name] for r in detail if name in r]
        if not v:continue
        a,b,n=np.asarray(v).T; gain=b-a
        stats[name]={'bars':len(v),'samples':int(n.sum()),'baseline':round(float(a.mean()),4),'candidate':round(float(b.mean()),4),
                     'gain':round(float(gain.mean()),4),'improved_bars':int(np.sum(gain>=.025)),
                     'degraded_bars':int(np.sum(gain<=-.025)),'substantially_degraded_bars':int(np.sum(gain<=-.10))}
    return stats,detail


def summarize(grid,rows,out,bars,ac,flux,radius):
    summary={}; csvrows=[]
    for mode,path in out.items():
        d=path['offsets']; proposed=grid+d
        if np.any(np.diff(proposed)<=0):raise ValueError('Non-monotonic candidate')
        stat,detail=assess(grid,bars,d,ac,flux)
        boundary_limited=bool(np.any(np.abs(d)>=radius-.13))
        moves=np.abs(d)>.12
        gains=[v['gain'] for v in stat.values()]; major=any(v['substantially_degraded_bars']>max(2,v['bars']*.20) for v in stat.values())
        # Research-only classification: no confidence guarantee, never commits.
        if boundary_limited: status='search_boundary_review'
        elif not moves.any():status='near_original'
        elif not gains or max(gains)<.025 or major:status='weak_or_conflicting_evidence'
        elif any(g<-.025 for g in gains):status='modality_disagreement'
        else:status='candidate_for_manual_review'
        summary[mode]={'status':status,'fine_status':path['fine_status'],'first_shift_ms':round(float(d[0])*1000),
            'last_shift_ms':round(float(d[-1])*1000),'median_shift_ms':round(float(np.median(d))*1000),
            'max_abs_shift_ms':round(float(np.max(np.abs(d)))*1000),'barlines_over_120ms':int(moves.sum()),
            'search_radius_touched':boundary_limited,'holdout_proxy':stat,'four_bar_windows':[]}
        for a in range(0,len(bars),4):
            z=min(len(bars),a+4); rec={'bars_1based':[int(rows[a,0])+1,int(rows[z-1,0])+1],
                'shift_start_ms':round(float(d[a])*1000),'shift_end_ms':round(float(d[z])*1000)}
            for name in ('harmonic','percussion'):
                x=[r[name] for r in detail[a:z] if name in r]
                if x:rec[name+'_holdout_gain']=round(float(np.mean([q[1]-q[0] for q in x])),4)
            summary[mode]['four_bar_windows'].append(rec)
        for i in range(len(grid)):
            csvrows.append({'method':mode,'boundary_before_output_bar_1based':int(rows[min(i,len(rows)-1),0])+1+(i==len(rows)),
                'captured_sec':round(float(grid[i]),6),'proposed_sec':round(float(proposed[i]),6),'shift_ms':round(float(d[i])*1000,2)})
    return summary,csvrows


def inspect(folder,args,cache,run,log):
    def say(msg):log(f'[{folder.name}] {msg}')
    analysis=r1.read_json(folder/'analysis.json')
    midi=next((folder/n for n in ('input.mid','input.midi') if (folder/n).is_file()),None)
    if midi is None: raise ValueError('Missing staged MIDI')
    midi_hash=r1.sha(midi)
    source,hits,info=r1.midi_data(midi)
    if r1.sha(midi)!=midi_hash:raise ValueError('MIDI changed during analysis')
    rows,total=r1.verified_mapping(folder,analysis,midi_hash)
    rows=contiguous_run(rows,total)
    grid=np.r_[rows[:,3],rows[-1,4]]
    audio=folder/'audio_clean.wav'
    if not audio.is_file():
        stored=Path(analysis.get('audio_path') or '')
        audio=folder/stored.name
        if not stored.name or not audio.is_file() or audio.suffix.lower() not in ('.wav','.flac','.ogg','.mp3'):
            raise ValueError('Decoded audio missing')
        say('WARNING: audio_clean.wav absent; using workspace analysis audio filename')
    ac,flux,duration,audio_sha=r1.audio_features(audio,cache,say)
    ref_duration=float(analysis['duration_sec'])
    if abs(duration-ref_duration)>max(.10,ref_duration*.001):raise ValueError('Audio duration differs from captured analysis')
    # A boundary outside decoded time is not a comparable baseline.
    if grid[0]<-.001 or grid[-1]>duration+.025:raise ValueError('Captured baseline outside decoded audio; review workspace')
    modes=tuple(args.modes)
    bars=features(source,hits,rows)
    say(f'Verified captured bars {int(rows[0,0])+1}-{int(rows[-1,0])+1}/{total}; baseline {grid[0]:.3f}–{grid[-1]:.3f}s; audio {duration:.3f}s')
    say('Comparing original captured grid, excluding manual grid/offset and simulator lead-in')
    out=multiscale(grid,bars,ac,flux,duration,args.radius,modes,say)
    summ,csvrows=summarize(grid,rows,out,bars,ac,flux,args.radius)
    # Safe filename; workspace path itself is never modified.
    safe=''.join(c if c.isalnum() or c in '-_' else '_' for c in folder.name)
    csvpath=run/(safe+'_barlines.csv')
    with csvpath.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(csvrows[0]));w.writeheader();w.writerows(csvrows)
    for mode,data in summ.items():
        say(f'{mode}: '+json.dumps({k:v for k,v in data.items() if k!='four_bar_windows'},separators=(',',':')))
    say('Read-only candidate timings: '+csvpath.name)
    return {'workspace':folder.name,'status':'complete','alignment_id':analysis.get('alignment_id'),
        'midi_sha256':midi_hash,'audio_sha256':audio_sha,'midi':info,'captured_bar_count':total,
        'first_compared_bar':int(rows[0,0])+1,'last_compared_bar':int(rows[-1,0])+1,'audio_duration_sec':round(duration,6),
        'baseline_first_sec':round(float(grid[0]),6),'baseline_last_sec':round(float(grid[-1]),6),
        'method':'Coarse-to-fine boundary-constrained Viterbi time warp; original capture time prior; fixed 60/40 fusion when both available; interleaved feature holdout, not ground truth.',
        'methods':summ,'barlines_csv':csvpath.name}


def self_test():
    # Synthetic feature tensors, not music. Known fixed time displacement.
    rng=np.random.default_rng(20); src=np.zeros((12,400),dtype=np.float32)
    for i in range(0,400,6):src[rng.integers(12),i:i+6]=1
    ac=np.zeros((12,600),dtype=np.float32); shift=48; ac[:,shift:shift+400]=src
    flux=np.zeros((2,600),dtype=np.float32); hits=[]
    for i in range(4,395,9):
        k=int(rng.integers(2)); hits.append((i*DT,k)); flux[k,i+shift-1:i+shift+2]=1
    # Source and captured mapping are identical; recording was deliberately displaced.
    grid=np.arange(9,dtype=float);rows=np.array([[i,i,i+1,i,i+1] for i in range(8)],dtype=float)
    bars=features(src,np.asarray(hits),rows)
    out=multiscale(grid,bars,ac,flux,12.,2.,MODES,lambda x:None)
    for mode in ('harmonic','combined','adaptive'):
        d=out[mode]['offsets']; assert np.max(np.abs(d-.96))<=.10,(mode,d)
    summary,_=summarize(grid,rows,out,bars,ac,flux,2.)
    assert summary['combined']['holdout_proxy']['harmonic']['gain']>.2,summary
    # Already aligned synthetic input must not receive a large move.
    aligned=multiscale(grid,bars,ac[:,shift:],flux[:,shift:],(600-shift)*DT,2.,('combined',),lambda x:None)
    assert np.max(np.abs(aligned['combined']['offsets']))<=.06,aligned
    print('PASS: known initial displacement, protected aligned control, held-out feature comparison.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('songs',nargs='*');p.add_argument('--root',type=Path,default=Path.cwd())
    p.add_argument('--radius',type=float,default=20.);p.add_argument('--modes',nargs='+',choices=MODES,default=list(MODES))
    p.add_argument('--self-test',action='store_true');p.add_argument('--list',action='store_true')
    args=p.parse_args()
    if args.self_test:self_test();return 0
    if not .24<=args.radius<=30:p.error('radius must be 0.24–30 seconds')
    root=args.root.resolve();ws=root/'workspace'
    if not (root/'src'/'taikolab').is_dir() or not ws.is_dir():p.error('Run from TaikoLab root')
    if args.list:
        for f in sorted(ws.iterdir()):
            if f.is_dir() and (f/'analysis.json').is_file():print(f.name)
        return 0
    if not args.songs:p.error('Supply workspace names or --list')
    sys.path.insert(0,str(root/'src'))
    base=root/'logs'/'alignment-research';run=base/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'_13D3');run.mkdir(parents=True)
    reports=[];failed=0
    with (run/'summary.txt').open('w',encoding='utf-8') as f:
        def log(msg):
            line='[TaikoLab Continuous Alignment] '+str(msg);print(line,flush=True);f.write(line+'\n');f.flush()
        log(f'{VERSION} | radius={args.radius:g}s | modes={args.modes} | read-only')
        for name in args.songs:
            start=time.monotonic();folder=Path(name)
            if not folder.is_absolute() and not folder.is_dir():folder=ws/name
            try:report=inspect(folder.resolve(),args,base/'cache',run,log)
            except Exception as exc:
                failed+=1;report={'workspace':folder.name,'status':'error','error':str(exc),'exception':type(exc).__name__};log(f'{folder.name}: {type(exc).__name__}: {exc}')
            report['elapsed_sec']=round(time.monotonic()-start,2);reports.append(report)
            log(f'{folder.name} finished in {report["elapsed_sec"]} seconds')
            # Incremental write survives interruption before later songs finish.
            tmp=run/'report.json.tmp';tmp.write_text(json.dumps({'version':VERSION,'reports':reports},indent=2,allow_nan=False),encoding='utf-8');tmp.replace(run/'report.json')
        log(f'NEW LOG FOLDER: {run}');log('No workspace or chart changes. Send summary.txt and report.json.')
    return int(bool(failed))


if __name__=='__main__':raise SystemExit(main())
