"""Section split regressions use synthetic source attacks."""
import unittest
import test_studio_b2a as f

class Feedback2Tests(unittest.TestCase):
    def test_identical_section_sources_preserve_early_downbeat(self):
        c=f.StudioB2Tests();c.setUp()
        d=c.dur
        c.ov.sections=[f.SectionOverride(start_sec=0,end_sec=2*d-.01),
                       f.SectionOverride(start_sec=2*d-.01,end_sec=8*d)]
        c.data["tracks"]=[f.row("drums",0,[d*i-.02 for i in range(1,8)])]
        chart=c.build(f.intent(("drums",),fidelity="preserve"),f.CourseSourceScopes())
        self.assertEqual(chart.measures[2].notes[0],1)
        report=chart.build_report["midi_routing"]
        self.assertEqual(report["source_intent"]["boundary_quantization_rejections"],0)
        self.assertEqual(report["feedback_check"]["downbeats"]["retained"],7)
    def test_different_source_rules_do_not_leak(self):
        c=f.StudioB2Tests();c.setUp()
        d=c.dur
        c.ov.sections=[f.SectionOverride(start_sec=0,end_sec=2*d-.01),
                       f.SectionOverride(start_sec=2*d-.01,end_sec=8*d)]
        c.data["tracks"]=[f.row("drums",0,[d*i-.02 for i in range(1,8)])]
        sec=f.SectionSourceScope(section_index=1,start_sec=2*d-.01,end_sec=8*d,
            shared=f.SourceScopeRule(mode="replace",intent=f.intent(("bass",))))
        chart=c.build(f.intent(("drums",)),f.CourseSourceScopes(sections=(sec,)))
        self.assertEqual(chart.measures[2].notes[0],0)
