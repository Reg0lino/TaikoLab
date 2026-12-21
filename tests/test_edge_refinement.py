import unittest
from unittest.mock import patch
from types import SimpleNamespace as NS
import numpy as np

from taikolab.ingest.alignment.edge_refinement import (
    Features, choose_shift, candidate_knots, _weights, pitched_attacks,
    refine_edges, _drums_nonregress, chord_states,
)


def feature_for(times, pitches, duration=50., step=.005):
    length=round(duration/step)+1
    env=np.zeros(length)
    chroma=np.zeros((12,length))
    for t,p in zip(times,pitches):
        i=round(t/step)
        if 0<=i<length:
            env[max(0,i-1):i+2]=1.
            chroma[p,i+7:i+25]=1.
    return Features(0,step,env,chroma)


def fixture():
    times=np.cumsum([.31,.48,.37,.61,.45,.22,.56,.33,.41,.27,.63,.36,.49,.57,.38,
                     .28,.42,.34,.66,.29,.46,.54,.37,.23,.51,.38,.47,.33,.58,.43])
    pitches=np.array([0,3,7,2,5,10,1,4,9,6,8,11,4,2,5,8,0,7,2,9,6,5,4,11,3,8,9,1,6,0])
    weights=np.eye(12)[pitches]
    return times,pitches,weights


class EdgeRefinementTests(unittest.TestCase):
    def test_intro_candidate(self):
        t,p,w=fixture()
        m=a=np.array([0.,20.,40.])
        f=feature_for(t+.27*_weights(t,0,16,"intro"),p)
        r=choose_shift(t,w,m,a,0,16,"intro",f)
        self.assertAlmostEqual(r.delta,.27,delta=.035,msg=r.reason)
        cm,ca=candidate_knots(m,a,0,16,"intro",r.delta)
        self.assertEqual(np.interp(20,cm,ca),20)
        self.assertEqual(np.interp(40,cm,ca),40)

    def test_tail_candidate(self):
        t,p,w=fixture()
        t+=23
        m=a=np.array([0.,20.,40.])
        f=feature_for(t-.24*_weights(t,20,40,"tail"),p)
        r=choose_shift(t,w,m,a,20,40,"tail",f)
        self.assertAlmostEqual(r.delta,-.24,delta=.035,msg=r.reason)
        cm,ca=candidate_knots(m,a,20,40,"tail",r.delta)
        self.assertEqual(np.interp(15,cm,ca),15)
        self.assertAlmostEqual(np.interp(40,cm,ca),40+r.delta)

    def test_flat_and_ambiguous_not_accepted(self):
        t,p,w=fixture()
        m=a=np.array([0.,20.,40.])
        f=Features(0,.01,np.ones(5000),np.ones((12,5000)))
        self.assertEqual(choose_shift(t,w,m,a,0,16,"intro",f).delta,0)

    def test_no_pitched_evidence(self):
        t,w=pitched_attacks([(0,1,36,True),(1,2,48,False),(1,2,60,False)],0,3)
        self.assertEqual(t.tolist(),[1.])
        self.assertEqual(w[0,0],1)

    def test_chord_states_do_not_discard_shared_root(self):
        w = np.zeros((3,12))
        for i, chord in enumerate(((0,4,7),(0,3,7),(0,5,9))):
            w[i,list(chord)] = 1/3
        self.assertEqual(len(set(np.argmax(w,axis=1))),1)
        self.assertEqual(chord_states(w),3)

    def test_repetitive_riff_multiband(self):
        t,_,w=fixture()
        w=np.tile(np.eye(12)[0],(len(t),1))
        m=a=np.array([0.,20.,40.])
        f=feature_for(t+.27*_weights(t,0,16,"intro"),np.zeros(len(t),dtype=int))
        f=Features(f.origin,f.step,f.onset,f.chroma,np.vstack([f.onset]*3))
        result=choose_shift(t,w,m,a,0,16,"intro",f)
        self.assertAlmostEqual(result.delta,.27,delta=.035,msg=result.reason)
        self.assertIn("multiband",result.reason)

    def test_repetitive_riff_single_band_not_enough(self):
        t,_,w=fixture()
        w=np.tile(np.eye(12)[0],(len(t),1))
        m=a=np.array([0.,20.,40.])
        f=feature_for(t+.27*_weights(t,0,16,"intro"),np.zeros(len(t),dtype=int))
        bands=np.vstack([f.onset,np.zeros_like(f.onset),np.zeros_like(f.onset)])
        f=Features(f.origin,f.step,f.onset,f.chroma,bands)
        self.assertEqual(choose_shift(t,w,m,a,0,16,"intro",f).delta,0)

    def test_repetitive_riff_ambiguous_periodic(self):
        t=np.arange(.5,14,.25)
        w=np.tile(np.eye(12)[0],(len(t),1))
        m=a=np.array([0.,20.,40.])
        f=feature_for(np.arange(0,20,.25),np.zeros(80,dtype=int))
        f=Features(f.origin,f.step,f.onset,f.chroma,np.vstack([f.onset]*3))
        self.assertEqual(choose_shift(t,w,m,a,0,16,"intro",f).delta,0)

    def test_drum_veto(self):
        m=a=np.array([0.,10.,20.])
        hits=[NS(time_sec=1.,drum_class="kick"),NS(time_sec=2.,drum_class="snare")]
        cm,ca=candidate_knots(m,a,0,10,"intro",.4)
        self.assertFalse(_drums_nonregress(m,a,cm,ca,hits,hits,0,10))

    def test_tail_gap_retry_freezes_earlier_bars(self):
        from taikolab.ingest.alignment.edge_refinement import EdgeChoice
        bars=[(float(i),float(i+1),240.,4,4) for i in range(40)]
        m=a=np.arange(41,dtype=float)
        # Wide tail has a clear attack gap before a dense final phrase.
        t=np.r_[np.arange(28.2,32,.2),np.arange(33.2,39.6,.2)]
        guide=[(float(x),float(x+.10),60,False) for x in t]
        f=feature_for(t,np.zeros(len(t),dtype=int))
        calls=[]
        def choose(t,w,m,a,lo,hi,edge,feature,geometry):
            calls.append((lo,hi,edge))
            if edge=="tail" and lo>=33:
                self.assertTrue(geometry(.1))
                return EdgeChoice(.1,"accepted synthetic phrase")
            return EdgeChoice(0.,"unchanged synthetic wide window")
        with patch("taikolab.ingest.alignment.edge_refinement.choose_shift",side_effect=choose):
            cm,ca,logs=refine_edges(None,m,a,bars,guide,[],[],42,reader=lambda *_:f)
        self.assertTrue(any("tail phrase: accepted" in msg for msg in logs),logs)
        self.assertEqual(np.interp(32,cm,ca),32.)
        self.assertAlmostEqual(np.interp(40,cm,ca),40.1)

    def test_refine_two_edges_with_frozen_middle(self):
        t,p,w=fixture()
        # 40 one-second bars; independently generated two edges.
        bars=[(float(i),float(i+1),240.,4,4) for i in range(40)]
        m=a=np.arange(41,dtype=float)
        ht=t[t<11]
        hp=p[:len(ht)]
        tt=t+27
        tp=p
        # Tail window 28..40; keep only attacks in it.
        valid=tt>=28
        tt,tp=tt[valid],tp[valid]
        guide=[(float(x),float(x+.15),60+int(y),False) for x,y in zip(np.r_[ht,tt],np.r_[hp,tp])]
        f=feature_for(np.r_[ht+.24*_weights(ht,0,12,"intro"),tt-.23*_weights(tt,28,40,"tail")],np.r_[hp,tp])
        cm,ca,logs=refine_edges(None,m,a,bars,guide,[],[],42,reader=lambda *_:f)
        self.assertEqual(np.interp(20,cm,ca),20)
        self.assertTrue(any("accepted" in s for s in logs),logs)

if __name__=="__main__":
    unittest.main()
