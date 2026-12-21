from pathlib import Path
import shutil
import subprocess

import pytest

from taikolab.schemas import ChartControlSettings
from taikolab.ui.chart_profiles import BUILTIN_PROFILES, PROFILE_INFO

ROOT = Path(__file__).resolve().parents[1]


def test_starters_validate_and_have_descriptions():
    assert len(BUILTIN_PROFILES) == 11
    assert set(BUILTIN_PROFILES) == set(PROFILE_INFO)
    for name, raw in BUILTIN_PROFILES.items():
        profile = ChartControlSettings.model_validate(raw)
        assert PROFILE_INFO[name]["description"]
        assert "target_highway_speed" not in raw
        assert "include_ura" not in raw
        assert set(profile.difficulty_overrides) == {"easy", "normal", "hard", "oni", "ura"}
        assert profile.groove_triple_style in ("hybrid", "pockets")
        assert profile.groove_quad_density_by_course["hard"] == 0
        assert profile.groove_stream_density_by_course["hard"] == 0
        assert profile.groove_triple_complexity_by_course["hard"] <= .15


def test_fidelity_and_distinct_cadences():
    for name in ("Drum Fidelity", "Odd-Meter Fidelity"):
        p = ChartControlSettings.model_validate(BUILTIN_PROFILES[name])
        assert all(r.follow_mode == "drums" and r.source_policy == "strict" for r in p.difficulty_overrides.values())
        for field in ("groove_triple_density_by_course", "groove_double_density_by_course",
                      "groove_quad_density_by_course", "fill_roll_density_by_course"):
            assert all(v == 0 for v in getattr(p, field).values())
    assert BUILTIN_PROFILES["Eight-Bar Call & Response"]["groove_phrase_cadence"] == "call_resp_8bar"
    assert BUILTIN_PROFILES["Eight-Bar Call & Response"]["default_blend_style"] == "alt_4bar"
    assert BUILTIN_PROFILES["Four-Bar Escalation"]["groove_phrase_cadence"] == "escalate_4bar"
    assert BUILTIN_PROFILES["Dense Streams & Endurance"]["groove_quad_density_by_course"]["oni"] > BUILTIN_PROFILES["Classic Arcade Patterns"]["groove_quad_density_by_course"]["oni"]


def test_section_profile_projection_and_rebuilder_merge():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable")
    import json
    subprocess.run([node, str(ROOT / "tests/test_chart_profiles.js"), json.dumps(BUILTIN_PROFILES)], check=True)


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
