import unittest

from taikolab.arranger.quantizer import (
    build_base_and_warped_slots, build_measure_slots, midi_grid_problem,
    slots_to_empty_measures, time_to_measure_slot,
)
from taikolab.schemas import (
    BeatEvent, DownbeatMarker, MidiMeasureSpan, SongAnalysis, SongOverrides,
    TempoRegion,
)


def fixture():
    # Nine beat markers would previously trigger heuristic split. A 2/4
    # measure at 267 BPM is shorter than the generic minimum, and the final
    # bar is deliberately a different length from its predecessor.
    spans = [(0.17,2.42,9,8),(2.42,2.87,2,4),(2.87,4.03,4,4),
             (4.03,5.84,5,4)]
    beats, regions, grid = [], [], []
    for i,(s,e,n,d) in enumerate(spans):
        grid.append(MidiMeasureSpan(solver_bar_index=i,start_sec=s,end_sec=e,
                                    numerator=n,denominator=d))
        beats.extend(BeatEvent(time_sec=round(s+k*(e-s)/n,4),is_downbeat=k==0)
                     for k in range(n))
        regions.append(TempoRegion(start_sec=s,end_sec=e,bpm=240*n/(d*(e-s)),
                                   numerator=n,denominator=d))
    return SongAnalysis(song_id="odd",title="Odd",audio_path="mix.wav",duration_sec=6.5,
                        alignment_id="fixture",midi_measure_spans=tuple(grid),
                        beats=beats,tempo_regions=regions)


class MidiGridTests(unittest.TestCase):
    def test_odd_meter_and_short_measures_are_not_split_or_dropped(self):
        a=fixture()
        self.assertIsNone(midi_grid_problem(a))
        slots=build_measure_slots(a)
        self.assertEqual(len(slots),4)
        self.assertEqual([(s.numerator,s.denominator) for s in slots],
                         [(9,8),(2,4),(4,4),(5,4)])
        for s,b in zip(slots,a.midi_measure_spans):
            self.assertEqual((s.start_sec,s.end_sec),(b.start_sec,b.end_sec))
            self.assertAlmostEqual(240*s.numerator/(s.denominator*s.bpm),
                                   s.end_sec-s.start_sec,places=8)
        empty=slots_to_empty_measures(slots)
        self.assertEqual(len(empty),4)
        self.assertEqual(time_to_measure_slot(2.42,slots),(1,0))

    def test_manual_barlines_change_warped_not_base_and_preserve_meters(self):
        a=fixture()
        ov=SongOverrides(song_id="odd",barline_times=[0.17,2.4,2.9,4.03,5.84])
        base,warped=build_base_and_warped_slots(a,ov)
        self.assertEqual([s.start_sec for s in base],[b.start_sec for b in a.midi_measure_spans])
        self.assertEqual([s.start_sec for s in warped],ov.barline_times[:-1])
        self.assertEqual([(s.numerator,s.denominator) for s in base],
                         [(s.numerator,s.denominator) for s in warped])

    def test_custom_taps_keep_priority(self):
        a=fixture()
        ov=SongOverrides(song_id="odd",custom_downbeats=[
            DownbeatMarker(time_sec=0.2),DownbeatMarker(time_sec=1.2),
            DownbeatMarker(time_sec=2.2)])
        slots=build_measure_slots(a,ov)
        self.assertEqual(slots[0].start_sec,0.2)
        self.assertEqual(slots[1].start_sec,1.2)

    def test_stale_grid_and_legacy_identical_fallback(self):
        a=fixture()
        a.beats[0].time_sec=0.2
        self.assertIn("downbeats",midi_grid_problem(a))
        expected=build_measure_slots(a.model_copy(update={"midi_measure_spans":None}))
        self.assertEqual(build_measure_slots(a),expected)

    def test_gap_and_conflicting_meter_rejected(self):
        a=fixture()
        a.midi_measure_spans=(a.midi_measure_spans[0].model_copy(update={"end_sec":2.4}),
                              *a.midi_measure_spans[1:])
        self.assertIn("gap",midi_grid_problem(a))
        a=fixture()
        a.tempo_regions[0].numerator=4
        self.assertIn("meter",midi_grid_problem(a))

    def test_analysis_json_roundtrip_preserves_geometry(self):
        a=fixture()
        b=SongAnalysis.model_validate_json(a.model_dump_json())
        self.assertEqual(build_measure_slots(a),build_measure_slots(b))
        self.assertIsNone(midi_grid_problem(b))
