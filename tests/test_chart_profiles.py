from pathlib import Path
import shutil
import subprocess

import pytest

from taikolab.schemas import ChartControlSettings
from taikolab.ui.chart_profiles import BUILTIN_PROFILES, PROFILE_INFO

ROOT = Path(__file__).resolve().parents[1]


def test_starters_validate_and_have_descriptions():
    assert "Drum Fidelity" in BUILTIN_PROFILES
    assert {name.split(" - ")[1] for name in BUILTIN_PROFILES if name.startswith("MIDI Test - ")} >= set("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    assert set(BUILTIN_PROFILES) == set(PROFILE_INFO)
    for name, raw in BUILTIN_PROFILES.items():
        profile = ChartControlSettings.model_validate(raw)
        assert PROFILE_INFO[name]["description"]
        assert "midi_routing" not in raw  # never save song-specific IDs in starter profiles
        assert set(profile.difficulty_overrides) == {"easy", "normal", "hard", "oni", "ura"}
        for field in ("groove_quad_density_by_course", "groove_stream_density_by_course",
                      "groove_triple_complexity_by_course"):
            assert all(0 <= value <= 1 for value in getattr(profile, field).values())


def test_fidelity_and_distinct_cadences():
    for name in ("Drum Fidelity", "MIDI Test - A - Legacy Drums", "MIDI Test - B - MIDI Drums"):
        p = ChartControlSettings.model_validate(BUILTIN_PROFILES[name])
        assert all(r.follow_mode == "drums" and r.source_policy == "strict" for r in p.difficulty_overrides.values())
        for field in ("groove_triple_density_by_course", "groove_double_density_by_course",
                      "groove_quad_density_by_course", "fill_roll_density_by_course"):
            assert all(v == 0 for v in getattr(p, field).values())
    assert BUILTIN_PROFILES["Fast Punk - Phrase Calls"]["groove_phrase_cadence"] == "call_resp_8bar"
    assert BUILTIN_PROFILES["Fast Punk - Phrase Calls"]["default_blend_style"] == "adaptive"
    assert BUILTIN_PROFILES["Endurance - Source Led"]["groove_phrase_cadence"] == "escalate_4bar"
    assert BUILTIN_PROFILES["Endurance - Source Led"]["groove_quad_density_by_course"]["oni"] > BUILTIN_PROFILES["Arcade Rock - Balanced Recovery"]["groove_quad_density_by_course"]["oni"]


def test_section_profile_projection_and_rebuilder_merge():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    import json
    subprocess.run([node, str(ROOT / "tests/test_chart_profiles.js")], input=json.dumps(BUILTIN_PROFILES), text=True, encoding="utf-8", check=True)


def test_all_four_ui_surfaces_share_catalog():
    static = ROOT / "src/taikolab/ui/static"
    for file in ("index.html", "wizard.html"):
        html = (static / file).read_text(encoding="utf-8")
        assert "chart-profiles.js" in html
        assert "chart-profiles.css" in html
    app = (static / "app.js").read_text(encoding="utf-8")
    assert 'TaikoProfiles.sectionPatch(profile, diff)' in app
    assert 'TaikoProfiles.sectionPatch(tr._stagedProfile, d)' in app
    assert 'TaikoProfiles.mergeCourseRules' in app
    assert 'setChartBuilderLiveEnabled(false)' in app
