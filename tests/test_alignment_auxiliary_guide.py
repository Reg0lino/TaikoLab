import tempfile
from pathlib import Path
import unittest


class AuxiliaryGuideTests(unittest.TestCase):
    def test_turntables_are_alignment_only_even_on_drum_channel(self):
        import mido
        from taikolab.ingest.tab_sync import _parse_midi_unified
        with tempfile.TemporaryDirectory() as d:
            midi=Path(d)/"test.mid"
            mid=mido.MidiFile(ticks_per_beat=480)
            t=mid.add_track("Turntables")
            t.append(mido.Message("note_on", channel=9, note=36, velocity=90,time=0))
            t.append(mido.Message("note_off",channel=9,note=36,time=120))
            t=mid.add_track("Drums")
            t.append(mido.Message("note_on",channel=9,note=36,velocity=90,time=1920))
            t.append(mido.Message("note_off",channel=9,note=36,time=120))
            mid.save(midi)
            parsed=_parse_midi_unified(midi)
            bars,drums,vocals,guitars,guide=parsed
            self.assertEqual(parsed.auxiliary_onsets,(0,))
            self.assertEqual([(h.time_sec,h.drum_class) for h in drums],[(2.0,"kick")])
            self.assertEqual(vocals,[])
            self.assertEqual(guitars,[])
            self.assertEqual([item[0] for item in guide],[0,2.0])
            self.assertEqual(guide[0][2:],(38,True))
