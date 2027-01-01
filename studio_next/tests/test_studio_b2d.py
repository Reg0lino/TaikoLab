"""Inspector filtering is display-only and never changes the saved route."""
import pathlib, shutil, subprocess, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class InspectorTests(unittest.TestCase):
    def test_filter_and_nominal_weights(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        script=r"""
const assert=require('node:assert/strict');
const {inspectTracks}=require('./src/taikolab/ui/static/studio-source.js');
const inventory={tracks:[{id:'t0:ch0',role:'vocals',name:'Lead',channel:1},
{id:'t1:ch9',role:'drums',name:'Drums',channel:10},{id:'t2:ch2',role:'bass',name:'Bass',channel:3}]};
const route={selected_ids:['t0:ch0','t1:ch9'],role_weights:{vocals:50,drums:0},track_weights:{'t0:ch0':80}};
const original=JSON.stringify(route), inv=JSON.stringify(inventory);
assert.equal(inspectTracks(inventory,route,{query:'lead vocals'})[0].weight,40);
assert.equal(inspectTracks(inventory,route,{visibility:'active'}).length,1);
assert.equal(inspectTracks(inventory,route,{visibility:'selected'}).length,2);
assert.equal(inspectTracks(inventory,route,{visibility:'excluded'}).length,2);
assert.equal(inspectTracks(inventory,route,{family:'bass'}).length,1);
assert.equal(inspectTracks(inventory,route,{query:'ch9'})[0].track.role,'drums');
assert.equal(JSON.stringify(route),original);assert.equal(JSON.stringify(inventory),inv);
"""
        subprocess.run([node,"-e",script],cwd=ROOT,check=True)
if __name__=="__main__":unittest.main()
