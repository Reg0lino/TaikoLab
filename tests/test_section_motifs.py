from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace as NS
import unittest

from taikolab.arranger.section_motifs import SectionMotifs, section_identity
from taikolab.arranger.groove_triples import apply_groove_triples
from taikolab.arranger.groove_memory import _label
from test_groove_fallback import fixture, run

class SectionMotifTests(unittest.TestCase):
    def test_label_vocabulary(self):
        matches=[
            ("Verse 1","VERSE II"),("Verse / Vocals","Part 20 — Verse / Vocals"),
            ("Pre-Chorus","PreChorus 2"),("Pre Chours","Pre-Chorus"),("Chorus","Final Chorus"),
            ("Chrous 2","Refrain"),("Main Riff","MAIN RIFF"),
            ("Part 1 — Drive / Riff","Part 27 — Drive / Riff"),
            ("Interlude 1","Transition"),("Bridge 1","Bridge II"),
            ("Grindy Section / Climax / Outro","Grindy section - Climax - Outro")]
        for a,b in matches:
            with self.subTest(a=a,b=b):
                self.assertIsNotNone(section_identity(a))
                self.assertEqual(section_identity(a),section_identity(b))
                self.assertEqual(_label(a),_label(b))
        for a,b in [("Pre-Chorus","Chorus"),("Post-Chorus","Chorus"),
                    ("Break","Breakdown"),("Main Riff","Riff A"),("Riff A","Riff B"),
                    ("Riff 1","Riff 2"),("Accelerando Bridge 2","Bridge 1"),
                    ("Grindy Section / Climax / Outro","Outro"),("Half-Time Chorus","Chorus"),
                    ("Part 1 — Instrumental","Part 2 — Drive / Riff")]:
            with self.subTest(a=a,b=b):self.assertNotEqual(section_identity(a),section_identity(b))
        for label in ("Part 1","Section 2","3","Unknown",""):
            self.assertIsNone(section_identity(label))

    def test_reference_and_quotas(self):
        a,m,p,c,_=fixture((("Verse I",158,(0,2,4,6,8,10,12,14)),
                           ("Chorus",158,(0,2,4,6,8,10,12,14)),
                           ("Verse 2",158,(0,2,4,6,8,10,12,14))),style="hybrid")
        mem=SectionMotifs(a,m,p)
        self.assertEqual(mem.reference,{i:i-16 for i in range(16,24)})
        cands=[(i,False) for i in range(24)]
        chosen=mem.choose(cands,[1,3,8,10,16,18])
        self.assertEqual(chosen,[1,3,8,10,17,19])
        self.assertEqual(mem.stats["shifted_selections"],2)
        self.assertEqual(mem.seed("triple",1,12),12)
        self.assertEqual(mem.seed("triple",17,77),12)
        self.assertEqual(mem.seed("quad",17,88),88)

    def test_classic_repeat_real_engine(self):
        a,m,p,c,_=fixture((("Verse",158,(0,4,8,12)),("Chorus",158,(0,4,8,12)),
                           ("Verse 2",158,(0,4,8,12))),style="hybrid")
        for plan in p:plan.groove_triple_complexity=.65
        before=deepcopy(m)
        mem=SectionMotifs(a,m,p)
        out=apply_groove_triples(m,c,p,"oni",section_motifs=mem)
        stats=mem.finish(m,out)
        self.assertGreater(stats["reused_choices"],0)
        self.assertGreater(stats["exact_motifs"]+stats["rhythm_motifs"],0)
        self.assertEqual(m,before)
        self.assertTrue(all(replace(x,notes=[])==replace(y,notes=[]) for x,y in zip(m,out)))

    def test_no_evidence_or_unsafe(self):
        a,m,p,c,data=fixture((("Verse",158,(0,4,8,12)),("Verse 2",158,(0,4,8,12))),style="hybrid")
        self.assertFalse(SectionMotifs(a,m,p,warped=True).reference)
        for plan in p[8:]:plan.groove_triple_complexity=.1
        self.assertFalse(SectionMotifs(a,m,p).reference)
        for plan in p[8:]:plan.groove_triple_complexity=.2
        memory=SectionMotifs(a,m,p,protected={9},strict_at=lambda i:i==10)
        self.assertNotIn(9,memory.reference)
        self.assertNotIn(10,memory.reference)
        for h in data["drum_hits"]:
            if h["time_sec"]>=m[8].start_sec and h["drum_class"]=="snare":h["drum_class"]="tom"
        self.assertFalse(SectionMotifs(a,m,p).reference)
        plain=apply_groove_triples(m,c,p,"oni")
        self.assertEqual(plain,apply_groove_triples(m,c,p,"oni",section_motifs=SectionMotifs(a,m,p)))

    def test_classic_fallback_report(self):
        a,m,p,c,_=fixture((("Verse",120,(0,4,8,12)),("Verse 2",120,(0,4,8,12))))
        out,stats=run(a,m,p,c)
        self.assertEqual(stats["section_motifs"]["compatible_phases"],8)
        self.assertGreater(stats["section_motifs"]["reused_choices"],0)
        self.assertGreater(stats["fallback_changed"],0)

if __name__=="__main__":unittest.main()
