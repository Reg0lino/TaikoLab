"""Small real MIDI -> analysis -> quantizer regression; no model processing."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

from taikolab.arranger.quantizer import build_measure_slots, midi_grid_problem
from taikolab.ingest.alignment.artifact import load_alignment_artifact
from taikolab.schemas import StemPaths


class MidiGridImportTests(unittest.TestCase):
    def test_real_midi_preserves_9_8_2_4_and_4_4(self):
        import mido
        from taikolab.ingest import tab_sync

        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            audio=root/"mix.wav"
            with wave.open(str(audio),"wb") as stream:
                stream.setnchannels(1)
                stream.setsampwidth(2)
                stream.setframerate(8000)
                stream.writeframes(b"\0\0"*48000)
            midi=root/"score.mid"
            mf=mido.MidiFile(ticks_per_beat=480)
            tr=mf.add_track("Drums")
            tr.append(mido.MetaMessage("set_tempo",tempo=500000,time=0))
            previous_tail=0
            for n,den,ticks in [(9,8,2160),(2,4,960),(4,4,1920)]:
                tr.append(mido.MetaMessage("time_signature",numerator=n,denominator=den,time=previous_tail))
                tr.append(mido.Message("note_on",channel=9,note=36,velocity=90,time=0))
                tr.append(mido.Message("note_off",channel=9,note=36,time=120))
                previous_tail=ticks-120
            tr.append(mido.MetaMessage("end_of_track",time=previous_tail))
            mf.save(midi)
            with patch.object(tab_sync,"discover_song_files",return_value=(audio,StemPaths())), \
                 patch.object(tab_sync,"_ensure_clean_simulator_audio",return_value=audio), \
                 patch.object(tab_sync,"get_audio_duration",return_value=6.0), \
                 patch.object(tab_sync,"configure_runtime_threads"), \
                 patch("taikolab.ingest.vocal_riff_tracker.ensure_energy_curve"):
                analysis=tab_sync.import_midi_aligned(
                    "odd",root,midi,manual_offset_sec=0.25,device="cpu")
            self.assertIsNone(midi_grid_problem(analysis))
            artifact=load_alignment_artifact(root)
            self.assertIsNotNone(artifact)
            slots=build_measure_slots(analysis)
            self.assertEqual([(s.numerator,s.denominator) for s in slots],[(9,8),(2,4),(4,4)])
            self.assertEqual([s.start_sec for s in slots],[0.25,2.5,3.5])
            self.assertAlmostEqual(slots[-1].end_sec,5.5)
            for s,b in zip(slots,artifact.output_bars):
                self.assertEqual((s.start_sec,s.end_sec),(b.audio_start_sec,b.audio_end_sec))
