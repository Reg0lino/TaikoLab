from pathlib import Path
from html.parser import HTMLParser
import shutil
import subprocess
import unittest

STATIC=Path(__file__).resolve().parents[1]/"src/taikolab/ui/static"

class Feedback12(unittest.TestCase):
    def test_sidebar_controls_moved_not_duplicated(self):
        html=(STATIC/"index.html").read_text(encoding="utf-8")
        for id in ("trimCutoffSelect","btnApplyTailTrim","timingReviewPanel","alignmentAnchorPanel","editGrid"):
            self.assertEqual(html.count('id="'+id+'"'),1)
        tail=html.split('data-side-page="tail"',1)[1].split("</section>",1)[0]
        alignment=html.split('data-side-page="alignment"',1)[1].split("</section>",1)[0]
        self.assertIn('id="btnApplyTailTrim"',tail)
        self.assertIn('id="timingReviewPanel"',alignment)
        self.assertIn('id="alignmentAnchorPanel"',alignment)
        self.assertIn('class="selection-grid-label"',html)
        self.assertEqual(html.count('data-diagnostics-filter-button='),8)
        self.assertEqual(html.count('<select data-diagnostics-filter '),1)
        builder=(STATIC/"wizard.html").read_text(encoding="utf-8")
        self.assertEqual(builder.count('data-diagnostics-filter-button='),8)

    def test_readable_diagnostics(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        js=(STATIC/"diagnostics.js").read_text(encoding="utf-8")
        fn=js[js.index("function readableMessage("):js.index("function classify(")]
        subprocess.run([node,"-e",fn+'''
const assert=require("node:assert/strict");
const raw='Report {"a":1,"b":[2,3]}';
assert.equal(readableMessage(raw),'Report\\n  a: 1\\n  b: [2,3]');
assert.equal(readableMessage("plain output"),"plain output");
assert.equal(readableMessage("invalid {not json}"),"invalid {not json}");
'''],check=True)
