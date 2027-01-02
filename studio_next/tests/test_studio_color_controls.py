"""Color intent regression: synthetic source anchors, not a real recording."""
from collections import Counter
from fractions import Fraction
from types import SimpleNamespace
import unittest
from taikolab.arranger.source_patterns import choose_pattern
from taikolab.arranger.instrument_development import _unified_colors
from taikolab.schemas import DifficultyRuleOverride
from taikolab.ui.chart_profiles import BUILTIN_PROFILES
import test_studio_b2b as fixtures
from test_studio_b2a import intent,row

class ColorControlTests(unittest.TestCase):
    def test_zero_variation_overrides_seed_and_complexity(self):
        self.assertEqual(choose_pattern("DKD",[True,False,False],0,.35,[.12,.12]),"DDD")
        for course in ("hard","oni","ura"):
            for complexity in (0,.6,1):
                plan=SimpleNamespace(groove_triple_complexity=complexity,groove_don_kat_balance=.35,color_variation=0)
                for role in ("drums","guitar","keys","vocals","bass"):
                    for n in (3,4,5):
                        for anchor in (1,2):
                            self.assertEqual(_unified_colors(plan,role,anchor,n,course,1,True,.12,variation_key=1),[anchor]*(n-1))

    def test_hard_vocabulary_frequency_and_anchors(self):
        for n in (3,4,5):
            seed=("DK"*n)[:n]
            results=[choose_pattern(seed,[True]+[False]*(n-1),.85,.35,[.12]*(n-1),
                      color_variation=1,course="hard",variation_key=k) for k in range(1000)]
            mixed=[p for p in results if len(set(p))>1]
            self.assertGreater(len(mixed),0)
            self.assertLessEqual(len(mixed),160)
            self.assertTrue(all(p[0]=="D" and sum(a!=b for a,b in zip(p,p[1:]))<=1 for p in results))
        self.assertEqual(choose_pattern("DKK",[True,False,True],.85,.35,[.12]*2,color_variation=0,course="hard")[::2],"DK")
        self.assertEqual(choose_pattern("DDK",[True,True,True],0,.35,[.12]*2,color_variation=0,course="hard"),"DDK")
        fast=choose_pattern("DDDDD",[True,False,False,False,False],1,.35,[.05]*4,color_variation=1,course="oni")
        self.assertEqual(fast,"DDDDD")

    def test_blend_preserves_anchors_and_color_slider_controls_development(self):
        b=fixtures.B2BTests();b.setUp();d=b.dur
        b.data["tracks"]=[row("drums",0,[i*d+d*j/4 for i in range(8) for j in (0,2)]),
                          row("guitar",1,[i*d+d*j/8 for i in range(8) for j in (1,3,5,7)]),
                          row("vocals",2,[i*d+d*j/4 for i in range(8) for j in (1,3)])]
        for track in b.data["tracks"]:
            for j,e in enumerate(track["events"]):
                e["pitch"]=(36 if j%2==0 else 38) if track["role"]=="drums" else 60+j%5
        for fam,v in zip(("double","triple","quad","stream"),(.2275,.3575,.2275,.1625)):
            setattr(b.ov,"groove_"+fam+"_density_by_course",{"hard":v})
        b.ov.groove_triple_complexity_by_course={"hard":.6}
        def hits(c):
            return {(i,Fraction(j,len(m.notes))):v for i,m in enumerate(c.measures) for j,v in enumerate(m.notes) if v}
        def chart(variation,strength):
            b.ov.difficulty_overrides={"hard":DifficultyRuleOverride(phrase_variation=variation,density_scale=1.15)}
            return b.build(intent(("drums","guitar","vocals"),fidelity="develop",development_strength=strength),course="hard")
        baseline=hits(chart(0,0));zero=hits(chart(0,55));high=hits(chart(1,55))
        self.assertGreater(len(zero),len(baseline))
        for result in (zero,high):
            self.assertEqual({k:result[k] for k in baseline},baseline)
        self.assertEqual(zero.keys(),high.keys())
        for (i,f),color in zero.items():
            if (i,f) in baseline:continue
            prior=max((k for k in baseline if k[0]==i and k[1]<f),key=lambda k:k[1])
            self.assertEqual(color in (1,3),baseline[prior] in (1,3))

    def test_s_profile_refined(self):
        p=BUILTIN_PROFILES["Studio Test - S - Vocal Holds Over Blend"]
        self.assertLessEqual(p["groove_stream_density_by_course"]["hard"],.05)
        self.assertEqual(p["groove_triple_complexity_by_course"]["hard"],.20)
        self.assertEqual(p["groove_stream_density_by_course"]["oni"],.25)
        self.assertEqual(p["source_balloon_share"],.25)
