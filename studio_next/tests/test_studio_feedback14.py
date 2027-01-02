"""Vocal hold priority is explicit, source-authorized, and scoped."""
import unittest
from pathlib import Path
import test_studio_b2b as fixtures
from test_studio_b2a import row,intent
from taikolab.arranger.source_scope import CourseSourceScopes,SectionSourceScope
from taikolab.source_intent_resolver import SourceScopeRule,SourceIntentAdjustment
from taikolab.schemas import SectionOverride

class VocalPriorityTests(unittest.TestCase):
    setUp=fixtures.B2BTests.setUp
    build=fixtures.B2BTests.build
    def prepare(self):
        d=self.dur
        self.data["tracks"]=[row("vocals",0,[0]),row("drums",1,[i*d/4 for i in range(16)]),row("guitar",2,[i*d/4+d/8 for i in range(16)])]
        self.data["tracks"][0]["events"][0]["duration_sec"]=2*d
        return intent(("vocals","drums","guitar"),fidelity="develop",sustain_rolls=100)
    def test_mixed_hold_reserves_then_resumes(self):
        base=self.prepare()
        focused=SourceIntentAdjustment(vocal_sustain_priority=True).resolve(base)
        chart=self.build(focused)
        report=chart.build_report["midi_routing"]
        self.assertIn(5,chart.measures[0].notes)
        self.assertIn(8,chart.measures[1].notes)
        self.assertTrue(any(x in (1,2,3,4) for x in chart.measures[2].notes))
        self.assertGreater(sum(x.get("vocal_sustain_suppressed_attacks",0) for x in report["source_intent"]["activity"]),0)
        plain=self.build(base)
        self.assertEqual(plain.measures[2].notes,chart.measures[2].notes)
    def test_strict_and_other_blends_are_not_overridden(self):
        base=self.prepare()
        for adj in (SourceIntentAdjustment(primary_roles=("drums",),lead_roles=("drums",)),
                    SourceIntentAdjustment(blend="adaptive_handoff"),
                    SourceIntentAdjustment(sustain_rolls=0)):
            value=adj.resolve(base)
            focused=SourceIntentAdjustment(vocal_sustain_priority=True).resolve(value)
            self.assertEqual([m.notes for m in self.build(value).measures],[m.notes for m in self.build(focused).measures])
    def test_section_scope_restores_other_sources(self):
        base=self.prepare();d=self.dur
        self.ov.sections=[SectionOverride(start_sec=0,end_sec=d)]
        scopes=CourseSourceScopes(sections=(SectionSourceScope(section_index=0,start_sec=0,end_sec=d,
            shared=SourceScopeRule(mode="adjust",adjustment=SourceIntentAdjustment(vocal_sustain_priority=True))),))
        c=self.build(base,scopes)
        self.assertTrue(any(n in (1,2,3,4) for n in c.measures[1].notes))

    def test_matrix_before_global_controls(self):
        html=(Path(__file__).resolve().parents[1]/"src/taikolab/ui/static/wizard.html").read_text()
        self.assertLess(html.index('id="studioPatternMatrix"'),html.index('id="highwaySpeedInput"'))
        self.assertLess(html.index('id="highwaySpeedInput"'),html.index('id="patternPocketsSelect"'))
        self.assertEqual(html.count('id="studioVocalPriority"'),1)
