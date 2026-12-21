"""Pin route regression: source path, refused topology and explicit legacy path."""
from hashlib import sha256
import unittest
from unittest.mock import patch

from taikolab.schemas import BeatEvent, SongAnalysis, TempoRegion
from test_alignment_source_pins import fixture
from test_editor_naming_safety import TestEditorFiles as _Fixture


class SourcePinsApiTests(unittest.TestCase):
    setUp = _Fixture.setUp

    def test_bound_artifact_routes_and_no_disk_writes(self):
        analysis = SongAnalysis(
            song_id=self.key,title=self.title,audio_path="audio.wav",duration_sec=6,
            alignment_id="case", beats=[BeatEvent(time_sec=i*0.5,is_downbeat=i%4==0)
                                       for i in range(12)],
            tempo_regions=[TempoRegion(start_sec=0,end_sec=6,bpm=120)],
        )
        analysis_path=self.folder/"analysis.json"
        analysis_bytes=analysis.model_dump_json().encode()
        analysis_path.write_bytes(analysis_bytes)
        mix=(self.folder/"audio.wav").read_bytes()
        artifact=fixture().model_copy(update={
            "analysis_sha256":sha256(analysis_bytes).hexdigest(),
            "audio_sha256":sha256(mix).hexdigest(),
        })
        sidecar=self.folder/"alignment.json"
        sidecar_bytes=artifact.model_dump_json().encode()
        sidecar.write_bytes(sidecar_bytes)
        self.ov.barline_times=[0,2.4,4,6]
        payload=dict(barline_times=[0,2.4,4,6],start_bar=0,end_bar=2,
                     overrides=self.ov.model_dump(),meters=[[4,4]]*3)
        url=f"/api/songs/{self.key}/grid/sync-between-pins"
        with patch("taikolab.ingest.tab_sync.sync_source_barlines_between_pins",
                   return_value=[0,1.7,4,6]) as source, \
             patch("taikolab.ingest.tab_sync.sync_barlines_between_pins",
                   return_value=[0,2.4,4,6]) as legacy:
            result=self.client.post(url,json=payload)
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["alignment_mode"],"source")
            self.assertTrue(result.json()["changed"])
            templates=source.call_args.args[3]
            self.assertEqual([len(t.events) for t in templates],[2,6])
            legacy.assert_not_called()
            wrong=dict(payload,meters=[[4,4],[3,4],[4,4]])
            result=self.client.post(url,json=wrong)
            self.assertEqual(result.status_code,422,result.text)
            source.assert_called_once()
            legacy.assert_not_called()
            self.assertEqual(analysis_path.read_bytes(),analysis_bytes)
            self.assertEqual(sidecar.read_bytes(),sidecar_bytes)
            sidecar.unlink()
            result=self.client.post(url,json=payload)
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["alignment_mode"],"legacy")
            self.assertFalse(result.json()["changed"])
            legacy.assert_called_once()


del _Fixture
