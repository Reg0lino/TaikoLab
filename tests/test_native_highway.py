"""Synthetic highway movement, clock and click scheduling contracts."""
from unittest import TestCase
from taikolab.schemas import ChartDifficulty,ChartMeasure
from taikolab.ui.native.highway_model import HighwayTrack,PlaybackClock,AudioClock,HitCursor
from taikolab.ui.native.hit_audio import click_wave,RATE


def track():
    course=ChartDifficulty(difficulty="oni",measures=[
        ChartMeasure(measure_idx=0,start_sec=0,end_sec=2,bpm=120,notes=[1,2,5,0]),
        ChartMeasure(measure_idx=1,start_sec=2,end_sec=3.5,bpm=120,numerator=3,
                     scroll=2.,notes=[8,4,0])])
    return HighwayTrack(course,.1,101.343)


class HighwayTests(TestCase):
    def test_distances_and_roll_crosses_bar(self):
        t=track()
        self.assertAlmostEqual(t.note_times[0],.1)
        self.assertAlmostEqual(t.note_times[-1],2.6)
        self.assertAlmostEqual(t.distance_at(.1),0.)
        self.assertAlmostEqual(t.distance_at(2.1),t.segments[1].distance)
        self.assertGreater(t.segments[1].speed,t.segments[0].speed)
        lo=t.distance_at(1.9);hi=t.distance_at(2.2)
        self.assertEqual(len(t.visible_rolls(lo,hi)),1)
        self.assertEqual(t.visible_notes(t.distance_at(2.2),t.distance_at(3.2))[0][2],4)

    def test_cursor_never_repeats_and_skips_discontinuities(self):
        c=HitCursor(track());c.reset(.05)
        self.assertEqual([n[2] for n in c.advance(.12)],[1])
        self.assertEqual(c.advance(.14),[])
        self.assertEqual(c.advance(.65),[])
        self.assertEqual(c.advance(.2),[])
        c.reset(.55)
        self.assertEqual([n[2] for n in c.advance(.65)],[2])
        self.assertEqual(c.advance(.65),[])

    def test_interpolation_bounded_and_seek(self):
        c=PlaybackClock();c.reset(2.,10.)
        self.assertAlmostEqual(c.sample(2.,10.05),2.05)
        self.assertAlmostEqual(c.sample(2.,11.),2.)
        self.assertAlmostEqual(c.sample(7.,11.1),7.)
        self.assertAlmostEqual(c.sample(1.,11.2),1.)

    def test_clicks_are_short_distinct_pcm(self):
        self.assertNotEqual(click_wave(1),click_wave(2))
        for code in (1,2,3,4):
            raw=click_wave(code);self.assertLess(len(raw),RATE*.1*2);self.assertEqual(raw[:2],b"\0\0")

    def test_distance_inverse_and_coarse_media_updates(self):
        t=track()
        for time in (-.2,.1,.8,2.1,2.4,3.6,4.):
            self.assertAlmostEqual(t.time_at_distance(t.distance_at(time)),time)
        c=PlaybackClock();a=AudioClock();c.reset(0.,0.);a.reset(0.,0.)
        visual=[];audio=[]
        for i in range(1,145):
            now=i/144;raw=int(now*4)/4
            visual.append(c.sample(raw,now));audio.append(a.sample(raw,now))
        self.assertTrue(all(b>=a for a,b in zip(visual,visual[1:])))
        self.assertTrue(all(b>=a for a,b in zip(audio,audio[1:])))
        self.assertGreater(visual[-1],.95)
        self.assertLess(max(b-a for a,b in zip(visual,visual[1:])),.02)

    def test_gain_beyond_unity(self):
        import struct
        normal=struct.unpack("<"+"h"*(len(click_wave(1))//2),click_wave(1))
        loud=struct.unpack("<"+"h"*(len(click_wave(1,2))//2),click_wave(1,2))
        self.assertGreater(sum(n*n for n in loud),sum(n*n for n in normal))

    def test_native_toolbar_and_canvas_when_qt_available(self):
        import importlib.util,os
        if not importlib.util.find_spec("PySide6"):self.skipTest("native-ui extra not installed")
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from PySide6.QtWidgets import QApplication
        from taikolab.ui.native.preview_panel import PreviewPanel
        app=QApplication.instance() or QApplication([])
        panel=PreviewPanel(lambda:None)
        self.assertIs(panel.lane,panel.highway.canvas)
        self.assertEqual(panel.audition.volume.value(),30)
        self.assertEqual(panel.highway.volume.value(),200)
        self.assertEqual(panel.highway.volume.maximum(),500)
        self.assertEqual([d for _,d in panel.edit_tool.items],[None,1,2,3,4,0])
        t=track()
        panel.highway.set_courses(ChartDifficulty(difficulty="oni",measures=[b.measure for b in t.segments]),None,.1,101.343,True)
        panel.lane.resize(800,260)
        self.assertEqual(len(panel.lane._view()[-1]),1)
        self.assertFalse(panel.highway.compare.isEnabled())
        panel.lane.grab()
        panel.close()
        panel.deleteLater()
        app.processEvents()
