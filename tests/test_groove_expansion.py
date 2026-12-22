import unittest
from copy import deepcopy
from test_groove_aware import setup,run
from taikolab.arranger.groove_aware import apply_groove_aware
from taikolab.arranger.groove_expansion import expanded_candidate,_steps,_cells
from taikolab.arranger.musical_tempo_audit import _bars,_groups

def fixture(bpm=200,course="hard",pattern=(0,2,4,6,8,10,12,14)):
    a,ms,ps,c,data=setup(bpm,pattern,course)
    for p in ps:
        p.groove_triple_style="groove_expanded"
        p.max_nps=12
        p.density_scale=1.
    return a,ms,ps,c,data

class ExpansionTests(unittest.TestCase):
    def test_midtempo_driving_inserts_anchored_triples(self):
        a,ms,ps,c,data=fixture(170)
        old=deepcopy(ms)
        out,st=run(a,ms,ps,c)
        self.assertGreater(st["added"],0)
        self.assertGreater(st["expanded"],0)
        self.assertEqual(ms,old)
        for m,n in zip(ms,out):
            self.assertEqual((m.start_sec,m.end_sec,m.bpm,len(m.notes)),(n.start_sec,n.end_sec,n.bpm,len(n.notes)))
            self.assertEqual([m.notes[j] for j in (0,4,12)],[n.notes[j] for j in (0,4,12)])
            added=[j for j,(x,y) in enumerate(zip(m.notes,n.notes)) if not x and y]
            self.assertLessEqual(len(added),1)
            for j in added:
                self.assertNotEqual(j%4,0)
                self.assertEqual(n.notes[j-1:j+2],[n.notes[j]]*3)

    def test_prior_mode_unchanged(self):
        a,ms,ps,c,data=fixture()
        for p in ps:p.groove_triple_style="groove_aware"
        out,st=run(a,ms,ps,c)
        self.assertEqual(st["added"],0)
        self.assertTrue(all(a or not b for m,n in zip(ms,out) for a,b in zip(m.notes,n.notes)))

    def test_double_time_physical_floor(self):
        a,ms,ps,c,data=fixture(290)
        for p in ps:
            self.assertEqual(_steps(list(range(0,16,2)),240/290/16,p,"fast_driving"),[2])
        out,st=run(a,ms,ps,c)
        self.assertEqual(st["added"],0)

    def test_density_and_strict_guard(self):
        a,ms,ps,c,data=fixture()
        for p in ps:p.max_nps=4
        out,st=run(a,ms,ps,c)
        self.assertEqual(st["added"],0)
        self.assertEqual(apply_groove_aware(a,ms,ps,c,None,strict_at=lambda *args:True)[0],ms)
        self.assertEqual(run(a,ms,ps,c,warped=True)[0],ms)
        for p in ps:p.max_nps=12;p.groove_triple_density=0
        self.assertEqual(run(a,ms,ps,c)[0],ms)

    def test_protected_fills_and_reduced_density(self):
        a,ms,ps,c,data=fixture()
        for p in ps:p.density_scale=.6
        out,st=run(a,ms,ps,c,protected_bars={2,3})
        self.assertEqual(out[2:4],ms[2:4])
        for old,new in zip(ms,out):
            self.assertLessEqual(sum(bool(n) for n in new.notes),sum(bool(n) for n in old.notes))

    def test_gallop_no_faster_subdivision_and_no_new_attack_before_turnaround(self):
        a,ms,ps,c,data=fixture(200,"oni",(0,1,2,4,5,6,8,9,10,12,13,14))
        rows=_groups(_bars(data),data["drum_hits"])
        p=ps[0]
        self.assertEqual(_steps([0,1,2,4,5,6,8,9,10,12,13,14],.075,p,"gallop"),[1])
        self.assertIsNone(expanded_candidate(ms[0],p,0,c,rows[0],4,0,False,"gallop"))

    def test_oni_can_expand_quad_and_ura_stream(self):
        a,ms,ps,c,data=fixture(200,"oni")
        for p in ps:
            p.groove_triple_density=0;p.groove_quad_density=1;p.groove_triple_complexity=.65
        out,st=run(a,ms,ps,c)
        self.assertGreater(st["added"],0)
        a,ms,ps,c,data=fixture(200,"ura")
        for p in ps:
            p.groove_triple_density=0;p.groove_stream_density=1;p.groove_triple_complexity=.65
        out,st=run(a,ms,ps,c)
        self.assertGreater(st["added"],0)

    def test_unknown_and_full_cymbal_unchanged(self):
        a,ms,ps,c,data=fixture()
        # Actual unknown and full ride anchors cannot act as disposable padding.
        for i,m in enumerate(ms):
            m.notes[7]=2
            from types import SimpleNamespace as NS
            c[i,7]=NS(source="drum:ride")
            ps[i].ride_cymbal_mode="full_kat"
        out,st=run(a,ms,ps,c)
        self.assertTrue(all(m.notes[7]==2 for m in out))

if __name__=="__main__":unittest.main()
