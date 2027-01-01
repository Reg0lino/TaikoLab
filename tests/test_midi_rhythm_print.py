"""A6 synthetic source evidence and transactional rhythm print."""
import unittest
from fractions import Fraction
from unittest.mock import patch

from taikolab.arranger.rhythm_print import (
    RhythmPrintRequest, preview_midi_rhythm_print, apply_midi_rhythm_print,
)
from taikolab.source_intent import MidiSelection
from taikolab.schemas import ChartDifficulty, ChartMeasure, TaikoChart, SongOverrides
from test_sprint15h_section_routing import fixture,row,BASS,DRUMS,DIGEST


def locations(course):
    return {(i,Fraction(j,len(m.notes))):n for i,m in enumerate(course.measures)
            for j,n in enumerate(m.notes) if n}


class RhythmPrintTests(unittest.TestCase):
    def setUp(self):
        self.cfg,self.base,self.analysis,self.data=fixture()
        self.ov=SongOverrides(song_id="synthetic")
        self.chart=TaikoChart(title="Synthetic",wave_filename="audio.wav",base_bpm=120,
            courses=[ChartDifficulty(difficulty=d,measures=[
                ChartMeasure(measure_idx=i,start_sec=i*2,end_sec=(i+1)*2,bpm=120,
                             notes=[0]*16) for i in range(4)]) for d in ("oni","hard")])
        self.course=self.chart.courses[0]
        self.data["tracks"]=[
            row(BASS,"bass",[(.25,120,.1),(.5,120,.1),(.75,120,.1),(2.5,120,.1)]),
            row(DRUMS,"drums",[(.25,120,.1),(.625,120,.1)])]
        self.grid_patch=patch("taikolab.arranger.rhythm_print.build_base_and_warped_slots",
                              side_effect=lambda *_:(self.base,self.base))
        self.ref_patch=patch("taikolab.arranger.rhythm_print.references",side_effect=lambda *_:self.data)
        self.grid_patch.start();self.ref_patch.start()
        self.addCleanup(self.grid_patch.stop);self.addCleanup(self.ref_patch.stop)

    def request(self,**kw):
        args={"difficulty":"oni","midi":MidiSelection(sha256=DIGEST,track_ids=(BASS,)),
              "start_sec":.2,"end_sec":.9}
        args.update(kw)
        return RhythmPrintRequest(**args)

    def preview(self,request):
        return preview_midi_rhythm_print(self.analysis,self.cfg,self.ov,self.chart,request)

    def apply(self,request,token):
        return apply_midi_rhythm_print(self.analysis,self.cfg,self.ov,self.chart,request,token)

    def test_merge_exact_selected_attacks_and_preserve_existing(self):
        self.course.measures[0].notes[4]=2
        self.course.measures[0].notes[12]=3
        before=self.chart.model_dump_json();original=self.ov.model_dump_json()
        req=self.request()
        p=self.preview(req)
        self.assertEqual(p.report["attacks"],3)
        self.assertEqual(p.report["existing_hit_collisions"],1)
        self.assertEqual(p.report["inserted"],2)
        new,ov,_=self.apply(req,p.token)
        self.assertEqual(locations(new.courses[0]),{(0,Fraction(1,8)):1,(0,Fraction(1,4)):2,
                      (0,Fraction(3,8)):1,(0,Fraction(3,4)):3})
        self.assertEqual(ov.note_edits,{"oni:0:p1/8":1,"oni:0:p3/8":1})
        self.assertEqual(new.courses[1],self.chart.courses[1])
        self.assertEqual(self.chart.model_dump_json(),before)
        self.assertEqual(self.ov.model_dump_json(),original)

    def test_replace_partial_bar_preserves_outside_and_ledger(self):
        self.course.measures[0].notes[0]=3
        self.course.measures[0].notes[3]=2
        self.course.measures[0].notes[4]=4
        self.course.measures[0].notes[12]=2
        self.ov.note_edits={"oni:0:p3/16":2,"oni:0:p1/4":4,"oni:0:p3/4":2,"hard:0:p1/4":2}
        req=self.request(mode="replace",color="ka")
        p=self.preview(req)
        new,ov,_=self.apply(req,p.token)
        self.assertEqual(locations(new.courses[0]),{(0,Fraction(0)):3,(0,Fraction(1,8)):2,
                        (0,Fraction(1,4)):2,(0,Fraction(3,8)):2,(0,Fraction(3,4)):2})
        self.assertEqual(ov.note_edits["oni:0:p3/16"],0)
        self.assertEqual(ov.note_edits["oni:0:p1/4"],2)
        self.assertEqual(ov.note_edits["oni:0:p3/4"],2)
        self.assertEqual(ov.note_edits["hard:0:p1/4"],2)
        self.assertEqual(p.report["removed"],1)
        self.assertEqual(p.report["recolored"],1)

    def test_custom_subdivision_preserves_rational_external_notes(self):
        self.course.measures[0].notes[15]=4
        self.data["tracks"][0]["events"]=[dict(time_sec=1/3,pitch=60,velocity=100,duration_sec=.1)]
        req=self.request(cells_per_quarter=6)
        p=self.preview(req)
        new,ov,_=self.apply(req,p.token)
        self.assertEqual(len(new.courses[0].measures[0].notes),48)
        self.assertEqual(locations(new.courses[0]),{(0,Fraction(1,6)):1,(0,Fraction(15,16)):4})
        self.assertEqual(ov.note_edits,{"oni:0:p1/6":1})
        self.assertEqual(new.courses[0].measures[1],self.course.measures[1])

    def test_collisions_and_boundary_rejections_reported(self):
        self.data["tracks"][0]["events"].append(dict(time_sec=.26,pitch=60,velocity=100,duration_sec=.1))
        req=self.request(midi=MidiSelection(sha256=DIGEST,track_ids=(BASS,DRUMS)),end_sec=.76)
        p=self.preview(req)
        self.assertEqual(p.report["attacks"],6)
        self.assertEqual(p.report["same_cell_collisions"],2)
        self.assertEqual(p.report["distinct_onset_collisions"],1)
        self.assertEqual(p.report["quantized_unique_cells"],4)
        self.assertGreater(p.report["max_snap_error_ms"],0)
        self.data["tracks"][0]["events"].append(dict(time_sec=.79,pitch=60,velocity=100,duration_sec=.1))
        self.assertEqual(self.preview(req).report["boundary_rejections"],0)
        req=self.request(start_sec=.26,end_sec=.9)
        self.assertEqual(self.preview(req).report["boundary_rejections"],1)

    def test_warped_clock_and_stale_preview(self):
        for m in self.course.measures:
            m.start_sec+=1;m.end_sec+=1
        req=self.request(start_sec=1.2,end_sec=1.9)
        p=self.preview(req)
        self.assertEqual(p.report["attacks"],3)
        self.course.measures[1].notes[0]=1
        with self.assertRaisesRegex(ValueError,"stale"):self.apply(req,p.token)

    def test_midi_identity_roll_protection_empty_replace_legacy(self):
        bad=self.request(midi=MidiSelection(sha256="b"*64,track_ids=(BASS,)))
        with self.assertRaisesRegex(ValueError,"fingerprint"):self.preview(bad)
        with self.assertRaisesRegex(ValueError,"empty replacement"):self.preview(self.request(start_sec=1,end_sec=1.9,mode="replace"))
        self.course.measures[0].notes[0]=5
        self.course.measures[1].notes[0]=8
        with self.assertRaisesRegex(ValueError,"intersects"):self.preview(self.request())
        self.course.measures[0].notes[0]=0
        self.course.measures[1].notes[0]=0
        self.ov.note_edits={"oni:0:6":1}
        with self.assertRaisesRegex(ValueError,"legacy slot"):self.preview(self.request())

    def test_real_source_grid_and_noop_reprint(self):
        self.grid_patch.stop()
        req=self.request()
        p=self.preview(req)
        chart,ov,_=self.apply(req,p.token)
        self.chart,self.ov=chart,ov
        second=self.preview(req)
        self.assertEqual(second.report["existing_hit_collisions"],3)
        self.assertFalse(second.changes)

    def test_stale_reference_and_playability_diagnostics(self):
        self.cfg.hori.min_gap_ms_oni=300
        req=self.request()
        p=self.preview(req)
        self.assertGreater(p.report["playability"]["new_hits_below_course_gap"],0)
        self.data["tracks"][0]["events"][0]["time_sec"]+=.005
        with self.assertRaisesRegex(ValueError,"stale"):self.apply(req,p.token)
        q=self.preview(req)
        new,_,_=self.apply(req,q.token)
        self.assertEqual(len(locations(new.courses[0])),3)
