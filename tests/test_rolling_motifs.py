import unittest
from dataclasses import replace
from copy import deepcopy
from test_groove_fallback import fixture
from taikolab.arranger.section_motifs import SectionMotifs
from taikolab.arranger.rolling_triples import rolling_candidate,apply_rolling_triples
from taikolab.arranger.groove_triples import apply_groove_triples

def row(spec):
    return [".DK".index(n) for n in spec]

class RollingMotifTests(unittest.TestCase):
    def setUp(self):
        self.a,self.m,self.p,self.c,self.data=fixture(
            (("Verse",158,(0,2,4,6,8,10,12)),("Verse 2",158,(0,2,4,6,8,10,12))),
            style="hybrid")
    def test_rolling_triple_and_colors(self):
        m=self.m[0];p=self.p[0]
        generated=replace(m,notes=row("D.D.K...DDD.K..."))
        p.difficulty="hard";p.groove_triple_complexity=.7
        trial,reason=rolling_candidate(m,generated,p,self.c,0,1)
        self.assertIsNone(reason)
        self.assertEqual(trial,row("D.D.K.DDD.D.K..."))
        p.difficulty="oni"
        trial,reason=rolling_candidate(m,generated,p,self.c,0,1)
        self.assertIsNone(reason)
        self.assertEqual(trial,row("D.D.K.DKD.D.K..."))
        self.assertEqual(m.notes,row("D.D.K.D.D.D.K..."))
    def test_preserve_outer_triple(self):
        m=self.m[0];p=self.p[0]
        generated=replace(m,notes=row("DDD.K...DDD.K..."))
        trial,reason=rolling_candidate(m,generated,p,self.c,0,1)
        self.assertIsNone(reason)
        self.assertEqual(trial[:4],generated.notes[:4])
        self.assertEqual(trial[6:9],[1,1,1])
    def test_guards(self):
        m=self.m[0];p=self.p[0]
        generated=replace(m,notes=row("D.D.K...DDD.K..."))
        p.max_nps=2
        self.assertEqual(rolling_candidate(m,generated,p,self.c,0,1)[1],"nps_budget")
        p.max_nps=12;p.groove_triple_density=0
        self.assertEqual(rolling_candidate(m,generated,p,self.c,0,1)[1],"zero_triples")
        p.groove_triple_density=1
        stream=replace(m,notes=row("D.D.K.DDDDDDK..."))
        self.assertIsNone(rolling_candidate(m,stream,p,self.c,0,1)[0])
        self.assertIsNone(rolling_candidate(replace(m,bpm=230),generated,p,self.c,0,1)[0])
        out,stats=apply_rolling_triples(self.m,[generated]+self.m[1:],self.p,self.c,protected={0})
        self.assertEqual(stats["changed"],0)
    def test_real_classic_and_repeated_phase(self):
        mem=SectionMotifs(self.a,self.m,self.p)
        out=apply_groove_triples(self.m,self.c,self.p,"oni",section_motifs=mem)
        arranged,stats=apply_rolling_triples(self.m,out,self.p,self.c,memory=mem)
        self.assertGreater(stats["changed"],0)
        self.assertEqual([m.notes for m in arranged[:8]],[m.notes for m in arranged[8:]])
        self.assertTrue(all(replace(x,notes=[])==replace(y,notes=[]) for x,y in zip(self.m,arranged)))
    def test_phase_survives_protected_first_bar(self):
        mem=SectionMotifs(self.a,self.m,self.p,protected={8})
        out=apply_groove_triples(self.m,self.c,self.p,"oni",protected_bars={8},section_motifs=mem)
        stats=mem.finish(self.m,out)
        self.assertEqual(out[8],self.m[8])
        self.assertGreater(stats["shifted_phrases"],0)
        self.assertGreater(stats["reused_choices"],0)
    def test_relaxed_evidence_and_diagnostics(self):
        for h in self.data["drum_hits"]:
            if h["time_sec"]>=self.m[8].start_sec and h["drum_class"]=="snare":h["time_sec"]+=.02
        for m in self.m[8:]:
            self.data["drum_hits"].append(dict(time_sec=m.start_sec,source="tab",drum_class="crash"))
        for p in self.p[8:]:p.gp_accent=True;p.drum_sensitivity=.7
        mem=SectionMotifs(self.a,self.m,self.p)
        self.assertEqual(mem.stats["compatible_phases"],8)
        self.assertEqual(mem.stats["candidate_section_pairs"],1)
        for p in self.p[8:]:p.groove_triple_complexity=.9
        mem=SectionMotifs(self.a,self.m,self.p)
        self.assertEqual(mem.stats["status"],"no_compatible_repeats")
        self.assertEqual(mem.stats["phase_rejections"]["pattern_or_source_settings"],8)
    def test_backbeat_mismatch(self):
        for h in self.data["drum_hits"]:
            if h["time_sec"]>=self.m[8].start_sec and h["drum_class"]=="snare":
                h["time_sec"]+=.19
        mem=SectionMotifs(self.a,self.m,self.p)
        self.assertFalse(mem.reference)
        self.assertEqual(mem.stats["phase_rejections"]["backbeat_difference"],8)

if __name__=="__main__":unittest.main()
