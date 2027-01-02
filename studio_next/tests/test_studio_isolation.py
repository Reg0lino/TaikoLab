"""No songs or Windows GUI required."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from taikolab.ui.studio_isolation import copy_reference_workspace, list_reference_workspaces, isolated_tja
from taikolab.config import load_config

class StudioIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.reference = Path(self.temp.name)
        (self.reference/"configs").mkdir()
        (self.reference/"configs/default_settings.yaml").write_text("workspace_dir: workspace\n",encoding="utf-8")
        self.root = self.reference/"studio_next"
        (self.root/"workspace").mkdir(parents=True)
        self.source = self.reference/"workspace"/"synthetic"
        self.source.mkdir(parents=True)
        (self.source/"audio.wav").write_bytes(b"synthetic audio fixture")
        (self.source/"drums.wav").write_bytes(b"synthetic stem fixture")
        (self.source/"synthetic.tja").write_text("TITLE:Test\nBPM:120\nWAVE:audio.wav\nCOURSE:Oni\nLEVEL:4\n#START\n1000,\n#END\n",encoding="utf-8")
        analysis={"song_id":"synthetic","audio_path":"audio.wav","alignment_id":"capture","stems":{"drums":str(self.source/"drums.wav")}}
        raw=json.dumps(analysis).encode()
        (self.source/"analysis.json").write_bytes(raw)
        (self.source/"alignment.json").write_text(json.dumps({"alignment_id":"capture","analysis_sha256":hashlib.sha256(raw).hexdigest()}))
        (self.source/"overrides.json").write_text(json.dumps({"song_id":"synthetic","global_offset_ms":10}))
    def snapshot(self):
        return {p.name:p.read_bytes() for p in self.source.iterdir()}
    def test_copy_preserves_reference_and_timing(self):
        old=self.snapshot()
        self.assertEqual(list_reference_workspaces(self.root)[0]["copied"],False)
        self.assertTrue(copy_reference_workspace(self.root,"synthetic")["copied"])
        folder=self.root/"workspace/synthetic"
        self.assertEqual((folder/"synthetic.tja").read_bytes(),old["synthetic.tja"])
        self.assertEqual((folder/"overrides.json").read_bytes(),old["overrides.json"])
        self.assertEqual((folder/"audio.wav").read_bytes(),old["audio.wav"])
        a=json.loads((folder/"analysis.json").read_bytes())
        self.assertEqual(Path(a["stems"]["drums"]),folder/"drums.wav")
        self.assertEqual(json.loads((folder/"alignment.json").read_bytes())["analysis_sha256"],hashlib.sha256((folder/"analysis.json").read_bytes()).hexdigest())
        (folder/"synthetic.tja").write_text("edited")
        self.assertFalse(copy_reference_workspace(self.root,"synthetic")["copied"])
        self.assertEqual((folder/"synthetic.tja").read_text(),"edited")
        self.assertEqual(self.snapshot(),old)
    def test_invalid_workspace_rejected(self):
        for bad in ("../synthetic","..","_backups","foo\\bar"):
            with self.assertRaises(ValueError):copy_reference_workspace(self.root,bad)
    def test_tja_import_copy(self):
        old=self.snapshot()
        p=isolated_tja(self.source/"synthetic.tja",self.root)
        self.assertTrue(p.is_relative_to(self.root))
        self.assertEqual((p.parent/"audio.wav").read_bytes(),old["audio.wav"])
        p.write_text("edited")
        self.assertEqual(self.snapshot(),old)
    def test_fork_root_and_renderer_contract(self):
        cfg=load_config()
        root=cfg.root_dir
        self.assertEqual(Path(cfg.settings.workspace_dir),root/"workspace")
        from unittest.mock import patch
        with patch("taikolab.config.load_wizard_preferences", return_value={}):
            self.assertEqual(Path(load_config().settings.opentaiko_songs_dir),root/"exports/Songs")
        static=root/"src/taikolab/ui/static"
        from test_studio_b2c import BuilderSourceTests
        BuilderSourceTests().test_builder_contract_and_original_renderer()
        html=(static/"index.html").read_text(encoding="utf-8")
        for id in ("laneZoom","waveZoom","taikoCanvas","laneContextMenu","hitVol","studioCopyWorkspace"):
            self.assertIn(f'id="{id}"',html)

if __name__=="__main__":unittest.main()
