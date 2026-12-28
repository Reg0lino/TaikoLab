"""13D7-8: experimental localized alignment, with fixed outer anchors."""
from __future__ import annotations
import csv
from datetime import datetime
import json
from pathlib import Path
import time
import numpy as np
from . import alignment_research_features as feats
from . import alignment_research_solver as solver

MODES=("local_geometry","local_audio","local_guarded","local_drift","local_compare")
DT=feats.DT
VERSION="13D7-onsets-v1"

def attack_events(midi):
    import mido
    events=set();t=0.
    for msg in mido.MidiFile(str(midi)):
        t+=msg.time
        if msg.type!='note_on' or msg.velocity<=0:continue
        if msg.channel!=9:k=5
        elif msg.note in (35,36):k=0
        elif msg.note in (37,38,39,40):k=1
        elif msg.note in (41,43,45,47,48,50):k=2
        elif msg.note in (42,44,46,49,51,52,53,55,57,59):k=3
        else:k=4
        events.add((int(round(t/DT)),k))
    if t>900:raise ValueError("MIDI exceeds research limit")
    return np.asarray(sorted(events),dtype=float).reshape(-1,2)*np.array([DT,1.])

def audio_onsets(path,cache,log,expected):
    import librosa
    from scipy.ndimage import maximum_filter1d,gaussian_filter1d
    digest=feats.sha(path)
    if digest!=expected:raise ValueError('Decoded audio fingerprint mismatch')
    cache.mkdir(parents=True,exist_ok=True)
    loc=cache/(VERSION+'_'+digest+'.npz')
    if loc.is_file():
        try:
            with np.load(loc,allow_pickle=False) as z:
                c,p,d=z['chroma'],z['flux'],float(z['duration'])
                if c.ndim==2 and c.shape[0]==12 and p.shape==(6,c.shape[1]) and np.isfinite(c).all() and np.isfinite(p).all() and 1<=d<=900:
                    log('Extended audio features: cache hit');return c,p,d
        except (OSError,ValueError,KeyError):pass
    log('Extended audio features: cache miss (multiband transients + harmonic chroma)')
    if librosa.get_duration(path=str(path))>900:raise ValueError('Audio exceeds research limit')
    y,sr=librosa.load(str(path),sr=feats.SR,mono=True)
    duration=len(y)/sr
    if duration<1:raise ValueError('Audio too short')
    mag=np.abs(librosa.stft(y,n_fft=4096,hop_length=feats.HOP))
    harmonic,percussive=librosa.decompose.hpss(mag)
    chroma=librosa.feature.chroma_stft(S=harmonic**2,sr=sr,n_fft=4096,hop_length=feats.HOP,norm=2).astype(np.float32)
    freq=librosa.fft_frequencies(sr=sr,n_fft=4096)
    def flux(m):
        a=np.log1p(m)
        return np.maximum(0,np.diff(a,axis=1,prepend=a[:,:1]))
    f=flux(percussive); full=flux(mag)
    def band(arr,lo,hi):
        x=arr[(freq>=lo)&(freq<hi)].mean(axis=0)
        scale=maximum_filter1d(x,size=101)
        x=np.clip(x/np.maximum(scale,max(1e-8,float(np.percentile(x,85))*.5)),0,1)
        return gaussian_filter1d(maximum_filter1d(x,size=3),sigma=.65)
    low=band(f,35,220);mid=band(f,250,4000);toms=band(f,70,800);high=band(f,3000,10500)
    broad=band(f,50,10000); attacks=band(full,80,9000)
    p=np.asarray([low,mid,toms,high,broad,attacks],dtype=np.float32)
    if feats.sha(path)!=digest:raise ValueError('Audio changed during extraction')
    tmp=loc.with_name(loc.stem+'.'+str(time.time_ns())+'.npz')
    np.savez_compressed(tmp,chroma=chroma,flux=p,duration=duration);tmp.replace(loc)
    return chroma,p,duration

def geometry(rows,meters):
    sd=rows[:,2]-rows[:,1];ad=rows[:,4]-rows[:,3];rat=ad/sd
    ref=np.array([np.median(rat[max(0,i-6):i+7]) for i in range(len(rat))])
    flag=np.abs(np.log(rat/ref))>=np.log(1.28)
    pair=[]
    for i in range(2,len(rat)-3):
        # Four surrounding measurements establish an undistorted expected pace.
        neighbors=[i-2,i-1,i+2,i+3];base=float(np.median(rat[neighbors]))
        if max(abs(rat[j]/base-1) for j in neighbors)>.14:continue
        if any(tuple(meters[j])!=tuple(meters[i]) for j in [*neighbors,i+1]):continue
        if max(abs(sd[j]/sd[i]-1) for j in [*neighbors,i+1])>.09:continue
        a,b=rat[i:i+2]/base
        scale=(ad[i]+ad[i+1])/(sd[i]+sd[i+1])
        if min(a,b)<.77 and max(a,b)>1.28 and abs(scale/base-1)<.07:
            shift=ad[i:i+2].sum()*sd[i]/sd[i:i+2].sum()-ad[i]
            if .15<=abs(shift)<=1.25:
                pair.append((i,float(shift)));flag[i:i+2]=True
    tail=np.arange(max(0,len(rat)-8),len(rat))
    flag[tail]|=np.abs(np.log(rat[tail]/np.median(rat)))>=np.log(1.45)
    groups=[]
    for i in np.flatnonzero(flag):
        i=int(i)
        if groups and i-groups[-1][-1]<=2:groups[-1].append(i)
        else:groups.append([i])
    windows=[]
    for g in groups:
        a,z=max(0,g[0]-2),min(len(rat),g[-1]+3)
        if windows and a<windows[-1][1]:
            x,y,old=windows[-1];windows[-1]=(x,max(y,z),old+g)
        else:windows.append((a,z,g))
    return sd,ref,pair,windows

def broad_bars(events,rows):
    # Split simultaneous attacks together, rather than counting a chord as
    # multiple independent validation events. Holdout every third cluster.
    t=events[:,0];groups=np.unique(t);val=groups[2::3]
    result=[]
    for _,s,e,a,b in rows:
        sel=(t>=s)&(t<e); q=events[sel]
        phase=(q[:,0]-s)/(e-s)
        result.append((phase,q[:,1].astype(int),np.isin(q[:,0],val),q[:,0]))
    return result

def broad_score(b,left,right,start,end,p,heldout):
    ph,k,hold,t=b;mask=hold==heldout
    ph,k,t=ph[mask],k[mask],t[mask]
    if not len(ph):return None,0
    # Weight simultaneous events so one chord or drum stack counts once.
    _,inv,count=np.unique(t,return_inverse=True,return_counts=True)
    weight=1./count[inv]
    values=[]
    for a in range(0,len(left),128):
        x=start+left[a:a+128,None]+ph[None,:]*(end-start+right[a:a+128,None]-left[a:a+128,None])
        idx=np.rint(x/DT).astype(int);ok=(idx>=0)&(idx<p.shape[1]);idx=np.clip(idx,0,p.shape[1]-1)
        values.extend(np.sum(np.where(ok,p[k[None,:],idx],0)*weight,axis=1)/weight.sum())
    return np.asarray(values),len(count)

def score(harm,broad,start,end,l,r,c,p,held):
    (h,n),_=solver.scores(harm,start,end,l,r,c,p[:2],held)
    q,m=broad_score(broad,l,r,start,end,p,held)
    return h,n,q,m

def lattice(grid,sd):
    geo=grid[0]+np.r_[0,np.cumsum(sd)]/sum(sd)*(grid[-1]-grid[0])
    out=[np.array([0.])]
    for i in range(1,len(grid)-1):
        seed=geo[i]-grid[i];lo=max(-1.25,min(-.32,seed-.28));hi=min(1.25,max(.32,seed+.28))
        x=np.r_[np.arange(np.ceil(lo/.04),np.floor(hi/.04)+1)*.04,0.]
        if abs(seed)<=1.25:x=np.r_[x,seed]
        out.append(np.unique(np.round(x,6)))
    return out+[np.array([0.])]

def solve_local(grid,sd,harm,broad,c,p,penalty):
    X=lattice(grid,sd);scale=(grid[-1]-grid[0])/sum(sd);prev=np.array([0.]);back=[]
    for i in range(len(sd)):
        dd=grid[i+1]-grid[i]+X[i+1][None,:]-X[i][:,None];target=sd[i]*scale
        ix,jx=np.where((dd>=max(.12,.55*target))&(dd<=1.65*target))
        if not len(ix):raise ValueError('No admissible duration')
        l,r=X[i][ix],X[i+1][jx];h,n,q,m=score(harm[i],broad[i],grid[i],grid[i+1],l,r,c,p,False)
        if h is None and q is None:v=np.zeros(len(l))
        elif h is None:v=q
        elif q is None:v=h
        else:v=.4*h+.6*q
        # Source-relative duration regularization and small movement prior.
        val=prev[ix]+v-penalty*np.abs(np.log(dd[ix,jx]/target))-.015*np.abs(l-r)-.006*np.abs((l+r)/2)
        best=np.full(len(X[i+1]),-np.inf);np.maximum.at(best,jx,val)
        pred=np.full(len(best),-1,dtype=int)
        good=np.isfinite(val)&(val==best[jx]);pred[jx[good]]=ix[good]
        if not np.isfinite(best).any():raise ValueError('No admissible path')
        prev=best;back.append(pred)
    k=int(np.argmax(prev));out=[X[-1][k]]
    for i in range(len(back)-1,-1,-1):k=int(back[i][k]);out.append(X[i][k])
    return np.asarray(out[::-1])

def assess(grid,d,harm,broad,c,p):
    values={'harmonic':[],'broad_onsets':[]}
    for i in range(len(harm)):
        h,n,q,m=score(harm[i],broad[i],grid[i],grid[i+1],np.array([0.,d[i]]),np.array([0.,d[i+1]]),c,p,True)
        for k,v,w in [('harmonic',h,n),('broad_onsets',q,m)]:
            if v is not None and w:values[k].append((float(v[0]),float(v[1]),int(w),i))
    out={}
    for k,v in values.items():
        if not v:continue
        a,b,w,i=np.asarray(v).T;gain=b-a
        out[k]={'bars':len(v),'samples':int(w.sum()),'baseline':round(float(np.average(a,weights=w)),5),
               'candidate':round(float(np.average(b,weights=w)),5),'gain':round(float(np.average(gain,weights=w)),5),
               'degraded_bars':int(sum(gain<-.10))}
    return out

def accept(stats,d,grid,sd):
    if np.max(np.abs(d))<.06:return False,'no meaningful displacement'
    if np.max(np.abs(d))>1.25 or d[0]!=0 or d[-1]!=0:return False,'unsafe anchors or displacement'
    target=sd*(grid[-1]-grid[0])/sum(sd)
    old=np.abs(np.log(np.diff(grid)/target));new=np.abs(np.log(np.diff(grid+d)/target))
    if np.max(new)>.36 and np.max(new)>np.max(old)+.01:return False,'new duration anomaly'
    on=stats.get('broad_onsets',{});h=stats.get('harmonic',{})
    if on.get('samples',0)<12 or on.get('bars',0)<3:return False,'insufficient independent held-out onset groups'
    if on['gain']<.045:return False,'weak local onset improvement'
    if h.get('samples',0)>=12 and (h.get('gain',0)<-.035 or h.get('degraded_bars',0)>1):return False,'harmonic evidence conflicts'
    if on['degraded_bars']>0:return False,'held-out onset degradation in neighboring bar'
    return True,'local withheld onset improvement; experimental listening required'

def run_local(folder,root,mode):
    from taikolab.schemas import SongAnalysis,SongOverrides
    from .experimental_alignment import apply_grid,fresh_overrides
    folder=Path(folder);root=Path(root)
    run=root/'logs'/'alignment-research'/(datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'_13D7_9');run.mkdir(parents=True)
    result={'workspace':folder.name,'mode':mode,'status':'fallback','regions':[]};csvrows=[]
    with (run/'summary.txt').open('w',encoding='utf-8') as f:
        def log(msg):
            line='[TaikoLab Local Alignment] '+str(msg);print(line,flush=True);f.write(line+'\n');f.flush()
        try:
            ad=feats.read_json(folder/'analysis.json');art=feats.read_json(folder/'alignment.json')
            analysis=SongAnalysis.model_validate(ad);ovp=folder/'overrides.json'
            ov=SongOverrides.model_validate(feats.read_json(ovp)) if ovp.is_file() else SongOverrides(song_id=analysis.song_id,title=analysis.title,artist=analysis.artist)
            oldhash=feats.sha(ovp) if ovp.is_file() else None
            if mode!='local_compare' and not fresh_overrides(ov):raise ValueError('Existing manual edits or timing overrides; use a fresh build')
            midi=next((folder/n for n in ('input.mid','input.midi') if (folder/n).is_file()),None)
            if midi is None:raise ValueError('Missing staged MIDI')
            digest=feats.sha(midi);rows,total=feats.verified_mapping(folder,ad,digest);rows=solver.contiguous_run(rows,total)
            if ad['alignment_id']!=art['alignment_id']:raise ValueError('Alignment identity mismatch')
            if art.get('solver')=='manual-offset':raise ValueError('Manual offset capture is protected')
            if feats.sha(folder/'audio_clean.wav')!=art['audio_sha256']:raise ValueError('Decoded audio fingerprint mismatch')
            grid=np.r_[rows[:,3],rows[-1,4]];meters=[(ad['midi_measure_spans'][int(i)]['numerator'],ad['midi_measure_spans'][int(i)]['denominator']) for i in rows[:,0]]
            sd,ref,pairs,windows=geometry(rows,meters);delta=np.zeros(len(grid))
            result.update(alignment_id=ad['alignment_id'],midi_sha256=digest,audio_sha256=art['audio_sha256'],verified_bars=len(rows),total_bars=total)
            log(f'Mode={mode}; {len(pairs)} compensated pairs, {len(windows)} suspect regions; bars reported 1-based')
            # Never change authored pre-drum opening, or unverified edge spans.
            src,hits,_=feats.midi_data(midi);events=attack_events(midi)
            if feats.sha(midi)!=digest:raise ValueError('Staged MIDI changed')
            core=events[events[:,1]<3,0];protect=max(2,int(np.searchsorted(rows[:,2],core[0],side='right'))+1) if len(core) else len(rows)
            if mode in ('local_drift','local_compare'):
                # Scan regular regions too, without overlapping geometry windows.
                for a in range(protect,len(rows)-8,8):
                    z=a+8
                    if not any(a<y and z>x for x,y,_ in windows):windows.append((a,z,[]))
                windows.sort()
            for i,s in pairs:
                rec={'type':'compensated_pair','bars':[int(rows[i,0])+1,int(rows[i+1,0])+1],'shift_ms':round(s*1000,2)}
                ok=i>=protect and i+2<len(rows) and not np.any(delta[i:i+3])
                rec['eligible']=bool(ok)
                rec['accepted']=bool(ok and mode=='local_geometry')
                if rec['accepted']:delta[i+1]=s
                result['regions'].append(rec);log(str(rec))
                csvrows.append({'method':'geometry','boundary_before_output_bar_1based':int(rows[i+1,0])+1,'captured_sec':float(grid[i+1]),'proposed_sec':float(grid[i+1]+s),'accepted':rec['accepted']})
            if mode=='local_geometry':
                for a,z,flag in windows:
                    rec={'type':'geometry_review','bars':[int(rows[a,0])+1,int(rows[z-1,0])+1],
                         'flagged':[{'bar':int(rows[i,0])+1,'source_sec':round(float(sd[i]),4),'captured_sec':round(float(grid[i+1]-grid[i]),4)} for i in flag],
                         'status':'only_compensated_pairs_eligible'}
                    result['regions'].append(rec);log(str(rec))
            if mode!='local_geometry' and windows:
                c,p,duration=audio_onsets(folder/'audio_clean.wav',root/'logs'/'alignment-research'/'cache',log,art['audio_sha256'])
                if abs(duration-analysis.duration_sec)>max(.1,duration*.001) or grid[-1]>duration+.025:raise ValueError('Audio duration mismatch')
                harm=solver.features(src,hits,rows);broad=broad_bars(events,rows)
                for a,z,flag in windows:
                    rec={'type':'anomaly' if flag else 'drift_scan','bars':[int(rows[a,0])+1,int(rows[z-1,0])+1],'flagged':[int(rows[i,0])+1 for i in flag],'methods':{}}
                    result['regions'].append(rec)
                    if a<protect or z>=len(rows) or z-a>14:
                        rec['status']='review_only_untrusted_edge_or_length';log(str(rec));continue
                    g=grid[a:z+1];s=sd[a:z];methods=('local_audio','local_guarded') if mode=='local_compare' else (('local_guarded',) if mode=='local_drift' else (mode,))
                    for name in methods:
                        try:
                            d=solve_local(g,s,harm[a:z],broad[a:z],c,p,.035 if name=='local_audio' else .24)
                            stats=assess(g,d,harm[a:z],broad[a:z],c,p);ok,reason=accept(stats,d,g,s)
                            applied=ok and mode!='local_compare' and not np.any(delta[a:z+1])
                            if applied:delta[a:z+1]=d
                            rec['methods'][name]={'accepted':bool(applied),'eligible':bool(ok),'reason':reason,'scores':stats,'max_shift_ms':round(float(np.max(np.abs(d)))*1000,2)}
                            for j in range(len(d)):csvrows.append({'method':name,'boundary_before_output_bar_1based':int(rows[a,0])+1+j,'captured_sec':float(g[j]),'proposed_sec':float(g[j]+d[j]),'accepted':bool(applied)})
                        except ValueError as exc:rec['methods'][name]={'accepted':False,'reason':str(exc)}
                    log(str(rec))
            if mode=='local_compare':result.update(status='comparison_only',reason='no grid changes requested')
            elif np.any(np.abs(delta)>.001):
                candidate=apply_grid(analysis,ov,rows,delta)
                if (feats.sha(ovp) if ovp.is_file() else None)!=oldhash:raise ValueError('Overrides changed during alignment')
                tmp=ovp.with_suffix('.local-alignment-tmp');tmp.write_text(candidate.model_dump_json(indent=2),encoding='utf-8');tmp.replace(ovp)
                result.update(status='applied_grid',reason='experimental local repair',changed_boundaries=int(sum(abs(delta)>.001)))
            else:result.update(reason='no eligible local correction; captured grid preserved')
        except Exception as exc:result.update(status='fallback',reason=f'{type(exc).__name__}: {exc}')
        if csvrows:
            with (run/'barlines.csv').open('w',encoding='utf-8',newline='') as out:
                w=csv.DictWriter(out,fieldnames=list(csvrows[0]));w.writeheader();w.writerows(csvrows)
        (run/'report.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
        log(f'RESULT={result["status"]} | {result.get("reason","")} | Logs: {run}')
    return result

def main():
    """Read-only comparisons on existing captures, without running the importer."""
    import argparse
    parser=argparse.ArgumentParser(description='Compare localized timing candidates without changing chart or workspace')
    parser.add_argument('workspaces',nargs='+',help='Exact directory names under workspace')
    args=parser.parse_args()
    root=Path.cwd()
    if not (root/'src'/'taikolab').is_dir():parser.error('Run from TaikoLab root')
    for name in args.workspaces:
        if Path(name).name!=name or name in ('.','..'):parser.error('Use workspace folder names, not paths')
        run_local(root/'workspace'/name,root,'local_compare')

if __name__=='__main__':main()
