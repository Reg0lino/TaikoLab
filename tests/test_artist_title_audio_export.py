from __future__ import annotations

import shutil
import wave
from pathlib import Path

import taikolab.exporters.tja_writer as tja_writer


def test_export_names_full_mix_from_artist_and_title_and_updates_wave(tmp_path: Path, monkeypatch) -> None:
    songs_dir = tmp_path / "Songs"
    songs_dir.mkdir()
    source_tja = tmp_path / "internal-chart.tja"
    source_audio = tmp_path / "audio_clean.wav"
    source_tja.write_text(
        "TITLE:Milk Lizard\n"
        "SUBTITLE:--The Dillinger Escape Plan\n"
        "WAVE:audio_clean.wav\n"
        "BPM:172\nOFFSET:0\n#START\n1000,\n#END\n",
        encoding="utf-8",
    )
    with wave.open(str(source_audio), "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", ""))
        wav.writeframes(bytes(16000))

    def copy_full_mix(source: Path, destination: Path) -> None:
        shutil.copy2(source, destination)

    monkeypatch.setattr(tja_writer, "_export_full_mix_as_wav", copy_full_mix)

    exported_tja = tja_writer.export_to_opentaiko(
        source_tja,
        source_audio,
        str(songs_dir),
        folder_name="internal-chart-auto",
    )

    assert exported_tja is not None
    destination = exported_tja.parent
    expected_audio = destination / "The Dillinger Escape Plan_Milk Lizard.wav"
    assert expected_audio.is_file()
    with wave.open(str(expected_audio), "rb") as wav:
        assert wav.getnframes() == 24000
    assert "WAVE:The Dillinger Escape Plan_Milk Lizard.wav" in exported_tja.read_text(encoding="utf-8")
    assert not (destination / "audio.wav").exists()
    assert not (destination / "audio_clean.wav").exists()