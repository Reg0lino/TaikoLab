"""A4: synthetic MIDI integration, independent family budgets and safety."""
import unittest
from test_source_intent_course import intent, hits
import test_source_intent_course as course_fixture
from test_sprint15h_section_routing import row, BASS
from taikolab.arranger.quantizer import MeasureSlot
from taikolab.schemas import BeatEvent, TempoRegion
from taikolab.arranger.instrument_development import _unified_shapes
from types import SimpleNamespace

FAMILIES=("double","triple","quad","stream")
ROLES=("drums","bass","guitar","keys","vocals","percussion","other")


def setup_case(role="bass", bpm=90, bars=8):
    case=course_fixture.IntentCourseTests()
    case.setUp()
    dur=240/bpm
    case.slots=[MeasureSlot(i,dur*i,dur*(i+1),bpm,4,4,16) for i in range(bars)]
    case.analysis.duration_sec=dur*bars
    case.analysis.beats=[BeatEvent(time_sec=dur/4*i,is_downbeat=i%4==0) for i in range(bars*4)]
    case.analysis.tempo_regions=[TempoRegion(start_sec=0,end_sec=dur*bars,bpm=bpm)]
    case.data["tracks"]=[row(BASS,role,[(dur*i+dur/4*j,120,.1) for i in range(bars) for j in range(4)])]
    return case


def configure(case,course="oni",**weights):
    for name in FAMILIES:
        setattr(case.ov,"groove_"+name+"_density_by_course",{course:weights.get(name,0.)})


def report(chart):
    return chart.build_report["midi_routing"]["instrument_development"]


class UnifiedPatternsTests(unittest.TestCase):
    def test_every_family_on_every_source(self):
        for role in ROLES:
            for family in FAMILIES:
                with self.subTest(role=role,family=family):
                    c=setup_case(role)
                    configure(c,**{family:1.})
                    plain=c.build(intent((role,)))
                    result=c.build(intent((role,),fidelity="develop"),100)
                    r=report(result)
                    self.assertGreater(r["families"][family]["retained"],0)
                    self.assertEqual(r["retained"],sum(v["retained"] for v in r["families"].values()))
                    self.assertTrue(all(v["retained"]==0 for k,v in r["families"].items() if k!=family))
                    self.assertEqual(hits(plain),{k:v for k,v in hits(result).items() if k in hits(plain)})
                    self.assertEqual([(m.start_sec,m.end_sec,m.numerator,m.denominator) for m in plain.measures],
                                     [(m.start_sec,m.end_sec,m.numerator,m.denominator) for m in result.measures])

    def test_course_shape_caps_and_stream_not_quad(self):
        p=SimpleNamespace(groove_triple_max_hits=8,**{"groove_"+f+"_density":1 for f in FAMILIES})
        expected={"easy":[2],"normal":[2,3],"hard":[2,3,4,5],"oni":[2,3,4,5,6],"ura":[2,3,4,5,6,7]}
        for course,shapes in expected.items():
            self.assertEqual(sorted(n for n,w in _unified_shapes(p,course)),shapes)
        p.groove_triple_max_hits=4
        p.groove_double_density=p.groove_triple_density=p.groove_quad_density=0
        self.assertEqual(_unified_shapes(p,"oni"),[])

    def test_additions_on_all_courses_when_playability_allows(self):
        for course,family in (("easy","double"),("normal","triple"),("hard","stream"),
                              ("oni","stream"),("ura","stream")):
            with self.subTest(course=course):
                c=setup_case()
                configure(c,course,**{family:1.})
                setattr(c.cfg.hori,"min_gap_ms_"+course,75.)
                setattr(c.cfg.hori,"max_nps_"+course,12.)
                self.assertGreater(report(c.build(intent(fidelity="develop"),100,course))["families"][family]["retained"],0)

    def test_weights_budget_and_determinism(self):
        c=setup_case(bars=16)
        configure(c,**dict.fromkeys(FAMILIES,1.))
        value=intent(fidelity="develop")
        a=c.build(value,100)
        b=c.build(value,100)
        self.assertEqual(hits(a),hits(b))
        self.assertTrue(all(x["selected"]>0 for x in report(a)["families"].values()))
        self.assertLessEqual(report(a)["changed"],12)
        configure(c,triple=.25)
        low=c.build(value,100)
        configure(c,triple=1.)
        high=c.build(value,100)
        self.assertGreater(report(high)["added"],report(low)["added"])
        configure(c)
        zero=c.build(value,100)
        self.assertEqual(hits(zero),hits(c.build(intent())))

    def test_no_stream_if_speed_or_spacing_disallows(self):
        c=setup_case(bpm=120)
        configure(c,stream=1.)
        result=c.build(intent(fidelity="develop"),100)
        self.assertEqual(report(result)["retained"],0)

    def test_vocal_sustain_protected(self):
        c=setup_case("vocals")
        for e in c.data["tracks"][0]["events"]:
            e["duration_sec"]=1.
        configure(c,triple=1.)
        result=c.build(intent(("vocals",),fidelity="develop"),100)
        self.assertEqual(report(result)["retained"],0)
        self.assertGreater(report(result)["rejections"]["vocal_sustain"],0)

    def test_same_track_required_for_development(self):
        c=setup_case()
        data=c.data["tracks"][0]
        # Each track has only one attack per bar. A different bass track
        # cannot serve as the continuation anchor.
        c.data["tracks"]=[row("t"+str(j)+":ch0","bass",[
            (e["time_sec"],120,.1) for i,e in enumerate(data["events"]) if i%4==j])
            for j in range(4)]
        configure(c,triple=1.)
        result=c.build(intent(fidelity="develop"),100)
        self.assertEqual(report(result)["retained"],0)
