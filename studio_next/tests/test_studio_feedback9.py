import json
from pathlib import Path
import shutil
import subprocess
import unittest

from taikolab.schemas import SectionOverride, SectionDifficultyRule
from taikolab.source_intent import SourceIntentV1
from taikolab.source_intent_resolver import SourceIntentAdjustment

ROOT=Path(__file__).resolve().parents[1]
STATIC=ROOT/"src/taikolab/ui/static"

class Feedback9(unittest.TestCase):
    def test_profile_identity_roundtrip(self):
        section=SectionOverride(start_sec=0,end_sec=4,difficulty_rules={
            "oni":SectionDifficultyRule(profile_key="builtin:Studio Test - C - Bass Preserve",profile_modified=True)})
        restored=SectionOverride.model_validate_json(section.model_dump_json())
        self.assertEqual(restored.difficulty_rules["oni"].profile_key,section.difficulty_rules["oni"].profile_key)
        self.assertTrue(restored.difficulty_rules["oni"].profile_modified)
        self.assertIsNone(restored.profile_key)

    def test_profile_adjustments_preserve_authorization(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        sha="a"*64
        song={"authorization":{"roles":["drums","bass"],"midi":{"sha256":sha,"track_ids":["t0:ch9","t1:ch0"]}}}
        inv={"sha256":sha,"tracks":[{"id":"t0:ch9","role":"drums"},{"id":"t1:ch0","role":"bass"},{"id":"t2:ch1","role":"vocals"}]}
        js=r'''
const assert=require("node:assert/strict"),p=require(process.argv[1]);
const {song,inv}=JSON.parse(process.argv[2]);
const r={role_weights:{drums:100,bass:100},required_roles:["drums","bass"],min_families:2,blend_mode:"adaptive_handoff",instrument_development:85,instrument_phrasing:30,handoff_support:25};
const s={fidelity:"develop",lead:"auto",primary:"blend",courseFocus:{oni:"bass:only",hard:"drums:fallback"}};
const a=p.sectionStudioAdjustment(r,s,song,"oni",inv);
assert.deepEqual(a.primary_roles,["bass"]);
assert.equal(a.handoff_support,25);
assert.equal(p.sectionStudioAdjustment(r,s,song,"hard",inv).fallback,"when_primary_absent");
assert.throws(()=>p.sectionStudioAdjustment({...r,role_weights:{vocals:100},required_roles:["vocals"]},s,song,"oni",inv),/additional/);
assert.throws(()=>p.sectionStudioAdjustment(r,s,song,"oni",{...inv,sha256:"b"}),/Scan/);
const b=p.sectionStudioAdjustment({role_weights:{bass:100},required_roles:["bass"],min_families:1}, {fidelity:"preserve",lead:"auto",primary:"blend"} ,song,"oni",inv);
assert.equal(b.development_strength,0);
console.log(JSON.stringify([a,b]));
'''
        raw=subprocess.check_output([node,"-e",js,str(STATIC/"chart-profiles.js"),json.dumps({"song":song,"inv":inv})],text=True)
        parent=SourceIntentV1.model_validate(song)
        a,b=[SourceIntentAdjustment.model_validate(x).resolve(parent) for x in json.loads(raw)]
        self.assertEqual(a.authorization,parent.authorization)
        self.assertEqual(a.primary_roles,("bass",))
        self.assertEqual(b.fidelity,"preserve")
        self.assertEqual(b.authorization,parent.authorization)

    def test_transport_and_section_controls(self):
        html=(STATIC/"index.html").read_text()
        for id in ("btnPlaybackSlower","btnPlaybackFaster","btnPlaybackReset","speedSelect","chkReferenceClicks","referenceVol","secProfileStatus","secUnifiedBlend","secUnifiedPhrase","secUnifiedSupport"):
            self.assertEqual(html.count(f'id="{id}"'),1,id)
        self.assertNotIn('data-side-open="mixer"',html)
        for speed in ("0.4","0.5","0.6","0.7","0.8","0.9","1","1.25","1.5","2"):
            self.assertIn(f'value="{speed}"',html.split('id="speedSelect"',1)[1].split("</select>",1)[0])
