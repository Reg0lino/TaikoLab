from pathlib import Path
import tempfile
import unittest
from test_editor_naming_safety import TestEditorFiles as _Fixture
from taikolab.exporters.tja_writer import capture_background, rebased_background, background_summary

class TestArchiveAndBackground(unittest.TestCase):
    setUp = _Fixture.setUp
    confirm = _Fixture.confirm

    def test_save_as_inherits_game_video_only(self):
        root = self.box.parent.parent
        video = root / "VideoLibrary" / "Generated_Reels" / "AFI_-_The_Leaving_Song_Part_II_SongVideo_20261216_163310_001.mp4"
        video.parent.mkdir(parents=True)
        video.write_bytes(b"video")
        game = self.box / self.key
        game.mkdir(parents=True)
        source = game / (self.key + ".tja")
        ref = "../../../VideoLibrary/Generated_Reels/" + video.name
        source.write_text("TITLE:Old\nBGMOVIE:" + ref + "\nMOVIEOFFSET:1.25\nCOURSE:Oni\n", encoding="utf-8")
        from taikolab.exporters.tja_writer import write_tja_file
        write_tja_file(self.chart, self.folder / (self.key + ".tja"))
        url = "/api/songs/" + self.key
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.text)
        got = response.json()["analysis_summary"]["background"]
        self.assertEqual(got["assets"][0]["reference"], ref)
        self.assertTrue(got["assets"][0]["exists"])
        for export in (True, False):
            r = self.client.post(url + "/save-as", json={"new_title":"BG v2", "overrides":self.ov.model_dump(),
                "chart_snapshot":self.chart.model_dump(), "export_to_sim":export})
            self.assertEqual(r.status_code, 200, r.text)
            data = r.json()
            if not export:
                data = self.confirm("POST", "/api/songs/"+data["song_id"]+"/export-editor", json={"overrides":data["overrides"],"chart_snapshot":data["chart"]})
            target = Path(data["exported_path"])
            self.assertIn("BGMOVIE:" + ref, target.read_text(encoding="utf-8"))
            self.assertIn("MOVIEOFFSET:1.25", target.read_text(encoding="utf-8"))
            self.assertEqual(background_summary(target)["assets"][0]["resolved"], str(video.resolve()))
        self.assertTrue(video.exists())
        self.assertIn("TITLE:Old", source.read_text())

    def test_all_archives_linked_draft_and_game_and_workspace(self):
        project = self.client.post("/api/projects/save",json=self.draft).json()
        game = self.box/self.key
        game.mkdir(parents=True)
        file = game/(self.key+".tja")
        file.write_text("TITLE:Test")
        video = self.box.parent/"outside.mp4"; video.touch()
        url="/api/songs/"+self.key
        review=self.client.delete(url,params={"scope":"all"})
        self.assertEqual(review.status_code,409,review.text)
        self.assertTrue(file.exists())
        self.assertTrue(self.folder.exists())
        self.assertIn(project["path"],review.json()["detail"]["paths"])
        done=self.client.delete(url,params={"scope":"all","confirmation":review.json()["detail"]["token"]})
        self.assertEqual(done.status_code,200,done.text)
        result=done.json()
        self.assertFalse(self.folder.exists()); self.assertFalse(game.exists())
        self.assertFalse(Path(project["path"]).exists())
        self.assertTrue(Path(result["workspace_backup"]).is_dir())
        self.assertTrue(Path(result["simulator_backup"]).is_dir())
        self.assertTrue(all(Path(p).exists() for p in result["draft_backups"]))
        self.assertTrue(video.exists())

    def test_legacy_target_is_preserved_instead_of_creating_duplicate(self):
        folder=self.box.parent/self.key; folder.mkdir(parents=True)
        file=folder/"custom filename.tja"
        file.write_text("TITLE:Old\nBGMOVIE:../../VideoLibrary/long file.mp4\n",encoding="utf-8")
        data=self.confirm("POST","/api/songs/"+self.key+"/export-editor",json={"overrides":self.ov.model_dump(),"chart_snapshot":self.chart.model_dump()})
        self.assertEqual(Path(data["exported_path"]),file)
        self.assertIn("BGMOVIE:../../VideoLibrary/long file.mp4",file.read_text(encoding="utf-8"))
        self.assertFalse((self.box/self.key).exists())

    def test_imported_archive_only_moves_tja(self):
        game=self.box/"imported"; game.mkdir(parents=True)
        chart=game/"opened.tja"; chart.write_text("TITLE:Test\nBPM:120\nWAVE:song.wav\nCOURSE:Oni\nLEVEL:5\n#START\n1000,\n#END\n")
        asset=game/"song.wav"; asset.write_bytes(b"audio")
        other=game/"other.tja"; other.write_text("TITLE:Other")
        opened=self.client.post("/api/import-tja",json={"path":str(chart)})
        self.assertEqual(opened.status_code,200,opened.text)
        url="/api/imported/"+opened.json()["import_id"]+"/archive"
        done=self.confirm("DELETE",url)
        self.assertFalse(chart.exists())
        self.assertTrue(asset.exists()); self.assertTrue(other.exists())
        self.assertTrue(list(Path(done["backup"]).rglob("opened.tja")))

    def test_rebase_different_directory_depth(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); old=root/"game"/"Songs"/"song.tja"; old.parent.mkdir(parents=True)
            video=root/"VideoLibrary"/"日本語 long.mp4"; video.parent.mkdir(); video.touch()
            old.write_text("BGMOVIE:../../VideoLibrary/"+video.name+"\n", encoding="utf-8")
            target=root/"game"/"Songs"/"box"/"song"/"song.tja"
            rows=rebased_background(capture_background(old),target).decode("utf-8")
            self.assertEqual(rows,"BGMOVIE:../../../../VideoLibrary/"+video.name+"\n")

del _Fixture
