from pathlib import Path
import re
import unittest
from test_editor_naming_safety import TestEditorFiles as _Fixture


class TestCustomizerA(unittest.TestCase):
    setUp = _Fixture.setUp

    def test_independent_archive_scopes(self):
        url = "/api/songs/" + self.key
        game = self.box / self.key
        game.mkdir(parents=True)
        file = game / (self.key + ".tja")
        file.write_text("TITLE:Test")
        for scope in ("workspace", "game"):
            review = self.client.delete(url, params={"scope":scope})
            self.assertEqual(review.status_code, 409)
            detail = review.json()["detail"]
            self.assertEqual(detail["paths"], [str(game if scope == "game" else self.folder)])
            if scope == "workspace":
                self.assertEqual(self.client.delete(url, params={"scope":"game","confirmation":detail["token"]}).status_code,409)
            res = self.client.delete(url, params={"scope":scope, "confirmation":detail["token"]})
            self.assertEqual(res.status_code,200,res.text)
            self.assertTrue(Path(res.json()["backup"]).is_dir())
            self.assertEqual(file.exists(), scope=="workspace")
            self.assertFalse(self.folder.exists())

    def test_game_only_with_linked_draft(self):
        self.client.post("/api/projects/save",json=self.draft)
        game = self.box/self.key
        game.mkdir(parents=True)
        (game/(self.key+".tja")).write_text("TITLE:Test")
        info = self.client.get("/api/editor/files/"+self.key).json()
        self.assertEqual(len(info["drafts"]),1)
        self.assertEqual(info["game"], [str(game)])
        url="/api/songs/"+self.key
        self.assertEqual(self.client.delete(url,params={"scope":"workspace"}).status_code,422)
        self.assertEqual(self.client.delete(url,params={"scope":"unknown"}).status_code,422)
        review=self.client.delete(url,params={"scope":"game"})
        self.assertEqual(review.status_code,409)
        self.assertTrue(game.exists())
        res=self.client.delete(url,params={"scope":"game","confirmation":review.json()["detail"]["token"]})
        self.assertEqual(res.status_code,200)
        self.assertTrue(self.folder.exists())
        self.assertFalse(game.exists())
        self.assertEqual(len(self.client.get("/api/projects").json()["projects"]),1)

    def test_dialog_and_controls(self):
        root=Path(__file__).resolve().parents[1]/"src/taikolab/ui/static"
        for name in ["app.js","wizard.js","editor-dialogs.js"]:
            self.assertIsNone(re.search(r"\b(alert|confirm|prompt)\s*\(", (root/name).read_text(encoding="utf-8")))
        html=(root/"index.html").read_text(encoding="utf-8")
        self.assertLess(html.index('id="matrixNameTitleInput"'),html.index('id="chartControlsCard"'))
        self.assertEqual(html.count('id="matrixNameTitleInput"'),1)
        js=(root/"app.js").read_text(encoding="utf-8")
        self.assertIn('"?scope=" + scope',js)
        self.assertIn('["oni","hard","normal","easy","ura"]',js)

del _Fixture
