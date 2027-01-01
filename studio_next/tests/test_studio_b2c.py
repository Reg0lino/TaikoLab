"""Builder adapter payload must validate and execute in the real arranger."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest
import test_studio_b2a as fixtures
from taikolab.source_arrangement import SourceArrangementSettings, preflight_new_song

ROOT=Path(__file__).resolve().parents[1]
STATIC=ROOT/"src/taikolab/ui/static"

class BuilderSourceTests(unittest.TestCase):
    def test_actual_js_payload_validates_and_builds(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        payload=json.loads(subprocess.check_output([node,str(ROOT/"tests/verify_studio_source.cjs"),"--json"],text=True))
        settings=SourceArrangementSettings.model_validate(payload)
        c=fixtures.StudioB2Tests();c.setUp()
        preflight_new_song(settings,{**c.data,"midi_type":1})
        c.ov.source_arrangement=settings
        result=c.build(None)
        report=result.build_report["midi_routing"]
        self.assertEqual(report["mode"],"scoped_source_intent_v1")
        self.assertEqual(report["tracks"]["t2:ch2"]["weighted"],0)
        self.assertEqual(report["source_intent"]["expression_by_bar"][0]["development_strength"],75)
        self.assertEqual([m.start_sec for m in result.measures],[s.start_sec for s in c.slots])
    def test_builder_contract_and_original_renderer(self):
        html=(STATIC/"wizard.html").read_text(encoding="utf-8")
        js=(STATIC/"wizard.js").read_text(encoding="utf-8")
        for key in ("studioSourceEngine","studioSourceFidelity","studioSourceLead","studioSourcePrimary","studioSourceEffective","studioPatternEffective","midiRoutingDevelopment"):
            self.assertEqual(html.count('id="'+key+'"'),1,key)
        self.assertLess(html.index("studio-source.js?v="),html.index("wizard.js?v=studio-b2c"))
        self.assertIn("source_arrangement: sourceArrangement",js)
        self.assertIn("delete chartControls.studio_source_options",js)
        self.assertIn("delete controls.studio_source_options",js)
        self.assertIn("Source-guided locked rebuild is not connected",js)
        # The actual Customizer renderer is kept byte-for-byte from the old app.
        self.assertEqual((STATIC/"app.js").read_bytes(),(ROOT.parent/"src/taikolab/ui/static/app.js").read_bytes())

if __name__=="__main__":unittest.main()
