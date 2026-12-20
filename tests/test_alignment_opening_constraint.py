import unittest
from types import SimpleNamespace as NS
import numpy as np

from taikolab.ingest.alignment.intro_guard import (
    OpeningConstraint, guard_intro, make_opening_constraint, opening_valid,
)


def fixture():
    edges=np.array([0.,1.071,2.143]+[2.143+1.25*j for j in range(1,7)])
    bars=[(s,e,240/(e-s),4,4) for s,e in zip(edges,edges[1:])]
    hits=[NS(time_sec=float(s+d),drum_class=c) for s,e,*_ in bars[2:]
          for d,c in [(0,"kick"),(.30,"snare"),(.62,"kick"),(.94,"snare")]]
    onset_times=np.linspace(0,2.0,16)
    guide=[(float(t),float(t+.03),38,True) for t in onset_times]
    return edges,bars,hits,guide


class OpeningConstraintTests(unittest.TestCase):
    def test_nonempty_prefix_never_accepts_negative_or_half_rate(self):
        m,bars,hits,guide=fixture()
        opening=make_opening_constraint(bars,hits,guide,None)
        self.assertEqual(opening.prefix_index,2)
        self.assertIsNone(opening.max_start_sec)
        self.assertTrue(opening_valid(m,m+0.2,bars,opening))
        self.assertFalse(opening_valid(m,m-2.318,bars,opening))
        compressed=m+1.46
        compressed[:3]=[2.406,2.982,3.603]
        self.assertFalse(opening_valid(m,compressed,bars,opening))

    def test_quiet_auxiliary_opening_seeds_near_audio_start(self):
        m,bars,hits,guide=fixture()
        env=np.zeros(1000)
        # Quiet scratch sequence begins at .14s. Later drum transients
        # have larger novelty but must not supply the start seed.
        for t,*_ in guide:
            env[round((t+.14-.01)/.01)]=.8
        env[250:900:20]=2
        opening=make_opening_constraint(bars,hits,guide,(env,.01,.01))
        self.assertIsNotNone(opening.max_start_sec)
        self.assertLess(opening.max_start_sec,.8)
        self.assertLess(abs(opening.seed_sec-.14),.08)
        self.assertFalse(opening_valid(m,m+2.406,bars,opening))

    def test_audio_cluster_inside_prefix_is_not_drum_entry_anchor(self):
        m,bars,hits,guide=fixture()
        opening=OpeningConstraint(2,.14,.6,.8)
        actual=[NS(time_sec=t,drum_class="kick") for t in [.14,.30,.50,.70]]
        actual += [NS(time_sec=h.time_sec+.14,drum_class=h.drum_class) for h in hits]
        mm,aa,logs=guard_intro(m,m+.14,bars,hits,actual,
                              auxiliary_onsets=[n[0] for n in guide],opening=opening)
        np.testing.assert_allclose(aa,m+.14)
        self.assertTrue(any("inside authored" in line for line in logs),logs)
        self.assertTrue(opening_valid(mm,aa,bars,opening))

    def test_no_constraint_for_empty_prefix_or_core_first_bar(self):
        m,bars,hits,guide=fixture()
        self.assertIsNone(make_opening_constraint(bars,hits,[],None))
        hits.insert(0,NS(time_sec=0,drum_class="kick"))
        self.assertIsNone(make_opening_constraint(bars,hits,guide,None))


class OpeningSolverTests(unittest.TestCase):
    def test_real_rolling_dp_does_not_accept_negative_intro_seed(self):
        from taikolab.ingest.tab_sync import _solve_bars_rolling_dp
        m,bars,hits,guide=fixture()
        actual=[NS(time_sec=t,drum_class="kick") for t in [.14,.30,.50,.70]]
        actual += [NS(time_sec=h.time_sec+.14,drum_class=h.drum_class) for h in hits]
        opening=OpeningConstraint(2,.14,.6,.8)
        result=_solve_bars_rolling_dp(bars,hits,actual,m[-1]+.6,pre_lag=-2.0,opening=opening)
        self.assertIsNotNone(result)
        mm,aa,pct=result
        self.assertTrue(opening_valid(mm,aa,bars,opening))
        self.assertGreater(pct,0)
        self.assertGreaterEqual(aa[0],-1e-8)
        self.assertGreater(aa[2],1.8)

    def test_rescue_keeps_opening_and_first_drum_anchor(self):
        from taikolab.ingest.tab_sync import _rescue_broken_dp_islands
        m,bars,hits,guide=fixture()
        prior=m+.14
        prior[3:5]+=.16
        actual=[NS(time_sec=h.time_sec+.14,drum_class=h.drum_class) for h in hits]
        opening=OpeningConstraint(2,.14,.6,.8)
        rescued,_=_rescue_broken_dp_islands(bars,prior,hits,actual,m[-1]+.6,
                                           opening=opening)
        np.testing.assert_array_equal(rescued[:3],prior[:3])
        self.assertTrue(opening_valid(m,rescued,bars,opening))
