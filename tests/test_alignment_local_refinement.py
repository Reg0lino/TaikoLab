from types import SimpleNamespace as NS
import unittest
import numpy as np

from taikolab.ingest.alignment.local_refinement import (
    class_audit, polish_local_drift,
)


def fixture(shift=.03,center=4):
    m=np.arange(0,10.01,1)
    bars=[(s,e,240,4,4) for s,e in zip(m,m[1:])]
    midi=[NS(time_sec=float(s+d),drum_class=c) for s,e,*_ in bars
          for d,c in [(0,"kick"),(.125,"snare"),(.25,"kick"),(.375,"snare"),
                      (.5,"kick"),(.625,"snare"),(.75,"kick"),(.875,"snare")]]
    real=[NS(time_sec=h.time_sec+shift*max(0,1-abs(h.time_sec-center)),
             drum_class=h.drum_class) for h in midi]
    fps=200
    flux={"fps":fps,"low":np.zeros(2200),"mid":np.zeros(2200)}
    for h in real:
        k=round(h.time_sec*fps)
        band="low" if h.drum_class=="kick" else "mid"
        flux[band][k]=1
        if k>0:
            flux[band][k-1]=.60
        flux[band][k+1]=.60
    return m,bars,midi,real,flux


class LocalRefinementTests(unittest.TestCase):
    def test_small_consistent_drift_corrected_with_anchors_unchanged(self):
        m,bars,midi,real,flux=fixture()
        r=polish_local_drift(m,m,bars,midi,real,flux,protected_through=2)
        self.assertTrue(r.changed,r.reason)
        self.assertIn((4,.03),r.changed)
        self.assertGreater(r.after.hits20,r.before.hits20)
        self.assertGreaterEqual(r.after.hits35,r.before.hits35)
        np.testing.assert_allclose(r.audio_knots[:3],m[:3])
        self.assertEqual(r.audio_knots[-1],m[-1])
        self.assertTrue(np.all(np.diff(r.audio_knots)>0))

    def test_correct_warp_unchanged(self):
        m,bars,midi,real,flux=fixture(0)
        r=polish_local_drift(m,m,bars,midi,real,flux)
        self.assertFalse(r.changed)
        np.testing.assert_array_equal(r.audio_knots,m)

    def test_protected_opening_unchanged(self):
        m,bars,midi,real,flux=fixture(.03,center=2)
        r=polish_local_drift(m,m,bars,midi,real,flux,protected_through=3)
        self.assertFalse(r.changed)
        np.testing.assert_array_equal(r.audio_knots,m)

    def test_no_independent_flux_no_correction(self):
        m,bars,midi,real,flux=fixture()
        self.assertFalse(polish_local_drift(m,m,bars,midi,real,None).changed)

    def test_flux_disagrees_with_transcriber_reject(self):
        m,bars,midi,real,_=fixture()
        _,_,_,_,flux=fixture(0)
        r=polish_local_drift(m,m,bars,midi,real,flux)
        self.assertFalse(r.changed)

    def test_class_audit_never_reuses_or_swaps_hits(self):
        expected=[NS(time_sec=1,drum_class="kick"),NS(time_sec=1.01,drum_class="kick"),
                  NS(time_sec=2,drum_class="snare")]
        actual=[NS(time_sec=1.005,drum_class="kick"),NS(time_sec=2,drum_class="kick")]
        a=class_audit(expected,actual,[(0,4,120,4,4,0,4)])
        self.assertIn("1/3 MIDI",a[0])
        self.assertIn("50.0% precision",a[0])
