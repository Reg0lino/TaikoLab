"""Workspace catalog and separate native session persistence."""
from pathlib import Path
from fractions import Fraction
from tempfile import TemporaryDirectory
from unittest import TestCase
from taikolab.schemas import TaikoChart,ChartDifficulty,ChartMeasure,SongOverrides
from taikolab.ui.native.preview_model import PreviewSession,WorkspaceContext,workspace_stamp
from taikolab.ui.native.session_store import list_workspaces,save_session,read_session,DRAFT_NAME
from taikolab.ui.native.source_model import SourceData,SourceDraft,Track,BINS
from test_sprint15h_section_routing import fixture,BASS,DIGEST


class SessionStoreTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.folder=self.root/"synthetic";self.folder.mkdir()
        self.chart=TaikoChart(title="Synthetic",wave_filename="audio.wav",base_bpm=120,
            courses=[ChartDifficulty(difficulty="oni",measures=[
                ChartMeasure(measure_idx=0,start_sec=0,end_sec=2,bpm=120,notes=[0]*16)])])
        cfg,_,analysis,_=fixture()
        ov=SongOverrides(song_id="synthetic")
        (self.folder/"analysis.json").write_text(analysis.model_dump_json())
        (self.folder/"overrides.json").write_text(ov.model_dump_json())
        (self.folder/"synthetic.tja").write_text("fixture")
        (self.folder/"input.mid").write_bytes(b"synthetic test fixture")
        self.context=WorkspaceContext(self.folder,analysis,cfg,ov,self.chart,"snapshot",workspace_stamp(self.folder))
        self.session=PreviewSession(self.context)
        self.data=SourceData(self.folder/"input.mid",DIGEST,1,
            (Track(BASS,"Bass","bass",1,4,(0,)*BINS),),"Aligned audio time",8,(),ov)
        self.source=SourceDraft(self.data)

    def test_catalog(self):
        (self.root/"empty").mkdir()
        (self.root/"A-Song").mkdir();(self.root/"A-Song"/"input.midi").touch()
        self.assertEqual([p.name for p in list_workspaces(self.root)],["A-Song","synthetic"])
        self.assertEqual(list_workspaces(self.root/"missing"),[])

    def test_save_reload_and_baseline_unchanged(self):
        baseline={p.name:p.read_bytes() for p in self.folder.iterdir()}
        self.session.edit("oni",0,Fraction(1,4),2)
        self.assertTrue(self.session.unsaved)
        self.source.strength=75;self.source.fidelity="develop"
        path=save_session(self.session,self.source)
        self.assertEqual(path,self.folder/DRAFT_NAME)
        self.assertTrue(self.session.pending);self.assertFalse(self.session.unsaved)
        for name,raw in baseline.items():self.assertEqual((self.folder/name).read_bytes(),raw)
        payload,draft=read_session(self.context,self.data)
        restored=PreviewSession(self.context);restored.restore_saved(payload.chart,payload.overrides)
        self.assertEqual(restored.chart,self.session.chart)
        self.assertEqual(restored.overrides.note_edits,{"oni:0:p1/4":2})
        self.assertEqual(draft.build(),self.source.build())
        self.assertFalse(restored.unsaved);self.assertFalse(restored.can_undo)
        self.session.undo()
        self.assertTrue(self.session.unsaved)
        self.session.redo();self.assertFalse(self.session.unsaved)
        restored.discard();self.assertTrue(restored.unsaved)

    def test_refuse_stale_content_and_pending_candidate(self):
        self.session.result=object()
        with self.assertRaisesRegex(ValueError,"pending preview"):save_session(self.session,self.source)
        self.session.invalidate();save_session(self.session,self.source)
        (self.folder/"synthetic.tja").write_text("new published")
        reopened=WorkspaceContext(self.folder,self.context.analysis,self.context.cfg,self.context.overrides,
            self.chart,"snapshot",workspace_stamp(self.folder))
        with self.assertRaisesRegex(ValueError,"changed since"):read_session(reopened,self.data)

    def test_refuse_changed_geometry(self):
        self.session.chart=self.session.chart.model_copy(deep=True)
        self.session.chart.courses[0].measures[0].end_sec=3
        with self.assertRaisesRegex(ValueError,"timing differs"):save_session(self.session,self.source)
        self.assertFalse((self.folder/DRAFT_NAME).exists())
