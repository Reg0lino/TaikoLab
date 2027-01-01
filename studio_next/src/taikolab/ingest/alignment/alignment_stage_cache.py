"""Opt-out exact-input alignment stage cache; no pickle or workspace edits."""
from __future__ import annotations
import functools
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import platform
import sys
import time

ROOT=None
ENABLED=False
VERSION='13D9-v1'

def configure(root,enabled=True):
    global ROOT,ENABLED
    ROOT=Path(root)/'logs'/'alignment-research'/'stage-cache'
    ENABLED=bool(enabled)
    print('[TaikoLab AlignCache] Expensive-stage reuse '+('enabled' if ENABLED else 'disabled'),flush=True)

def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def signature(fn,audio,extra,modules,packages,model_files=()):
    if not ENABLED or ROOT is None:return None
    try:
        paths=[Path(fn.__code__.co_filename)]
        for name in modules:
            spec=importlib.util.find_spec(name)
            if not spec or not spec.origin:return None
            paths.append(Path(spec.origin))
        code=[sha(path) for path in paths]
        versions={}
        for name in packages:
            try:versions[name]=importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError:versions[name]='not-installed'
        identity={'v':VERSION,'stage':fn.__name__,'audio':sha(audio),'extra':extra,'code':code,'packages':versions,
                  'model_files':[sha(x) for x in model_files],'python':sys.version,'platform':platform.platform()}
        key=hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        return ROOT/(fn.__name__+'_'+key+'.json')
    except Exception as exc:
        print(f'[TaikoLab AlignCache] Cache identity unavailable: {exc}',flush=True);return None

def cached(fn,args,kwargs,path,decode,encode):
    start=time.perf_counter()
    if path is not None and path.is_file():
        try:
            raw=json.loads(path.read_text(encoding='utf-8'))
            if raw['version']!=VERSION or raw['key']!=path.stem:raise ValueError('cache identity mismatch')
            result=decode(raw['data'])
            print(f'[TaikoLab AlignCache] HIT {fn.__name__} ({time.perf_counter()-start:.2f}s)',flush=True)
            return result
        except Exception as exc:print(f'[TaikoLab AlignCache] Invalid entry; recomputing {fn.__name__}: {exc}',flush=True)
    print(f'[TaikoLab AlignCache] {"MISS" if path else "BYPASS"} {fn.__name__}',flush=True)
    result=fn(*args,**kwargs)
    print(f'[TaikoLab AlignCache] {fn.__name__} completed in {time.perf_counter()-start:.1f}s',flush=True)
    if path is not None:
        try:
            data=encode(result)
            if data is not None:
                # Validate the serialized form before storing.
                decode(data)
                path.parent.mkdir(parents=True,exist_ok=True)
                tmp=path.with_name(path.stem+'.'+str(time.time_ns())+'.tmp')
                tmp.write_text(json.dumps({'version':VERSION,'key':path.stem,'data':data},allow_nan=False),encoding='utf-8');tmp.replace(path)
        except Exception as exc:print(f'[TaikoLab AlignCache] Not cached {fn.__name__}: {exc}',flush=True)
    return result

def cache_drums(fn):
    @functools.wraps(fn)
    def wrapper(main_audio,stems,midi_drums,duration_sec,effective_mode,device,demucs_model):
        args=(main_audio,stems,midi_drums,duration_sec,effective_mode,device,demucs_model)
        # GPU-anchor selections depend on the source score. Only cache pure CPU
        # HPSS without an explicit drum stem, whose result is audio-only.
        if not ENABLED or stems.drums or effective_mode!='cpu_hpss':return fn(*args)
        path=None
        try:
            spec=importlib.util.find_spec('adtof_pytorch')
            weights=Path(spec.origin).parent/'data'/'adtof_frame_rnn_pytorch_weights.pth' if spec and spec.origin else None
            if weights and weights.is_file():
                path=signature(fn,main_audio,[float(duration_sec),'cpu_hpss'],['taikolab.ingest.drum_transcriber','taikolab.ingest.drum_dsp','taikolab.ingest.stem_loader'],['adtof-pytorch','torch','librosa','numpy','scipy','pretty-midi','soundfile'],[weights])
        except Exception:pass
        from taikolab.schemas import DrumHit
        def decode(data):
            r=[DrumHit.model_validate(x) for x in data]
            if not r or not any(h.source=='adtof' for h in r):raise ValueError('No ADTOF evidence')
            if any(not 0<=h.time_sec<=duration_sec+.5 for h in r) or any(a.time_sec>b.time_sec for a,b in zip(r,r[1:])):raise ValueError('Invalid cached time series')
            return r
        return cached(fn,args,{},path,decode,lambda r:[h.model_dump(mode='json') for h in r] if r else None)
    return wrapper

def cache_beats(fn):
    @functools.wraps(fn)
    def wrapper(audio_path,duration_sec,device='cuda'):
        if not ENABLED:return fn(audio_path,duration_sec,device=device)
        import numpy as np
        path=signature(fn,audio_path,[float(duration_sec),device,'final0'],['taikolab.ingest.beat_tracker','taikolab.ingest.stem_loader'],['beat-this','torch','librosa','numpy','scipy','soundfile'])
        def decode(data):
            a,b=(np.asarray(v,dtype=np.float64) for v in data)
            if not len(a) or a.ndim!=1 or b.ndim!=1 or any(not np.isfinite(v).all() or np.any(np.diff(v)<0) or np.any(v<0) or np.any(v>duration_sec+.5) for v in (a,b)):raise ValueError('Invalid cached beats')
            return a,b
        return cached(fn,(audio_path,duration_sec),{'device':device},path,decode,lambda r:[v.tolist() for v in r] if len(r[0]) else None)
    return wrapper

def cache_harmonic(fn):
    @functools.wraps(fn)
    def wrapper(audio_path,synth_guide,raw_bars,duration_sec,pre_rate=1.,pre_lag=0.):
        args=(audio_path,synth_guide,raw_bars,duration_sec)
        kwargs={'pre_rate':pre_rate,'pre_lag':pre_lag}
        if not ENABLED:return fn(*args,**kwargs)
        import numpy as np
        # Exact MIDI guide and geometry, not just audio identity; changes in
        # the source score, pre-rate, pre-lag or bar splitting invalidate it.
        extra=[synth_guide,raw_bars,float(duration_sec),float(pre_rate),float(pre_lag)]
        path=signature(fn,audio_path,extra,[],['synctoolbox','librosa','numpy','scipy','soundfile'])
        def decode(data):
            a=np.asarray(data,dtype=np.float64)
            if a.shape!=(len(raw_bars)+1,) or not np.isfinite(a).all() or np.any(np.diff(a)<0):raise ValueError('Invalid cached harmonic prior')
            return a
        return cached(fn,args,kwargs,path,decode,lambda r:r.tolist() if r is not None else None)
    return wrapper
