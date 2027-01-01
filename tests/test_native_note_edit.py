"""Manual edit and bounded history tests, synthetic chart only."""
from fractions import Fraction
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from taikolab.schemas import TaikoChart,ChartDifficulty,ChartMeasure,SongOverrides
from taikolab.ui.native.note_edit import edit_note,snap_grid,snap_position
from taikolab.ui.native.preview_model import PreviewSession,WorkspaceContext,workspace_stamp
from test_sprint15h_section_routing import fixture


class ManualNotes(TestCase):
    def setUp(self):
        self.chart=TaikoChart(title="Synthetic",wave_filename="audio.wav",base_bpm=120,
            courses=[ChartDifficulty(difficulty=d,measures=[
                ChartMeasure(measure_idx=i,start_sec=i*2,end_sec=(i+1)*2,bpm=120,
                    notes=[1]+[0]*15) for i in range(4)]) for d in ("oni","hard")])
        self.ov=SongOverrides(song_id="synthetic")
        self.course=self.chart.courses[0]
        cfg,_,analysis,_=fixture();tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        folder=Path(tmp.name)
        self.ctx=WorkspaceContext(folder,analysis,cfg,self.ov,self.chart,"snapshot",workspace_stamp(folder))

    def test_refine_erase_and_canonical_ledger(self):
        chart,ov=edit_note(self.chart,self.ov,"oni",0,Fraction(1,12),4)
        self.assertEqual(len(chart.courses[0].measures[0].notes),48)
        self.assertEqual(chart.courses[0].measures[0].notes[4],4)
        self.assertEqual(chart.courses[0].measures[0].notes[0],1)
        self.assertIs(chart.courses[1],self.chart.courses[1])
        self.assertEqual(ov.note_edits,{"oni:0:p1/12":4})
        chart,ov=edit_note(chart,ov,"oni",0,Fraction(2,24),0)
        self.assertEqual(ov.note_edits,{"oni:0:p1/12":0})
        self.assertFalse(self.ov.note_edits)
        self.assertEqual(len(self.course.measures[0].notes),16)
        no_op,_=edit_note(chart,ov,"oni",0,Fraction(2,24),0)
        self.assertIs(no_op,chart)

    def test_roll_protection_and_legacy_keys(self):
        self.course.measures[0].notes[-1]=5
        self.course.measures[1].notes[3]=8
        with self.assertRaisesRegex(ValueError,"roll or balloon"):
            edit_note(self.chart,self.ov,"oni",1,Fraction(1,16),1)
        self.ov.note_edits["oni:2:0"]=1
        with self.assertRaisesRegex(ValueError,"legacy slot"):
            edit_note(self.chart,self.ov,"oni",2,Fraction(1,8),2)

    def test_snap_meter_and_edges(self):
        self.assertEqual(snap_position(self.course,1.99,4),(0,Fraction(15,16)))
        self.assertEqual(snap_position(self.course,2,4),(1,Fraction(0)))
        self.assertIsNone(snap_position(self.course,8,4))
        m=self.course.measures[0].model_copy(update={"numerator":9,"denominator":8})
        with self.assertRaisesRegex(ValueError,"meter"):snap_grid(m,3)
        self.assertEqual(snap_grid(m,6),27)

    def test_history_and_new_edit_clears_redo(self):
        s=PreviewSession(self.ctx)
        s.edit("oni",0,Fraction(1,4),1)
        self.assertTrue(s.pending);self.assertTrue(s.can_undo)
        self.assertTrue(s.undo());self.assertFalse(s.pending);self.assertTrue(s.can_redo)
        self.assertTrue(s.redo());self.assertTrue(s.pending)
        s.undo();s.edit("oni",0,Fraction(1,4),2)
        self.assertFalse(s.can_redo)
        s.result=object()
        with self.assertRaisesRegex(ValueError,"pending preview"):s.undo()
        with self.assertRaisesRegex(ValueError,"pending preview"):s.edit("oni",0,Fraction(1,4),3)
        s.discard();self.assertFalse(s.pending);self.assertFalse(s.can_undo)

    def test_history_limit(self):
        s=PreviewSession(self.ctx)
        for i in range(40):s.edit("oni",0,Fraction(1,4),1+i%2)
        self.assertEqual(len(s._undo),s.HISTORY_LIMIT)
