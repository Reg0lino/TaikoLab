import argparse
import sys
import types

import pytest

from taikolab import cli
from taikolab.ingest import tab_sync


def test_undecodable_flac_reports_clear_input_error(tmp_path, monkeypatch):
    audio_path = tmp_path / "audio.flac"
    audio_path.write_bytes(b"not valid FLAC data")

    def fail_decode(*_args, **_kwargs):
        raise OSError("FLAC decoder lost sync")

    monkeypatch.setitem(
        sys.modules,
        "librosa",
        types.SimpleNamespace(load=fail_decode),
    )
    monkeypatch.setattr(tab_sync, "_find_ffmpeg_exe", lambda: None)

    with pytest.raises(tab_sync.AudioDecodeError) as error:
        tab_sync._ensure_clean_simulator_audio(tmp_path, audio_path)

    message = str(error.value)
    assert "INPUT AUDIO ERROR" in message
    assert "damaged or truncated audio" in message
    assert "No ffmpeg decoder was available" in message
    assert "stopped before chart generation" in message


def test_import_tab_prints_decode_error_without_traceback(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        cli,
        "load_config",
        lambda _preset: types.SimpleNamespace(root_dir=tmp_path, song_dir=lambda _song: tmp_path),
    )
    monkeypatch.setattr(cli, "find_staged_gp_input", lambda _song_dir: None)

    def fail_decode(**_kwargs):
        raise tab_sync.AudioDecodeError(
            "INPUT AUDIO ERROR: TaikoLab could not read 'audio.flac'. "
            "Replace the file with a known-good audio source."
        )

    monkeypatch.setattr(tab_sync, "import_midi_aligned", fail_decode)
    args = argparse.Namespace(
        preset=None,
        song="test-song",
        use_stems=False,
        ingest_mode=None,
        tab="input.mid",
        title=None,
        artist="Unknown",
        offset=None,
        demucs_model="htdemucs",
        gp=None,
        no_alignment_cache=True,
    )

    with pytest.raises(SystemExit) as exit_error:
        cli._cmd_import_tab(args)

    output = capsys.readouterr()
    assert exit_error.value.code == 2
    assert "INPUT AUDIO ERROR" in output.err
    assert "known-good audio source" in output.err
    assert "Traceback" not in output.err
