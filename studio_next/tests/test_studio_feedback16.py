import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import shutil
import subprocess

from taikolab.config import load_config
from taikolab.exporters.tja_writer import (
    box_metadata, ensure_export_box, export_to_opentaiko, game_tja_paths,
    resolve_opentaiko_box_dir, simulator_storage_parent,
)
from taikolab.song_setup import normalize_songs_directory

ROOT=Path(__file__).resolve().parents[1]


class ExportDestinationTests(unittest.TestCase):
    def test_direct_folder_and_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            songs=root/"Songs"
            box=songs/"Custom test"
            box.mkdir(parents=True)
            source=root/"synthetic.tja"
            source.write_text("TITLE:Test\nBPM:120\nWAVE:test.wav\nOFFSET:0\nCOURSE:Oni\n#START\n1000,\n#END\n")
            self.assertEqual(resolve_opentaiko_box_dir(str(box)),box)
            self.assertEqual(normalize_songs_directory(box),box.resolve())
            dest=export_to_opentaiko(source,None,str(box),startup_preroll_sec=0)
            self.assertEqual(dest,box/"synthetic"/"synthetic.tja")
            self.assertEqual(game_tja_paths(str(box),"synthetic"),[dest])
            self.assertEqual(box_metadata(box)["title"],"Custom test")
            self.assertFalse((box/"00 _TaikoLab AutoCharts").exists())
            self.assertEqual(simulator_storage_parent(box),root)
            root_export=export_to_opentaiko(source,None,str(songs),startup_preroll_sec=0)
            self.assertEqual(root_export,songs/"synthetic"/"synthetic.tja")
            self.assertFalse((songs/"box.def").exists())
            ensure_export_box(songs,title="Never write this",subtitle="No")
            self.assertFalse((songs/"box.def").exists())

    def test_box_metadata_preserves_existing_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            box=Path(tmp)/"Custom"
            box.mkdir()
            path=box/"box.def"
            original="#TITLE:Existing\n#GENRE:Rock\n#BOXCOLOR:#123456\n#BOXEXPLANATION1:Old\n#BOXEXPLANATION3:Remove me\n".encode()
            path.write_bytes(original)
            ensure_export_box(box)
            self.assertEqual(path.read_bytes(),original)
            ensure_export_box(box,title="New title",subtitle="Line one\nLine two")
            self.assertEqual(box_metadata(box),{"enabled":True,"title":"New title","subtitle":"Line one\nLine two"})
            self.assertIn("#BOXCOLOR:#123456",path.read_text(encoding="utf-8"))
            self.assertIn("#GENRE:Rock",path.read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                ensure_export_box(box,title="Invalid\n#GENRE:Injected")
            self.assertNotIn("Remove me",path.read_text(encoding="utf-8"))

    def test_destination_preference_and_api(self):
        from fastapi.testclient import TestClient
        from taikolab.ui.server import create_app
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"pyproject.toml").touch()
            shutil.copytree(ROOT/"configs",root/"configs",ignore=shutil.ignore_patterns("wizard_settings.json"))
            songs=root/"Songs"; songs.mkdir()
            box=songs/"Named box"
            def config(): return load_config(root_dir=root)
            with patch("taikolab.ui.server.load_config",side_effect=config):
                client=TestClient(create_app())
                self.assertEqual(config().settings.opentaiko_songs_dir,str(root/"exports"/"Songs"))
                result=client.post("/api/wizard/settings",json={"songs_dir":str(box)})
                self.assertEqual(result.status_code,200,result.text)
                self.assertTrue(result.json()["export_destination_saved"])
                self.assertTrue(box.is_dir())
                self.assertEqual(config().settings.opentaiko_songs_dir,str(box.resolve()))
                result=client.post("/api/wizard/settings",json={"songs_dir":str(box),"save_box":True,"box_title":"Studio Tests","box_subtitle":"Experimental"})
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(box_metadata(box)["title"],"Studio Tests")
                self.assertFalse(client.post("/api/wizard/settings",json={"export_settings_open":False}).json()["export_settings_open"])
                self.assertEqual(client.post("/api/wizard/settings",json={"songs_dir":"relative"}).status_code,422)
                self.assertEqual(config().settings.opentaiko_songs_dir,str(box.resolve()))
                result=client.post("/api/wizard/settings",json={"songs_dir":str(songs)})
                self.assertFalse(result.json()["box_metadata"]["enabled"])
                self.assertFalse((songs/"box.def").exists())


class GridInputTests(unittest.TestCase):
    def test_grid_targets_and_closest_line(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        app=(ROOT/"src/taikolab/ui/static/app.js").read_text(encoding="utf-8")
        begin=app.index("function findBarlineAt(")
        end=app.index("function pinHighwayBar(",begin)
        script=app[begin:end]+r'''
const assert=require("node:assert/strict");
const BARLINE_HIT_PX=7;
const state={activeTool:"don",barlineScreenItems:[{x:100,barIdx:1},{x:106,barIdx:2}]};
assert.equal(gridBarlineAt(105,20,300,null,null).barIdx,2);
assert.equal(gridBarlineAt(105,180,300,null,null).barIdx,2);
assert.equal(gridBarlineAt(105,108,300,null,null),null);
assert.equal(gridBarlineAt(105,20,300,{key:"note"},null),null);
assert.equal(gridBarlineAt(105,180,300,null,{startKey:"roll"}),null);
state.activeTool="ka";
assert.equal(gridBarlineAt(105,20,300,null,null).barIdx,2);
state.activeTool="grid";
assert.equal(gridBarlineAt(105,108,300,null,null).barIdx,2);
'''
        subprocess.run([node,"-e",script],check=True)

