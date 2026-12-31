import tempfile
import unittest
import wave
from pathlib import Path

from taikolab.exporters.tja_writer import export_to_opentaiko, merge_background_headers
from taikolab.ui.tja_editor import load_tja, save_tja_edits


class TestTrackingDefaultsAndBackground(unittest.TestCase):
    def test_background_and_scene_are_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "chart-id.tja"
            audio = root / "audio_clean.wav"
            with wave.open(str(audio), "wb") as out:
                out.setparams((1, 2, 8000, 0, "NONE", ""))
                out.writeframes(bytes(16000))
            source.write_text("TITLE:Song v2\nSUBTITLE:--Band\nBPM:120\nOFFSET:0\nWAVE:audio_clean.wav\nSCENEPRESET:MARIO\nCOURSE:Oni\nLEVEL:4\n#START\n1000,\n#END\n", encoding="utf-8")
            dest = export_to_opentaiko(source, audio, str(root / "Songs"), "chart-id")
            text = dest.read_text(encoding="utf-8")
            dest.write_text(text.replace("COURSE:Oni", "BGMOVIE:../../VideoLibrary/clip.mp4\nMOVIEOFFSET:1.25\nBGIMAGE:art.png\nCOURSE:Oni"), encoding="utf-8")
            source.write_text(source.read_text().replace("MARIO", "Clouds"), encoding="utf-8")
            export_to_opentaiko(source, audio, str(root / "Songs"), "chart-id")
            text = dest.read_text(encoding="utf-8")
            for value in ("BGMOVIE:../../VideoLibrary/clip.mp4", "MOVIEOFFSET:1.25", "BGIMAGE:art.png", "SCENEPRESET:Clouds", "WAVE:Band_Song v2.wav"):
                self.assertIn(value, text)
            self.assertEqual(text.count("BGMOVIE:"), 1)
            with wave.open(str(audio), "rb") as original, wave.open(str(dest.parent / "Band_Song v2.wav"), "rb") as exported:
                self.assertEqual(exported.getnframes(), original.getnframes() + 2 * original.getframerate())
                self.assertEqual(exported.readframes(2 * original.getframerate()), bytes(2 * original.getframerate() * 2))
                self.assertEqual(exported.readframes(original.getnframes()), original.readframes(original.getnframes()))
            # External video edit after opening the chart must win at imported save.
            document = load_tja(dest)
            dest.write_text(text.replace("clip.mp4", "new.mp4"), encoding="utf-8")
            save_tja_edits(document, document.chart)
            self.assertIn("BGMOVIE:../../VideoLibrary/new.mp4", dest.read_text(encoding="utf-8"))

    def test_shift_jis_background_preservation(self):
        old = "TITLE:曲\r\nBGMOVIE:日本語.mp4\r\nMOVIEOFFSET:0.3\r\nCOURSE:Oni\r\n".encode("cp932")
        new = b"TITLE:New\nBGMOVIE:stale.mp4\nCOURSE:Oni\n#START\n0,\n#END\n"
        merged = merge_background_headers(new, old).decode("utf-8")
        self.assertIn("BGMOVIE:日本語.mp4", merged)
        self.assertNotIn("stale.mp4", merged)
        self.assertIn("MOVIEOFFSET:0.3", merged)

    def test_tracking_ui_contract(self):
        static = Path(__file__).resolve().parents[1] / "src/taikolab/ui/static"
        html = (static / "index.html").read_text(encoding="utf-8")
        js = (static / "app.js").read_text(encoding="utf-8")
        self.assertIn('id="lblMusicVol">30%', html)
        self.assertIn('id="lblHitVol">200%', html)
        self.assertIn('restoreMixerLevels();', js)
        self.assertIn('localeCompare', js)
        self.assertIn('Draft Projects (★ Unexported)', js)
