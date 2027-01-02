"""Synthetic source pockets: added rhythm may never replace anchors."""
import unittest
from fractions import Fraction
import test_studio_b2a as f
from test_studio_b2b import B2BTests
from taikolab.arranger.source_patterns import _groups

def hits(chart):
    return {(i,Fraction(j,len(m.notes))):n for i,m in enumerate(chart.measures)
            for j,n in enumerate(m.notes) if n}

class Feedback4Tests(unittest.TestCase):
    def fixture(self,eighths=False):
        c=f.StudioB2Tests();c.setUp()
        n=8 if eighths else 4
        c.data["tracks"]=[f.row("drums",0,[c.dur*i+c.dur*j/n for i in range(8) for j in range(n)])]
        c.ov.burst_speed_ceiling=250
        for family in ("double","triple","quad","stream"):
            setattr(c.ov,"groove_"+family+"_density_by_course",{"oni":float(family==("stream" if eighths else "triple"))})
        return c
    def test_more_pockets_preserve_source_and_timing(self):
        c=self.fixture()
        intent=f.intent(("drums",),fidelity="develop")
        plain=c.build(f.intent(("drums",),fidelity="preserve"))
        c.ov.pattern_pockets_per_bar=1
        standard=c.build(intent,strength=100)
        c.ov.pattern_pockets_per_bar=3
        intensive=c.build(intent,strength=100)
        r=intensive.build_report["midi_routing"]["instrument_development"]
        self.assertGreater(r["retained"],standard.build_report["midi_routing"]["instrument_development"]["retained"])
        self.assertGreater(r["pockets"],r["changed"])
        self.assertEqual(hits(plain),{k:v for k,v in hits(intensive).items() if k in hits(plain)})
        self.assertEqual([(m.start_sec,m.end_sec) for m in plain.measures],[(m.start_sec,m.end_sec) for m in intensive.measures])
        self.assertEqual(hits(intensive),hits(c.build(intent,strength=100)))
    def test_stream_can_end_on_surviving_attack(self):
        c=self.fixture(True)
        c.ov.pattern_pockets_per_bar=3
        r=c.build(f.intent(("drums",),fidelity="develop"),strength=100).build_report["midi_routing"]["instrument_development"]
        self.assertGreater(r["families"]["stream"]["retained"],0)
        self.assertEqual(r["pockets_per_bar_cap"],3)

    def test_source_development_keeps_selected_phrase_style_and_cadence(self):
        c=self.fixture()
        c.ov.groove_triple_style="full_phrases"
        c.ov.groove_phrase_cadence="call_resp_8bar"
        chart=c.build(f.intent(("drums",),fidelity="develop"),strength=100)
        self.assertEqual({bar["style"] for bar in chart.build_report["bars"]},{"full_phrases"})
        self.assertEqual([(m.start_sec,m.end_sec) for m in chart.measures],
                         [(slot.start_sec,slot.end_sec) for slot in c.slots])

    def test_triple_only_does_not_create_layered_streams(self):
        c=B2BTests();c.setUp();d=c.dur
        offsets=(0,2,3,4,8,12)
        c.data["tracks"]=[f.row("drums",0,[d*i+d*j/16 for i in range(8) for j in offsets])]
        for family in ("double","triple","quad","stream"):
            setattr(c.ov,"groove_"+family+"_density_by_course",{"hard":float(family=="triple")})
        c.ov.groove_triple_complexity_by_course={"hard":0.}
        source=f.intent(("drums",),fidelity="preserve")
        developed=f.intent(("drums",),fidelity="develop")
        baseline=c.build(source,course="hard")
        chart=c.build(developed,course="hard",strength=100)
        before=hits(baseline);after=hits(chart);added=set(after)-set(before)
        for bar,measure in enumerate(chart.measures):
            for group in _groups(measure.notes,Fraction(4*measure.numerator,measure.denominator)):
                if any((bar,Fraction(index,len(measure.notes))) in added for index in group):
                    self.assertLessEqual(len(group),3)
        report=chart.build_report["midi_routing"]["instrument_development"]
        self.assertEqual(report["families"]["stream"]["selected"],0)
        self.assertEqual(report["final_chart_families"]["stream"],0)
        self.assertEqual(report["family_mismatch_runs"],0)
        self.assertLessEqual(report["shared_arranger"]["retained"],report["shared_arranger"]["added"])
        self.assertEqual({key:after[key] for key in before},before)
