"""Color intent regression: synthetic source anchors, not a real recording."""
from collections import Counter
from fractions import Fraction
from types import SimpleNamespace
import unittest
from taikolab.arranger.source_patterns import choose_pattern, _family, _groups
from taikolab.arranger.instrument_development import _unified_colors, _unified_shapes
from taikolab.arranger.effective_controls import effective_controls
from taikolab.arranger.midi_routing import _course_color_complexity, _planned_color_complexity, _ka_only_source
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

    def test_complexity_gates_streams_and_color_vocabulary(self):
        plan=SimpleNamespace(difficulty="hard",groove_triple_complexity=.54,groove_triple_max_hits=8,
            groove_double_density=0.,groove_triple_density=0.,groove_quad_density=0.,groove_stream_density=.8)
        self.assertEqual(_unified_shapes(plan,"hard",180),[])
        plan.groove_triple_complexity=.55
        self.assertEqual(_unified_shapes(plan,"hard",180),[(5,.8)])
        plan.difficulty="oni";plan.groove_triple_complexity=.35
        self.assertEqual(max(n for n,_ in _unified_shapes(plan,"oni",180)),5)
        plan.groove_triple_complexity=1.
        self.assertEqual(max(n for n,_ in _unified_shapes(plan,"oni",180)),6)
        simple=choose_pattern("DDDD",[True,False,False,False],0,.35,[.12]*3,
            color_variation=1,course="oni",variation_key=0)
        self.assertEqual(simple,"DDDD")
        expanded=choose_pattern("DDDD",[True,False,False,False],.45,.35,[.12]*3,
            color_variation=1,course="oni",variation_key=0)
        self.assertGreater(len(set(expanded)),1)

    def test_effective_controls_report_ura_fallback_and_pattern_results(self):
        overrides=SimpleNamespace(
            groove_triple_density_by_course={"oni":.2},groove_double_density_by_course={"oni":.1},
            groove_quad_density_by_course={"oni":0.},groove_stream_density_by_course={"oni":.35},
            groove_triple_complexity_by_course={"oni":.4},
            difficulty_overrides={"ura":SimpleNamespace(phrase_variation=0.,density_scale=.8)},
            pattern_pockets_per_bar=2,stream_rate_limit=7,sections=[],note_edits={},
            groove_triple_complexity=None,groove_triple_style=None)
        plan=SimpleNamespace(
            groove_triple_density=.2,groove_double_density=.1,groove_quad_density=0.,
            groove_stream_density=.35,groove_triple_complexity=.4,color_variation=0.,
            density_scale=.8,pattern_pockets_per_bar=2,stream_rate_limit=7,
            fill_roll_density=0.,groove_triple_style="source_patterns",follow_mode="drums",
            source_section=None,rhythm_pulse_multiplier=1.,rhythm_speed_mode="auto",
            burst_speed_ceiling=None)
        report=effective_controls(overrides,[plan],"ura","ura",{}, {},[],{"strength":100})
        self.assertEqual(report["requested"]["quads"],0.)
        self.assertEqual(report["requested"]["streams"],.35)
        self.assertEqual(report["requested"]["complexity"],.4)
        self.assertEqual(report["requested"]["color_variation"],0.)
        self.assertEqual(report["planned_pattern_controls"]["quads"],[0.,0.])
        self.assertEqual(report["midi_pattern_generation"]["strength"],100)

    def test_midi_color_quota_uses_course_default_and_explicit_zero(self):
        settings=SimpleNamespace(groove_triple_complexity_by_course={},groove_triple_complexity=None)
        self.assertEqual(_course_color_complexity(settings,"oni"),.8)
        settings.groove_triple_complexity_by_course={"oni":.6}
        self.assertEqual(_course_color_complexity(settings,"ura"),.6)
        settings.groove_triple_complexity_by_course={"ura":0.}
        self.assertEqual(_course_color_complexity(settings,"ura"),0.)
        plans=[SimpleNamespace(groove_triple_complexity=.7),SimpleNamespace(groove_triple_complexity=0.)]
        self.assertEqual(_planned_color_complexity(plans,0,.85),.7)
        self.assertEqual(_planned_color_complexity(plans,1,.85),0.)

    def test_auxiliary_midi_sources_are_ka(self):
        self.assertTrue(_ka_only_source({"role":"drums","name":"Shakers"}))
        self.assertTrue(_ka_only_source({"role":"percussion","name":"Drum track"}))
        self.assertFalse(_ka_only_source({"role":"drums","name":"Drum kit"}))

    def test_shaker_track_is_mapped_as_ka_in_source_guided_build(self):
        b=fixtures.B2BTests();b.setUp();d=b.dur
        b.data["tracks"]=[row("drums",0,[i*d for i in range(8)])]
        b.data["tracks"][0]["name"]="Shakers"
        for event in b.data["tracks"][0]["events"]:event["pitch"]=69
        chart=b.build(intent(("drums",),fidelity="preserve"),course="hard")
        colors=[note for measure in chart.measures for note in measure.notes if note]
        self.assertTrue(colors)
        self.assertTrue(all(note in (2,4) for note in colors))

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
        baseline=hits(chart(0,0))
        zero_chart=chart(0,55);high_chart=chart(1,55)
        zero=hits(zero_chart);high=hits(high_chart)
        self.assertGreater(len(zero),len(baseline))
        for result in (zero,high):
            self.assertEqual({k:result[k] for k in baseline},baseline)
        self.assertEqual(zero.keys(),high.keys())
        for (i,f),color in zero.items():
            if (i,f) in baseline:continue
            prior=max((k for k in baseline if k[0]==i and k[1]<f),key=lambda k:k[1])
            self.assertEqual(color in (1,3),baseline[prior] in (1,3))
        zero_report=zero_chart.build_report["midi_routing"]["instrument_development"]
        self.assertEqual(zero_report["color_profiles"]["generated_additions"]["mixed"],0)
        self.assertEqual(zero_report["family_mismatch_runs"],0)

    def test_develop_enforces_family_and_color_on_source_authored_groups(self):
        b=fixtures.B2BTests();b.setUp();d=b.dur
        b.data["tracks"]=[row("guitar",0,[i*d+d*j/16 for i in range(8) for j in range(6)])]
        for event in b.data["tracks"][0]["events"]:event["pitch"]=60
        b.ov.groove_double_density_by_course={"hard":0.}
        b.ov.groove_triple_density_by_course={"hard":1.}
        b.ov.groove_quad_density_by_course={"hard":0.}
        b.ov.groove_stream_density_by_course={"hard":0.}
        b.ov.groove_triple_complexity_by_course={"hard":0.}
        b.ov.difficulty_overrides={"hard":DifficultyRuleOverride(phrase_variation=0.,density_scale=1.)}

        chart=b.build(intent(("guitar",),fidelity="develop"),course="hard",strength=100)
        groups=[group for measure in chart.measures
                for group in _groups(measure.notes,Fraction(4*measure.numerator,measure.denominator))]
        self.assertTrue(groups)
        self.assertTrue(all(_family(len(group))=="triple" for group in groups))
        self.assertTrue(all(len({measure.notes[j] in (1,3) for j in group})==1
                            for measure in chart.measures
                            for group in _groups(measure.notes,Fraction(4*measure.numerator,measure.denominator))))
        self.assertEqual([(m.start_sec,m.end_sec) for m in chart.measures],
                         [(slot.start_sec,slot.end_sec) for slot in b.slots])
        constraints=chart.build_report["midi_routing"]["pattern_constraints"]
        self.assertGreater(constraints["source_hits_removed"],0)
        self.assertEqual(constraints["grid_changes"],0)

    def test_s_profile_refined(self):
        p=BUILTIN_PROFILES["Studio Test - S - Vocal Holds Over Blend"]
        self.assertLessEqual(p["groove_stream_density_by_course"]["hard"],.05)
        self.assertEqual(p["groove_triple_complexity_by_course"]["hard"],.20)
        self.assertEqual(p["groove_stream_density_by_course"]["oni"],.25)
        self.assertEqual(p["source_balloon_share"],.25)
