from pathlib import Path
from types import SimpleNamespace as NS

from taikolab.arranger.tom_voicing import (
    TOM_PITCHES, alternate_tom_runs, pitched_tom_target, tom_settings,
)
from taikolab.schemas import ChartControlSettings, SectionOverride, SectionDifficultyRule, SongOverrides, TaikoNote


def test_pitch_threshold_is_deterministic_and_monotonic():
    assert [pitched_tom_target(p, .5) for p in TOM_PITCHES] == ["don"] * 3 + ["kat"] * 3
    assert all(pitched_tom_target(p, 0) == "don" for p in TOM_PITCHES)
    assert all(pitched_tom_target(p, 1) == "kat" for p in TOM_PITCHES)
    counts = [sum(pitched_tom_target(p, i/20) == "kat" for p in TOM_PITCHES) for i in range(21)]
    assert counts == sorted(counts)
    assert pitched_tom_target(None, .5, "don") == "don"
    assert pitched_tom_target(None, .5, "kat") == "kat"
    assert pitched_tom_target(None, .8) == "kat"


def test_inheritance_and_profile_round_trip():
    old = SongOverrides(song_id="old")
    assert tom_settings(old, None, "oni") == ("legacy", .5, False)
    ov = SongOverrides(song_id="test", tom_mode="faithful", tom_ka_bias=.7, tom_alternate=True)
    sec = SectionOverride(start_sec=0, end_sec=2, tom_ka_bias=0,
                          difficulty_rules={"oni": SectionDifficultyRule(tom_alternate=False)})
    assert tom_settings(ov, sec, "hard") == ("faithful", 0, True)
    assert tom_settings(ov, sec, "oni") == ("faithful", 0, False)
    restored = ChartControlSettings.model_validate_json(ov.model_dump_json())
    assert restored.tom_ka_bias == .7 and restored.tom_alternate is True
    assert tom_settings(ov, None, "oni") == ("faithful", .7, True)


def test_alternation_resets_at_other_hits_and_long_gaps():
    def c(t, src="drum:tom", note=TaikoNote.DON, alt=True):
        return NS(time_sec=t, measure_idx=0, slot_idx=0, note_type=note,
                  source=src, tom_alternate=alt)
    notes = [c(0), c(.1, note=TaikoNote.BIG_DON), c(.2),
             c(.3, "drum:kick"), c(.4), c(.5), c(1.2)]
    alternate_tom_runs(dict(enumerate(notes)), [NS(bpm=120)])
    assert [x.note_type for x in notes] == [1, 4, 1, 1, 1, 2, 1]


def test_ui_and_pipeline_hooks():
    root = Path(__file__).resolve().parents[1] / "src/taikolab"
    app = (root/"ui/static/app.js").read_text(encoding="utf-8")
    wizard = (root/"ui/static/wizard.js").read_text(encoding="utf-8")
    mapper = (root/"arranger/mapper_drums.py").read_text(encoding="utf-8")
    difficulty = (root/"arranger/difficulty.py").read_text(encoding="utf-8")
    assert 'TaikoTomUI.mount("wizardTomControls"' in wizard
    assert 'TaikoTomUI.mount("ctrlTomControls"' in app
    assert 'TaikoTomUI.mount("secTomControls"' in app
    assert 'TaikoTomUI.mount(tomHost' in app
    assert 'tom_color_locked' in mapper
    assert 'pitch=h.pitch' in difficulty
    assert '| locked_tom_bars' in difficulty


def test_mapper_faithful_tom_run_and_endpoints():
    # Full application dependencies are installed on the user's normal project.
    from taikolab.arranger.mapper_drums import map_drum_hits
    from taikolab.arranger.quantizer import MeasureSlot
    from taikolab.arranger.section_builder import MeasurePlan
    from taikolab.schemas import DrumHit
    cfg = NS(preset=NS(drum_mapping={"tom":"don", "kick":"don"}, big_note_threshold=.9))
    slot = MeasureSlot(0, 0., 2., 120., 4, 4, 16)
    plan = MeasurePlan(0,"drums",difficulty="oni",enable_big_notes=False)
    hits = [DrumHit(time_sec=i*.125,drum_class="tom",pitch=p,velocity=.8,source="tab")
            for i,p in enumerate([41,41,41,48,48,48,41,41])]
    for bias, expected in [(0,[1]*8),(.5,[1,1,1,2,2,2,1,1]),(1,[2]*8)]:
        ov=SongOverrides(song_id="test",tom_mode="faithful",tom_ka_bias=bias)
        mapped=map_drum_hits(hits,[slot],[plan],cfg,ov)
        assert [int(c.note_type) for _,c in sorted(mapped.items())] == expected
    ov=SongOverrides(song_id="test",tom_mode="faithful",tom_ka_bias=0,tom_alternate=True)
    mapped=map_drum_hits(hits,[slot],[plan],cfg,ov)
    assert [int(c.note_type) for _,c in sorted(mapped.items())] == [1,2]*4
