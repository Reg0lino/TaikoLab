"""Synthetic regression cases; no songs, audio, or workspace writes required."""
import unittest
from copy import deepcopy
from types import SimpleNamespace as NS
from test_groove_aware import setup, run
from test_groove_expansion import fixture
from taikolab.arranger.groove_aware import detect, apply_groove_aware, _motif
from taikolab.arranger.groove_recognition import backbeat


def change_bar(data, i, pattern):
    span=data["midi_measure_spans"][i]
    start,end=span["start_sec"],span["end_sec"]
    data["drum_hits"]=[h for h in data["drum_hits"] if not start<=h["time_sec"]<end]
    for j,c in pattern:
        data["drum_hits"].append(dict(time_sec=start+j*(end-start)/16,source="tab",drum_class=c))


class BackbeatTests(unittest.TestCase):
    def test_midtempo_rock_prints_playable_patterns(self):
        a,ms,ps,c,data=fixture(130)
        old=deepcopy(ms)
        self.assertEqual(detect(data)[0].family,"midtempo_rock")
        out,stats=run(a,ms,ps,c)
        self.assertGreater(stats["added"],0)
        self.assertGreater(stats["selected_patterns"][3],0)
        self.assertEqual(ms,old)
        for m,n in zip(ms,out):
            self.assertEqual([m.notes[j] for j in (0,4,12)],[n.notes[j] for j in (0,4,12)])
            self.assertEqual((m.start_sec,m.end_sec,m.bpm,len(m.notes)),(n.start_sec,n.end_sec,n.bpm,len(n.notes)))

    def test_repeating_alternating_bars(self):
        *_,d=setup()
        for i in (1,3,5,7):
            change_bar(d,i,[(j,"snare" if j in (4,12) else "kick") for j in (0,3,4,7,8,11,12,15)])
        diag={}
        runs=detect(d,diag)
        self.assertEqual([(r.first,r.end) for r in runs],[(0,8)])
        self.assertEqual(diag["repeat_periods"],{2:1})

    def test_variable_kicks_keep_backbeat(self):
        *_,d=setup()
        for i in (1,3,5,7):
            change_bar(d,i,[(j,"snare" if j in (4,12) else "kick") for j in (0,2,4,7,8,10,12,15)])
        diag={}
        self.assertEqual([(r.first,r.end) for r in detect(d,diag)],[(0,8)])
        self.assertEqual(diag["repeat_periods"],{1:1})

    def test_early_downbeats_recognition_only(self):
        *_,d=setup()
        for s in d["midi_measure_spans"][1:]:
            for h in d["drum_hits"]:
                if abs(h["time_sec"]-s["start_sec"])<1e-8:
                    h["time_sec"]-=.010
        old=deepcopy(d);diag={}
        self.assertEqual([(r.first,r.end) for r in detect(d,diag)],[(0,8)])
        self.assertEqual(diag["recognition_only_early_downbeats"],7)
        self.assertEqual(d,old)

    def test_snare_rolls_and_tom_fills_not_recognized(self):
        *_,d=setup()
        for i in range(8):
            change_bar(d,i,[(j,"snare") for j in (1,2,3,5,6,7,9,11)]+[(j,"kick") for j in (0,4,8,12)])
        self.assertFalse(detect(d))
        *_,d=setup()
        d["drum_hits"].append(dict(time_sec=4.9,source="tab",drum_class="tom"))
        self.assertFalse(any(r.first<=4<r.end for r in detect(d)))

    def test_fast_short_bars_with_one_snare(self):
        *_,d=setup(290)
        for i in range(8):
            change_bar(d,i,[(0,"kick"),(4,"kick"),(8,"snare")])
        runs=detect(d)
        self.assertEqual([(r.first,r.end,r.family) for r in runs],[(0,8,"gallop")])

    def test_backbeat_ghost_and_phase(self):
        self.assertEqual(backbeat({8,24,29},180),(16,8))
        self.assertEqual(backbeat({4,20},180),(16,4))
        self.assertIsNone(backbeat({1,5,9,11,13,15},180))

    def test_no_valid_pattern_does_not_claim_run(self):
        a,ms,ps,c,_=setup()
        claimed=set()
        for p in ps:p.groove_triple_max_bpm=80
        out,stats=apply_groove_aware(a,ms,ps,c,None,strict_at=lambda *args:False,claimed_bars=claimed)
        self.assertEqual(out,ms)
        self.assertFalse(claimed)
        self.assertEqual(stats["native_empty_chunks"],1)
        for p in ps:p.groove_triple_max_bpm=235
        out,stats=apply_groove_aware(a,ms,ps,c,None,strict_at=lambda *args:False,claimed_bars=claimed)
        self.assertGreater(stats["changed"],0)
        self.assertEqual(claimed,set(range(8)))

    def test_double_does_not_invent_color_change(self):
        p=NS(difficulty="oni",groove_triple_complexity=.9)
        self.assertEqual(_motif([1,1],(0,1),set(),p),[1,1])
        self.assertEqual(_motif([1,2],(0,1),set(),p),[1,2])

    def test_section_boundary_stops_repeat_without_label_convention(self):
        *_,d=setup()
        d["gp_hints"]["sections"].append(dict(label="Riff B",time_sec=d["midi_measure_spans"][4]["start_sec"]))
        self.assertEqual([(r.first,r.end) for r in detect(d)],[(0,4),(4,8)])


if __name__=="__main__":unittest.main()
