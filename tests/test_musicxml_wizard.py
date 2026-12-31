"""Optional MusicXML wizard input: stage, persist, and forward the exact score."""
import ast
import json
from pathlib import Path
import pytest
from taikolab.song_setup import stage_song_inputs, write_build_manifest

@pytest.mark.parametrize("extension", [".musicxml", ".xml", ".mxl"])
def test_optional_score_staging(tmp_path, extension):
    audio, midi, gp, xml = (tmp_path / n for n in ("song.wav", "score.mid", "score.gp", "score"+extension))
    for p in (audio, midi, gp, xml):
        p.write_bytes(p.name.encode())
    workspace = tmp_path / "workspace"
    a, m = stage_song_inputs(workspace, audio, midi, gp_source=gp, musicxml_source=xml)
    assert a.name == "audio.wav" and m.name == "input.mid"
    assert (workspace / ("input"+extension)).read_bytes() == xml.read_bytes()
    assert (workspace / "input.gp").read_bytes() == gp.read_bytes()
    manifest = write_build_manifest(workspace, song_id="test", artist="A", title="T",
        preset="taiko_auto", audio_source=audio, midi_source=midi, gp_source=gp,
        metadata_source="manual", status="complete", musicxml_source=xml)
    data = json.loads(manifest.read_text())
    assert data["musicxml_source_path"] == str(xml)
    assert data["musicxml_source_name"] == xml.name

def test_no_score_preserves_existing_staging(tmp_path):
    audio = tmp_path / "song.wav"
    audio.write_bytes(b"audio")
    workspace = tmp_path / "workspace"
    a, m = stage_song_inputs(workspace, audio, None)
    assert m is None and list(workspace.iterdir()) == [a]

@pytest.mark.parametrize("extension,has_midi", [(".musicxml", False), (".txt", True)])
def test_invalid_selection_does_not_create_workspace(tmp_path, extension, has_midi):
    audio, midi, xml = (tmp_path / n for n in ("song.wav", "song.mid", "score"+extension))
    for p in (audio, midi, xml):
        p.write_bytes(b"test")
    workspace = tmp_path / "workspace"
    with pytest.raises(ValueError, match="MusicXML"):
        stage_song_inputs(workspace, audio, midi if has_midi else None, musicxml_source=xml)
    assert not workspace.exists()

def test_wizard_wiring_and_all_manifest_updates():
    root = Path(__file__).resolve().parents[1] / "src" / "taikolab" / "ui"
    markup = (root / "static" / "wizard.html").read_text(encoding="utf-8")
    js = (root / "static" / "wizard.js").read_text(encoding="utf-8")
    assert markup.count('id="musicxmlPathInput"') == 1
    assert 'wireBrowse("btnBrowseMusicxml", "musicxmlPathInput", "musicxml")' in js
    assert '["musicxmlPathInput", session.musicxml_path]' in js
    assert '["musicxmlPathInput","source_musicxml_path"]' in js
    assert 'document.getElementById(field).value=summary[key]||""' in js
    assert 'musicxml_path:' in js and 'btnClearMusicxml' in js
    server = (root / "server.py").read_text(encoding="utf-8")
    route = next(n for n in ast.walk(ast.parse(server)) if isinstance(n, ast.FunctionDef) and n.name == "_start_build_chart")
    calls = [n for n in ast.walk(route) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    manifests = [n for n in calls if n.func.id == "write_build_manifest"]
    assert manifests and all("musicxml_source" in [k.arg for k in n.keywords] for n in manifests)
    assert "archived_source(musicxml_src)" in server
    assert 'cmd.extend(("--musicxml",' in server
    assert "--edge-refine" not in ast.unparse(route)
