"""U4 selection and in-memory print transaction tests, synthetic MIDI only."""
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
from taikolab.ui.native.print_model import section_bars,make_request,build_print_preview
from taikolab.ui.native.preview_model import WorkspaceContext,PreviewSession,workspace_stamp
from taikolab.ui.native.source_model import SourceData,Track,BINS
from taikolab.schemas import ChartDifficulty,ChartMeasure,TaikoChart,SongOverrides,SectionOverride
from test_sprint15h_section_routing import fixture,BASS,DIGEST


class NativePrintTests(TestCase):
    def setUp(self):
        self.cfg,self.slots,self.analysis,self.refs=fixture()
        self.ov=SongOverrides(song_id="synthetic")
        self.chart=TaikoChart(title="Synthetic",wave_filename="audio.wav",base_bpm=120,
            courses=[ChartDifficulty(difficulty=d,measures=[ChartMeasure(
                measure_idx=i,start_sec=i*2,end_sec=(i+1)*2,bpm=120,notes=[0]*16)
                for i in range(4)]) for d in ("oni","hard")])
        self.course=self.chart.courses[0]
        self.data=SourceData(Path("input.mid"),DIGEST,1,(Track(BASS,"Bass","bass",1,4,(0,)*BINS),),
                             "Aligned audio time",8)
        temp=TemporaryDirectory();self.addCleanup(temp.cleanup)
        folder=Path(temp.name)
        self.ctx=WorkspaceContext(folder,self.analysis,self.cfg,self.ov,self.chart,"snapshot",workspace_stamp(folder))

    def test_section_midpoint_and_overlap(self):
        sections=[SectionOverride(start_sec=2,end_sec=4,label="Break"),
                  SectionOverride(start_sec=0,end_sec=8,label="Song")]
        self.assertEqual(section_bars(self.course,sections),[("Song",1,1),("Break",2,2),("Song",3,4)])

    def test_direct_print_accepts_in_session_without_touching_other_bars(self):
        req=make_request(self.course,self.data,[BASS],2,2,"replace","ka",4)
        self.assertEqual((req.start_sec,req.end_sec),(2,4))
        with patch("taikolab.arranger.rhythm_print.references",return_value=self.refs),patch(
            "taikolab.arranger.rhythm_print.build_base_and_warped_slots",return_value=(self.slots,self.slots)):
            result=build_print_preview(self.ctx,self.chart,self.ov,req)
        new=result.candidate.courses[0]
        self.assertEqual(new.measures[0],self.course.measures[0])
        self.assertEqual(new.measures[2:],self.course.measures[2:])
        self.assertEqual(result.candidate.courses[1],self.chart.courses[1])
        self.assertIn(2,new.measures[1].notes)
        self.assertFalse(any(self.course.measures[1].notes))
        self.assertIsNone(result.overrides.source_arrangement)
        self.assertTrue(result.overrides.note_edits)
        self.assertFalse(self.ov.note_edits)
        session=PreviewSession(self.ctx);session.result=result;session.accept(result)
        self.assertTrue(session.pending)
        session.discard();self.assertIs(session.chart,self.chart)
        self.assertEqual(list(self.ctx.folder.iterdir()),[])

    def test_invalid_selection(self):
        for ids,first,last in [([],1,1),([BASS],4,3),(["t9:ch9"],1,2)]:
            with self.subTest(ids=ids,first=first,last=last),self.assertRaises(ValueError):
                make_request(self.course,self.data,ids,first,last,"merge","source",None)
