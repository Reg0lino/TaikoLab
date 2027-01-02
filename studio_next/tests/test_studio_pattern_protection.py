"""Develop trims ordinary bursts without disabling timing or roll protection."""
from fractions import Fraction
from types import SimpleNamespace
import unittest

from taikolab.arranger.source_patterns import normalize_source_patterns, _groups
from taikolab.schemas import ChartMeasure


def measure(notes, bar=0):
    return ChartMeasure(measure_idx=bar,start_sec=bar*2,end_sec=bar*2+2,
                        bpm=120,notes=notes)


def plan():
    return SimpleNamespace(difficulty="hard",free_timing=False,is_blast_zone=False,
        low_energy_guitar=False,groove_double_density=0.,groove_triple_density=.75,
        groove_quad_density=0.,groove_stream_density=0.,groove_triple_complexity=0.,
        groove_triple_max_hits=8,groove_don_kat_balance=.35,color_variation=0.)


class PatternProtectionTests(unittest.TestCase):
    def normalize(self, measures, **kwargs):
        baseline=[tuple(m.notes) for m in measures]
        return normalize_source_patterns(measures,[plan() for m in measures],
            "hard",baseline,range(len(measures)),**kwargs)

    def test_boundary_keeps_downbeat_and_nearest_attack(self):
        m=measure([1,2,1,2,1,2,1]+[0]*9)
        report=self.normalize([m],boundary_times=[.74])
        self.assertEqual(m.notes[0],1)
        self.assertIn(m.notes[6],(1,2))
        self.assertLessEqual(sum(n!=0 for n in m.notes),3)
        self.assertEqual(report["boundary_anchors_preserved"],2)
        self.assertEqual(report["grid_changes"],0)

    def test_rolls_and_balloons_are_not_whole_bar_exemptions(self):
        for start in (5,6,7,9):
            a=measure([start]+[0]*15)
            b=measure([0,8,0,1,2,1,2,1,2,1]+[0]*6,1)
            report=self.normalize([a,b],protected_bars={0})
            self.assertEqual(a.notes[0],start)
            self.assertEqual(b.notes[1],8)
            self.assertEqual(sum(n in (1,2,3,4) for n in b.notes),3)
            self.assertEqual(report["roll_bars_processed"],1)

    def test_locked_tom_colors_survive_trimming(self):
        m=measure([1,2,1,2,1,2,1]+[0]*9)
        original=list(m.notes)
        self.normalize([m],locked_colors={0:{Fraction(i,16) for i in range(7)}})
        self.assertEqual(sum(n!=0 for n in m.notes),3)
        self.assertTrue(all(n==0 or n==o for n,o in zip(m.notes,original)))

    def test_manual_refined_and_preserve_bars_stay_untouched(self):
        m=measure([1,2,1,2,1,2,1]+[0]*9)
        old=list(m.notes)
        self.normalize([m],protected_bars={0},boundary_times=[.2])
        self.assertEqual(m.notes,old)
        normalize_source_patterns([m],[plan()],"hard",[old],[],boundary_times=[.2])
        self.assertEqual(m.notes,old)

    def test_roll_marker_breaks_groups(self):
        notes=[1,1,5,8,1,1]+[0]*10
        self.assertEqual(list(_groups(notes,Fraction(4))),[[0,1],[4,5]])

    def test_build_path_enforces_shape_on_section_boundary(self):
        from test_studio_b2b import B2BTests
        from test_studio_b2a import row,intent
        from taikolab.schemas import SectionOverride,DifficultyRuleOverride
        b=B2BTests(); b.setUp(); d=b.dur
        b.data["tracks"]=[row("guitar",0,[i*d+d*j/16 for i in range(8) for j in range(7)])]
        b.ov.sections=[SectionOverride(start_sec=d+d/32,end_sec=4*d+d/32)]
        b.ov.groove_double_density_by_course={"hard":0.}
        b.ov.groove_triple_density_by_course={"hard":.75}
        b.ov.groove_quad_density_by_course={"hard":0.}
        b.ov.groove_stream_density_by_course={"hard":0.}
        b.ov.groove_triple_complexity_by_course={"hard":0.}
        b.ov.difficulty_overrides={"hard":DifficultyRuleOverride(phrase_variation=0.,density_scale=1.)}
        chart=b.build(intent(("guitar",),fidelity="develop"),course="hard",strength=100)
        for m in chart.measures:
            self.assertIn(m.notes[0],(1,2,3,4))
            self.assertTrue(all(len(g)<=3 for g in _groups(m.notes,Fraction(4))))
        report=chart.build_report["midi_routing"]["pattern_constraints"]
        self.assertGreater(report["boundary_anchors_preserved"],0)
        self.assertEqual(report["grid_changes"],0)
