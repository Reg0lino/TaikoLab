"""Timing-only operations never invoke the note generator or write project files."""
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from test_sprint_b_chart_rebuild import TestLockedChartRebuild as _Fixture


class TestTimingGrid(unittest.TestCase):
    setUp = _Fixture.setUp
    setup_song = _Fixture.setup_song

    def test_derive_grid_without_arranger_or_writes(self):
        self.setup_song(False)
        self.ov.barline_times = []
        url = f"/api/songs/{self.key}/grid/derive-timing"
        analysis = self.analysis_path.read_bytes()
        with patch("taikolab.ui.server.arrange_song", side_effect=AssertionError("must not arrange")), \
             patch("taikolab.arranger.difficulty.build_course", side_effect=AssertionError("must not build notes")):
            result = self.client.post(url,json={"overrides":self.ov.model_dump(),"measure_count":4})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["barline_times"],[0,2,4,6,8])
            self.assertEqual(result.json()["meters"],[[4,4]]*4)
            bad = self.client.post(url,json={"overrides":self.ov.model_dump(),"measure_count":3})
            self.assertEqual(bad.status_code,422,bad.text)
            self.ov.trim_end_sec = 4
            trimmed = self.client.post(url,json={"overrides":self.ov.model_dump(),"measure_count":2})
            self.assertEqual(trimmed.status_code,200,trimmed.text)
            self.assertEqual(trimmed.json()["barline_times"],[0,2,4])
            # A different nearest cutoff index must not silently remap old notes.
            bad_trim = self.client.post(url,json={"overrides":self.ov.model_dump(),"measure_count":3})
            self.assertEqual(bad_trim.status_code,422,bad_trim.text)
        self.assertEqual(self.analysis_path.read_bytes(),analysis)
        self.assertEqual(self.tja.read_text(),"unchanged")
        self.assertFalse((self.folder/"overrides.json").exists())

    def test_frontend_timing_transactions(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node is optional")
        root = Path(__file__).resolve().parents[1]
        subprocess.run([node,"tests/verify_sprint_b3_timing.cjs"],cwd=root,check=True)

    def test_frontend_routes_do_not_rearrange(self):
        root = Path(__file__).resolve().parents[1]
        js = (root/"src/taikolab/ui/static/app.js").read_text(encoding="utf-8")
        drag = js.split("if (drag.kind === \"barline\")",1)[1].split("const point = pointFromPointer",1)[0]
        self.assertIn("applyTimingBarlines(preview",drag)
        self.assertNotIn("rebuildChart(false)",drag)
        timing = js.split("// TIMING-ONLY GRID:",1)[1].split("function computeFlattenedEvents(",1)[0]
        self.assertNotIn("rebuildChart(",timing)
        self.assertIn("derive-timing",timing)


del _Fixture
