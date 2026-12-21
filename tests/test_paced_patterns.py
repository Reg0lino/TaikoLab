import copy
from dataclasses import dataclass, replace
from types import SimpleNamespace
import unittest
from math import isclose
from taikolab.arranger.paced_patterns import find_runs, apply_runs

@dataclass
class Measure:
    measure_idx:int
    start_sec:float
    end_sec:float
    bpm:float=290.
    numerator:int=4
    denominator:int=4
    notes:list=None
    free_timing:bool=False
    def model_copy(self, update=None, deep=False):
        return replace(copy.deepcopy(self) if deep else self, **(update or {}))

@dataclass
class Plan:
    measure_idx:int
    groove_triple_style:str="hybrid"
    groove_triple_density:float=.65
    groove_triple_max_bpm:float=235.
    gp_accent:bool=False
    gp_tremolo:bool=False
    free_timing:bool=False
    is_blast_zone:bool=False
    low_energy_guitar:bool=False
    min_gap_ms:float=55.
    max_nps:float=12.

def setup(bpm=290, grid=16):
    duration=240/bpm
    ms=[Measure(i,i*duration,(i+1)*duration,bpm,notes=[1 if j% (grid//4)==0 else 0 for j in range(grid)]) for i in range(16)]
    ps=[Plan(i) for i in range(16)]
    spans=[dict(start_sec=m.start_sec,end_sec=m.end_sec,numerator=4,denominator=4,solver_bar_index=i) for i,m in enumerate(ms)]
    hits=[dict(time_sec=m.start_sec+j*duration/8,drum_class="kick" if j%2==0 else "snare",source="tab") for m in ms for j in range(8)]
    data=dict(midi_measure_spans=spans,drum_hits=hits,gp_hints=dict(sections=[dict(label="Verse",time_sec=0)]))
    a=SimpleNamespace(midi_measure_spans=spans,model_dump=lambda **_:data)
    return a,ms,ps,data

def runs(a,ms,ps,**kwargs):
    return find_runs(a,ms,ps,None,strict_at=lambda *args:False,**kwargs)

def fake(ms,drums,ps,diff,protected_bars):
    out=[m.model_copy(deep=True) for m in ms]
    for i,m in enumerate(out):
        if i not in protected_bars:
            assert isclose(m.bpm,145)
            m.notes[2]=2
    return out

def engines(fn):
    return fn,"source_patterns",None,"musical_hybrid",None

def test_pacing_and_projection():
    a,ms,ps,_=setup()
    before=copy.deepcopy(ms)
    r=runs(a,ms,ps)
    assert r==[list(range(0,16,2))]
    out,stats=apply_runs(ms,ms,ps,{}, {},r,"oni",engines=engines(fake))
    assert stats==dict(pairs=8,changed=8,rejected=0)
    assert ms==before
    assert out[0].notes[2]==2
    assert all(replace(x,notes=[])==replace(y,notes=[]) for x,y in zip(ms,out))

def test_native_and_warp_and_no_gp_unchanged():
    a,ms,ps,data=setup(206)
    assert not runs(a,ms,ps)
    a,ms,ps,data=setup()
    assert not runs(a,ms,ps,warped=True)
    data["gp_hints"]={}
    assert not runs(a,ms,ps)

def test_section_split_and_strict():
    a,ms,ps,d=setup()
    d["gp_hints"]["sections"].append(dict(label="Chorus",time_sec=ms[8].start_sec))
    assert runs(a,ms,ps)==[[0,2,4,6],[8,10,12,14]]
    assert not find_runs(a,ms,ps,None,strict_at=lambda *args:True)

def test_protected_roll_and_fine_grid_not_modified():
    a,ms,ps,_=setup()
    ms[0].notes[0]=5
    ms[3].notes[0]=8
    assert runs(a,ms,ps)==[[4,6,8,10,12,14]]
    a,ms,ps,_=setup(grid=32)
    ms[0].notes[1]=1
    assert runs(a,ms,ps)==[[2,4,6,8,10,12,14]]

def test_reject_off_lattice_and_big_note_changes():
    a,ms,ps,_=setup()
    ms[0].notes[0]=3
    def unsafe(mm,*args,**kwargs):
        out=[m.model_copy(deep=True) for m in mm]
        out[0].notes[0]=1
        out[1].notes[1]=2
        return out
    out,stats=apply_runs(ms,ms,ps,{}, {},runs(a,ms,ps),"oni",engines=engines(unsafe))
    assert stats["rejected"]==2
    assert out==ms

def test_round_trip_grid():
    for grid in (8,16,32):
        a,ms,ps,_=setup(grid=grid)
        out,stats=apply_runs(ms,ms,ps,{}, {},runs(a,ms,ps),"oni",engines=engines(fake))
        assert stats["changed"]==8
        assert all(len(m.notes)==grid for m in out)

def test_zero_sliders_and_manual_geometry():
    a,ms,ps,_=setup()
    assert not runs(a,ms,[replace(p,groove_triple_density=0) for p in ps])
    ms[0].start_sec+=.02
    assert not runs(a,ms,ps)


def load_tests(loader, suite, pattern):
    return unittest.TestSuite(unittest.FunctionTestCase(fn) for name,fn in globals().items() if name.startswith("test_"))
