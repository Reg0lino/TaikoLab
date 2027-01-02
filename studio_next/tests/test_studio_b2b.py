"""B2B: explicit expression, scope safety, migration compatibility."""
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
import test_studio_b2a as fixtures
from test_studio_b2a import intent, row
from taikolab.arranger.difficulty import build_course
from taikolab.arranger.source_scope import CourseSourceScopes,SectionSourceScope
from taikolab.schemas import SectionOverride,MidiTrackRouting
from taikolab.source_intent_resolver import SourceScopeRule, SourceIntentAdjustment
from taikolab.source_arrangement import draft_midi_migration,SourceArrangementSettings
from taikolab.arranger.roll_spacing import assess

# Reuse the synthetic setup without rediscovering B2A test methods.
class B2BTests(unittest.TestCase):
    def setUp(self):
        fixtures.StudioB2Tests.setUp(self)
    def build(self,value,scopes=None,course="oni",strength=0):
        with patch("taikolab.arranger.midi_routing.references",return_value=self.data),redirect_stdout(StringIO()):
            return build_course(self.analysis,self.slots,course,self.cfg,self.ov,source_intent=value,
                                source_scopes=scopes,development_strength=strength)
    def test_scope_strength_and_awareness(self):
        d=self.dur
        self.data["tracks"]=[row("bass",0,[d*i+d*j/4 for i in range(8) for j in range(4)])]
        self.ov.groove_triple_density_by_course={"oni":1.0}
        self.ov.sections=[SectionOverride(start_sec=2*d,end_sec=4*d)]
        base=intent(("bass",),fidelity="develop",development_strength=0)
        local=intent(("bass",),fidelity="develop",development_strength=100,phrase_awareness=100)
        scopes=CourseSourceScopes(sections=(SectionSourceScope(section_index=0,start_sec=2*d,end_sec=4*d,
            shared=SourceScopeRule(mode="replace",intent=local)),))
        c=self.build(base,scopes)
        r=c.build_report["midi_routing"]
        self.assertGreater(r["instrument_development"]["retained"],0)
        self.assertTrue(set(r["instrument_development"]["bars"])<={3,4})
        self.assertTrue(r["instrument_development"]["phrase_evidence"])
        self.assertEqual([x["development_strength"] for x in r["source_intent"]["expression_by_bar"]],[0,0,100,100,0,0,0,0])
    def test_sustain_rolls_scope_and_safety(self):
        d=self.dur
        self.data["tracks"]=[row("vocals",0,[d*i for i in range(8)])]
        for e in self.data["tracks"][0]["events"]:e["duration_sec"]=d*1.1
        self.ov.sections=[SectionOverride(start_sec=2*d,end_sec=4*d)]
        base=intent(("vocals",))
        local=intent(("vocals",),fidelity="develop",sustain_rolls=100)
        scopes=CourseSourceScopes(sections=(SectionSourceScope(section_index=0,start_sec=2*d,end_sec=4*d,
            shared=SourceScopeRule(mode="replace",intent=local)),))
        plain=self.build(base,course="normal");chart=self.build(base,scopes,course="normal")
        r=chart.build_report["midi_routing"]["sustain_rolls"]
        self.assertGreater(r["retained"],0)
        self.assertTrue(all(x["bar"] in (3,4) and x["end_bar"] in (3,4) for x in r["examples"]))
        self.assertEqual(assess(chart.measures,"normal")["malformed"],0)
        self.assertEqual(assess(chart.measures,"normal")["violations"],0)
        for i in (0,1,4,5,6,7):self.assertEqual(chart.measures[i].notes,plain.measures[i].notes)
        self.assertEqual([m.start_sec for m in chart.measures],[s.start_sec for s in self.slots])
        # Unified sustains are available on every course.
        self.assertGreater(self.build(local).build_report["midi_routing"]["sustain_rolls"]["retained"],0)
        self.ov.source_balloon_share=1
        c=self.build(local)
        self.assertTrue(c.balloon_counts)
        self.assertTrue(any(7 in m.notes for m in c.measures))
    def test_awareness_for_every_source_family(self):
        from test_studio_b2a import ROLES
        d=self.dur
        self.ov.groove_triple_density_by_course={"oni":1.0}
        for role in ROLES:
            self.data["tracks"]=[row(role,0,[d*i+d*j/4 for i in range(8) for j in range(4)])]
            with self.subTest(role=role):
                c=self.build(intent((role,),fidelity="develop",development_strength=100,phrase_awareness=100))
                r=c.build_report["midi_routing"]["instrument_development"]
                self.assertTrue(r["phrase_evidence"])
                self.assertGreater(r["retained"],0)
    def test_manual_edit_blocks_sustain(self):
        d=self.dur
        self.data["tracks"]=[row("vocals",0,[0,d,2*d])]
        for e in self.data["tracks"][0]["events"]:e["duration_sec"]=d*.8
        self.ov.note_edits={"normal:0:0":4}
        chart=self.build(intent(("vocals",),fidelity="develop",sustain_rolls=100),course="normal")
        self.assertEqual(chart.measures[0].notes[0],4)
        self.assertFalse(any(x in (5,8) for x in chart.measures[0].notes))
    def test_fidelity_clears_inherited_controls(self):
        base=intent(("bass",),fidelity="develop",development_strength=45,phrase_awareness=60,sustain_rolls=80)
        x=SourceIntentAdjustment(fidelity="preserve").resolve(base)
        self.assertEqual((x.development_strength,x.phrase_awareness,x.sustain_rolls),(0,0,0))
        with self.assertRaises(ValueError):intent(("bass",),sustain_rolls=10)
        self.assertEqual(SourceIntentAdjustment(development_strength=0).resolve(base).development_strength,0)
    def test_explicit_migration_preserves_route_and_expression(self):
        self.ov.midi_routing=MidiTrackRouting(sha256=self.data["sha256"],selected_ids=["t0:ch0","t1:ch9"],
            blend_mode="adaptive_handoff",instrument_development=65,instrument_phrasing=45,sustain_rolls=30,handoff_support=20)
        old=self.ov.model_dump_json()
        a=draft_midi_migration(self.ov,self.data["sha256"],self.data["tracks"],carry_expression=True)
        self.assertEqual(self.ov.model_dump_json(),old)
        self.assertEqual((a.song.development_strength,a.song.phrase_awareness,a.song.sustain_rolls,a.song.handoff_support),(65,45,30,20))
        self.assertEqual(a.song.blend,"adaptive_handoff")
        self.assertEqual(SourceArrangementSettings.model_validate_json(a.model_dump_json()),a)
        self.ov.source_arrangement=a
        with patch("taikolab.arranger.midi_routing.references",return_value=self.data),redirect_stdout(StringIO()):
            c=build_course(self.analysis,self.slots,"oni",self.cfg,self.ov)
        self.assertEqual(c.build_report["midi_routing"]["instrument_development"]["strength"],65)
        self.assertEqual(self.ov.midi_routing.instrument_development,65)

if __name__=="__main__":unittest.main()
