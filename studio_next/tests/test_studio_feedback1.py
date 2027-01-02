"""Synthetic regression for musical feedback: bass color, downbeat and real burst endpoints."""
import unittest
import test_studio_b2a as fixtures

class FeedbackTests(unittest.TestCase):
    def test_bass_maps_both_colors_without_pattern_additions(self):
        c=fixtures.StudioB2Tests();c.setUp()
        c.data["tracks"]=[fixtures.row("bass",0,[c.dur*i+c.dur*j/8 for i in range(8) for j in range(8)])]
        chart=c.build(fixtures.intent(("bass",),fidelity="preserve"))
        notes=[n for m in chart.measures for n in m.notes]
        self.assertIn(1,notes)
        self.assertIn(2,notes)
    def test_early_downbeat_and_cymbal_only(self):
        c=fixtures.StudioB2Tests();c.setUp()
        drums=fixtures.row("drums",0,[c.dur*i-.02 for i in range(1,8)])
        crash=fixtures.row("drums",1,[c.dur*i+c.dur/2 for i in range(8)])
        for e in crash["events"]:e["pitch"]=49
        c.data["tracks"]=[drums,crash]
        c.ov.enable_big_notes=False
        chart=c.build(fixtures.intent(("drums",),fidelity="preserve"))
        self.assertTrue(all(m.notes[0] == 1 for m in chart.measures[1:]))
        self.assertTrue(all(m.notes[len(m.notes)//2] == 2 for m in chart.measures))
    def test_triple_can_end_on_next_surviving_attack(self):
        c=fixtures.StudioB2Tests();c.setUp()
        c.data["tracks"]=[fixtures.row("bass",0,[c.dur*i+c.dur*j/8 for i in range(8) for j in range(8)])]
        for family in ("double","triple","quad","stream"):
            setattr(c.ov,"groove_"+family+"_density_by_course",{"oni":float(family=="triple")})
        chart=c.build(fixtures.intent(("bass",),fidelity="develop"),strength=100)
        report=chart.build_report["midi_routing"]["instrument_development"]
        self.assertGreater(report["families"]["triple"]["retained"],0)
