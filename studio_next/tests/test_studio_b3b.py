"""Quick Rebuilder delegates to the same source compiler as Auto Builder."""
import shutil
import subprocess
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

class QuickSourceTests(unittest.TestCase):
    def test_quick_source_compile(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        subprocess.run([node,"-e",r"""
const assert=require('node:assert/strict');
const a=require('./src/taikolab/ui/static/studio-source.js');
const sha='a'.repeat(64), inv={sha256:sha,tracks:[{id:'t0:ch9',role:'drums'},{id:'t1:ch1',role:'bass'}]};
const route={sha256:sha,selected_ids:['t0:ch9','t1:ch1'],role_weights:{drums:100,bass:100},track_weights:{}};
const opts={...a.defaults(),engine:'unified',courseFocus:{oni:'bass:only'}};
const original=a.compile(route,inv,opts);
const ov={source_arrangement:original,midi_routing:route};
const ctx=a.quickContext(ov,inv);
assert.deepEqual(a.quickCompile(ctx.route,inv,ctx.options,ov),original);
const changed=a.quickCompile(ctx.route,inv,{...ctx.options,fidelity:'preserve',courseFocus:{oni:'drums:only'}},ov);
assert.equal(changed.song.fidelity,'preserve');
assert.deepEqual(changed.course_rules.oni.adjustment.primary_roles,['drums']);
assert.deepEqual(original.course_rules.oni.adjustment.primary_roles,['bass']);
assert.throws(()=>a.quickCompile(route,inv,opts,{sections:[{midi_routing_mode:'tracks'}]}),/migration/);
assert.equal(a.quickCompile(null,inv,a.defaults(),ov),null);
"""],cwd=ROOT,check=True)
