"""Phase 2A & 2B tests: downbeat-anchored triples/doubles, decoupled sliders, and Kusudama (code 9)."""

from pathlib import Path

from taikolab.arranger.engine import arrange_song
from taikolab.arranger.groove_triples import (
    _find_pockets,
    _hard_phrase_patterns,
    _oni_phrase_patterns,
    _oni_pure_triple_patterns,
    _short_double_turnarounds,
    apply_groove_triples,
)
from taikolab.arranger.section_builder import MeasurePlan
from taikolab.config import load_config
from taikolab.exporters.diagnostics import analyze_course
from taikolab.exporters.tja_writer import render_tja_text
from taikolab.schemas import (
    BeatEvent,
    ChartMeasure,
    DrumHit,
    SongAnalysis,
    SongOverrides,
    TaikoNote,
    TempoRegion,
)
from taikolab.ui.tja_editor import apply_tja_edits, load_tja, save_tja_edits

_DON = TaikoNote.DON.value
_KAT = TaikoNote.KAT.value


def test_all_phrase_and_pocket_starts_anchor_on_main_even_subdivisions():
    for pool in (_hard_phrase_patterns(), _oni_pure_triple_patterns(), _oni_phrase_patterns()):
        for p1, p2 in pool:
            for pat in (p1, p2):
                assert pat[0] in (_DON, _KAT)
                for idx in range(len(pat) - 1):
                    assert not (pat[idx] == 0 and pat[idx + 1] == 0), f"Multi-rest gap in {pat}"

    for tag in _short_double_turnarounds(1.0):
        assert len(tag) == 8
        assert tag[0] in (_DON, _KAT)

    odd_only_bar = [0] * 16
    odd_only_bar[1] = _DON
    odd_only_bar[3] = _KAT
    odd_only_bar[5] = _DON
    assert _find_pockets(odd_only_bar, None, 1) == []


def test_decoupled_double_frequency_vs_triple_density():
    skate = [_DON, 0, 0, 0, _KAT, 0, _DON, _DON, 0, 0, _KAT, 0, _DON, 0, _KAT, _DON]
    measures = [
        ChartMeasure(
            measure_idx=i,
            start_sec=i * 1.333,
            end_sec=(i + 1) * 1.333,
            bpm=180.0,
            notes=list(skate),
        )
        for i in range(8)
    ]

    plans_pure_triple = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.70,
            groove_double_density=0.0,
            groove_triple_style="full_phrases",
        )
        for i in range(8)
    ]
    out_pure = apply_groove_triples(measures, {}, plans_pure_triple, "oni")
    assert out_pure[2].notes != skate
    for m in (out_pure[2], out_pure[3]):
        idx = 0
        while idx < len(m.notes):
            if m.notes[idx] != 0:
                run = 0
                while idx + run < len(m.notes) and m.notes[idx + run] != 0:
                    run += 1
                assert run != 2
                idx += run
            else:
                idx += 1

    plans_dbl_only = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.0,
            groove_double_density=1.0,
            groove_triple_style="full_phrases",
        )
        for i in range(8)
    ]
    out_dbl = apply_groove_triples(measures, {}, plans_dbl_only, "oni")
    assert out_dbl[3].notes[:8] == skate[:8]
    assert out_dbl[3].notes[8:] == [_KAT, _KAT, 0, _KAT, _KAT, 0, _KAT, 0]


def test_universal_style_applies_to_slower_sparse_beats():
    cfg = load_config("taiko_auto")
    bar_dur = 2.0
    beats = [BeatEvent(time_sec=i * 0.5, is_downbeat=(i % 4 == 0)) for i in range(16)]
    drums = []
    for b in range(4):
        s = b * bar_dur
        drums.append(DrumHit(time_sec=s, drum_class="kick", velocity=0.9))
        drums.append(DrumHit(time_sec=s + 1.0, drum_class="snare", velocity=0.9))

    analysis = SongAnalysis(
        song_id="slow-univ",
        title="Slow Univ",
        audio_path="audio.wav",
        duration_sec=8.0,
        beats=beats,
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=8.0, bpm=120.0)],
        drum_hits=drums,
    )
    ov = SongOverrides(
        song_id="slow-univ",
        groove_triple_style="universal",
        groove_triple_density_by_course={"easy": 1.0},
    )
    chart = arrange_song(analysis, cfg, overrides=ov)
    easy = next(c for c in chart.courses if c.difficulty == "easy")
    assert any(sum(1 for n in m.notes if n != 0) >= 5 for m in easy.measures)


def test_kusudama_note_9_roundtrip_and_auto_finale(tmp_path: Path):
    tja_path = tmp_path / "kusu.tja"
    tja_path.write_text(
        "\n".join([
            "TITLE:Kusu",
            "BPM:150",
            "WAVE:audio.wav",
            "OFFSET:0",
            "DEMOSTART:0",
            "",
            "COURSE:Oni",
            "LEVEL:8",
            "BALLOON:12,20",
            "",
            "#START",
            "0700080000000000,",
            "0900000008000000,",
            "#END",
            "",
        ]),
        encoding="utf-8",
    )
    doc = load_tja(tja_path)
    oni = doc.chart.courses[0]
    assert oni.measures[0].notes[1] == TaikoNote.BALLOON.value
    assert oni.measures[1].notes[1] == TaikoNote.KUSUDAMA.value
    assert oni.balloon_counts == [12, 20]

    ov = SongOverrides(
        song_id="imported",
        note_edits={"oni:0:p1/16": TaikoNote.KUSUDAMA.value},
        balloon_counts_by_course={"oni": [25, 20]},
    )
    edited = apply_tja_edits(doc, ov)
    save_tja_edits(doc, edited, overrides=ov)
    reopened = load_tja(tja_path)
    assert reopened.chart.courses[0].measures[0].notes[1] == TaikoNote.KUSUDAMA.value
    assert analyze_course(reopened.chart.courses[0]).kusudama_count == 2

    cfg = load_config("taiko_auto")
    bar_dur = 1.6
    beats = []
    drums = []
    for m_idx in range(8):
        s = m_idx * bar_dur
        for q in range(4):
            beats.append(BeatEvent(time_sec=s + q * 0.4, is_downbeat=(q == 0)))
        if m_idx == 6:
            for k in range(7):
                drums.append(
                    DrumHit(
                        time_sec=s + 0.8 + k * 0.08,
                        drum_class="snare" if k % 2 == 0 else "tom",
                        velocity=0.92,
                    )
                )
        elif m_idx == 7:
            drums.append(DrumHit(time_sec=s, drum_class="kick", velocity=0.95))
            drums.append(DrumHit(time_sec=s, drum_class="crash", velocity=0.95))
        else:
            drums.append(DrumHit(time_sec=s, drum_class="kick", velocity=0.9))

    analysis = SongAnalysis(
        song_id="kusu-auto",
        title="Kusu Auto",
        audio_path="audio.wav",
        duration_sec=8 * bar_dur,
        beats=beats,
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=8 * bar_dur, bpm=150.0)],
        drum_hits=drums,
    )
    chart = arrange_song(
        analysis,
        cfg,
        overrides=SongOverrides(
            song_id="kusu-auto",
            fill_rolls_by_course={"oni": 2},
            kusudama_density=0.5,
        ),
    )
    oni_auto = next(c for c in chart.courses if c.difficulty == "oni")
    assert TaikoNote.KUSUDAMA.value in oni_auto.measures[6].notes
    tja_out = render_tja_text(chart)
    assert "9" in tja_out.split("COURSE:Oni")[1]


def test_ui_exposes_double_sliders_and_kusudama_tool():
    static_dir = Path("src/taikolab/ui/static")
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    js = (static_dir / "app.js").read_text(encoding="utf-8")
    css = (static_dir / "styles.css").read_text(encoding="utf-8")

    assert 'data-tool="9"' in html
    assert "ctrlCourseDoubles" in html
    assert "ctrlKusudamaDensity" in html
    assert "secDoubleDensity" in html
    assert "secTripleDensity" in html
    assert ".swatch-kusudama" in css
    assert "r.kusudama" in js