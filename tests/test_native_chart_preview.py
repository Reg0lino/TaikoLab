"""Native preview tests: synthetic evidence, no user charts or GUI required."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

from taikolab.arranger.engine import arrange_song
from taikolab.arranger.chart_rebuild import geometry
from taikolab.schemas import SongOverrides
from taikolab.source_arrangement import SourceArrangementSettings
from taikolab.ui.native.preview_model import (
    CourseTuning, WorkspaceContext, PreviewSession, build_preview, apply_tuning,
    workspace_stamp, load_workspace_context,
)
from taikolab.ui.native.source_model import SourceData
from test_sprint15h_section_routing import fixture, route, DRUMS, DIGEST
from test_source_intent_course import intent


class NativePreviewTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)/"synthetic";self.folder.mkdir()
        self.cfg,_,self.analysis,self.refs=fixture()
        self.ov=SongOverrides(song_id="synthetic",midi_routing=route(DRUMS))
        self.settings=SourceArrangementSettings(song=intent())
        mock=patch("taikolab.arranger.midi_routing.references",return_value=self.refs)
        mock.start();self.addCleanup(mock.stop)
        with redirect_stdout(StringIO()):
            self.chart=arrange_song(self.analysis,self.cfg,self.ov,("oni","hard"))
        self.context=WorkspaceContext(self.folder,self.analysis,self.cfg,self.ov,self.chart,"snapshot",workspace_stamp(self.folder))

    def test_explicit_controls_and_zero_preserved(self):
        ov=apply_tuning(self.ov,self.settings,"oni",CourseTuning(
            fidelity="develop",strength=80,density=150,triples=100,quads=0,streams=75))
        self.assertEqual(ov.groove_triple_density_by_course,{"oni":1.0})
        self.assertEqual(ov.groove_quad_density_by_course,{"oni":0.0})
        self.assertEqual(ov.groove_stream_density_by_course,{"oni":.75})
        self.assertEqual(ov.difficulty_overrides["oni"].density_scale,1.5)
        self.assertEqual(ov.source_arrangement.course_rules["oni"].adjustment.fidelity,"develop")
        self.assertEqual(ov.source_arrangement.strength_by_course,{"oni":80})
        self.assertFalse(self.ov.groove_triple_density_by_course)
        self.assertFalse(self.settings.course_rules)

    def test_locked_preview_and_transaction(self):
        session=PreviewSession(self.context)
        before=self.chart.model_dump()
        original_ov=self.ov.model_dump()
        with redirect_stdout(StringIO()):
            result=build_preview(self.context,session.chart,session.overrides,self.settings,"oni",CourseTuning())
        oni,hard=result.candidate.courses
        self.assertEqual(hard,self.chart.courses[1])
        self.assertEqual([geometry(m) for m in oni.measures],[geometry(m) for m in self.chart.courses[0].measures])
        self.assertNotEqual(oni.measures,self.chart.courses[0].measures)
        self.assertGreater(result.report["midi_routing"]["retained_source_anchors"],0)
        self.assertEqual(self.chart.model_dump(),before)
        self.assertEqual(self.ov.model_dump(),original_ov)
        self.assertEqual(list(self.folder.iterdir()),[])
        with self.assertRaisesRegex(ValueError,"stale"):session.accept(result)
        session.result=result;session.accept(result)
        self.assertTrue(session.pending)
        self.assertIs(session.chart,result.candidate)
        self.assertIsNone(session.result)
        session.discard()
        self.assertIs(session.chart,self.chart)
        self.assertFalse(session.pending)

    def test_changed_workspace_rejected(self):
        (self.folder/"alignment.json").write_text("changed")
        with self.assertRaisesRegex(ValueError,"changed on disk"):
            build_preview(self.context,self.chart,self.ov,self.settings,"oni",CourseTuning())

    def test_loading_uses_selected_workspace_and_refuses_unmatched_grid(self):
        (self.folder/"analysis.json").write_text(self.analysis.model_dump_json())
        (self.folder/"overrides.json").write_text(self.ov.model_dump_json())
        (self.folder/"synthetic.tja").write_text("fixture")
        data=SourceData(self.folder/"input.mid",DIGEST,1,(),"Aligned audio time",8,(),self.ov)
        with patch("taikolab.ui.native.preview_model.load_config",return_value=self.cfg), patch(
            "taikolab.ui.native.preview_model.load_published_chart",return_value=(self.chart,"snapshot")
        ) as loader:
            context=load_workspace_context(data)
            self.assertEqual(context.cfg.song_dir("synthetic"),self.folder)
            self.assertEqual(loader.call_args.args[0],self.folder/"synthetic.tja")
            loader.return_value=(self.chart,"legacy_tja_grid")
            with self.assertRaisesRegex(ValueError,"could not be matched"):load_workspace_context(data)
