from dataclasses import dataclass
from types import SimpleNamespace as NS
import unittest

import numpy as np

from taikolab.ingest.alignment.artifact import capture_artifact
from taikolab.ingest.alignment.pin_repair import (
    build_pin_templates, solve_source_pins, verify_pin_grid,
)
from taikolab.ingest.alignment.score_map import build_score_map


DRUM_MAP = {36:"kick", 38:"snare"}


def fixture():
    positions = [(480,36),(1440,38),(2160,36),(2400,38),(2640,36),
                 (2880,38),(3120,36),(3360,38)]
    messages, previous = [], 0
    for tick, pitch in positions:
        messages.append(NS(type="note_on", time=tick-previous, channel=9, note=pitch, velocity=90))
        previous = tick
    messages.append(NS(type="end_of_track", time=5760-previous))
    score = build_score_map(NS(type=1,ticks_per_beat=480,tracks=[messages]),source_sha256="a"*64)
    return capture_artifact(
        score=score,track_names=["Drums"],solver_bars=[(0,2,120,4,4),(2,4,120,4,4),(4,6,120,4,4)],
        warped_bars=[(0,2,120,4,4,0,2),(2,4,120,4,4,2,2),(4,6,120,4,4,4,2)],
        kept_indices=[0,1,2],score_knots=[0,6],audio_knots=[0,6],
        reference_duration=6,solver="manual-offset",ingest_mode="cpu_hpss",
        alignment_id="case",analysis_bytes=b"{}",audio_sha256="b"*64,input_audio_sha256="c"*64,
    )


@dataclass
class Slot:
    measure_idx: int
    start_sec: float
    end_sec: float
    numerator: int = 4
    denominator: int = 4


class SourcePinsTests(unittest.TestCase):
    def test_uneven_counts_offbeat_first_hit_and_silent_bar(self):
        t = build_pin_templates(fixture(),0,3,DRUM_MAP,())
        self.assertEqual([len(x.events) for x in t],[2,6,0])
        self.assertEqual([x.fraction for x in t[0].events],[0.25,0.75])
        self.assertEqual(t[1].events[0].fraction,0.125)
        self.assertEqual(len({e.source_id for bar in t for e in bar.events}),8)

    def test_grid_gate_ignores_dragged_edges_but_rejects_topology(self):
        a = fixture()
        slots = [Slot(0,0,2),Slot(1,2,4),Slot(2,4,6)]
        verify_pin_grid(a,slots,[(4,4)]*3,3,0,2)
        with self.assertRaises(ValueError):
            verify_pin_grid(a,[Slot(0,0,1),Slot(1,1,4),slots[2]],[(4,4)]*3,3,0,2)
        with self.assertRaises(ValueError):
            verify_pin_grid(a,slots,[(4,4),(3,4),(4,4)],3,0,2)

    def test_clipped_or_ambiguous_span_is_refused(self):
        a=fixture()
        b=a.output_bars[0].model_copy(update={"audio_start_sec":0.05})
        altered=a.model_copy(update={"output_bars":(b,*a.output_bars[1:])})
        with self.assertRaisesRegex(ValueError,"clipped"):
            build_pin_templates(altered,0,2,DRUM_MAP,())

    def test_synthetic_local_drift_exact_pins_and_offset(self):
        templates=build_pin_templates(fixture(),0,2,DRUM_MAP,())
        fps=200
        flux={"fps":fps,"low":np.zeros(1500),"mid":np.zeros(1500)}
        true=[0.0,1.7,4.0]
        offset=0.125
        for i,t in enumerate(templates):
            for e in t.events:
                position=(true[i]+(true[i+1]-true[i])*e.fraction+offset)*fps
                arr=flux["low" if e.drum_class=="kick" else "mid"]
                arr[:] += np.exp(-0.5*((np.arange(len(arr))-position)/1.2)**2)
        previous=[0.0,2.4,4.0,6.0]
        result=solve_source_pins(previous,0,2,templates,flux,offset_sec=offset)
        self.assertEqual([result[0],result[2],result[3]],[0.0,4.0,6.0])
        self.assertLess(abs(result[1]-1.7),0.03)
        self.assertEqual(previous,[0.0,2.4,4.0,6.0])
        # Re-solving must still use the same original membership.
        again=solve_source_pins(result,0,2,templates,flux,offset_sec=offset)
        self.assertEqual(again,result)

    def test_no_evidence_preserves_grid(self):
        templates=build_pin_templates(fixture(),0,2,DRUM_MAP,())
        previous=[0.0,2.3,4.0,6.0]
        flux={"fps":200,"low":np.zeros(1500),"mid":np.zeros(1500)}
        self.assertEqual(solve_source_pins(previous,0,2,templates,flux),previous)

    def test_intra_bar_tempo_retained_as_score_time_fraction(self):
        # The raw fraction is 3/4, but after a tempo change the note sits at 2/3 of score time.
        msgs=[NS(type="set_tempo",time=0,tempo=500000),
              NS(type="set_tempo",time=960,tempo=1000000),
              NS(type="note_on",time=480,channel=9,note=36,velocity=90),
              NS(type="end_of_track",time=480)]
        score=build_score_map(NS(type=1,ticks_per_beat=480,tracks=[msgs]),source_sha256="d"*64)
        a=capture_artifact(score=score,track_names=["Drums"],solver_bars=[(0,3,80,4,4)],
            warped_bars=[(0,3,80,4,4,0,3)],kept_indices=[0],score_knots=[0,3],audio_knots=[0,3],
            reference_duration=3,solver="manual-offset",ingest_mode="cpu_hpss",alignment_id="tempo",
            analysis_bytes=b"{}",audio_sha256="b"*64,input_audio_sha256="c"*64)
        self.assertEqual(a.source_events[0].bar_fraction,"3/4")
        self.assertAlmostEqual(build_pin_templates(a,0,1,DRUM_MAP,())[0].events[0].fraction,2/3)
