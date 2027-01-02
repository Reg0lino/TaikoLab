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
        self.assertIn("changes.source_arrangement=sourceArrangement",js)
        # Only arrangement handlers may differ; compare all other Customizer code.
        actual=(STATIC/"app.js").read_text(encoding="utf-8")
        handoff='    }else if(key==="source_arrangement"){\n      // Source intent is an atomic staged value, not a per-field merge.\n      draft.overrides.source_arrangement=structuredClone(value);\n'
        self.assertEqual(actual.count(handoff),1)
        original=(ROOT.parent/"src/taikolab/ui/static/app.js").read_text(encoding="utf-8")
        def non_arrangement_code(code):
            import re
            code=re.sub(r"\n/\* STUDIO_COLOR_CONTROLS_BEGIN \*/.*?/\* STUDIO_COLOR_CONTROLS_END \*/", "", code, flags=re.S)
            for start,end in [
                ("function midiDevelopmentControls(", "let sectionMidiDraft="),
                ("function populateInspector()", "function applySectionHighwaySpeedOnly()"),
                ("let sectionMidiDraft=", "function newSectionMidiDraft()"),
                ("function paintSectionMidiRouting()", "bindMidiDevelopment(\"secMidi\""),
                ("async function refreshSliderProfiles()", 'document.getElementById("btnDeleteSliderProfile").addEventListener('),
            ]:
                i=code.index(start);j=code.index(end,i)
                code=code[:i]+code[j:]
            code=re.sub(r'for\(const \[id,label\] of \[\["secStreamDensity".*?\n', "", code)
            return code.replace(handoff,"").replace(
                "if(draft.routingChanged&&draft.overrides.midi_routing&&!draft.overrides.source_arrangement){",
                "if(draft.routingChanged&&draft.overrides.midi_routing){").replace(
                "  if(document.getElementById(id)?.dataset.studioSourceDisabled)return;\n","")
        self.assertEqual(non_arrangement_code(actual),non_arrangement_code(original))

if __name__=="__main__":unittest.main()
