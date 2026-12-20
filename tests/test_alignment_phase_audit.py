import random
import unittest
from types import SimpleNamespace as NS

from taikolab.ingest.alignment.phase_audit import audit_phases, summarize


def fixture(n=32, shift=0, repeated=False):
    bars = [(float(i), float(i+1), 240., 4, 4, float(i), 1.) for i in range(n)]
    rng = random.Random(8142)
    hits = []
    for i in range(n):
        # Irregular class-coded patterns, intentionally not identical bar to bar.
        positions = [0, 2, 4, 6, 8, 10, 12, 14] if repeated else sorted(rng.sample(range(16), 8))
        for j, p in enumerate(positions):
            c = ("kick" if j%2 else "snare") if repeated else rng.choice(("kick","snare"))
            hits.append(NS(time_sec=i+p/16, drum_class=c))
    real = [NS(time_sec=h.time_sec+shift, drum_class=h.drum_class)
            for h in hits if 0 <= h.time_sec+shift < n]
    return bars, list(range(n)), hits, real


class PhaseAuditTests(unittest.TestCase):
    def test_correct_nonrepeating_warp_not_flagged(self):
        b,i,h,a = fixture()
        r = audit_phases(b,i,h,a)
        self.assertFalse(r.runs)
        self.assertTrue(all(w.status in ("supported","ambiguous") for w in r.windows))
        self.assertTrue(all(w.baseline.recall==1 for w in r.windows))

    def test_whole_phrase_shift_both_directions(self):
        for shift in (8,-2,1,-8):
            with self.subTest(shift=shift):
                b,i,h,a = fixture(shift=shift)
                r = audit_phases(b,i,h,a)
                self.assertTrue(any(run.shift==shift and run.windows>=2 for run in r.runs),
                                [(w.start,w.status,w.shift) for w in r.windows])
                self.assertTrue(any("Sustained phase review" in line for line in summarize(r)))

    def test_repeated_groove_not_a_unique_alternative(self):
        b,i,h,a = fixture(repeated=True)
        r = audit_phases(b,i,h,a)
        self.assertFalse(r.runs)
        self.assertTrue(all(w.status=="ambiguous" for w in r.windows))
        self.assertFalse(any(w.status=="alternative" for w in r.windows))

    def test_clipped_and_missing_bar_identity_are_not_searched(self):
        b,i,h,a = fixture(shift=2)
        b[0] = (0.,1.,240.,4,4,-.2,1.2)
        i[2:] = [j+1 for j in i[2:]]
        self.assertEqual(audit_phases(b,i,h,a).windows[0].status,"unsearchable")

    def test_incompatible_meter_not_used(self):
        b,i,h,a = fixture(n=8,shift=4)
        b[4:] = [(*x[:3], 3, 4, *x[5:]) for x in b[4:]]
        self.assertFalse(any(w.status=="alternative" for w in audit_phases(b,i,h,a).windows))

    def test_insufficient_audio_not_reported_as_success(self):
        b,i,h,a = fixture()
        r = audit_phases(b,i,h,[])
        self.assertTrue(r.reason)
        self.assertFalse(r.windows)
        self.assertIn("unavailable",summarize(r)[0])

    def test_single_window_not_sustained(self):
        b,i,h,a = fixture(n=8,shift=4)
        r = audit_phases(b,i,h,a)
        self.assertFalse(r.runs)

    def test_local_shift_only_reported_where_supported(self):
        b,i,h,a = fixture(n=40)
        # A missing/extra-material hypothesis in the middle: the earlier and
        # later portions remain aligned. This is evidence, not an edit.
        a = [NS(time_sec=x.time_sec+(2 if 12 <= x.time_sec < 24 else 0),
                drum_class=x.drum_class) for x in h
             if not 24 <= x.time_sec < 26]
        r = audit_phases(b,i,h,a)
        self.assertTrue(any(run.shift==2 and run.start>=12 and run.end<=24 for run in r.runs))
        self.assertTrue(all(w.status!="alternative" for w in r.windows if w.end<=12 or w.start>=28))

    def test_round_trip_report_serialization(self):
        from pydantic import TypeAdapter
        from taikolab.ingest.alignment.phase_audit import PhaseAudit
        b,i,h,a = fixture(shift=4)
        r = audit_phases(b,i,h,a)
        adapter = TypeAdapter(PhaseAudit)
        self.assertEqual(adapter.validate_json(adapter.dump_json(r)),r)

    def test_input_not_changed(self):
        b,i,h,a = fixture(shift=4)
        before = repr((b,i,h,a))
        audit_phases(b,i,h,a)
        self.assertEqual(repr((b,i,h,a)),before)

    def test_one_class_only_is_low_evidence(self):
        b,i,h,a = fixture()
        for ev in h:
            ev.drum_class = "kick"
        r = audit_phases(b,i,h,a)
        self.assertTrue(all(w.status=="low_evidence" for w in r.windows))


if __name__=="__main__":
    unittest.main()
