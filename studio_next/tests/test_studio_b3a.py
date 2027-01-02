"""Locked source scan uses the workspace copy and verifies alignment identity."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from taikolab.ui.server import create_app

class StagedInventoryTests(unittest.TestCase):
    def test_staged_midi_alignment_identity(self):
        endpoint=next(r.endpoint for r in create_app().routes
                      if getattr(r,"path",None)=="/api/songs/{song_id}/staged-midi-inventory")
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);midi=folder/"input.mid";midi.touch()
            (folder/"analysis.json").write_text(json.dumps({"alignment_id":"aligned"}))
            sidecar={"alignment_id":"aligned","midi_sha256":"a"*64,"ticks_per_quarter":480}
            (folder/"alignment.json").write_text(json.dumps(sidecar))
            def scan(_path):
                return dict(sha256="a"*64,ticks_per_beat=480,warnings=[],tracks=[],note_count=0)
            with patch("taikolab.ui.server.load_config",return_value=SimpleNamespace(song_dir=lambda _:folder)),patch("taikolab.ingest.midi_tracks.scan_midi",side_effect=scan) as scanner:
                self.assertTrue(endpoint("test")["alignment_verified"])
                scanner.assert_called_with(midi)
                sidecar["midi_sha256"]="b"*64
                (folder/"alignment.json").write_text(json.dumps(sidecar))
                self.assertFalse(endpoint("test")["alignment_verified"])
