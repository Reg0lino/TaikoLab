try:
    import torch  # noqa: F401  # Load before numpy/soundfile on Windows to avoid c10.dll init clashes
except Exception:
    pass

"""Regression test for audio-only cli._cmd_build & pipeline gp_path support."""

import types
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf

from taikolab import cli as cli_mod
from taikolab.ingest import pipeline as pipeline_mod
from taikolab.schemas import BeatEvent, DrumHit, TempoRegion


def test_cli_audio_only_build_with_staged_gp(tmp_path: Path, monkeypatch):
    song_dir = tmp_path / "afi-test-auto"
    song_dir.mkdir()
    sf.write(str(song_dir / "audio.wav"), np.zeros(22050 * 4, dtype=np.float32), 22050)

    xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        "<GPIF><MasterBars>"
        "<MasterBar><Section><Text>Intro</Text></Section></MasterBar>"
        "<MasterBar><Section><Text>Verse</Text></Section></MasterBar>"
        "</MasterBars></GPIF>"
    )
    with zipfile.ZipFile(song_dir / "input.gp", "w") as zf:
        zf.writestr("Content/score.gpif", xml)

    real_load = cli_mod.load_config

    def fake_load(preset_name=None, root_dir=None):
        c = real_load(preset_name, root_dir)
        c.settings.workspace_dir = str(tmp_path)
        c.settings.opentaiko_songs_dir = ""
        return c

    monkeypatch.setattr(cli_mod, "load_config", fake_load)
    monkeypatch.setattr(
        pipeline_mod,
        "track_beats_and_regions",
        lambda *_a, **_kw: (
            [BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 4 == 0)) for i in range(8)],
            [TempoRegion(start_sec=0.0, end_sec=4.0, bpm=120.0)],
        ),
    )
    monkeypatch.setattr(
        pipeline_mod,
        "run_adtof_transcription",
        lambda *_a, **_kw: [DrumHit(time_sec=0.0, drum_class="kick", velocity=0.9)],
    )
    monkeypatch.setattr(pipeline_mod, "extract_vocal_events", lambda *_a, **_kw: [])
    monkeypatch.setattr(pipeline_mod, "extract_guitar_events", lambda *_a, **_kw: [])

    args = types.SimpleNamespace(
        song="afi-test-auto",
        title="A Single Second",
        artist="AFI",
        preset="taiko_auto",
        device="cpu",
        demucs_model="htdemucs",
        force=True,
    )
    cli_mod._cmd_build(args)
    assert (song_dir / "analysis.json").is_file()
    assert (song_dir / "afi-test-auto.tja").is_file()
