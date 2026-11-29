"""Sprint C tests: Editable title suffix, MIDI/audio version check, TJA audio discovery & auto-heal."""

import tkinter as tk
import pytest
from fastapi.testclient import TestClient

from taikolab.song_setup import estimate_audio_midi_durations
from taikolab.ui.server import create_app
from taikolab.ui.tja_editor import load_tja
from taikolab.ui.wizard import TaikoWizard


def test_editable_title_suffix_and_clean_mode():
    assert TaikoWizard.format_chart_title("Dumpweed", True).startswith("Dumpweed --auto")
    assert TaikoWizard.format_chart_title("Dumpweed", False) == "Dumpweed -auto"
    assert TaikoWizard.format_chart_title("Dumpweed", False, custom_suffix="--auto") == "Dumpweed"
    assert TaikoWizard.format_chart_title("Dumpweed", True, custom_suffix="[Custom]") == "Dumpweed [Custom]"
    assert TaikoWizard.format_chart_title("Dumpweed", True, custom_suffix="   ") == "Dumpweed"


def test_estimate_audio_midi_durations(tmp_path):
    import wave
    import mido

    wav_path = tmp_path / "test.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"\x00\x00" * 16000)

    mid_path = tmp_path / "test.mid"
    mid = mido.MidiFile(ticks_per_beat=480)
    tr = mido.MidiTrack()
    tr.append(mido.MetaMessage("set_tempo", tempo=500000, time=0))
    tr.append(mido.Message("note_on", note=36, velocity=100, time=0))
    tr.append(mido.Message("note_off", note=36, velocity=0, time=480 * 40))
    mid.tracks.append(tr)
    mid.save(str(mid_path))

    a_dur, m_dur = estimate_audio_midi_durations(wav_path, mid_path)
    assert a_dur == pytest.approx(2.0, abs=0.1)
    assert m_dur == pytest.approx(20.0, abs=0.2)


def test_tja_candidate_audio_discovery_and_attach_wave_repair(tmp_path):
    tja_path = tmp_path / "song.tja"
    tja_path.write_text(
        "TITLE:Test\nBPM:120\nWAVE:missing_track.ogg\nOFFSET:0\nCOURSE:Oni\nLEVEL:7\n#START\n1000100010001000,\n#END\n",
        encoding="utf-8",
    )
    (tmp_path / "alt_a.ogg").write_bytes(b"OggS")
    (tmp_path / "alt_b.mp3").write_bytes(b"ID3")

    doc = load_tja(tja_path)
    assert doc.wave_matched is False
    assert doc.audio_path is None
    assert len(doc.candidate_audio_paths) == 2

    app = create_app()
    client = TestClient(app)
    imp = client.post("/api/import-tja", json={"path": str(tja_path)}).json()
    assert imp["wave_matched"] is False
    assert len(imp["candidate_audio_paths"]) == 2

    att = client.post(f"/api/imported/{imp['import_id']}/attach-audio", json={"path": str(tmp_path / 'alt_a.ogg')})
    assert att.status_code == 200
    assert att.json()["wave_filename"] == "alt_a.ogg"


def test_external_tja_with_unclosed_roll_and_mismatch_balloon_opens(tmp_path):
    tja_path = tmp_path / "broken_rolls.tja"
    tja_path.write_text(
        "TITLE:External Chart\nBPM:140\nWAVE:audio.ogg\nOFFSET:0\n"
        "COURSE:Oni\nLEVEL:8\nBALLOON:5\n#START\n"
        "7000000000000000,\n"
        "7000800000000000,\n"
        "#END\n",
        encoding="utf-8",
    )
    app = create_app()
    client = TestClient(app)
    imp = client.post("/api/import-tja", json={"path": str(tja_path)})
    assert imp.status_code == 200
    import_id = imp.json()["import_id"]
    loaded = client.get(f"/api/imported/{import_id}")
    assert loaded.status_code == 200
    assert loaded.json()["chart"]["title"] == "External Chart"


def test_wizard_update_output_preview_with_custom_suffix(monkeypatch):
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tk display not available in headless environment")

    monkeypatch.setattr("taikolab.ui.wizard.load_wizard_preferences", lambda *a, **kw: {"title_append_text": "[Custom]"})
    try:
        wiz = TaikoWizard(root)
        wiz.title.set("Toxicity")
        wiz.artist.set("System of a Down")
        wiz._update_output_preview()
        assert "Toxicity [Custom]" in wiz.output_preview.get()
        wiz._clear_title_tag()
        wiz._update_output_preview()
        assert wiz.output_preview.get().endswith("Toxicity")
    finally:
        root.destroy()


def test_wizard_start_build_custom_tag_no_nameerror(tmp_path, monkeypatch):
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tk display not available in headless environment")

    audio_f = tmp_path / "song.wav"
    audio_f.write_bytes(b"RIFF0000WAVE")
    songs_dir = tmp_path / "Songs"
    songs_dir.mkdir()

    monkeypatch.setattr("taikolab.ui.wizard.load_wizard_preferences", lambda *a, **kw: {"title_append_text": "[Tag]"})
    saved_calls = []
    monkeypatch.setattr("taikolab.ui.wizard.save_wizard_preferences", lambda *a, **kw: saved_calls.append(kw))
    monkeypatch.setattr("taikolab.ui.wizard.threading.Thread", lambda *a, **kw: type("T", (), {"start": lambda self: None})())

    try:
        wiz = TaikoWizard(root)
        wiz.audio_path.set(str(audio_f))
        wiz.title.set("Betterment")
        wiz.artist.set("Baptists")
        wiz.songs_directory.set(str(songs_dir))
        wiz._choose_song_id = lambda: ("baptists-betterment-auto", False, True)
        wiz._start_build()
        assert saved_calls and saved_calls[-1]["title_append_text"] == "[Tag]"
    finally:
        root.destroy()


def test_adaptive_version_detection_and_clear_tag(tmp_path, monkeypatch):
    import json
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tk display not available in headless environment")

    ws = tmp_path / "workspace"
    ws.mkdir()
    monkeypatch.setattr("taikolab.ui.wizard.load_wizard_preferences", lambda *a, **kw: {"append_version_tag": True, "title_append_text": ""})
    monkeypatch.setattr("taikolab.ui.wizard.save_wizard_preferences", lambda *a, **kw: None)

    try:
        wiz = TaikoWizard(root)
        wiz.cfg.settings.workspace_dir = str(ws)
        wiz.songs_directory.set(str(tmp_path / "Songs"))
        wiz.artist.set("Baptists")
        wiz.title.set("Betterment")

        # 1st build -> v1
        assert wiz.title_append_text.get() == "v1"
        assert wiz.output_preview.get().endswith("Betterment v1")

        # Simulate existing v1 + archived v2 -> detects v3
        (ws / "baptists-betterment-auto").mkdir()
        (ws / "_backups" / "baptists-betterment-auto_old").mkdir(parents=True)
        (ws / "_backups" / "baptists-betterment-auto_old" / "build_manifest.json").write_text(
            json.dumps({"version_num": 2}), encoding="utf-8"
        )
        wiz._refresh_adaptive_version()
        assert wiz.title_append_text.get() == "v3"

        # Clear Tag button removes suffix cleanly
        wiz._clear_title_tag()
        assert wiz.append_version_tag.get() is False
        assert wiz.title_append_text.get() == ""
        assert wiz.output_preview.get().endswith("Betterment")
    finally:
        root.destroy()


def test_wizard_start_build_custom_tag_no_nameerror(tmp_path, monkeypatch):
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tk display not available in headless environment")

    audio_f = tmp_path / "song.wav"
    audio_f.write_bytes(b"RIFF0000WAVE")
    songs_dir = tmp_path / "Songs"
    songs_dir.mkdir()

    monkeypatch.setattr("taikolab.ui.wizard.load_wizard_preferences", lambda *a, **kw: {"append_version_tag": True, "title_append_text": "[Tag]"})
    saved_calls = []
    monkeypatch.setattr("taikolab.ui.wizard.save_wizard_preferences", lambda *a, **kw: saved_calls.append(kw))
    monkeypatch.setattr("taikolab.ui.wizard.threading.Thread", lambda *a, **kw: type("T", (), {"start": lambda self: None})())

    try:
        wiz = TaikoWizard(root)
        wiz.audio_path.set(str(audio_f))
        wiz.title.set("Betterment")
        wiz.artist.set("Baptists")
        wiz.songs_directory.set(str(songs_dir))
        wiz._choose_song_id = lambda: ("baptists-betterment-auto", False, True)
        wiz._start_build()
        assert saved_calls and saved_calls[-1]["title_append_text"] == "[Tag]"
    finally:
        root.destroy()
