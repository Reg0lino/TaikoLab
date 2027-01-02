"""Cross-bar duration, authorization and recovery regressions."""
import unittest
from types import SimpleNamespace
import test_studio_b2b as fixtures
from test_studio_b2a import intent, row
from taikolab.arranger.roll_spacing import assess, source_balloon_target

class SustainRecoveryTests(unittest.TestCase):
    def setUp(self):
        fixtures.B2BTests.setUp(self)

    build = fixtures.B2BTests.build

    def test_long_hold_keeps_end_in_silent_bar(self):
        d=self.dur
        track=row("vocals",0,[0,3*d])
        track["events"][0]["duration_sec"]=2.8*d
        self.data["tracks"]=[track]
        c=self.build(intent(("vocals",),fidelity="develop",sustain_rolls=100))
        self.assertIn(5,c.measures[0].notes)
        self.assertIn(8,c.measures[2].notes)
        self.assertFalse(any(c.measures[1].notes))
        self.assertEqual(set(c.measures[2].notes),{0,8})
        end=c.measures[2]
        t=end.start_sec+(end.end_sec-end.start_sec)*end.notes.index(8)/len(end.notes)
        self.assertGreaterEqual(3*d-t+1e-7,d/2)
        self.assertEqual(assess(c.measures,"oni")["malformed"],0)
        self.assertEqual(c.build_report["midi_routing"]["sustain_rolls"]["retained"],1)

    def test_fallback_does_not_leak_other_tracks(self):
        d=self.dur
        self.data["tracks"]=[row("drums",0,[0,2*d]),row("guitar",1,[0,d,2*d]),row("bass",2,[d])]
        c=self.build(intent(("drums","guitar"),primary_roles=("drums",),fallback="when_primary_absent"))
        r=c.build_report["midi_routing"]
        self.assertEqual(r["tracks"]["t2:ch2"]["weighted"],0)
        self.assertEqual(r["tracks"]["t1:ch1"]["primary_candidates"],1)
        self.assertTrue(any(c.measures[1].notes))

    def test_tempo_sensitive_target_is_bounded(self):
        slow=SimpleNamespace(start_sec=0,end_sec=4,numerator=4,denominator=4)
        fast=SimpleNamespace(start_sec=0,end_sec=1,numerator=4,denominator=4)
        self.assertLess(source_balloon_target(2,slow,"oni"),source_balloon_target(2,fast,"oni"))
        self.assertGreaterEqual(source_balloon_target(.35,slow,"easy"),2)

if __name__=="__main__":unittest.main()
