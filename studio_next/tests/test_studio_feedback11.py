from pathlib import Path
import shutil
import subprocess
import unittest

APP=Path(__file__).resolve().parents[1]/"src/taikolab/ui/static/app.js"

class Feedback11(unittest.TestCase):
    def test_nearest_note_when_hit_areas_overlap(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        app=APP.read_text(encoding="utf-8")
        fn=app[app.index("function findNoteAt("):app.index("function findRollAt(")]
        script=fn+"""
const assert=require("node:assert/strict");
const state={hitScreenItems:[
  {x:100,y:50,r:25,mIdx:0,sIdx:0,grid:16,code:1},
  {x:115,y:50,r:25,mIdx:0,sIdx:1,grid:16,code:2}
]};
const resolveRenderedEditIdentity=(m,s)=>({key:String(s),ambiguous:false});
assert.equal(findNoteAt(113,50).key,"1");
assert.equal(findNoteAt(102,50).key,"0");
assert.equal(findNoteAt(200,50),null);
"""
        subprocess.run([node,"-e",script],check=True)
