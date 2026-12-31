"""The accepted editor lane is isolated from unapplied slider interactions."""
from pathlib import Path
import shutil
import re
import subprocess
import unittest

from fastapi.testclient import TestClient
from taikolab.ui.server import create_app


class TestPreviewGuard(unittest.TestCase):
    def test_console_cache_version(self):
        root = Path(__file__).resolve().parents[1]
        html = (root/"src/taikolab/ui/static/index.html").read_text(encoding="utf-8")
        script = re.search(r'app\.js\?v=[^"\s]+', html)
        self.assertIsNotNone(script)
        self.assertIn('id="chkChartBuilderLive" autocomplete="off"',html)
        with TestClient(create_app()) as client:
            for url in ("/console","/editor","/?console=1"):
                response=client.get(url)
                self.assertEqual(response.status_code,200)
                self.assertIn("no-store",response.headers["cache-control"])
                self.assertIn(script.group(),response.text)

    def test_builder_actions_are_above_all_slider_groups(self):
        root = Path(__file__).resolve().parents[1]
        html = (root/"src/taikolab/ui/static/index.html").read_text(encoding="utf-8")
        card = html.split('id="chartControlsCard"', 1)[1].split("</section>", 1)[0]
        self.assertLess(card.index('class="chart-builder-actions"'), card.index("<details"))
        for control in ("chartBuilderLiveScope", "btnExpandChartGroups", "btnCollapseChartGroups",
                        "chkChartBuilderLive", "btnPreviewChartBuilder", "btnDiscardChartBuilder",
                        "btnRebuildWholeChart"):
            self.assertEqual(card.count(f'id="{control}"'), 1)
            self.assertLess(card.index(f'id="{control}"'), card.index("<details"))

    @unittest.skipUnless(shutil.which("node"),"Node is optional")
    def test_actual_slider_events(self):
        root = Path(__file__).resolve().parents[1]
        subprocess.run([shutil.which("node"),"tests/verify_sprint_b3_preview_guard.cjs"],cwd=root,check=True)
