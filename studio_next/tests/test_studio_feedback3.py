import unittest
import test_studio_b2a as f
from taikolab.arranger.mapper_drums import map_drum_hits
from taikolab.arranger.section_builder import MeasurePlan
from taikolab.schemas import DrumHit

class Feedback3Tests(unittest.TestCase):
    def test_cymbal_and_unknown_ratios_preserve_grid_and_core(self):
        c=f.StudioB2Tests();c.setUp()
        c.ov.enable_big_notes=False
        d=c.dur
        def track(i,pitch,offset):
            r=f.row("drums",i,[d*j+offset for j in range(8)])
            for e in r["events"]:e["pitch"]=pitch
            return r
        c.data["tracks"]=[track(0,36,0),track(1,49,0),track(2,49,d/4),track(3,90,d/2)]
        results=[]
        for ratio in (0.,1.):
            c.ov.isolated_cymbal_ka_ratio=ratio;c.ov.unknown_drum_ka_ratio=ratio
            chart=c.build(f.intent(("drums",),fidelity="preserve"))
            for m in chart.measures:
                self.assertEqual(m.notes[0],1)
                self.assertEqual(m.notes[len(m.notes)//4],2 if ratio else 1)
                self.assertEqual(m.notes[len(m.notes)//2],2 if ratio else 1)
            results.append([[n!=0 for n in m.notes] for m in chart.measures])
        self.assertEqual(*results)
    def test_audio_ratio_excludes_midi_backed_slots(self):
        c=f.StudioB2Tests();c.setUp()
        c.ov.audio_found_ka_ratio=1.
        hits=[DrumHit(time_sec=0,drum_class="kick",velocity=.9,source="tab"),
              DrumHit(time_sec=c.dur/4,drum_class="kick",velocity=.9,source="dsp")]
        plans=[MeasurePlan(i,"drums",enable_big_notes=False) for i in range(8)]
        m=map_drum_hits(hits,c.slots,plans,c.cfg,c.ov)
        self.assertEqual(m[(0,0)].note_type,1)
        self.assertEqual(m[(0,4)].note_type,2)
