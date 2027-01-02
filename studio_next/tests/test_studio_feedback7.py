import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
from test_studio_b2a import row, intent
import test_studio_b2a as fixtures
from taikolab.arranger.difficulty import build_course
from taikolab.arranger.roll_spacing import assess

class RollTests(unittest.TestCase):
    def setUp(self):
        fixtures.StudioB2Tests.setUp(self)
        self.ov.fill_roll_density_by_course={c:1 for c in ("easy","normal","hard","oni","ura")}
        self.ov.source_balloon_share=1

    def build(self,course="oni",fidelity="develop",roles=("drums",),**kwargs):
        with patch("taikolab.arranger.midi_routing.references",return_value=self.data),redirect_stdout(StringIO()):
            return build_course(self.analysis,self.slots,course,self.cfg,self.ov,source_intent=intent(roles,fidelity=fidelity,**kwargs))

    def fill(self):
        d=self.dur
        track=row("drums",0,[d*i+d*j/16 for i in range(8) for j in (0,8,9,10,11,12)])
        for e in track["events"]:
            e["pitch"]=38 if e["time_sec"]%d>.1 else 36
        self.data["tracks"]=[track]

    def test_fill_rolls_and_balloons_all_high_courses(self):
        self.fill()
        for course in ("hard","oni","ura"):
            with self.subTest(course=course):
                c=self.build(course)
                self.assertGreater(c.build_report["extended_rolls"]["created"],0)
                self.assertTrue(c.balloon_counts)
                self.assertEqual(assess(c.measures,course)["malformed"],0)
                self.assertEqual(assess(c.measures,course)["violations"],0)
                self.assertEqual([m.start_sec for m in c.measures],[s.start_sec for s in self.slots])
        self.assertFalse(any(7 in m.notes for m in self.build(fidelity="preserve").measures))

    def test_repeating_fast_groove_protected(self):
        d=self.dur
        track=row("drums",0,[d*i+d*j/16 for i in range(8) for j in range(16)])
        for i,e in enumerate(track["events"]):e["pitch"]=36 if i%2==0 else 38
        self.data["tracks"]=[track]
        for course in ("hard","oni","ura"):
            with self.subTest(course=course):
                c=self.build(course)
                self.assertEqual(c.build_report["extended_rolls"]["created"],0)
                self.assertFalse(any(n in (5,6,7,9) for m in c.measures for n in m.notes))

    def test_optional_fast_folding_lower_courses(self):
        d=self.dur
        track=row("drums",0,[d*i+d*j/32 for i in range(8) for j in range(32)])
        for i,e in enumerate(track["events"]):e["pitch"]=36 if i%2==0 else 38
        self.data["tracks"]=[track]
        c=self.build("normal")
        self.assertGreater(c.build_report["extended_rolls"]["created"],0)
        self.assertEqual(assess(c.measures,"normal")["violations"],0)
        self.assertEqual(self.build("oni").build_report["extended_rolls"]["created"],0)

    def test_mixed_and_manual_protected(self):
        self.fill()
        self.data["tracks"].append(row("bass",1,[self.dur*i+self.dur*.65 for i in range(8)]))
        c=self.build(roles=("bass","drums"))
        self.assertEqual(c.build_report["extended_rolls"]["created"],0)
        self.data["tracks"].pop()
        self.ov.note_edits={"oni:0:0":4}
        c=self.build()
        self.assertEqual(c.measures[0].notes[0],4)
        self.assertFalse(any(n in (5,6,7,9) for n in c.measures[0].notes))

    def test_bass_only_vs_simultaneous(self):
        d=self.dur
        self.data["tracks"]=[row("bass",0,[d*i for i in range(8)]),row("drums",1,[d*i+d/2 for i in range(8)])]
        a=self.build(roles=("bass","drums"),primary_roles=("bass",),fallback="never")
        r=a.build_report["midi_routing"]["tracks"]
        self.assertGreater(r["t0:ch0"]["primary_candidates"],0)
        self.assertEqual(r["t1:ch9"]["primary_candidates"],0)

if __name__=="__main__":unittest.main()
