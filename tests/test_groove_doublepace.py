import unittest
from dataclasses import replace
from test_groove_expansion import fixture
from test_groove_aware import run

def packed():
    a,ms,ps,c,d=fixture(200,"hard")
    packed=[];plans=[];mapped={};spans=[]
    for i in range(0,8,2):
        m=replace(ms[i],end_sec=ms[i+1].end_sec,bpm=100,notes=ms[i].notes+ms[i+1].notes)
        packed.append(m)
        p=ps[i]
        p.groove_triple_style="groove_blocks";p.groove_phrase_cadence="call_resp_8bar";p.groove_triple_density=.9
        plans.append(p)
        spans.append(dict(start_sec=m.start_sec,end_sec=m.end_sec,numerator=4,denominator=4,solver_bar_index=i//2))
        for h in range(2):
            for j in range(16):
                if (i+h,j) in c:mapped[i//2,16*h+j]=c[i+h,j]
    d["midi_measure_spans"]=spans
    return a,packed,plans,mapped

class DoublepaceTests(unittest.TestCase):
    def test_packed_fast_chain(self):
        a,ms,ps,c=packed()
        out,st=run(a,ms,ps,c)
        r=st["doublepace_blocks"]
        self.assertEqual(r["recognized_source_bars"],4)
        self.assertEqual(r["committed_calls"],1)
        self.assertEqual(r["changed_source_bars"],2)
        self.assertEqual(r["patterns"]["3+3+3"],3)
        self.assertEqual(out[2:],ms[2:])
        self.assertTrue(all((m.bpm,m.start_sec,m.end_sec,len(m.notes))==(o.bpm,o.start_sec,o.end_sec,len(o.notes)) for m,o in zip(ms,out)))

    def test_true_slow_and_protected(self):
        a,ms,ps,c,_=fixture(100)
        for p in ps:p.groove_triple_style="groove_blocks"
        out,st=run(a,ms,ps,c)
        self.assertEqual(st["doublepace_blocks"]["recognized_logical_bars"],0)
        a,ms,ps,c=packed()
        out,st=run(a,ms,ps,c,protected_bars={0})
        self.assertEqual(out[0],ms[0])

if __name__=="__main__":unittest.main()
