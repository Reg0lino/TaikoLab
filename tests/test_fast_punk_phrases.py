import unittest
from copy import deepcopy
from test_groove_expansion import fixture
from test_groove_aware import run
from test_groove_memory import repeat_fixture
from taikolab.arranger.groove_aware import apply_groove_aware
from taikolab.arranger.fast_punk_phrases import compound_candidate
from taikolab.arranger.musical_tempo_audit import _bars,_groups

class FastPunkTests(unittest.TestCase):
    def test_chains_and_gp_reuse(self):
        a,ms,ps,c,_=repeat_fixture()
        for p in ps:p.groove_triple_density=1
        original=deepcopy(ms);trace={}
        out,stats=run(a,ms,ps,c,trace=trace)
        self.assertEqual(ms,original)
        self.assertGreater(stats["fast_compound"]["selected"],0)
        self.assertGreater(stats["fast_compound"]["patterns"].get("3+3",0),0)
        self.assertGreater(stats["motifs_reused"],0)
        self.assertEqual([m.notes for m in out[:8]],[m.notes for m in out[16:]])
        for i,m in enumerate(out):
            self.assertEqual((m.start_sec,m.end_sec,m.bpm,len(m.notes)),(ms[i].start_sec,ms[i].end_sec,ms[i].bpm,len(ms[i].notes)))
            self.assertTrue(all(m.notes[j] for j in (0,4,12)))
            self.assertLessEqual(sum(bool(n) for n in m.notes),round(ps[i].max_nps*(m.end_sec-m.start_sec)))
            if trace[i].get("fast_compound"):
                # Each group has multiple actual 16th hits, not slow recoloring.
                chains=''.join('1' if n else '0' for n in m.notes).split('0')
                self.assertGreaterEqual(sum(len(x)==3 for x in chains),2)
                if i%4 != 3:
                    triples=[m.notes[j:j+3] for j in range(14) if all(m.notes[j:j+3]) and (j==0 or not m.notes[j-1]) and (j+3==16 or not m.notes[j+3])]
                    self.assertEqual(len(set(n for group in triples for n in group)),1)
    def test_double_pair_and_gallop(self):
        for pattern in ((0,2,4,6,8,10,12,14),(0,1,2,4,5,6,8,9,10,12,13,14)):
            a,ms,ps,c,_=fixture(200,"oni",pattern)
            for p in ps:p.groove_triple_density=0;p.groove_double_density=1
            out,stats=run(a,ms,ps,c)
            self.assertGreater(stats["fast_compound"]["patterns"].get("2+1",0),0)
            for bar in stats["fast_compound"]["bars"]:
                self.assertEqual((bar-1)%4, 3)
                m=out[bar-1]
                self.assertTrue(all(m.notes[j] for j in (0,4,12)))
                self.assertLessEqual(sum(bool(n) for n in m.notes),round(ps[bar-1].max_nps*(m.end_sec-m.start_sec)))
            # No new compound pattern in the reserved call/rest phases.
            self.assertTrue(all((bar-1)%4==3 for bar in stats["fast_compound"]["bars"]))
    def test_guardrails_and_slow(self):
        for bpm in (158,290):
            a,ms,ps,c,_=fixture(bpm)
            _,stats=run(a,ms,ps,c)
            self.assertEqual(stats.get("fast_compound",{}).get("selected",0),0)
        a,ms,ps,c,data=fixture()
        rows=_groups(_bars(data),data["drum_hits"])
        p=ps[0]
        p.groove_triple_max_bpm=180
        self.assertIsNone(compound_candidate(ms[0],p,0,c,rows[0],3,0,False))
        p.groove_triple_max_bpm=235
        p.max_nps=4
        self.assertIsNone(compound_candidate(ms[0],p,0,c,rows[0],3,0,False))
        self.assertEqual(apply_groove_aware(a,ms,ps,c,None,strict_at=lambda *args:True)[0],ms)
        out,_=run(a,ms,ps,c,protected_bars={3})
        self.assertEqual(out[3],ms[3])
    def test_color_controls(self):
        a,ms,ps,c,data=fixture()
        rows=_groups(_bars(data),data["drum_hits"])
        for course,complexity in (("hard",.2),("hard",.9),("oni",.9),("ura",.9)):
            p=ps[0];p.difficulty=course;p.groove_triple_complexity=complexity
            trial,groups=compound_candidate(ms[0],p,0,c,rows[0],3,3,False)
            triples=[trial[j:j+3] for j in range(14) if all(trial[j:j+3]) and (j==0 or not trial[j-1]) and (j+3==16 or not trial[j+3])]
            if course=="hard":
                self.assertTrue(all(len(set(t))==1 for t in triples))
            else:self.assertTrue(any(len(set(t))>1 for t in triples))
