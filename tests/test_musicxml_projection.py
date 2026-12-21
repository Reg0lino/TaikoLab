from types import SimpleNamespace as NS
from fractions import Fraction as F
import unittest

from taikolab.ingest.alignment.musicxml_score import XmlScore,XmlPart,XmlMeasure,XmlNote
from taikolab.ingest.alignment.musicxml_projection import onset_evidence,project_geometry


def fixtures():
    notes=(XmlNote(F(0),F(1,4),"1","1",36,None,True,False,False,None,()),
           XmlNote(F(1,3),F(1,3),"1","1",48,None,True,False,False,(3,2),()))
    bars=tuple(XmlMeasure(i,str(i+1),(4,4),((2,4),(2,4)),F(4*i),F(4),False,notes,(),(),(),(),()) for i in range(3))
    x=XmlScore("x","test",(XmlPart("D","Drums",bars),),())
    mb=[NS(bar_id=i,start_tick=i*1920,end_tick=(i+1)*1920,numerator=4,denominator=4) for i in range(3)]
    ev=[NS(bar_id=i,tick=i*1920+t,pitch=p,channel=9)
        for i in range(3) for t,p in [(0,36),(160,50)]]
    m=NS(source_sha256="m",ticks_per_quarter=480,bars=mb,events=ev)
    sb=[NS(start_tick=str(i*1920),end_tick=str((i+1)*1920),
           start_sec=i*2,end_sec=(i+1)*2,numerator=4,denominator=4) for i in range(3)]
    a=NS(midi_sha256="m",ticks_per_quarter=480,source_bars=sb,output_bars=[])
    return x,m,a


def span(oi,i,start,end,*,n=4,lineage="contained",ids=None,clip=0):
    return NS(output_index=oi,source_bar_ids=(i,) if ids is None else ids,lineage=lineage,
              source_start_sec=start,source_end_sec=end,numerator=n,denominator=4,
              audio_start_sec=start+clip,audio_end_sec=end,full_audio_start_sec=start,
              full_audio_end_sec=end)


class ProjectionTests(unittest.TestCase):
    def test_pitch_independent_onset_agreement(self):
        x,m,_=fixtures()
        r=onset_evidence(x,m,[1,2,3])
        self.assertEqual(r["xml_onset_coverage"],1)
        self.assertEqual(r["midi_pitch_agnostic_hit_coverage"],1)
        self.assertEqual(r["same_pitch_hits_at_paired_onsets"],3)
        self.assertEqual(r["likely_pitch_substitutions"],[{"xml_pitch":48,"midi_pitch":50,"count":3}])

    def test_dedup_and_missed_onset(self):
        x,m,_=fixtures()
        m.events.append(m.events[0])
        m.events[3].tick+=3
        r=onset_evidence(x,m,[1,2,3])
        self.assertEqual(r["midi_onsets"],6)
        self.assertEqual(r["matched_onsets"],5)

    def test_exact_split_omitted(self):
        x,m,a=fixtures()
        a.output_bars=[span(0,0,0,2),span(1,1,2,3,n=2),span(2,1,3,4,n=2)]
        r=project_geometry(x,m,[1,2,3],a,[NS(bar_idx=i,label=str(i)) for i in range(3)])
        self.assertEqual(r["exact_count"],1)
        self.assertEqual(r["split_or_shared_count"],1)
        self.assertEqual(r["omitted_with_notes"],1)
        self.assertEqual(r["output_meter_conflict_count"],2)
        self.assertEqual(r["tuplet_output_bars"],[1])
        self.assertEqual(len(r["gp_section_candidates"]),1)
        self.assertEqual(len(r["gp_sections_unresolved"]),2)

    def test_clipped_crossing_and_no_metadata(self):
        x,m,a=fixtures()
        a.output_bars=[span(0,0,0,2,clip=.1),span(1,1,2,6,lineage="crosses",ids=(1,2))]
        r=project_geometry(x,m,[1,2,3],a)
        self.assertEqual(r["unsafe_count"],3)
        self.assertEqual(r["exact_count"],0)
        self.assertEqual(r["tuplet_output_bars"],[])

    def test_stale_capture(self):
        x,m,a=fixtures()
        a.midi_sha256="other"
        with self.assertRaises(ValueError):
            project_geometry(x,m,[1,2,3],a)
        a.midi_sha256="m"
        a.source_bars[1].start_tick="100"
        with self.assertRaises(ValueError):
            project_geometry(x,m,[1,2,3],a)

    def test_empty_tail_not_authored(self):
        x,m,a=fixtures()
        a.output_bars=[span(i,i,i*2,(i+1)*2) for i in range(3)]
        r=project_geometry(x,m,[1,2,None],a)
        self.assertEqual(r["authored_bars"],2)
        self.assertEqual(r["unmapped_output_bars"],[3])

if __name__=="__main__":
    unittest.main()
