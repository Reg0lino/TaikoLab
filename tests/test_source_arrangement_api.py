"""A7 HTTP draft/preview/apply transactions, no user workspace writes."""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from taikolab.ui.server import create_app
from taikolab.schemas import SongOverrides,TaikoChart,ChartDifficulty,ChartMeasure
from taikolab.source_intent import MidiSelection
from taikolab.arranger.rhythm_print import RhythmPrintRequest
from test_sprint15h_section_routing import fixture,route,BASS,DIGEST


class SourceArrangementApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cfg,self.slots,self.analysis,self.data=fixture()
        self.cfg.root_dir=Path(self.temp.name)
        self.folder=self.cfg.song_dir("synthetic")
        self.folder.mkdir(parents=True)
        (self.folder/"analysis.json").write_text(self.analysis.model_dump_json(),encoding="utf8")
        self.ov=SongOverrides(song_id="synthetic",midi_routing=route(BASS))
        self.chart=TaikoChart(title="Test",wave_filename="audio.wav",base_bpm=120,courses=[
            ChartDifficulty(difficulty="oni",measures=[ChartMeasure(measure_idx=i,start_sec=i*2,end_sec=(i+1)*2,
                bpm=120,notes=[0]*16) for i in range(4)])])
        self.client=TestClient(create_app())
        for target,value in (("taikolab.ui.server.load_config",self.cfg),
                             ("taikolab.arranger.rhythm_print.references",self.data),
                             ("taikolab.arranger.midi_routing.references",self.data)):
            p=patch(target,return_value=value);p.start();self.addCleanup(p.stop)
        self.prefix="/api/songs/synthetic"

    def body(self):
        return {"overrides":self.ov.model_dump(mode="json"),"chart_snapshot":self.chart.model_dump(mode="json"),
                "request":RhythmPrintRequest(difficulty="oni",midi=MidiSelection(sha256=DIGEST,track_ids=(BASS,)),
                    start_sec=0,end_sec=2).model_dump(mode="json")}

    def test_preview_apply_stale_no_workspace_writes(self):
        body=self.body()
        preview=self.client.post(self.prefix+"/rhythm-print/preview",json=body)
        self.assertEqual(preview.status_code,200,preview.text)
        token=preview.json()["preview_token"]
        response=self.client.post(self.prefix+"/rhythm-print/apply",json={**body,"preview_token":token})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["report"]["inserted"],1)
        self.assertEqual(response.json()["overrides"]["note_edits"],{"oni:0:p5/8":1})
        body["chart_snapshot"]["courses"][0]["measures"][1]["notes"][0]=1
        stale=self.client.post(self.prefix+"/rhythm-print/apply",json={**body,"preview_token":token})
        self.assertEqual(stale.status_code,422)
        self.assertIn("stale",stale.json()["detail"])
        self.assertEqual([p.name for p in self.folder.iterdir()],["analysis.json"])

    def test_migration_draft_and_workspace_identity(self):
        response=self.client.post(self.prefix+"/source-arrangement/migration-draft",
                                  json={"overrides":self.ov.model_dump(mode="json")})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["source_arrangement"]["song"]["authorization"]["midi"]["track_ids"],[BASS])
        self.assertIsNone(self.ov.source_arrangement)
        body=self.body();body["overrides"]["song_id"]="different"
        self.assertEqual(self.client.post(self.prefix+"/rhythm-print/preview",json=body).status_code,422)
