"""Synthetic source pockets: added rhythm may never replace anchors."""
import unittest
from fractions import Fraction
import test_studio_b2a as f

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
