from __future__ import annotations

import shutil
from pathlib import Path

from taikolab.config import load_config, load_wizard_preferences, save_wizard_preferences
from taikolab.schemas import ChartControlSettings


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _make_clean_config_root(root: Path) -> Path:
    shutil.copytree(
        PROJECT_ROOT / "configs",
        root / "configs",
        ignore=shutil.ignore_patterns("wizard_settings.json"),
    )
    (root / "pyproject.toml").write_text("[project]\nname = 'taikolab-test-root'\n", encoding="utf-8")
    return root


def test_fresh_install_has_no_development_simulator_path(tmp_path: Path) -> None:
    root = _make_clean_config_root(tmp_path)

    cfg = load_config(root_dir=root)

    assert cfg.settings.opentaiko_songs_dir == ""


def test_songs_folder_preference_persists_without_losing_chart_controls(tmp_path: Path) -> None:
    root = _make_clean_config_root(tmp_path)
    songs_dir = tmp_path / "Simulator" / "Songs"
    songs_dir.mkdir(parents=True)
    updated_songs_dir = tmp_path / "OtherSimulator" / "Songs"
    updated_songs_dir.mkdir(parents=True)

    chart_controls = ChartControlSettings(
        groove_quad_density_by_course={"hard": 0.10, "oni": 0.25},
        groove_phrase_cadence="asymmetric",
        snare_upbeat_triple_chance=0.20,
        groove_syncopation_variety=0.35,
        groove_don_kat_balance=0.30,
    ).model_dump(exclude_none=True)
    slider_profiles = {
        "Quad test": {"groove_quad_density_by_course": {"hard": 0.10, "oni": 0.25}}
    }

    save_wizard_preferences(
        root,
        str(songs_dir),
        chart_controls=chart_controls,
        slider_profiles=slider_profiles,
    )

    first_load = load_config(root_dir=root)
    assert first_load.settings.opentaiko_songs_dir == str(songs_dir)

    # Saving a changed Songs path must leave chart controls and saved profiles intact.
    save_wizard_preferences(root, str(updated_songs_dir))

    second_load = load_config(root_dir=root)
    preferences = load_wizard_preferences(root)
    restored_controls = ChartControlSettings.model_validate(preferences["chart_controls"])

    assert second_load.settings.opentaiko_songs_dir == str(updated_songs_dir)
    assert restored_controls.groove_quad_density_by_course == {"hard": 0.10, "oni": 0.25}
    assert restored_controls.groove_phrase_cadence == "asymmetric"
    assert restored_controls.snare_upbeat_triple_chance == 0.20
    assert preferences["slider_profiles"] == slider_profiles


def test_browser_session_does_not_override_durable_songs_folder_preference() -> None:
    wizard_js = (PROJECT_ROOT / "src" / "taikolab" / "ui" / "static" / "wizard.js").read_text(
        encoding="utf-8"
    )

    assert 'async function persistSongsDirectory()' in wizard_js
    assert 'if (inputId === "songsDirInput") {' in wizard_js
    assert 'document.getElementById("songsDirInput")?.addEventListener("change"' in wizard_js
    assert '["songsDirInput", session.songs_dir]' not in wizard_js
    assert 'songs_dir: document.getElementById("songsDirInput")?.value || ""' not in wizard_js
