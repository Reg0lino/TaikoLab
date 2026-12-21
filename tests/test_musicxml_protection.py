from fractions import Fraction as F
from types import SimpleNamespace as NS
from pathlib import Path
import unittest

from taikolab.ingest.alignment.musicxml_score import XmlScore,XmlPart,XmlMeasure,XmlNote
from taikolab.ingest.alignment.musicxml_protection import validate_protection,gp_mapping


def fixture():
    notes=tuple(XmlNote(F(i,8),F(1,8),"1","1",51,None,True,False,False,None,()) for i in range(32))
    b=XmlMeasure(0,"1",(4,4),((4,4),),F(0),F(4),False,notes,(),(),(),(),())
    x=XmlScore("xml","test",(XmlPart("P","Drums",(b,)),),())
    m=NS(source_sha256="midi",ticks_per_quarter=480,
         bars=[NS(bar_id=0,start_tick=0,end_tick=1920,numerator=4,denominator=4)],
         events=[NS(bar_id=0,tick=i*60,pitch=59,channel=9) for i in range(32)],
         seconds_at=lambda tick: float(tick)/960)
    return x,m,[(0.,2.,120.,4,4)]


class ProtectionTests(unittest.TestCase):
    def test_same_onsets_different_pitch_accept(self):
        x,m,b=fixture()
        p=validate_protection(x,m,b)
        self.assertEqual(p.protected_indices,frozenset({0}))
        self.assertEqual(p.onset_coverage,(1.,1.))
        self.assertEqual(gp_mapping(p,{0:(4,4)}),(0,))
        self.assertIsNone(gp_mapping(p,{0:(3,4)}))

    def test_shifted_or_sparse_score_rejected(self):
        x,m,b=fixture()
        m.events[0:3]=[]
        with self.assertRaises(ValueError):
            validate_protection(x,m,b)

    def test_solver_bar_geometry_disagreement(self):
        x,m,b=fixture()
        with self.assertRaises(ValueError):
            validate_protection(x,m,[(0.,1.9,120.,4,4)])

    def test_empty_unmapped_tail_not_protected(self):
        x,m,b=fixture()
        m.bars.append(NS(bar_id=1,start_tick=1920,end_tick=2160,numerator=4,denominator=4))
        p=validate_protection(x,m,b+[(2.,4.,120.,4,4)])
        self.assertEqual(p.midi_to_xml,(1,None))
        self.assertEqual(gp_mapping(p,{0:(4,4)}),(0,None))
        self.assertEqual(p.protected_indices,frozenset({0}))

    def test_captured_grid_preserves_fine_density_without_meter_change(self):
        from taikolab.schemas import SongAnalysis, MidiMeasureSpan, BeatEvent, TempoRegion
        from taikolab.arranger.quantizer import build_measure_slots
        span = MidiMeasureSpan(solver_bar_index=0,start_sec=0,end_sec=2,numerator=4,denominator=4)
        analysis = SongAnalysis(song_id="fixture",title="fixture",audio_path="audio.wav",
            duration_sec=2,alignment_id="fixture",midi_measure_spans=(span,),
            beats=[BeatEvent(time_sec=0,is_downbeat=True)],
            tempo_regions=[TempoRegion(start_sec=0,end_sec=2,bpm=120,numerator=4,denominator=4)])
        old=build_measure_slots(analysis)[0]
        self.assertEqual(old.grid_size,16)
        analysis.midi_measure_spans=(span.model_copy(update={"musicxml_dense_grid":True}),)
        new=build_measure_slots(analysis)[0]
        self.assertEqual(new.grid_size,32)
        self.assertEqual((new.start_sec,new.end_sec,new.numerator,new.denominator,new.bpm),
                         (old.start_sec,old.end_sec,old.numerator,old.denominator,old.bpm))

    def test_production_dense_grid_and_split_hooks(self):
        from taikolab.ingest.tab_sync import _split_double_time_bars
        from taikolab.schemas import DrumHit
        bars=[(0.,2.,120.,4,4)]
        drums=[DrumHit(time_sec=i/16, drum_class="kick", velocity=.8, source="tab") for i in range(30)]
        self.assertEqual(len(_split_double_time_bars(bars,drums)),2)
        dense=set()
        self.assertEqual(_split_double_time_bars(bars,drums,protected_indices=frozenset({0}),retained_dense_starts=dense),bars)
        self.assertEqual(dense,{0.})

if __name__=="__main__":
    unittest.main()
