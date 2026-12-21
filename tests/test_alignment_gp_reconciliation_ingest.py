"""Real mido import integration; mock only expensive audio-analysis components."""
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave
import zipfile

from taikolab.ingest.alignment.artifact import load_alignment_artifact


class GpReconciliationIngestTests(unittest.TestCase):
    def test_disagreeing_gp_does_not_relabel_midi_meter(self):
        import mido
        from taikolab.ingest import tab_sync
        from taikolab.schemas import StemPaths

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            audio = root / "mix.wav"
            with wave.open(str(audio), "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(8000)
                f.writeframes(b"\0\0" * 40000)
            midi_path = root / "score.mid"
            mid = mido.MidiFile(ticks_per_beat=480)
            tr = mid.add_track("Drums")
            tr.extend([
                mido.MetaMessage("set_tempo", tempo=500000, time=0),
                mido.Message("note_on", channel=9, note=36, velocity=90, time=240),
                mido.Message("note_off", channel=9, note=36, time=120),
                mido.Message("note_on", channel=9, note=38, velocity=90, time=1800),
                mido.Message("note_off", channel=9, note=38, time=120),
                mido.MetaMessage("end_of_track", time=1560),
            ])
            mid.save(midi_path)
            gp_path = root / "input.gp"
            with zipfile.ZipFile(gp_path, "w") as archive:
                archive.writestr("Content/score.gpif", "<GPIF><MasterBars>"
                    "<MasterBar><Time>7/8</Time><Section><Text>Intro</Text></Section></MasterBar>"
                    "<MasterBar><Time>4/4</Time></MasterBar></MasterBars></GPIF>")
            with patch.object(tab_sync, "discover_song_files", return_value=(audio, StemPaths())), \
                 patch.object(tab_sync, "_ensure_clean_simulator_audio", return_value=audio), \
                 patch.object(tab_sync, "get_audio_duration", return_value=5.0), \
                 patch.object(tab_sync, "configure_runtime_threads"), \
                 patch("taikolab.ingest.vocal_riff_tracker.ensure_energy_curve"):
                analysis = tab_sync.import_midi_aligned(
                    "fixture", root, midi_path, manual_offset_sec=0.25, device="cpu", gp_path=gp_path,
                )
            artifact = load_alignment_artifact(root)
            self.assertIsNotNone(artifact)
            self.assertEqual(artifact.alignment_id, analysis.alignment_id)
            self.assertEqual(artifact.midi_sha256, sha256(midi_path.read_bytes()).hexdigest())
            self.assertEqual(artifact.audio_sha256, sha256(audio.read_bytes()).hexdigest())
            self.assertEqual(artifact.solver, "manual-offset")
            self.assertEqual(artifact.source_events[0].bar_fraction, "1/8")
            self.assertEqual([h.time_sec for h in analysis.drum_hits], [0.5, 2.5])
            self.assertEqual([b.time_sec for b in analysis.beats if b.is_downbeat], [0.25, 2.25])
            self.assertEqual([b.source_bar_ids for b in artifact.output_bars], [(0,), (1,)])
            self.assertEqual([b.audio_start_sec for b in artifact.output_bars], [0.25, 2.25])
            self.assertEqual(artifact.output_bars[-1].audio_end_sec, 4.25)

            self.assertEqual([(b.numerator,b.denominator) for b in artifact.output_bars], [(4,4),(4,4)])
            self.assertTrue(all((r.numerator,r.denominator)==(4,4) for r in analysis.tempo_regions))
            self.assertEqual(artifact.gp_reconciliation.status,"meter_or_count_mismatch")
            self.assertEqual(artifact.gp_reconciliation.positional_meter_conflicts,(0,))
            self.assertEqual(analysis.gp_hints.sections[0].time_sec,0.25)
            from taikolab.ingest.alignment.gp_reconciliation import audit_workspace
            self.assertEqual(audit_workspace(root),artifact.gp_reconciliation)
