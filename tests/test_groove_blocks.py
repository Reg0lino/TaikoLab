import unittest
from test_groove_expansion import fixture
from test_groove_aware import run
from test_groove_memory import repeat_fixture

class GrooveBlockTests(unittest.TestCase):
    def configured(self,*args):
        a,ms,ps,c,data=fixture(*args)
        for p in ps:
            p.groove_triple_style="groove_blocks"
            p.groove_phrase_cadence="call_resp_8bar"
            p.groove_triple_density=.9
        return a,ms,ps,c,data

    def test_four_bar_call_and_unchanged_response(self):
        a,ms,ps,c,_=self.configured(200)
        out,stats=run(a,ms,ps,c)
        r=stats["groove_blocks"]
        self.assertEqual(r["blocks"],[[1,2,3,4]])
        self.assertEqual(r["patterns"],{"3+3+3":3,"3+3":1})
        self.assertEqual(out[4:],ms[4:])
        # Color balance determines the palette independently of call geometry.
        self.assertEqual(out[0].notes,[2,2,2,0,2,2,2,0,2,2,2,0,2,0,0,0])
        for p in ps:p.groove_don_kat_balance=0.
        don,_=run(a,ms,ps,c)
        self.assertEqual(don[0].notes,[1,1,1,0,1,1,1,0,1,1,1,0,1,0,0,0])
        self.assertEqual(out[4:],don[4:])
        self.assertTrue(all(x.start_sec==y.start_sec and x.end_sec==y.end_sec for x,y in zip(out,ms)))

    def test_protection_and_zero(self):
        a,ms,ps,c,_=self.configured(200)
        out,stats=run(a,ms,ps,c,protected_bars={1})
        self.assertEqual(out[0:2],ms[0:2])
        self.assertEqual(stats["groove_blocks"]["blocks"],[[3,4]])
        for p in ps:p.groove_triple_density=0
        self.assertEqual(run(a,ms,ps,c)[0],ms)

    def test_gp_repeat_and_gallop(self):
        a,ms,ps,c,_=repeat_fixture()
        for p in ps:
            p.groove_triple_style="groove_blocks"
            p.groove_phrase_cadence="call_resp_8bar"
            p.groove_triple_density=.9
        out,stats=run(a,ms,ps,c)
        self.assertEqual([m.notes for m in out[:8]],[m.notes for m in out[16:24]])
        a,ms,ps,c,_=self.configured(200,"oni",(0,1,2,4,5,6,8,9,10,12,13,14))
        out,stats=run(a,ms,ps,c)
        self.assertGreater(stats["groove_blocks"]["committed_calls"],0)
        self.assertEqual(out[4:],ms[4:])

if __name__=="__main__":unittest.main()
