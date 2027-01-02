"""Experimental profiles must compile to authorized, portable arrangements."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from taikolab.ui.chart_profiles import BUILTIN_PROFILES, PROFILE_INFO
from taikolab.ui.profile_recipes import saved_profile
from taikolab.source_arrangement import SourceArrangementSettings, preflight_new_song

ROOT=Path(__file__).resolve().parents[1]

class StudioProfileTests(unittest.TestCase):
    def test_experiments_compile_and_roundtrip(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        trials={n:PROFILE_INFO[n] for n in BUILTIN_PROFILES
                if n.startswith("Studio Test - ") or n=="Vocal Holds Over Blend"}
        self.assertEqual(len(trials),20)
        self.assertEqual(len(BUILTIN_PROFILES)-len(trials),39)
        inv={"sha256":"a"*64,"midi_type":1,"tracks":[{"id":f"t{i}:ch{i}","role":r}
            for i,r in enumerate(("drums","bass","guitar","keys","vocals","percussion","other"))]}
        script=r"""
const p=require('./src/taikolab/ui/static/chart-profiles.js');
const a=require('./src/taikolab/ui/static/studio-source.js');
const assert=require('node:assert/strict');
const {trials,inv}=JSON.parse(require('fs').readFileSync(0,'utf8'));
const result={};
for(const [name,meta] of Object.entries(trials)){
  const key='__builtin__:'+name;
  assert.throws(()=>p.midiRouting(key,trials,inv,{}),/Full Auto Builder/);
  const route=p.midiRouting(key,trials,inv,{},true);
  const options={...a.defaults(),engine:'unified',...p.studioRecipe(key,trials,{})};
  result[name]=a.compile(route,inv,options);
}
process.stdout.write(JSON.stringify(result));
"""
        output=json.loads(subprocess.check_output([node,"-e",script],cwd=ROOT,
            input=json.dumps({"trials":trials,"inv":inv}).encode()))
        for name,meta in trials.items():
            with self.subTest(profile=name):
                payload=SourceArrangementSettings.model_validate(output[name])
                preflight_new_song(payload,inv)
                saved=saved_profile({**BUILTIN_PROFILES[name],**meta})
                self.assertEqual(saved["studio_source_recipe"],meta["studio_source_recipe"])
                self.assertEqual(saved["midi_routing_recipe"],meta["midi_routing_recipe"])
                self.assertNotIn("midi_routing",saved)
                self.assertNotIn("track_role_overrides",json.dumps(saved))
                self.assertIsNone(saved_profile({**saved,"studio_source_recipe":None})["studio_source_recipe"])
        self.assertTrue(output["Studio Test - S - Vocal Holds Over Blend"]["song"]["vocal_sustain_priority"])
        self.assertEqual(output["Studio Test - R - Drums First Guitar Fallback"]["song"]["fallback"],"when_primary_absent")
        split=output["Studio Test - K - Course Source Split"]
        self.assertEqual(split["course_rules"]["normal"]["adjustment"]["primary_roles"],["bass"])
        self.assertEqual(split["course_rules"]["oni"]["adjustment"]["primary_roles"],["bass"])
        self.assertEqual(output["Studio Test - H - Vocal Sustain"]["song"]["sustain_rolls"],100)
        self.assertTrue(output["Vocal Holds Over Blend"]["song"]["vocal_sustain_priority"])
        self.assertEqual(output["Vocal Holds Over Blend"]["song"]["sustain_rolls"],100)
        self.assertEqual(BUILTIN_PROFILES["Vocal Holds Over Blend"]["source_balloon_share"],.25)
        self.assertEqual(output["Studio Test - J - Bass + Drums Handoff"]["song"]["handoff_support"],25)
    def test_reject_song_specific_recipe_fields(self):
        meta=PROFILE_INFO["Studio Test - A - Drums Preserve"]
        with self.assertRaises(ValueError):
            saved_profile({**meta,"studio_source_recipe":{**meta["studio_source_recipe"],"roleOverrides":{"t0:ch0":"drums"}}})
