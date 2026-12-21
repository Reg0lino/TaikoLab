from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import zipfile

from taikolab.ingest.alignment.gp_reconciliation import (
    project_gp_hints, read_navigation, reconcile_gp,
)
from taikolab.schemas import GpHints, GpSectionMarker


def build(meters):
    raw = []
    t = 0.
    for n, d in meters:
        end = t + 2*n/d
        raw.append(SimpleNamespace(start_sec=t, end_sec=end, numerator=n, denominator=d))
        t = end
    return raw


def warped(s, e, n=4, d=4, a=None, b=None):
    return (s if a is None else a, e if b is None else b, 120, n, d, s, e-s)


class GpReconciliationTests(unittest.TestCase):
    def test_split_followed_by_odd_meter_projects_flags_and_sections(self):
        raw = build([(4,4), (7,8), (5,4)])
        solver = [(0,1),(1,2),(2,3.75),(3.75,6.25)]
        wb = [warped(0,1),warped(1,2),warped(2,3.75,7,8),warped(3.75,6.25,5,4)]
        hints = GpHints(bar_meters={0:(4,4),1:(7,8),2:(5,4)},
                        accent_bars=[0,1], sections=[GpSectionMarker(bar_idx=1,label="Verse")])
        report = reconcile_gp(hints,raw,solver,range(4),wb)
        self.assertEqual(report.status,"linear_meter_match")
        self.assertEqual(report.output_to_midi,(0,0,1,2))
        self.assertEqual(report.split_midi_bars,(0,))
        out = project_gp_hints(hints,report,raw,solver,range(4),wb)
        self.assertEqual(out.accent_bars,[0,1,2])
        self.assertEqual(out.sections[0].bar_idx,2)
        self.assertEqual(out.sections[0].time_sec,2)
        self.assertEqual(out.bar_meters[2],(7,8))
        self.assertEqual(hints.sections[0].bar_idx,1)

    def test_clipped_and_missing_first_bar_do_not_move_marker(self):
        raw = build([(4,4)]*3)
        solver = [(0,2),(2,4),(4,6)]
        wb = [warped(2,4,a=2.5),warped(4,6)]
        hints = GpHints(bar_meters={i:(4,4) for i in range(3)},
                        sections=[GpSectionMarker(bar_idx=i,label=str(i)) for i in range(3)])
        report = reconcile_gp(hints,raw,solver,[1,2],wb)
        self.assertEqual(report.output_to_midi,(None,2))
        self.assertEqual(report.omitted_midi_bars,(0,1))
        out = project_gp_hints(hints,report,raw,solver,[1,2],wb)
        self.assertEqual([(s.bar_idx,s.label) for s in out.sections],[(1,"2")])

    def test_mismatched_meters_and_count_are_not_guessed(self):
        for gm in ({0:(4,4),1:(6,8)}, {0:(4,4)}, {1:(4,4),2:(4,4)}):
            hints=GpHints(bar_meters=gm)
            raw=build([(4,4),(3,4)])
            report=reconcile_gp(hints,raw,[],[],[])
            self.assertFalse(report.midi_to_gp)
            self.assertIsNone(project_gp_hints(hints,report,raw,[],[],[]))

    def test_explicit_repeat_expansion_and_unexpanded_midi(self):
        hints = GpHints(bar_meters={0:(4,4),1:(5,8),2:(3,4)})
        for meters, expected in [
            ([(4,4),(5,8),(4,4),(5,8),(3,4)],(0,1,0,1,2)),
            ([(4,4),(5,8),(3,4)],(0,1,2)),
        ]:
            report=reconcile_gp(hints,build(meters),[],[],[],repeats=((0,1,2),))
            self.assertEqual(report.midi_to_gp,expected)
        self.assertFalse(reconcile_gp(hints,build(meters),[],[],[],
                          navigation_warnings=("gp_complex_navigation",)).midi_to_gp)

    def test_parse_repeat_and_refuse_complex_navigation(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"input.gp"
            for extra, expected in [
                ("",(((0,1,2),),())),
                ("<AlternateEndings>1</AlternateEndings>",((),("gp_complex_navigation",))),
            ]:
                with zipfile.ZipFile(path,"w") as z:
                    z.writestr("Content/score.gpif", '<GPIF><MasterBars>'
                        '<MasterBar><Repeat start="true"/></MasterBar>'
                        '<MasterBar><Repeat end="true" count="2"/>'+extra+'</MasterBar>'
                        '</MasterBars></GPIF>')
                self.assertEqual(read_navigation(path),expected)

    def test_crossing_and_padding_never_project(self):
        raw=build([(4,4)]*2)
        hints=GpHints(bar_meters={0:(4,4),1:(4,4)},accent_bars=[0,1])
        solver=[(0,3),(3,5)]
        wb=[warped(0,3),warped(3,5)]
        report=reconcile_gp(hints,raw,solver,[0,1],wb)
        self.assertEqual(report.output_to_midi,(None,None))
        self.assertEqual(project_gp_hints(hints,report,raw,solver,[0,1],wb).accent_bars,[])

    def test_audit_detects_old_positional_meter_override(self):
        raw=build([(4,4),(7,8)])
        hints=GpHints(bar_meters={0:(4,4),1:(7,8)})
        solver=[(0,1),(1,2),(2,3.75)]
        wb=[warped(0,1),warped(1,2,7,8),warped(2,3.75,5,4)]
        report=reconcile_gp(hints,raw,solver,[0,1,2],wb)
        self.assertEqual(report.output_meter_conflicts,(1,2))
