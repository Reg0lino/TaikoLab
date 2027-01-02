"""Manual family assignment is scoped to an exact MIDI, including note decoding."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import shutil

from taikolab.ingest.midi_tracks import inventory, apply_role_overrides
from taikolab.ingest.instrument_reference import build_references
from taikolab.source_arrangement import SourceArrangementSettings, preflight_new_song
from taikolab.arranger.difficulty import build_course
import test_studio_b2a as fixtures

SHA = "a"*64
ID = "t0:ch9"
ROOT = Path(__file__).resolve().parents[1]

class Track(list):
    name = "Unnamed"

def midi():
    def msg(kind, pitch, time):
        return NS(type=kind, note=pitch, channel=9, velocity=100 if kind=="note_on" else 0, time=time)
    return NS(type=1, ticks_per_beat=480, tracks=[Track([
        msg("note_on",60,0),msg("note_on",64,0),
        msg("note_off",60,480),msg("note_off",64,240)])])

def settings(role="vocals"):
    return SourceArrangementSettings(song={"authorization":{"roles":[role],"midi":{"sha256":SHA,"track_ids":[ID]}}},
                                     track_role_overrides={ID:role})

class AssignmentTests(unittest.TestCase):
    def test_exact_identity_and_nonmutation(self):
        raw=inventory(midi(),SHA)
        corrected=apply_role_overrides(raw,{ID:"vocals"},SHA)
        self.assertEqual(raw["tracks"][0]["role"],"drums")
        self.assertEqual(corrected["tracks"][0]["role"],"vocals")
        self.assertEqual(corrected["tracks"][0]["detected_role"],"drums")
        preflight_new_song(settings(),raw)
        for bad,digest in [({ID:"vocals"},"b"*64),({"t9:ch9":"vocals"},SHA),({ID:"invalid"},SHA)]:
            with self.subTest(bad=bad,digest=digest),self.assertRaises(ValueError):
                apply_role_overrides(raw,bad,digest)
        with self.assertRaises(ValueError):
            preflight_new_song(settings(),inventory(midi(),"b"*64))
        with self.assertRaises(ValueError):
            SourceArrangementSettings(song={"authorization":{"roles":["vocals"]}},track_role_overrides={ID:"vocals"})
    def test_reclassify_before_grouping_and_warp(self):
        sidecar={"midi_sha256":SHA,"ticks_per_quarter":480,"score_knots_sec":[0,2],
                 "audio_knots_sec":[.1,2.1],"source_tempos":[{"tick":0,"elapsed_microseconds":0,
                                                              "microseconds_per_quarter":500000}]}
        auto=build_references(midi(),sidecar,SHA,3)["tracks"][0]
        corrected=build_references(midi(),sidecar,SHA,3,role_overrides={ID:"vocals"},expected_sha256=SHA)["tracks"][0]
        self.assertEqual(len(auto["events"]),2)
        self.assertTrue(all(e["duration_sec"]==0 for e in auto["events"]))
        self.assertEqual(len(corrected["events"]),1)
        event=corrected["events"][0]
        self.assertEqual((event["chord_size"],event["time_sec"],event["duration_sec"]),(2,.1,.75))
    def test_arranger_uses_effective_family(self):
        case=fixtures.StudioB2Tests()
        case.setUp()
        case.ov.source_arrangement=settings()
        row=fixtures.row("vocals",0,[s.start_sec for s in case.slots])
        row.update(id=ID,detected_role="drums")
        with patch("taikolab.arranger.midi_routing.references",return_value={"sha256":SHA,"tracks":[row]}) as refs,redirect_stdout(StringIO()):
            chart=build_course(case.analysis,case.slots,"oni",case.cfg,case.ov)
        self.assertEqual(refs.call_args.kwargs,{"role_overrides":{ID:"vocals"},"expected_sha256":SHA})
        report=chart.build_report["midi_routing"]["tracks"][ID]
        self.assertEqual(report["role"],"vocals")
        self.assertEqual(report["detected_role"],"drums")
        self.assertGreater(report["weighted"],0)
        self.assertEqual([m.start_sec for m in chart.measures],[s.start_sec for s in case.slots])
    def test_browser_payload_roundtrip(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        subprocess.run([node,"-e",r"""
const assert=require('node:assert/strict');
const api=require('./src/taikolab/ui/static/studio-source.js');
const sha='a'.repeat(64),id='t0:ch9';
const inv={sha256:sha,midi_type:1,tracks:[{id,role:'drums',name:'Unnamed'}]};
const route={sha256:sha,selected_ids:[id],role_weights:{vocals:70},track_weights:{}};
const opts={...api.defaults(),engine:'unified',roleOverrides:{[id]:'vocals'},roleOverrideSha:sha};
const payload=api.compile(route,inv,opts);
assert.deepEqual(payload.song.authorization.roles,['vocals']);
assert.deepEqual(payload.track_role_overrides,{[id]:'vocals'});
assert.equal(inv.tracks[0].role,'drums');
const restored=api.restore(payload,null);
assert.deepEqual(api.compile(restored.route,inv,restored.options),payload);
assert.throws(()=>api.compile(route,inv,{...opts,roleOverrideSha:'b'.repeat(64)}),/assignments/);
assert.equal(api.effectiveInventory(api.effectiveInventory(inv,opts),api.defaults()).tracks[0].role,'drums');
"""],cwd=ROOT,check=True)
