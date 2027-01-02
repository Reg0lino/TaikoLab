"""Course focus preserves the same authorized MIDI and timing."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO

import test_studio_b2a as fixtures
from taikolab.source_arrangement import SourceArrangementSettings, preflight_new_song
from taikolab.arranger.difficulty import build_course

ROOT=Path(__file__).resolve().parents[1]

class CourseFocusTests(unittest.TestCase):
    def test_course_focus_roundtrip_and_actual_chart(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        script=r"""
const assert=require('node:assert/strict');
const api=require('./src/taikolab/ui/static/studio-source.js');
const sha='a'.repeat(64);
const inv={sha256:sha,midi_type:1,tracks:[{id:'t0:ch0',role:'bass'},{id:'t1:ch9',role:'drums'},{id:'t2:ch2',role:'guitar'}]};
const route={sha256:sha,selected_ids:['t0:ch0','t1:ch9'],role_weights:{bass:100,drums:100},track_weights:{}};
const options={...api.defaults(),engine:'unified',courseFocus:{easy:'drums:only',oni:'bass:only',hard:'bass:fallback',normal:'all',ura:'bass:prefer'}};
const payload=api.compile(route,inv,options);
assert.deepEqual(payload.song.authorization.midi.track_ids,route.selected_ids);
const restored=api.restore(payload,null);
assert.deepEqual(api.compile(restored.route,inv,restored.options),payload);
assert.throws(()=>api.compile(route,inv,{...options,courseFocus:{oni:'guitar:only'}}),/active source/);
assert.throws(()=>api.compile({...route,role_weights:{bass:100,drums:0}},inv,{...options,courseFocus:{oni:'bass:fallback'}}),/fallback/);
assert.ok(api.restore({...payload,course_rules:{oni:{mode:'adjust',adjustment:{...payload.course_rules.oni.adjustment,fidelity:'preserve'}}}},null).options.unsupported);
process.stdout.write(JSON.stringify(payload));
"""
        settings=SourceArrangementSettings.model_validate_json(subprocess.check_output([node,"-e",script],cwd=ROOT))
        case=fixtures.StudioB2Tests();case.setUp()
        preflight_new_song(settings,{**case.data,"midi_type":1})
        case.ov.source_arrangement=settings
        for course,expected,excluded in [("easy","t1:ch9","t0:ch0"),("oni","t0:ch0","t1:ch9")]:
            with self.subTest(course=course),patch("taikolab.arranger.midi_routing.references",return_value=case.data),redirect_stdout(StringIO()):
                chart=build_course(case.analysis,case.slots,course,case.cfg,case.ov)
                tracks=chart.build_report["midi_routing"]["tracks"]
                self.assertGreater(tracks[expected]["weighted"],0)
                self.assertEqual(tracks[excluded]["primary_candidates"],0)
                self.assertEqual(tracks["t2:ch2"]["weighted"],0)
                self.assertEqual([m.start_sec for m in chart.measures],[s.start_sec for s in case.slots])
