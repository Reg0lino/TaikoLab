"""Transactional chart preview and waveform lifecycle regressions."""
from pathlib import Path
import re
import shutil
import subprocess
import unittest

from taikolab.schemas import SavedProject
from test_sprint_b_chart_rebuild import TestLockedChartRebuild as _Fixture


class TestPreviewTransaction(unittest.TestCase):
    setUp = _Fixture.setUp
    setup_song = _Fixture.setup_song

    def test_recovery_uses_accepted_settings_not_candidate(self):
        self.setup_song()
        before = self.ov.model_copy(deep=True)
        candidate = self.ov.model_copy(deep=True)
        candidate.groove_triple_density_by_course["oni"] = 0.9
        url = f"/api/songs/{self.key}/rebuild-locked"
        req = dict(overrides=candidate.model_dump(), chart_snapshot=self.chart.model_dump(),
                   difficulties=["oni"], recovery=False)
        preview = self.client.post(url, json=req)
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertIsNone(preview.json()["recovery_path"])
        self.assertFalse((self.folder.parent/"_backups").exists())
        req.update(recovery=True, recovery_overrides=before.model_dump())
        applied = self.client.post(url, json=req)
        self.assertEqual(applied.status_code, 200, applied.text)
        payload = applied.json()
        preview_chart, applied_chart = preview.json()["chart"], payload["chart"]
        for chart in (preview_chart, applied_chart):
            for course in chart["courses"]:
                (course.get("build_report") or {}).pop("built_at", None)
        self.assertEqual(preview_chart, applied_chart)
        self.assertEqual(payload["overrides"], candidate.model_dump())
        recovery = SavedProject.model_validate_json(Path(payload["recovery_path"]).read_text(encoding="utf-8"))
        self.assertEqual(recovery.overrides, before)
        self.assertEqual(recovery.chart_snapshot, self.chart)
        self.assertEqual(self.tja.read_text(), "unchanged")
        self.assertFalse((self.folder/"overrides.json").exists())

    def test_wrong_recovery_song_refused(self):
        self.setup_song()
        bad=self.ov.model_copy(update={"song_id":"unrelated"})
        r=self.client.post(f"/api/songs/{self.key}/rebuild-locked",json={
            "overrides":self.ov.model_dump(),"chart_snapshot":self.chart.model_dump(),
            "recovery":True,"recovery_overrides":bad.model_dump()})
        self.assertEqual(r.status_code,422)
        self.assertFalse((self.folder.parent/"_backups").exists())

    def test_frontend_contract(self):
        static=Path(__file__).resolve().parents[1]/"src/taikolab/ui/static"
        js=(static/"app.js").read_text(encoding="utf-8")
        html=(static/"index.html").read_text(encoding="utf-8")
        self.assertNotRegex(html,r'id="chkChartBuilderLive"[^>]*checked')
        self.assertIn('function applyChartControlsToOverrides(ov)',js)
        self.assertIn('chartSnapshot: JSON.parse',js)
        self.assertIn('state.data.chart = JSON.parse(JSON.stringify(snapshot.chartSnapshot))',js)
        restore=js.split("async function restoreEditorSliderSession()",1)[1].split("let wavesurfer",1)[0]
        self.assertNotIn("rebuildChart(",restore)
        self.assertIn('["laneZoom","waveZoom"].includes(id)',restore)
        self.assertIn("!waveformRegionsReady || !hasWaveAudio()",js)
        self.assertIn("secs: secs.map(sec => [sec.start_sec, sec.end_sec, sec.label])",js)

    @unittest.skipUnless(shutil.which("node"),"Node.js not installed")
    def test_javascript_preview_and_regions(self):
        root=Path(__file__).resolve().parents[1]
        r=subprocess.run(["node",str(root/"tests/verify_sprint_b2_preview.cjs")],cwd=root,
                         text=True,capture_output=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)


del _Fixture
