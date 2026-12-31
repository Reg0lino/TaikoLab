"""Regression checks for editor identity, guarded writes, and reversible removal."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

from fastapi.testclient import TestClient
from taikolab.ui import server
from taikolab.schemas import ChartDifficulty, ChartMeasure, SongAnalysis, SongOverrides, TaikoChart


class TestEditorFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.cfg = server.load_config("punk_gallop")
        self.cfg.root_dir = root
        self.cfg.settings.workspace_dir = "workspace"
        self.cfg.settings.opentaiko_songs_dir = str(root / "Songs")
        self.box = server.resolve_opentaiko_box_dir(str(root / "Songs"))
        self.key = "kate-bush-running-up-that-hill-auto"
        self.folder = self.cfg.song_dir(self.key)
        self.folder.mkdir(parents=True)
        self.title = "Running Up That Hill (A Deal With God)"
        audio = self.folder / "audio.wav"
        with wave.open(str(audio), "wb") as out:
            out.setparams((1, 2, 8000, 0, "NONE", ""))
            out.writeframes(bytes(64000))
        analysis = SongAnalysis(song_id=self.key, title=self.title, artist="Kate Bush",
                                audio_path=audio.name, duration_sec=4, energy_curve=[{"time_sec":0.0}])
        (self.folder / "analysis.json").write_text(analysis.model_dump_json(), encoding="utf-8")
        self.chart = TaikoChart(title=self.title, subtitle="Kate Bush", base_bpm=120,
            wave_filename=audio.name, courses=[ChartDifficulty(difficulty="hard", measures=[
                ChartMeasure(measure_idx=0, start_sec=0, end_sec=2, bpm=120, notes=[1]+[0]*15)
            ])])
        self.ov = SongOverrides(song_id=self.key, title=self.title, artist="Kate Bush")
        for obj in (patch.object(server, "load_config", lambda *a, **kw: self.cfg.model_copy(deep=True)),
                    patch.object(server, "arrange_song", lambda *a, **kw: self.chart.model_copy(deep=True))):
            obj.start()
            self.addCleanup(obj.stop)
        self.client = TestClient(server.create_app())
        self.addCleanup(self.client.close)
        self.draft = dict(project_name="kate-bush-experimental-v2", mode="song", song_id=self.key,
                          overrides=self.ov.model_dump(), chart_snapshot=self.chart.model_dump())

    def confirm(self, method, url, **kwargs):
        res = self.client.request(method, url, **kwargs)
        self.assertEqual(res.status_code, 409, res.text)
        token = res.json()["detail"]["token"]
        res = self.client.request(method, url, params={"confirmation": token}, **kwargs)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_draft_identity_and_reversible_delete(self):
        res = self.client.post("/api/projects/save", json=self.draft)
        self.assertEqual(res.status_code, 200, res.text)
        slug = res.json()["project_id"]
        self.confirm("POST", "/api/projects/save", json=self.draft)
        project = self.client.post(f"/api/projects/{slug}/open").json()["project"]
        self.assertEqual(project["song_id"], self.key)
        self.assertEqual(project["chart_snapshot"]["title"], self.title)
        self.assertEqual(self.client.delete("/api/songs/"+self.key).status_code, 422)
        info = self.confirm("DELETE", "/api/projects/"+slug)
        self.assertTrue(list(Path(info["backup"]).rglob("*.taikolab.json")))
        self.assertTrue(self.folder.is_dir())
        self.assertEqual(self.client.delete("/api/projects/"+slug).status_code, 404)

    def test_save_as_keeps_metadata_separate(self):
        for tag in ["", "v2", "My MIX 日本"]:
            title = (self.title + " " + tag).strip()
            self.ov.editor_append_tag = tag
            res = self.client.post(f"/api/songs/{self.key}/save-as", json={
                "new_title": title, "overrides": self.ov.model_dump(),
                "chart_snapshot": self.chart.model_dump()})
            self.assertEqual(res.status_code, 200, res.text)
            data = res.json()
            self.assertNotEqual(data["song_id"], self.key)
            path = Path(data["exported_path"])
            rows = path.read_text(encoding="utf-8-sig").splitlines()
            self.assertIn("TITLE:" + title, rows)
            self.assertIn("SUBTITLE:--Kate Bush", rows)
            self.assertEqual(data["overrides"]["song_id"], data["song_id"])
            self.assertEqual(data["overrides"]["editor_append_tag"], tag)
            self.assertTrue(self.folder.is_dir())
            self.confirm("DELETE", "/api/songs/"+data["song_id"])
            self.assertFalse(path.exists())
            self.assertTrue(self.folder.is_dir())

    def test_overwrite_and_preview(self):
        tja = self.folder / (self.key+".tja")
        from taikolab.exporters.tja_writer import write_tja_file
        write_tja_file(self.chart, tja)
        original = tja.read_bytes()
        url = "/api/songs/"+self.key
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url+"/arrange?preview_only=true", json=self.ov.model_dump()).status_code, 200)
        self.assertEqual(tja.read_bytes(), original)
        self.assertFalse((self.folder/"overrides.json").exists())
        payload = dict(overrides=self.ov.model_dump(), chart_snapshot=self.chart.model_dump())
        path = Path(self.confirm("POST", url+"/export-editor", json=payload)["exported_path"])
        self.assertEqual(Path(str(tja)+".bak").read_bytes(), original)
        pending = self.client.post(url+"/export-editor", json=payload)
        self.assertEqual(pending.status_code, 409)
        token = pending.json()["detail"]["token"]
        path.write_text("changed meanwhile", encoding="utf-8")
        self.assertEqual(self.client.post(url+"/export-editor?confirmation="+token, json=payload).status_code, 409)
        self.assertEqual(path.read_text(), "changed meanwhile")
        self.confirm("POST", url+"/export-editor", json=payload)
        self.assertEqual(Path(str(path)+".bak").read_text(), "changed meanwhile")
        self.assertTrue(Path(str(tja)+".bak.001").exists())
        self.assertTrue(list(path.parent.glob("*.wav.bak")))

    def test_unlinked_export_and_ambiguous_folder(self):
        path = self.box / "solo" / "solo.tja"
        path.parent.mkdir(parents=True)
        path.write_text("TITLE:Test")
        self.assertIn("solo", self.client.get("/api/editor/unlinked-exports").json()["ids"])
        other = path.parent/"other.tja"
        other.touch()
        self.assertEqual(self.client.delete("/api/songs/solo").status_code, 422)
        self.assertTrue(path.exists())
        other.unlink()
        self.confirm("DELETE", "/api/songs/solo")
        self.assertFalse(path.exists())
        self.assertTrue(self.folder.exists())

    def test_imported_editor_confirms_before_replacing(self):
        path = self.folder / "custom.tja"
        original = ("TITLE:Original\nSUBTITLE:--Kate Bush\nBPM:120\nWAVE:audio.wav\n"
                    "COURSE:Hard\nLEVEL:5\n#START\n1000,\n#END\n")
        path.write_text(original, encoding="utf-8")
        self.cfg.settings.opentaiko_songs_dir = ""
        opened = self.client.post("/api/import-tja", json={"path": str(path)})
        key = opened.json()["import_id"]
        url = "/api/imported/" + key + "/export"
        body = SongOverrides(song_id=key).model_dump()
        res = self.client.post(url, json=body, params={"review":True})
        self.assertEqual(res.status_code, 409, res.text)
        self.assertEqual(path.read_text(), original)
        res = self.client.post(url, json=body, params={"review":True, "confirmation":res.json()["detail"]["token"]})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(Path(str(path)+".bak").read_text(), original)
        self.assertIn("TITLE:Original", path.read_text(encoding="utf-8-sig"))

    def test_stale_draft_cannot_delete_base(self):
        self.client.post("/api/projects/save", json=self.draft)
        res = self.client.delete("/api/projects/absent")
        self.assertEqual(res.status_code, 404)
        self.assertTrue(self.folder.exists())
        self.assertEqual(self.client.delete("/api/songs/saved_projects").status_code, 422)
        self.assertEqual(len(self.client.get("/api/projects").json()["projects"]), 1)

    def test_open_requires_published_chart_and_draft_preview_does_not_publish(self):
        url = "/api/songs/" + self.key
        target = self.folder / (self.key + ".tja")
        r = self.client.post(url + "/arrange?preview_only=true", json=self.ov.model_dump())
        self.assertEqual(r.status_code, 200)
        self.assertFalse(target.exists())
        self.assertEqual(self.client.get(url).status_code, 409)
        self.assertFalse(target.exists())
        self.assertEqual(self.client.post(url + "/arrange", json=self.ov.model_dump()).status_code, 200)
        self.assertIn("TITLE:" + self.title, target.read_text(encoding="utf-8"))
        edited = target.read_bytes() + b"\n// custom edits\n"
        target.write_bytes(edited)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(target.read_bytes(), edited)

    def test_two_matching_simulator_folders_stop_deletion(self):
        for root in [self.box, self.box.parent]:
            folder = root / self.key
            folder.mkdir(parents=True)
            (folder / (self.key + ".tja")).touch()
        self.assertEqual(self.client.delete("/api/songs/" + self.key).status_code, 422)
        for folder in [self.folder, self.box / self.key, self.box.parent / self.key]:
            self.assertTrue(folder.exists())
