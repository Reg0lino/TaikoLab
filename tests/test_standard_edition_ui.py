from pathlib import Path

from taikolab.edition import get_install_edition

ROOT = Path(__file__).resolve().parents[1]


def test_edition_marker_selects_standard_or_ml(tmp_path, monkeypatch):
    monkeypatch.setattr("taikolab.edition.importlib.util.find_spec", lambda _name: None)
    marker = tmp_path / ".taikolab-edition"

    marker.write_text("Standard", encoding="utf-8")
    assert get_install_edition(tmp_path) == "Standard"

    marker.write_text("ML", encoding="utf-8")
    assert get_install_edition(tmp_path) == "ML"


def test_unmarked_cpu_environment_defaults_to_standard(tmp_path, monkeypatch):
    monkeypatch.setattr("taikolab.edition.importlib.util.find_spec", lambda _name: None)
    assert get_install_edition(tmp_path) == "Standard"


def test_unmarked_environment_with_demucs_detects_ml(tmp_path, monkeypatch):
    monkeypatch.setattr("taikolab.edition.importlib.util.find_spec", lambda name: object() if name == "demucs" else None)
    assert get_install_edition(tmp_path) == "ML"


def test_standard_web_wizard_hides_gpu_pipeline_controls():
    static_dir = ROOT / "src" / "taikolab" / "ui" / "static"
    html = (static_dir / "wizard.html").read_text(encoding="utf-8")
    js = (static_dir / "wizard.js").read_text(encoding="utf-8")
    server = (ROOT / "src" / "taikolab" / "ui" / "server.py").read_text(encoding="utf-8")

    assert 'id="mlPipelineOptions"' in html
    assert 'id="standardPipelineNotice"' in html
    assert 'wizardState.edition = data.edition === "ML" ? "ML" : "Standard";' in js
    assert "configurePipelineEdition();" in js
    assert '"edition": edition' in server
    assert 'ingest_mode = "cpu_hpss"' in server


def test_standard_ingest_guards_disable_demucs_for_audio_and_midi():
    pipeline = (ROOT / "src" / "taikolab" / "ingest" / "pipeline.py").read_text(encoding="utf-8")
    tab_sync = (ROOT / "src" / "taikolab" / "ingest" / "tab_sync.py").read_text(encoding="utf-8")

    assert 'if get_install_edition() != "ML":' in pipeline
    assert "use_demucs = False" in pipeline
    assert 'if get_install_edition() != "ML":' in tab_sync
    assert 'effective_mode = "cpu_hpss"' in tab_sync


def test_stem_audio_selector_disables_when_only_full_mix_exists():
    static_dir = ROOT / "src" / "taikolab" / "ui" / "static"
    js = (static_dir / "app.js").read_text(encoding="utf-8")
    html = (static_dir / "index.html").read_text(encoding="utf-8")

    assert "function populateStemAudioSelector" in js
    assert "stems.length <= 1" in js
    assert 'id="stemSelect" disabled' in html
    assert 'populateStemAudioSelector(["mix"], true);' in js