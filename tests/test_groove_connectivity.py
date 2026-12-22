import unittest
from types import SimpleNamespace as NS
from taikolab.arranger.groove_connectivity import connected, connect_expansion, fast_step
from taikolab.arranger.build_report import make_build_report
from test_groove_expansion import fixture
from test_groove_aware import run

def notes(*positions):
    return [1 if i in positions else 0 for i in range(16)]

class ConnectivityTests(unittest.TestCase):
    def test_pairs_require_partner(self):
        n=notes(0,2,4,6,8,9,12,14)
        self.assertFalse(connected(n,(8,9),1))
        result=connect_expansion(n,(8,9),1,False,lambda j:j==11)
        self.assertEqual(result,notes(0,2,4,6,8,9,11,12,14))
        self.assertIsNone(connect_expansion(n,(8,9),1,False,lambda j:False))
    def test_quad_and_triple_exit(self):
        n=notes(0,2,4,6,7,8,9,12)
        self.assertFalse(connected(n,(6,7,8,9),1))
        self.assertEqual(connect_expansion(n,(6,7,8,9),1,False,lambda j:j==10),
                         notes(0,2,4,6,7,8,9,10,12))
        self.assertTrue(connected(notes(0,2,4,5,6,8,12),(4,5,6),1))
    def test_intentional_phrase_end(self):
        n=notes(0,2,4,6,12,13)
        self.assertTrue(connected(n,(12,13),1,True))
        self.assertFalse(connected(n,(12,13),1,False))
    def test_physical_subdivisions(self):
        _,ms,_,_,_=fixture(158)
        self.assertTrue(fast_step(ms[0],1))
        self.assertFalse(fast_step(ms[0],2))
        _,ms,_,_,_=fixture(290)
        self.assertTrue(fast_step(ms[0],2))
    def test_trace_and_report(self):
        a,ms,p,c,_=fixture(158)
        trace={}
        out,stats=run(a,ms,p,c,trace=trace)
        report=make_build_report(out,p,[tuple(m.notes) for m in ms],
                                 [tuple(m.notes) for m in out],trace,stats,{},set())
        self.assertEqual(report["engines"].get("native_burst",0),stats["changed"])
        self.assertEqual(sum(b["added"] for b in report["bars"]),stats["added"])
        self.assertEqual(len(report["bars"]),8)
        self.assertTrue(all(b["family"]=="fast_driving" for b in report["bars"]))
if __name__=="__main__":unittest.main()
