from taikolab.ui.chart_profiles import BUILTIN_PROFILES, PROFILE_INFO
from taikolab.schemas import ChartControlSettings

def test_midi_test_profiles_are_generic():
    names=[n for n in BUILTIN_PROFILES if n.startswith("MIDI Test - ")]
    assert len(names)==26
    for n in names:
        raw=BUILTIN_PROFILES[n]
        assert "midi_routing" not in raw
        assert not raw["enable_big_notes"] and raw["hihat_mode"]=="ignore" and raw["ride_cymbal_mode"]=="ignore"
        assert ChartControlSettings.model_validate(raw).midi_routing is None
        assert "midi_routing_recipe" in PROFILE_INFO[n]
def test_matched_blend_pair():
    a="MIDI Test - K - Simultaneous Blend";b="MIDI Test - L - Phrase Focus Blend"
    assert BUILTIN_PROFILES[a]==BUILTIN_PROFILES[b]
    x=PROFILE_INFO[a]["midi_routing_recipe"];y=PROFILE_INFO[b]["midi_routing_recipe"]
    assert x["role_weights"]==y["role_weights"]
    assert x["blend_mode"]=="simultaneous" and y["blend_mode"]=="phrase_focus"
def test_drum_reference_pair():
    assert BUILTIN_PROFILES["MIDI Test - A - Legacy Drums"]==BUILTIN_PROFILES["MIDI Test - B - MIDI Drums"]
