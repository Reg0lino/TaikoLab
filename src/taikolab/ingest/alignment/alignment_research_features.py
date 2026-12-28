"""TaikoLab alignment research 01. Read-only workspace inspection and offset comparison.
Run from TaikoLab root with its existing Python environment. No model inference, network,
chart changes, or source exports. Only aggregate diagnostics and local feature cache.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
import time
import zipfile
import xml.etree.ElementTree as ET

VERSION = '13D2-r1'
HOP = 441
SR = 22050
DT = HOP / SR
MAX_XML = 64 * 1024 * 1024


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def tag(value):
    return value.rsplit('}', 1)[-1]


def inspect_xml(data):
    if len(data) > MAX_XML or b'<!ENTITY' in data.upper():
        raise ValueError('XML is too large or declares custom entities')
    root = ET.fromstring(data)
    counts = Counter(tag(e.tag) for e in root.iter())
    # Only schema names and counts are reported, never score/note content.
    hints = Counter()
    for e in root.iter():
        name = tag(e.tag)
        if any(s in name.lower() for s in ('sync', 'timestamp', 'audio', 'backing', 'latency', 'offset', 'tempo')):
            hints[name] += 1
        for attr in e.attrib:
            a = tag(attr)
            if any(s in a.lower() for s in ('sync', 'timestamp', 'audio', 'latency', 'offset', 'tempo')):
                hints[name + '@' + a] += 1
        if name == 'Automation':
            typ = next((c.text or '' for c in e if tag(c.tag) == 'Type'), '')
            if typ.lower() in ('tempo', 'sync', 'syncpoint', 'audio'):
                hints['Automation:' + typ] += 1
    return {'root': tag(root.tag), 'version': root.attrib.get('version'),
            'parts': counts['part'] or counts['Track'], 'measures_total_all_parts': counts['measure'],
            'repeats': counts['repeat'], 'sound_tempo': sum(tag(e.tag)=='sound' and 'tempo' in e.attrib for e in root.iter()),
            'timing_metadata_hints': dict(sorted(hints.items()))}


def inspect_score(path):
    info = {'name': path.name, 'bytes': path.stat().st_size, 'sha256': sha(path)}
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            members = z.infolist()
            info['embedded_audio_members'] = sum(Path(x.filename).suffix.lower() in ('.wav','.mp3','.ogg','.flac','.m4a') for x in members)
            xmls = [x for x in members if Path(x.filename).suffix.lower() in ('.gpif','.xml','.musicxml') and x.file_size <= MAX_XML]
            info['xml_members'] = len(xmls)
            info['metadata'] = []
            for m in xmls[:20]:
                try:
                    info['metadata'].append({'member': Path(m.filename).name, **inspect_xml(z.read(m))})
                except (ET.ParseError, ValueError, OSError, RuntimeError) as e:
                    info['metadata'].append({'member': Path(m.filename).name, 'error': str(e)})
    elif path.suffix.lower() in ('.xml','.musicxml'):
        if path.stat().st_size > MAX_XML:
            raise ValueError('XML exceeds size limit')
        info['metadata'] = [inspect_xml(path.read_bytes())]
    else:
        info['note'] = 'Legacy/non-ZIP GP container: no XML inventory; sync data unknown.'
    return info


def midi_data(path):
    import mido
    import numpy as np
    midi = mido.MidiFile(str(path))
    if midi.type == 2:
        raise ValueError('Independent MIDI sequences are not supported')
    now = 0.; tempos=[]; meters=[]; pitches=[]; hits=[]; active=defaultdict(list)
    first_pitched=None; first_drum=None; notes=0
    for msg in midi:
        now += msg.time
        if msg.type == 'set_tempo': tempos.append(msg.tempo)
        elif msg.type == 'time_signature': meters.append((msg.numerator,msg.denominator))
        elif msg.type in ('note_on','note_off'):
            on = msg.type=='note_on' and msg.velocity>0
            if msg.channel == 9:
                if on:
                    if first_drum is None: first_drum = now
                    if msg.note in (35,36,37,38,40): hits.append((now, int(msg.note not in (35,36))))
                continue
            key = (msg.channel,msg.note)
            if on:
                if first_pitched is None: first_pitched=now
                active[key].append(now); notes+=1
            elif active[key]:
                start=active[key].pop(0)
                if now > start: pitches.append((start,now,msg.note%12))
    # Incomplete note pairs are not fabricated into sustained evidence.
    if now > 900: raise ValueError('MIDI exceeds 15-minute research limit')
    size=max(1,int(np.ceil(now/DT))+1)
    chroma=np.zeros((12,size+1),dtype=np.float32)
    for a,b,p in pitches:
        lo=min(size-1,int(a/DT)); hi=min(size,max(lo+1,int(np.ceil(b/DT))))
        chroma[p,lo]+=1; chroma[p,hi]-=1
    chroma=np.sqrt(np.maximum(0,np.cumsum(chroma[:,:size],axis=1)))
    norm=np.linalg.norm(chroma,axis=0)
    chroma/=np.maximum(norm,1e-9)
    return chroma,np.asarray(hits,dtype=float).reshape(-1,2),{
        'duration_sec':round(now,3),'tracks':len(midi.tracks),'ppq':midi.ticks_per_beat,
        'tempo_events':len(tempos),'distinct_tempos':len(set(tempos)),
        'tempo_bpm_range':[round(60e6/max(tempos),2),round(60e6/min(tempos),2)] if tempos else [120,120],
        'meters':dict(Counter(f'{n}/{d}' for n,d in meters)), 'first_pitched_sec':first_pitched,
        'first_drum_sec':first_drum,'pitched_note_count':notes,'unclosed_notes':sum(map(len,active.values())),
        'kick_snare_count':len(hits)}


def verified_mapping(folder, analysis, midi_hash):
    import numpy as np
    from taikolab.ingest.alignment.artifact import load_alignment_artifact
    artifact=load_alignment_artifact(folder)
    if artifact is None or artifact.midi_sha256 != midi_hash:
        raise ValueError('Missing verified alignment artifact or staged MIDI hash mismatch')
    spans=analysis.get('midi_measure_spans') or []
    outputs=list(artifact.output_bars); rows=[]; j=0
    for i,s in enumerate(spans):
        while j<len(outputs) and outputs[j].audio_end_sec < s['end_sec']-.025: j+=1
        if j>=len(outputs): raise ValueError('Incomplete captured output mapping')
        b=outputs[j]; j+=1
        a0,a1=float(s['start_sec']),float(s['end_sec'])
        if (abs(b.audio_start_sec-a0)>.025 or abs(b.audio_end_sec-a1)>.025 or
                (b.numerator,b.denominator)!=(s['numerator'],s['denominator'])):
            raise ValueError('Captured output geometry differs from saved analysis')
        if abs(b.audio_start_sec-b.full_audio_start_sec)>.001 or abs(b.audio_end_sec-b.full_audio_end_sec)>.001:
            # A clipped edge has no safe full-bar phase. Skip, preserving output ordinal.
            continue
        r0,r1=float(b.source_start_sec),float(b.source_end_sec)
        if r0<0 or r1<=r0 or a1<=a0: raise ValueError('Invalid captured span')
        rows.append((i,r0,r1,a0,a1))
    if not rows: raise ValueError('No verified unclipped spans')
    rows=np.asarray(rows,dtype=float)
    if any(np.any(rows[1:,k]<rows[:-1,k+1]-.015) for k in (1,3)):
        raise ValueError('Overlapping or non-monotonic captured spans')
    return rows,len(spans)


def audio_features(path, cache, report):
    import numpy as np
    import librosa
    from scipy.ndimage import maximum_filter1d, gaussian_filter1d
    digest=sha(path); cache.mkdir(parents=True,exist_ok=True)
    loc=cache/(VERSION+'_'+digest+'.npz')
    if loc.is_file():
        try:
            with np.load(loc,allow_pickle=False) as f:
                c,p,d=f['chroma'],f['flux'],float(f['duration'])
                if c.ndim==2 and c.shape[0]==12 and p.ndim==2 and p.shape[0]==2 and c.shape[1]==p.shape[1] and np.isfinite(c).all() and np.isfinite(p).all():
                    report('Audio features: cache hit'); return c,p,d,digest
        except (OSError,ValueError,KeyError): pass
    report('Audio features: cache miss; extracting lightweight STFT/HPSS, no neural transcription')
    if librosa.get_duration(path=str(path))>900: raise ValueError('Audio exceeds 15-minute research limit')
    y,sr=librosa.load(str(path),sr=SR,mono=True)
    duration=len(y)/sr
    if duration<1: raise ValueError('Audio too short')
    mag=np.abs(librosa.stft(y,n_fft=4096,hop_length=HOP))
    harmonic,_=librosa.decompose.hpss(mag)
    chroma=librosa.feature.chroma_stft(S=harmonic**2,sr=sr,n_fft=4096,hop_length=HOP,norm=2).astype(np.float32)
    del harmonic
    freq=librosa.fft_frequencies(sr=sr,n_fft=4096)
    flux=np.maximum(0,np.diff(np.log1p(mag),axis=1,prepend=np.log1p(mag[:,:1])))
    bands=[]
    for lo,hi in ((35,220),(250,5000)):
        e=flux[(freq>=lo)&(freq<hi)].mean(axis=0)
        scale=maximum_filter1d(e,size=101)
        e=np.clip(e/np.maximum(scale,max(1e-8,float(np.percentile(e,85))*.5)),0,1)
        bands.append(gaussian_filter1d(maximum_filter1d(e,size=3),sigma=.65))
    flux=np.asarray(bands,dtype=np.float32)
    if sha(path)!=digest: raise ValueError('Audio changed during analysis')
    temp=loc.with_name(loc.stem+'.'+str(time.time_ns())+'.npz')
    np.savez_compressed(temp,chroma=chroma,flux=flux,duration=duration)
    temp.replace(loc)
    return chroma,flux,duration,digest


def score_offsets(source_chroma, hits, audio_chroma, flux, rows, radius, *, raw_open=False):
    import numpy as np
    # Compare the same symbolic evidence for every candidate. 60 ms chroma samples;
    # percussion uses a soft band-transient proxy, not classified drum ground truth.
    xs=[]; refs=[]; ht=[]; hk=[]
    for _,r0,r1,a0,a1 in rows:
        if raw_open:
            start=rows[0,3]; origin=rows[0,1]; a0,a1=start+r0-origin,start+r1-origin
        idx=np.arange(max(0,int(np.ceil(r0/DT))),min(source_chroma.shape[1],int(np.ceil(r1/DT))),3)
        idx=idx[np.linalg.norm(source_chroma[:,idx],axis=0)>.5]
        if len(idx):
            xs.extend(a0+(idx*DT-r0)/(r1-r0)*(a1-a0)); refs.append(source_chroma[:,idx])
        sel=hits[(hits[:,0]>=r0)&(hits[:,0]<r1)]
        if len(sel):
            ht.extend(a0+(sel[:,0]-r0)/(r1-r0)*(a1-a0)); hk.extend(sel[:,1].astype(int))
    x=np.asarray(xs); h=np.asarray(ht); k=np.asarray(hk,dtype=int)
    ref=np.concatenate(refs,axis=1) if refs else np.empty((12,0))
    have_c=len(x)>=30; have_p=len(h)>=12
    if not have_c and not have_p: return {'status':'low_evidence','harmonic_samples':len(x),'drum_events':len(h)}
    shifts=np.arange(-int(radius/DT),int(radius/DT)+1)*DT
    # A coarse 60 ms lattice, always including exact zero.
    shifts=shifts[np.rint(shifts/DT).astype(int)%3==0]
    results=[]
    for shift in shifts:
        ci=np.rint((x+shift)/DT).astype(int); pi=np.rint((h+shift)/DT).astype(int)
        if (have_c and (ci.min()<0 or ci.max()>=audio_chroma.shape[1])) or (have_p and (pi.min()<0 or pi.max()>=flux.shape[1])): continue
        c=float(np.mean(np.sum(ref*audio_chroma[:,ci],axis=0))) if have_c else None
        p=float(np.mean(flux[k,pi])) if have_p else None
        both=(.60*c+.40*p) if have_c and have_p else None
        results.append({'shift_ms':int(round(shift*1000)),'harmonic':c,'percussion':p,'combined':both})
    baseline=next((r for r in results if r['shift_ms']==0),None)
    summary={'status':'ok' if baseline else 'baseline_outside_audio','harmonic_samples':len(x),'drum_events':len(h),'tested_candidates':len(results),'methods':{}}
    for mode in ('harmonic','percussion','combined'):
        ranked=sorted((r for r in results if r[mode] is not None),key=lambda r:(r[mode],-abs(r['shift_ms'])),reverse=True)
        if not ranked: continue
        best=ranked[0]; distinct=[]
        for r in ranked:
            if all(abs(r['shift_ms']-v['shift_ms'])>=240 for v in distinct): distinct.append({'shift_ms':r['shift_ms'], 'score':round(r[mode],4)})
            if len(distinct)==3: break
        b=baseline[mode] if baseline else None
        margin=round(best[mode]-distinct[1]['score'],4) if len(distinct)>1 else None
        summary['methods'][mode]={'baseline':round(b,4) if b is not None else None,'candidates':distinct,'gain':round(best[mode]-b,4) if b is not None else None,'separation':margin,'ambiguous':margin is None or margin<.025}
    return summary


def inspect_workspace(folder, args, log, cache):
    def say(message): log(f'[{folder.name}] {message}')
    result={'workspace':folder.name,'version':VERSION,'status':'metadata_only'}
    candidates=sorted(p for p in folder.iterdir() if p.is_file() and p.stem.lower()=='input')
    result['score_files']=[]
    for p in candidates:
        if p.suffix.lower() in ('.gp','.gpx','.gp3','.gp4','.gp5','.gp6','.gp7','.xml','.musicxml','.mxl'):
            try:
                info=inspect_score(p); result['score_files'].append(info)
                say(f'Score metadata {p.name}: '+json.dumps(info,ensure_ascii=True))
            except (OSError,ValueError,ET.ParseError,zipfile.BadZipFile) as e:
                result['score_files'].append({'name':p.name,'error':str(e)}); say(f'Score inspection failed: {e}')
    if not result['score_files']: say('No staged GP/MusicXML sidecar found.')
    midi=next((p for p in candidates if p.suffix.lower() in ('.mid','.midi')),None)
    if midi is None: raise ValueError('No staged input.mid/input.midi')
    midi_hash=sha(midi)
    chroma,hits,info=midi_data(midi)
    result['midi']={'name':midi.name,'sha256':midi_hash,**info}
    say('MIDI metadata: '+json.dumps(result['midi']))
    if args.metadata_only: return result
    analysis=read_json(folder/'analysis.json')
    result['alignment_id']=analysis.get('alignment_id')
    if sha(midi)!=midi_hash: raise ValueError('MIDI changed during analysis')
    rows,total=verified_mapping(folder,analysis,midi_hash)
    overrides=read_json(folder/'overrides.json') if (folder/'overrides.json').is_file() else {}
    result['baseline']={'type':'original captured alignment, NOT editor overrides or export lead-in',
          'output_bars':total,'verified_unclipped_bars':len(rows),
          'first_verified_output_bar':int(rows[0,0])+1,'first_verified_audio_sec':round(float(rows[0,3]),4),
          'last_verified_audio_sec':round(float(rows[-1,4]),4),'global_offset_ms_excluded':overrides.get('global_offset_ms',0),
          'manual_grid_present':bool(overrides.get('barline_times')),'locked_anchors':len(overrides.get('alignment_anchors') or [])}
    say('Baseline: '+json.dumps(result['baseline']))
    # Decode-coordinate evidence only. Do not silently substitute simulator audio or original MP3.
    audio=folder/'audio_clean.wav'
    if not audio.is_file():
        stored=Path(analysis.get('audio_path') or '')
        audio=folder/stored.name
        if not stored.name or not audio.is_file() or audio.suffix.lower() not in ('.wav','.flac','.ogg','.mp3'):
            raise ValueError('Decoded workspace audio missing; cannot compare grid')
        say('WARNING: audio_clean.wav missing; using analysis.audio_path filename in workspace. Verify recording identity.')
    ac,flux,duration,audio_hash=audio_features(audio,cache,say)
    reference_duration=float(analysis['duration_sec'])
    if abs(duration-reference_duration)>max(.10,reference_duration*.001):
        raise ValueError(f'Audio duration differs from captured analysis ({duration:.3f} vs {reference_duration:.3f}s)')
    result['audio']={'file':audio.name,'sha256':audio_hash,'duration_sec':round(duration,4),'capture_duration_sec':reference_duration}
    result['method']='60ms offset search; harmonic pitch-class cosine, kick/snare frequency-band flux, weighted combined (60/40). Proxy scores, not accuracy percentages.'
    result['windows']=[]
    for offset in range(0,total,args.window_bars):
        chunk=rows[(rows[:,0]>=offset)&(rows[:,0]<offset+args.window_bars)]
        if not len(chunk): continue
        row={'output_bars_1based':[int(chunk[0,0])+1,int(chunk[-1,0])+1],
             'verified_bars':len(chunk),'start_sec':round(float(chunk[0,3]),3),
             **score_offsets(chroma,hits,ac,flux,chunk,args.radius)}
        result['windows'].append(row)
        say(f'Bars {row["output_bars_1based"]}: '+json.dumps(row,separators=(',',':')))
    opening=rows[rows[:,0]<args.window_bars]
    if len(opening)>0:
        result['raw_tempo_opening']={'first_verified_bar':int(opening[0,0])+1,
              'seed_audio_sec':round(float(opening[0,3]),4), 'description':'raw MIDI tempo; shifts relative to captured start, not absolute song offsets',
              **score_offsets(chroma,hits,ac,flux,opening,args.radius,raw_open=True)}
        say('Raw-tempo opening: '+json.dumps(result['raw_tempo_opening'],separators=(',',':')))
    import statistics
    result['summary']={}
    for mode in ('harmonic','percussion','combined'):
        windows=[w['methods'][mode] for w in result['windows'] if mode in w.get('methods',{})]
        distinct=[w for w in windows if not w['ambiguous'] and w['gain'] is not None]
        result['summary'][mode]={'windows':len(windows),'ambiguous_windows':sum(w['ambiguous'] for w in windows),
            'distinct_median_shift_ms':statistics.median(w['candidates'][0]['shift_ms'] for w in distinct) if distinct else None,
            'distinct_windows_gain_ge_0_05':sum(w['gain']>=.05 for w in distinct)}
    result['status']='complete'; say('Summary: '+json.dumps(result['summary']))
    say('READ ONLY: no chart changes; offset alternatives require ear/reference verification.')
    return result


def self_test():
    import numpy as np
    # Synthetic feature arrays, not generated music or downloaded scores.
    rng=np.random.default_rng(8)
    src=np.zeros((12,500),dtype=float)
    for i in range(0,500,20): src[rng.integers(12),i:i+20]=1
    target=np.zeros((12,800)); target[:,50:550]=src
    drum=np.zeros((2,800)); hits=[]
    for i in range(6,490,17):
        k=i%2; hits.append((i*DT,k)); drum[k,i+50]=1
    rows=np.array([[0,0,10,0,10]],dtype=float)
    # Known +1s displacement lies 20ms from the search lattice.
    r=score_offsets(src,np.asarray(hits),target,drum,rows,2)
    assert abs(r['methods']['harmonic']['candidates'][0]['shift_ms']-1000)<=60,r
    # Exact 0 candidate is retained, low-evidence inputs do not produce suggestions.
    assert r['methods']['harmonic']['baseline'] is not None
    empty=score_offsets(np.zeros_like(src),np.empty((0,2)),target,drum,rows,2)
    assert empty['status']=='low_evidence',empty
    data=b'<score-partwise version="4.0"><part><measure><sound tempo="120"/><listening><sync/></listening></measure></part></score-partwise>'
    info=inspect_xml(data)
    assert info['sound_tempo']==1 and info['timing_metadata_hints']['sync']==1
    print('Self-test passed: known displacement, zero candidate, no-evidence handling, metadata inventory.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('songs',nargs='*',help='Workspace folder names or explicit paths to workspace folders')
    p.add_argument('--root',type=Path,default=Path.cwd(),help='TaikoLab installation root')
    p.add_argument('--list',action='store_true',help='List existing workspace folder names')
    p.add_argument('--metadata-only',action='store_true',help='Inspect score/MIDI metadata without decoding audio')
    p.add_argument('--radius',type=float,default=8.,help='Maximum offset in seconds (default 8, maximum 20)')
    p.add_argument('--window-bars',type=int,default=8,help='Output measures per comparison window (default 8)')
    p.add_argument('--self-test',action='store_true')
    args=p.parse_args()
    if args.self_test: self_test(); return 0
    if not 0.12<=args.radius<=20 or not 2<=args.window_bars<=32: p.error('radius must be 0.12–20 sec and window-bars 2–32')
    root=args.root.resolve(); ws=root/'workspace'
    if not (root/'src'/'taikolab').is_dir() or not ws.is_dir(): p.error('Run from TaikoLab root or supply --root')
    if args.list:
        for f in sorted(ws.iterdir()):
            if f.is_dir() and (f/'analysis.json').is_file(): print(f.name)
        return 0
    if not args.songs: p.error('Provide one or more workspace names, or use --list')
    sys.path.insert(0,str(root/'src'))
    base=root/'logs'/'alignment-research'; run=base/datetime.now().strftime('%Y%m%d_%H%M%S_%f'); run.mkdir(parents=True)
    logpath=run/'summary.txt'; failed=0; reports=[]
    with logpath.open('w',encoding='utf-8') as handle:
        def log(message):
            line='[TaikoLab Alignment Research] '+str(message)
            print(line,flush=True); handle.write(line+'\n'); handle.flush()
        log(f'{VERSION} | read-only workspace audit | radius={args.radius}s | window={args.window_bars} bars')
        for name in args.songs:
            start=time.monotonic(); folder=Path(name)
            if not folder.is_absolute() and not folder.is_dir(): folder=ws/name
            try:
                report=inspect_workspace(folder.resolve(),args,log,base/'cache')
            except Exception as exc:
                failed+=1; report={'workspace':folder.name,'status':'error','error':str(exc),'exception':type(exc).__name__}
                log(f'{folder.name}: {type(exc).__name__}: {exc}')
            report['elapsed_sec']=round(time.monotonic()-start,2); reports.append(report)
            log(f'{folder.name} finished in {report["elapsed_sec"]} seconds')
        (run/'report.json').write_text(json.dumps({'version':VERSION,'reports':reports},indent=2,allow_nan=False),encoding='utf-8')
        log(f'Reports: {run / "report.json"} and {logpath}. No workspace or TJA writes.')
    return int(bool(failed))


if __name__=='__main__':
    raise SystemExit(main())
