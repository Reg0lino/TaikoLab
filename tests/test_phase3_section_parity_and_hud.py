"""Phase 3A, 3B & 4A tests: section parity, 0.10-5.0x scroll, Go-Go/Barline effects, roll density %, and HUD."""

from pathlib import Path

from taikolab.arranger.engine import arrange_song
from taikolab.config import load_config
from taikolab.exporters.tja_writer import render_tja_text
from taikolab.schemas import (
    BeatEvent,
    DrumHit,
    SectionDifficultyRule,
    SectionOverride,
    SongAnalysis,
    SongOverrides,
    TaikoNote,
    TempoRegion,
)
from taikolab.ui.tja_editor import load_tja


def test_section_wide_scroll_gogo_barline_off_and_tja_roundtrip(tmp_path: Path):
    cfg = load_config("taiko_auto")
    bar_dur = 1.6
    beats = [BeatEvent(time_sec=i * 0.4, is_downbeat=(i % 4 == 0)) for i in range(16)]
    drums = [DrumHit(time_sec=i * 0.4, drum_class="kick" if i % 2 == 0 else "snare", velocity=0.9) for i in range(16)]

    analysis = SongAnalysis(
        song_id="fx-test",
        title="FX Test",
        audio_path="audio.wav",
        duration_sec=4 * bar_dur,
        beats=beats,
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=4 * bar_dur, bpm=150.0)],
        drum_hits=drums,
    )
    ov = SongOverrides(
        song_id="fx-test",
        sections=[
            SectionOverride(
                start_sec=0.0,
                end_sec=2 * bar_dur,
                label="Slow Crawl",
                difficulty_rules={
                    "hard": SectionDifficultyRule(
                        follow_mode="drums",
                        scroll_multiplier=0.15,
                        barline_off=True,
                        gogo_time=False,
                    )
                },
            ),
            SectionOverride(
                start_sec=2 * bar_dur,
                end_sec=4 * bar_dur,
                label="Hyper Go-Go",
                difficulty_rules={
                    "hard": SectionDifficultyRule(
                        follow_mode="drums",
                        scroll_multiplier=4.00,
                        barline_off=False,
                        gogo_time=True,
                    )
                },
            ),
        ],
    )

    chart = arrange_song(analysis, cfg, overrides=ov)
    hard = next(c for c in chart.courses if c.difficulty == "hard")
    assert hard.measures[0].scroll == 0.15
    assert hard.measures[0].barline_off is True
    assert hard.measures[0].gogo is False
    assert hard.measures[2].scroll == 4.00
    assert hard.measures[2].barline_off is False
    assert hard.measures[2].gogo is True

    tja_text = render_tja_text(chart, normalize_scroll=True, target_highway_speed=150.0)
    assert "#BARLINEOFF" in tja_text
    assert "#BARLINEON" in tja_text
    assert "#GOGOSTART" in tja_text
    assert "#GOGOEND" in tja_text
    assert "#SCROLL 0.150" in tja_text
    assert "#SCROLL 4.000" in tja_text

    tja_file = tmp_path / "fx.tja"
    tja_file.write_text(tja_text, encoding="utf-8")
    reloaded = load_tja(tja_file)
    r_hard = next(c for c in reloaded.chart.courses if c.difficulty == "hard")
    assert r_hard.measures[0].barline_off is True
    assert r_hard.measures[0].gogo is False
    assert r_hard.measures[2].barline_off is False
    assert r_hard.measures[2].gogo is True


def test_fill_roll_density_percentage_scales_rolls():
    cfg = load_config("taiko_auto")
    bar_dur = 1.6
    beats = []
    drums = []
    for m_idx in range(13):
        s = m_idx * bar_dur
        for q in range(4):
            beats.append(BeatEvent(time_sec=s + q * 0.4, is_downbeat=(q == 0)))
        drums.append(DrumHit(time_sec=s, drum_class="kick", velocity=0.8))
        if m_idx in (0, 4, 8, 12):
            for k in range(6):
                drums.append(DrumHit(time_sec=s + 0.80 + k * 0.09, drum_class="snare", velocity=0.85))

    analysis = SongAnalysis(
        song_id="roll-den",
        title="Roll Den",
        audio_path="audio.wav",
        duration_sec=13 * bar_dur,
        beats=beats,
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=13 * bar_dur, bpm=150.0)],
        drum_hits=drums,
    )
    chart_off = arrange_song(analysis, cfg, overrides=SongOverrides(song_id="roll-den", fill_roll_density_by_course={"hard": 0.0}))
    chart_half = arrange_song(analysis, cfg, overrides=SongOverrides(song_id="roll-den", fill_roll_density_by_course={"hard": 0.5}))
    chart_full = arrange_song(analysis, cfg, overrides=SongOverrides(song_id="roll-den", fill_roll_density_by_course={"hard": 1.0}))

    c_off = sum(TaikoNote.DRUMROLL.value in m.notes for m in next(c for c in chart_off.courses if c.difficulty == "hard").measures)
    c_half = sum(TaikoNote.DRUMROLL.value in m.notes for m in next(c for c in chart_half.courses if c.difficulty == "hard").measures)
    c_full = sum(TaikoNote.DRUMROLL.value in m.notes for m in next(c for c in chart_full.courses if c.difficulty == "hard").measures)
    assert c_off == 0
    assert c_half == 2
    assert c_full == 4


def test_playback_hud_and_section_parity_dom():
    static_dir = Path("src/taikolab/ui/static")
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    js = (static_dir / "app.js").read_text(encoding="utf-8")

    for dom_id in (
        "btnSnapLaneZoom100",
        "lblActualSpeedHud",
        "secScrollMult",
        "secFillRollDensity",
        "secKusudamaDensity",
        "secBigNoteThresh",
        "secVocalMin",
        "secGuitarMin",
        "secCymbalSens",
        "secRideMode",
        "secQuietThresh",
        "secQuietBehavior",
        "secGogoTime",
        "secBarlineOff",
    ):
        assert dom_id in html
        assert dom_id in js
