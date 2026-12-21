import unittest
from test_groove_aware import setup,run
from taikolab.arranger.groove_recovery import recovery_candidate

class RecoveryTests(unittest.TestCase):
    def test_difficulty_and_timing(self):
        for course,expected in (("hard",2),("oni",1),("ura",0)):
            a,ms,p,c,d=setup(course=course)
            out,st=run(a,ms,p,c)
            self.assertEqual(st["recovery_bars"],expected)
            for old,new in zip(ms,out):
                self.assertEqual((old.start_sec,old.end_sec,old.bpm,len(old.notes)),(new.start_sec,new.end_sec,new.bpm,len(new.notes)))
                self.assertEqual([old.notes[j] for j in (0,4,12)],[new.notes[j] for j in (0,4,12)])

    def test_no_recovery_on_protected_or_zero_budget(self):
        a,ms,p,c,d=setup()
        out,st=run(a,ms,p,c,protected_bars={0,4})
        self.assertEqual(st["recovery_bars"],0)
        for plan in p:plan.groove_triple_density=0
        self.assertEqual(run(a,ms,p,c)[0],ms)

    def test_preserve_accents_and_gallop(self):
        a,ms,p,c,d=setup()
        from taikolab.arranger.musical_tempo_audit import _groups,_bars
        rows=_groups(_bars(d),d["drum_hits"])[0]
        self.assertIsNone(recovery_candidate(ms[0],p[0],0,c,rows,0,False,"gallop"))
        ms[0].notes[14]=3
        self.assertIsNone(recovery_candidate(ms[0],p[0],0,c,rows,0,False,"fast_driving"))
