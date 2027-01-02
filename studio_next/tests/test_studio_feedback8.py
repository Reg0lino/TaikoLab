import unittest
from unittest.mock import patch
from io import StringIO
from contextlib import redirect_stdout
import test_studio_b2a as fixtures
from taikolab.schemas import SectionOverride,SectionDifficultyRule
from taikolab.source_intent import SourceIntentV1,SourceAuthorization
from taikolab.source_intent_resolver import SourceIntentAdjustment
from taikolab.source_arrangement import SourceArrangementSettings,saved_build_inputs
from taikolab.arranger.difficulty import build_course
from taikolab.arranger.section_builder import build_measure_plans

class SectionStudioTests(unittest.TestCase):
    def setUp(self):
        fixtures.StudioB2Tests.setUp(self)
        self.ov.source_arrangement=SourceArrangementSettings(song=SourceIntentV1(
            authorization=SourceAuthorization(roles=("drums","bass"),midi={"sha256":self.data["sha256"],"track_ids":["t0:ch0","t1:ch9"]}),
            fidelity="develop",development_strength=100))
        self.ov.sections=[SectionOverride(start_sec=self.dur*2,end_sec=self.dur*4,difficulty_rules={"oni":SectionDifficultyRule(
            source_adjustment=SourceIntentAdjustment(expected_source_sha256=self.data["sha256"],primary_roles=("bass",),lead_roles=("bass",),fallback="never"),
            groove_stream_density=1,source_balloon_share=.75,pattern_pockets_per_bar=3,stream_rate_limit=7)})]
    def test_scoped_source_rules(self):
        _,_,scope,_=saved_build_inputs(self.ov,"oni")
        self.assertEqual(scope.sections[0].course.adjustment.primary_roles,("bass",))
        _,_,scope,_=saved_build_inputs(self.ov,"hard")
        self.assertFalse(scope.sections)
        with patch("taikolab.arranger.midi_routing.references",return_value=self.data),redirect_stdout(StringIO()):
            c=build_course(self.analysis,self.slots,"oni",self.cfg,self.ov)
        self.assertEqual([m.start_sec for m in c.measures],[s.start_sec for s in self.slots])
        zones=c.build_report["midi_routing"]["source_intent"]["zones"]
        self.assertTrue(zones)
        # Bar 3 has no bass in the fixture, while drums exist; bass-only must leave it empty.
        self.assertFalse(any(c.measures[2].notes))
        self.assertTrue(any(c.measures[1].notes))
    def test_local_pattern_control_precedence(self):
        self.ov.groove_stream_density_by_course={"oni":.2}
        self.ov.source_balloon_share=.1
        self.ov.pattern_pockets_per_bar=1
        self.ov.stream_rate_limit=12
        plans=build_measure_plans(self.slots,self.analysis,"oni",self.cfg,self.ov)
        self.assertEqual((plans[0].groove_stream_density,plans[0].source_balloon_share,plans[0].pattern_pockets_per_bar,plans[0].stream_rate_limit),(.2,.1,1,12))
        self.assertEqual((plans[2].groove_stream_density,plans[2].source_balloon_share,plans[2].pattern_pockets_per_bar,plans[2].stream_rate_limit),(1,.75,3,7))

if __name__=="__main__":unittest.main()
