import unittest
from test_groove_expansion import fixture
from test_groove_aware import run
from taikolab.arranger.groove_blocks import chain_bar
from taikolab.arranger.musical_tempo_audit import _bars,_groups

class CreativeChainTests(unittest.TestCase):
    def test_broken_gallop_offbeat_snare(self):
        pattern=(0,2,5,6,8,10,13,14)
        a,ms,ps,c,d=fixture(200,"oni",pattern)
        for i,m in enumerate(ms):
            for j in pattern:
                kind="snare" if j in (2,6,10,14) else "kick"
                c[i,j].source="drum:"+kind
                m.notes[j]=2 if kind=="snare" else 1
        for h in d["drum_hits"]:
            j=round((h["time_sec"]/(240/200)%1)*16)%16
            h["drum_class"]="snare" if j in (2,6,10,14) else "kick"
        for p in ps:
            p.groove_triple_style="groove_blocks"
            p.groove_phrase_cadence="call_resp_8bar"
            p.groove_triple_density=.9
        out,st=run(a,ms,ps,c)
        self.assertEqual(st["groove_blocks"]["blocks"],[[1,2,3,4]])
        self.assertGreater(st["groove_blocks"]["patterns"].get("3+3+3",0),0)
        self.assertEqual(out[4:],ms[4:])

    def test_real_guard_reports_spacing_and_accent(self):
        a,ms,ps,c,d=fixture(200)
        rows=_groups(_bars(d),d["drum_hits"])
        p=ps[0];diag={}
        p.min_gap_ms=85
        self.assertIsNone(chain_bar(ms[0],p,0,c,rows[0],0,8,False,False,diag))
        self.assertIn("physical_spacing",diag["reasons"])
        p.min_gap_ms=55
        ms[0].notes[0]=3
        result=chain_bar(ms[0],p,0,c,rows[0],0,8,False,False,{})
        self.assertIsNotNone(result)
        self.assertEqual(result[0][0],3)

if __name__=="__main__":unittest.main()
