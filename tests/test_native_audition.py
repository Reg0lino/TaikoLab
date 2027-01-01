"""Audition helper contracts, using only synthetic timing."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from taikolab.ui.native.audition_model import audio_offset, audio_path, bar_at, grid_at_fraction


class AuditionTests(TestCase):
    def test_effective_offset_not_double_applied(self):
        course=SimpleNamespace(measures=[SimpleNamespace(start_sec=2.)])
        self.assertAlmostEqual(audio_offset(SimpleNamespace(offset_sec=2.125),course),.125)
        self.assertAlmostEqual(audio_offset(SimpleNamespace(offset_sec=1.8),course),-.2)

    def test_variable_meter_navigation_with_gaps(self):
        starts=[1.,2.5,5.]
        ends=[2.5,4.,7.]
        for time,expected in [(0,None),(1,0),(2.499,0),(2.5,1),(4,None),(5,2),(7,None)]:
            with self.subTest(time=time):self.assertEqual(bar_at(starts,ends,time),expected)
        self.assertEqual(grid_at_fraction(2.5,5.,.5),3.75)
        self.assertEqual(grid_at_fraction(2.5,5.,1.5),5.)

    def test_uses_original_analysis_audio(self):
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            context=SimpleNamespace(folder=folder,analysis=SimpleNamespace(audio_path="audio_clean.wav"))
            with self.assertRaisesRegex(ValueError,"missing"):audio_path(context)
            wav=folder/"audio_clean.wav";wav.touch()
            (folder/"export.wav").touch()
            self.assertEqual(audio_path(context),wav.resolve())
