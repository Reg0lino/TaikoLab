import unittest
from types import SimpleNamespace as NS
import numpy as np

from taikolab.ingest.alignment.intro_guard import (
    _count_ordered, _aux_score, choose_intro_candidate, first_core_bar,
    guard_intro, missing_source_summary, read_prefix_flux,
)


def fixture():
    edges=np.array([0,1.071,2.143]+[2.143+1.25*i for i in range(1,13)])
    bars=[(s,e,190,4,4) for s,e in zip(edges,edges[1:])]
    hits=[]
    for i,(s,e,*_) in enumerate(bars[2:]):
        # Distinctive accents prevent all one-bar shifts matching by accident.
        for dt,c in [(0,"kick"),(0.28,"snare"),(0.56,"kick"),(0.94,"snare")]:
            hits.append(NS(time_sec=s+dt,drum_class=c))
        if i%3==0:
            hits.append(NS(time_sec=s+0.12,drum_class="kick"))
    bad=edges+1.46
    bad[:3]=[2.406,2.982,3.603]
    actual=[NS(time_sec=h.time_sec+0.26,drum_class=h.drum_class) for h in hits]
    return edges,bars,hits,bad,actual


class IntroGuardTests(unittest.TestCase):
    def test_repeated_transient_cannot_match_multiple_source_hits(self):
        self.assertEqual(_count_ordered([1.00,1.02,1.03],[1.015]),1)

    def test_earlier_phase_and_prefix_restore(self):
        m,bars,hits,a,actual=fixture()
        self.assertEqual(first_core_bar(bars,hits),2)
        mm,aa,logs=guard_intro(m,a,bars,hits,actual,auxiliary_onsets=[0,0.3,0.6,0.9])
        self.assertTrue(any("accepted earlier" in line for line in logs),logs)
        self.assertTrue(any("protected 2" in line for line in logs),logs)
        np.testing.assert_allclose(aa[:3],[0.26,1.331,2.403],atol=0.025)
        np.testing.assert_allclose(aa[2:],m[2:]+0.26,atol=0.025)
        self.assertTrue(np.all(np.diff(aa)>0))

    def test_later_correct_sections_prevent_global_shift(self):
        m,bars,hits,a,actual=fixture()
        for h,t in zip(actual,hits):
            if t.time_sec >= bars[5][0]:
                h.time_sec=t.time_sec+1.46
        _,aa,logs=guard_intro(m,a,bars,hits,actual)
        self.assertTrue(any("kept downstream" in line for line in logs),logs)
        np.testing.assert_allclose(aa[2:],a[2:])
        self.assertAlmostEqual(aa[0],1.46,places=3)

    def test_earlier_dp_candidate_selected_only_with_class_evidence(self):
        m,bars,hits,a,actual=fixture()
        early=m+0.26
        selected,pct,changed=choose_intro_candidate(m,[(a,0.77),(early,0.74)],bars,hits,actual)
        self.assertTrue(changed)
        np.testing.assert_array_equal(selected,early)
        self.assertEqual(pct,0.74)

    def test_core_drum_in_first_bar_leaves_legacy_warp_alone(self):
        m,bars,hits,a,actual=fixture()
        hits.insert(0,NS(time_sec=0,drum_class="kick"))
        mm,aa,logs=guard_intro(m,a,bars,hits,actual)
        np.testing.assert_array_equal(mm,m)
        np.testing.assert_array_equal(aa,a)
        self.assertEqual(logs,())

    def test_does_not_force_prefix_before_audio(self):
        m,bars,hits,a,actual=fixture()
        a[:3]=[0.1,0.4,0.7]
        a[3:]=m[3:]-1.443
        _,aa,logs=guard_intro(m,a,bars,hits,[])
        self.assertTrue(any("would precede audio" in line for line in logs))
        np.testing.assert_array_equal(aa,a)

    def test_aux_out_of_range_gets_no_endpoint_credit(self):
        env=np.ones(100)
        self.assertEqual(_aux_score([-9,-8,-7,10,20,30],(env,.01,.01)),0)

    def test_missing_source_note_counts(self):
        artifact=NS(source_bars=[NS()]*4, output_bars=[NS(source_bar_ids=(0,1))],
                    source_events=[NS(bar_id=i) for i in [0,2,2,3]])
        self.assertIn("1-based: 3, 4",missing_source_summary(artifact))
        self.assertIn("3 raw note-on",missing_source_summary(artifact))

    def test_prefix_flux_uses_full_mix_and_bounded_read(self):
        from unittest.mock import patch
        import sys
        rng=np.random.default_rng(1)
        y=np.zeros((48000,2),dtype=np.float32)
        for start in range(2000,44000,3000):
            y[start:start+500]=rng.normal(0,0.2,(500,2))
        class FakeStream:
            samplerate=24000
            frames=len(y)
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self, frames, **kwargs): return y[:frames]
        with patch.dict(sys.modules,{"soundfile":NS(SoundFile=lambda _: FakeStream())}):
            feature=read_prefix_flux("dummy.wav",6)
        self.assertIsNotNone(feature)
        self.assertAlmostEqual(feature[1],0.01)
        self.assertGreater(float(feature[0].max()),1)
