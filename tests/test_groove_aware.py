from copy import deepcopy
from dataclasses import dataclass,replace
from types import SimpleNamespace as NS
import unittest
from taikolab.arranger.groove_aware import detect,apply_groove_aware

@dataclass
class M:
    start_sec:float
    end_sec:float
    bpm:float
    notes:list
    numerator:int=4
    denominator:int=4
    free_timing:bool=False
    def model_copy(self,update):
        return replace(self,**update)

def setup(bpm=200,pattern=(0,2,4,6,8,10,12,14),course="hard"):
    dur=240/bpm
    ms=[]; ps=[]; hits=[]; c={}; spans=[]
    for i in range(8):
        start=i*dur
        notes=[0]*16
        for idx,j in enumerate(pattern):
            kind="snare" if j in (4,12) else "kick"
            hits.append(dict(time_sec=start+j*dur/16,source="tab",drum_class=kind))
            notes[j]=2 if kind=="snare" else 1
            c[i,j]=NS(source="drum:"+kind)
        ms.append(M(start,start+dur,bpm,notes))
        spans.append(dict(start_sec=start,end_sec=start+dur,numerator=4,denominator=4,solver_bar_index=i))
        ps.append(NS(groove_triple_style="groove_aware",difficulty=course,follow_mode="drums",
            is_blast_zone=False,free_timing=False,low_energy_guitar=False,
            groove_double_density=0.,groove_triple_density=1.,groove_quad_density=0.,
            groove_stream_density=0.,groove_triple_complexity=.2,groove_phrase_cadence="classic_4bar",
            groove_triple_max_bpm=235.,groove_triple_max_hits=8,min_gap_ms=55.,
            ride_cymbal_mode="ignore"))
    data=dict(midi_measure_spans=spans,drum_hits=hits,gp_hints=dict(sections=[dict(label="Verse",time_sec=0)]))
    a=NS(model_dump=lambda **_:data)
    return a,ms,ps,c,data

def run(a,ms,ps,c,**kw):
    return apply_groove_aware(a,ms,ps,c,None,strict_at=lambda *args:False,**kw)

class GrooveTests(unittest.TestCase):
    def test_driving_and_gallop(self):
        *_,data=setup()
        self.assertEqual(detect(data)[0].family,"fast_driving")
        *_,data=setup(pattern=(0,1,2,4,5,6,8,9,10,12,13,14))
        self.assertEqual(detect(data)[0].family,"gallop")
    def test_no_gp_no_repeat_and_fill(self):
        *_,d=setup()
        d["gp_hints"]={}
        self.assertFalse(detect(d))
        *_,d=setup()
        d["drum_hits"]=[h for h in d["drum_hits"] if h["time_sec"]<2]
        self.assertFalse(detect(d))
        *_,d=setup()
        d["drum_hits"].append(dict(time_sec=4.9,source="tab",drum_class="tom"))
        self.assertFalse(any(r.first<=4<r.end for r in detect(d)))
    def test_groove_shapes_without_new_onsets(self):
        a,ms,ps,c,_=setup()
        orig=deepcopy(ms)
        out,stats=run(a,ms,ps,c)
        self.assertGreater(stats["changed"],0)
        self.assertGreater(stats["removed"],0)
        self.assertEqual(ms,orig)
        for old,new in zip(ms,out):
            self.assertEqual(replace(old,notes=[]),replace(new,notes=[]))
            self.assertTrue(all(o or not n for o,n in zip(old.notes,new.notes)))
            self.assertEqual([old.notes[j] for j in (0,4,12)],[new.notes[j] for j in (0,4,12)])
    def test_strict_zero_and_other_mode(self):
        a,ms,ps,c,_=setup()
        self.assertEqual(apply_groove_aware(a,ms,ps,c,None,strict_at=lambda *args:True)[0],ms)
        for p in ps:p.groove_triple_density=0
        self.assertEqual(run(a,ms,ps,c)[0],ms)
        for p in ps:p.groove_triple_density=1;p.groove_triple_style="hybrid"
        self.assertEqual(run(a,ms,ps,c)[0],ms)
    def test_protection(self):
        a,ms,ps,c,_=setup()
        ms[0].notes[0]=5;ms[2].notes[0]=8
        out,_=run(a,ms,ps,c,protected_bars={3})
        self.assertEqual(out[:4],ms[:4])
    def test_compound_and_warped(self):
        a,ms,ps,c,d=setup()
        self.assertEqual(run(a,ms,ps,c,warped=True)[0],ms)
        for m,b in zip(ms,d["midi_measure_spans"]):
            m.numerator=b["numerator"]=6;m.denominator=b["denominator"]=8
        self.assertEqual(run(a,ms,ps,c)[0],ms)
    def test_physical_limit(self):
        a,ms,ps,c,_=setup(bpm=290,pattern=(0,2,4,6,8,10,12,14))
        out,st=run(a,ms,ps,c)
        self.assertGreater(st["changed"],0)
        for p in ps:p.groove_triple_max_bpm=120
        self.assertEqual(run(a,ms,ps,c)[0],ms)
    def test_interleaved_hat_not_promoted(self):
        a,ms,ps,c,_=setup()
        for i,m in enumerate(ms):
            m.notes[7]=2;c[i,7]=NS(source="drum:hihat")
        out,st=run(a,ms,ps,c)
        self.assertGreater(st["changed"],0)
        self.assertTrue(any(m.notes[7]==0 for m in out))
if __name__=="__main__":unittest.main()
