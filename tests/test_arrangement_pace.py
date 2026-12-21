import copy
import unittest

from taikolab.arranger.arrangement_pace import plan


def fixture(bpm=290, n=16, dense=False):
    dur=240/bpm
    bars=[{"start_sec":i*dur,"end_sec":(i+1)*dur,
           "numerator":4,"denominator":4,"solver_bar_index":i} for i in range(n)]
    hits=[]
    for i,b in enumerate(bars):
        count=16 if dense else 8
        for j in range(count):
            hits.append({"time_sec":b["start_sec"]+j/count*dur,
                         "drum_class":"kick" if j%2==0 else "snare","source":"tab"})
    return {"song_id":"synthetic","midi_measure_spans":bars,"drum_hits":hits,
            "gp_hints":{"sections":[{"label":"Verse","time_sec":0,"bar_idx":0}]}}


class PaceTests(unittest.TestCase):
    def test_fast_backbeat_can_stay_authored_but_pair_for_phrasing(self):
        d=fixture()
        before=copy.deepcopy(d)
        r=plan(d,gp_present=True)
        self.assertEqual(r["paired_units"],8)
        self.assertEqual(r["logical_units"],8)
        self.assertEqual(r["units"][0]["arrangement_bpm"],145)
        self.assertEqual(d,before)
        self.assertEqual(r["units"][0]["source_boundaries_sec"],
                         [0,d["midi_measure_spans"][0]["end_sec"],d["midi_measure_spans"][1]["end_sec"]])

    def test_normal_183_and_206_retained(self):
        for bpm in (183,206):
            self.assertEqual(plan(fixture(bpm),gp_present=True)["paired_units"],0)

    def test_fast_dense_sixteenths_not_auto_paired(self):
        r=plan(fixture(dense=True),gp_present=True)
        self.assertEqual(r["paired_units"],0)
        self.assertEqual(r["regions"][0]["decision"],"dense_or_mixed_subdivision")

    def test_fast_rolls_in_minority_of_bars_do_not_dominate(self):
        d=fixture()
        dense=fixture(dense=True)
        cutoff=d["midi_measure_spans"][4]["start_sec"]
        d["drum_hits"]=[h for h in d["drum_hits"] if h["time_sec"]>=cutoff]+[h for h in dense["drum_hits"] if h["time_sec"]<cutoff]
        r=plan(d,gp_present=True)
        self.assertEqual(r["paired_units"],8)

    def test_gp_boundaries_and_odd_tail(self):
        d=fixture(n=17)
        d["gp_hints"]["sections"].append({"label":"Chorus","time_sec":d["midi_measure_spans"][9]["start_sec"],"bar_idx":9})
        r=plan(d,gp_present=True)
        self.assertEqual(r["paired_units"],8)
        self.assertFalse(any(u["first_bar"]<=9<u["last_bar"] for u in r["units"]))
        self.assertEqual([u["first_bar"] for u in r["units"] if u["factor"]==1],[9])
        self.assertEqual([b for u in r["units"] for b in range(u["first_bar"],u["last_bar"]+1)],list(range(1,18)))

    def test_no_gp_no_automatic_pair(self):
        self.assertEqual(plan(fixture(),gp_present=False)["paired_units"],0)

    def test_no_source_hits_no_automatic_pair(self):
        d=fixture()
        for hit in d["drum_hits"]:hit["source"]="adtof"
        self.assertEqual(plan(d,gp_present=True)["paired_units"],0)

    def test_meter_and_partial_end_not_paired(self):
        d=fixture(n=17)
        d["midi_measure_spans"][-1]["numerator"]=2
        r=plan(d,gp_present=True)
        self.assertEqual(r["units"][-1]["reason"],"non_4_4")

    def test_exact_source_piecewise_bounds_preserved(self):
        d=fixture()
        d["midi_measure_spans"][0]["end_sec"]*=.98
        d["midi_measure_spans"][1]["start_sec"]=d["midi_measure_spans"][0]["end_sec"]
        r=plan(d,gp_present=True)
        self.assertEqual(r["units"][0]["factor"],.5)
        self.assertEqual(r["units"][0]["source_boundaries_sec"][1],d["midi_measure_spans"][1]["start_sec"])


if __name__=="__main__":
    unittest.main()
