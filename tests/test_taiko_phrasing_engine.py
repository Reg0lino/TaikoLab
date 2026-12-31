"""Unit tests for the expanded Taiko Phrasing Engine."""

from __future__ import annotations

from taikolab.arranger.groove_triples import apply_groove_triples
from taikolab.arranger.mapper_drums import PlacedCandidate
from taikolab.arranger.section_builder import MeasurePlan
from taikolab.schemas import ChartMeasure, TaikoNote

_D = TaikoNote.DON.value
_K = TaikoNote.KAT.value
_HITS = {_D, _K, TaikoNote.BIG_DON.value, TaikoNote.BIG_KAT.value}


def _make_rock_measures(count: int = 8, bpm: float = 150.0) -> tuple[list[ChartMeasure], dict[tuple[int, int], PlacedCandidate]]:
    bar_dur = 240.0 / bpm
    measures: list[ChartMeasure] = []
    cands: dict[tuple[int, int], PlacedCandidate] = {}
    base_16 = [_D, 0, _D, 0, _K, 0, _D, 0, _D, 0, _D, 0, _K, 0, 0, 0]
    for m in range(count):
        t0 = m * bar_dur
        measures.append(
            ChartMeasure(
                measure_idx=m,
                start_sec=t0,
                end_sec=t0 + bar_dur,
                bpm=bpm,
                numerator=4,
                denominator=4,
                notes=list(base_16),
            )
        )
        for s, code in enumerate(base_16):
            if code:
                src = "drum:kick" if code == _D else "drum:snare"
                cands[(m, s)] = PlacedCandidate(m, s, t0 + (s / 16.0) * bar_dur, TaikoNote(code), 0.9, src)
    return measures, cands


def _max_consecutive_hits(notes: list[int]) -> int:
    best = cur = 0
    for n in notes:
        if n in _HITS:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


def test_zero_quad_triple_double_shutoff():
    measures, cands = _make_rock_measures(8, bpm=150.0)
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.0,
            groove_double_density=0.0,
            groove_quad_density=0.0,
            groove_triple_style="hybrid",
        )
        for i in range(8)
    ]
    out = apply_groove_triples(measures, cands, plans, "oni")
    assert [m.notes for m in out] == [m.notes for m in measures]


def test_quads_and_streams_downbeat_anchored():
    measures, cands = _make_rock_measures(8, bpm=155.0)
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.0,
            groove_double_density=0.0,
            groove_quad_density=1.0,
            groove_triple_complexity=0.80,
            groove_triple_style="full_phrases",
            groove_phrase_cadence="classic_4bar",
        )
        for i in range(8)
    ]
    out = apply_groove_triples(measures, cands, plans, "oni")
    # At least one bar should have a 4-note or 5-note cluster starting strictly on a downbeat (0, 4, 8, 12)
    found_downbeat_quad = False
    for m in out:
        for s in (0, 4, 8, 12):
            if all(m.notes[s + k] in _HITS for k in range(4)):
                found_downbeat_quad = True
        # Ensure zero artificial 3-note clusters when triples=0%
        assert _max_consecutive_hits(m.notes) != 3
    assert found_downbeat_quad


def test_snare_upbeat_triple_gating():
    # Beat 2 Kat at slot 4 with open space at 6..8 -> surf_mid_don candidate
    bar_dur = 240.0 / 150.0
    base_16 = [_D, 0, 0, 0, _K, 0, 0, 0, _D, 0, 0, 0, _K, 0, 0, 0]
    measures = [
        ChartMeasure(
            measure_idx=m,
            start_sec=m * bar_dur,
            end_sec=(m + 1) * bar_dur,
            bpm=150.0,
            numerator=4,
            denominator=4,
            notes=list(base_16),
        )
        for m in range(6)
    ]
    cands = {
        (m, s): PlacedCandidate(m, s, m * bar_dur + (s / 16.0) * bar_dur, TaikoNote(code), 0.9, "drum:kick" if code == _D else "drum:snare")
        for m in range(6)
        for s, code in enumerate(base_16)
        if code
    }

    plans_zero = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="hard",
            groove_triple_density=1.0,
            snare_upbeat_triple_chance=0.0,
            groove_triple_style="pockets",
        )
        for i in range(6)
    ]
    out_zero = apply_groove_triples(measures, cands, plans_zero, "hard")
    # With snare_upbeat_triple_chance=0, slots 6..8 must NOT get a mid-bar upbeat triple launch
    for m in out_zero:
        assert not (m.notes[4] == _K and m.notes[5] == 0 and m.notes[6] in _HITS and m.notes[7] in _HITS and m.notes[8] in _HITS)


def test_don_kat_balance_shifts_voice_ratio():
    measures, cands = _make_rock_measures(8, bpm=155.0)
    don_plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.9,
            groove_triple_complexity=0.5,
            groove_triple_style="full_phrases",
            groove_don_kat_balance=0.0,
        )
        for i in range(8)
    ]
    kat_plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.9,
            groove_triple_complexity=0.5,
            groove_triple_style="full_phrases",
            groove_don_kat_balance=1.0,
        )
        for i in range(8)
    ]
    out_don = apply_groove_triples(measures, cands, don_plans, "oni")
    out_kat = apply_groove_triples(measures, cands, kat_plans, "oni")
    dons_in_don = sum(1 for m in out_don for n in m.notes if n == _D)
    kats_in_kat = sum(1 for m in out_kat for n in m.notes if n == _K)
    assert dons_in_don > sum(1 for m in out_don for n in m.notes if n == _K)
    assert kats_in_kat > sum(1 for m in out_kat for n in m.notes if n == _D)


def test_call_resp_8bar_and_turnaround_cadences():
    measures, cands = _make_rock_measures(16, bpm=155.0)
    turn_plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.9,
            groove_triple_complexity=0.75,
            groove_triple_style="full_phrases",
            groove_phrase_cadence="turnaround",
        )
        for i in range(16)
    ]
    out_turn = apply_groove_triples(measures, cands, turn_plans, "oni")
    # Turnaround leaves Bars 0,1,2 of each 4-bar block untouched in Beat 1..2
    assert out_turn[0].notes[:8] == measures[0].notes[:8]
    assert out_turn[1].notes[:8] == measures[1].notes[:8]
    assert out_turn[2].notes[:8] == measures[2].notes[:8]

    cr8_plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.9,
            groove_triple_complexity=0.80,
            groove_triple_style="full_phrases",
            groove_phrase_cadence="call_resp_8bar",
        )
        for i in range(16)
    ]
    out_cr8 = apply_groove_triples(measures, cands, cr8_plans, "oni")
    # Bars 4 & 5 remain groove anchor bars inside the 8-bar span
    assert out_cr8[4].notes == measures[4].notes
    assert out_cr8[5].notes == measures[5].notes
    # Bars 2-3 (Motif A) and 6-7 (Motif B) are modified and contrasting
    assert out_cr8[2].notes != measures[2].notes
    assert out_cr8[6].notes != measures[6].notes
    assert out_cr8[2].notes != out_cr8[6].notes


def test_high_complexity_two_bar_chain():
    measures, cands = _make_rock_measures(8, bpm=160.0)
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=1.0,
            groove_triple_complexity=0.90,
            groove_syncopation_variety=0.50,
            groove_triple_style="full_phrases",
            groove_phrase_cadence="classic_4bar",
        )
        for i in range(8)
    ]
    out = apply_groove_triples(measures, cands, plans, "oni")
    # First 2-bar phrase at bars 2 & 3 should produce the 3-over-4 chained motif (ddd_ddd_ddd_d_d_ -> ddd_ddd_d___k___)
    assert sum(1 for n in out[2].notes if n in _HITS) == 11
    assert sum(1 for n in out[3].notes if n in _HITS) == 8


def test_compound_68_respects_zero_triples_with_quads_or_doubles():
    bar_dur = 1.2
    base_12 = [_D, 0, 0, _K, 0, 0, _D, 0, 0, _K, 0, 0]
    measures = [
        ChartMeasure(
            measure_idx=m,
            start_sec=m * bar_dur,
            end_sec=(m + 1) * bar_dur,
            bpm=150.0,
            numerator=6,
            denominator=8,
            notes=list(base_12),
        )
        for m in range(4)
    ]
    cands = {}
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.0,
            groove_double_density=0.8,
            groove_quad_density=0.0,
        )
        for i in range(4)
    ]
    out = apply_groove_triples(measures, cands, plans, "oni")
    for m in out:
        assert _max_consecutive_hits(m.notes) <= 2


def test_section_override_phrasing_parity_and_ui_elements():
    from pathlib import Path
    from taikolab.arranger.engine import arrange_song
    from taikolab.config import load_config
    from taikolab.schemas import BeatEvent, DrumHit, SectionOverride, SongAnalysis, SongOverrides, TempoRegion

    # Verify Wizard, Console, and Matrix all expose the new phrasing controls
    wizard_html = Path("src/taikolab/ui/static/wizard.html").read_text(encoding="utf-8")
    index_html = Path("src/taikolab/ui/static/index.html").read_text(encoding="utf-8")
    app_js = Path("src/taikolab/ui/static/app.js").read_text(encoding="utf-8")

    assert "Phrasing &amp; arrangement" in wizard_html
    for wid in ("phraseCadenceSelect", "quadsEasyInput", "quadsOniInput", "snareUpbeatInput", "syncopationInput", "donKatBalanceInput"):
        assert wid in wizard_html
    for cid in ("ctrlPhraseCadence", "ctrlCourseQuads", "ctrlSnareUpbeat", "ctrlSyncopation", "ctrlDonKatBalance", "secPhraseCadence", "secQuadDensity", "secSnareUpbeat", "secSyncopation", "secDonKatBalance"):
        assert cid in index_html
    for mx in ("mx-tstyle", "mx-cadence", "mx-quads", "mx-comp", "mx-syncopation", "mx-snare-up", "mx-donkat"):
        assert mx in app_js

    # End-to-end arrange_song: Section 0 has 0% quads/triples, Section 1 enables 100% quads + asymmetric cadence
    cfg = load_config("punk_gallop")
    bpm = 155.0
    bar_dur = 240.0 / bpm
    beats = []
    drums = []
    for m in range(8):
        t0 = m * bar_dur
        for b in range(4):
            beats.append(BeatEvent(time_sec=t0 + b * (bar_dur / 4.0), is_downbeat=(b == 0)))
        for s_idx, cls in ((0, "kick"), (2, "kick"), (4, "snare"), (6, "kick"), (8, "kick"), (10, "kick"), (12, "snare")):
            drums.append(DrumHit(time_sec=t0 + bar_dur * (s_idx / 16.0), drum_class=cls, velocity=0.85))
    analysis = SongAnalysis(
        song_id="phrasing_sec_test",
        title="Phrasing Section Test",
        audio_path="audio.wav",
        duration_sec=8 * bar_dur,
        beats=beats,
        tempo_regions=[TempoRegion(start_sec=0.0, end_sec=8 * bar_dur, bpm=bpm, numerator=4, denominator=4)],
        drum_hits=drums,
    )
    overrides = SongOverrides(
        song_id="phrasing_sec_test",
        groove_triple_density_by_course={"oni": 0.0},
        groove_quad_density_by_course={"oni": 0.0},
        sections=[
            SectionOverride(
                start_sec=0.0,
                end_sec=4 * bar_dur,
                label="Clean Verse",
                groove_triple_density=0.0,
                groove_quad_density=0.0,
            ),
            SectionOverride(
                start_sec=4 * bar_dur,
                end_sec=8 * bar_dur,
                label="Quad Climax",
                groove_triple_style="full_phrases",
                groove_phrase_cadence="asymmetric",
                groove_triple_density=0.0,
                groove_quad_density=1.0,
                groove_triple_complexity=0.85,
            ),
        ],
    )
    chart = arrange_song(analysis, cfg, overrides=overrides, difficulties=("oni",))
    oni = chart.courses[0]
    assert all(_max_consecutive_hits(m.notes) < 4 for m in oni.measures[:4])
    assert any(_max_consecutive_hits(m.notes) >= 4 for m in oni.measures[4:])


def test_no_orphan_downbeat_quads_and_e1_e3_curated_phrases():
    from taikolab.arranger.groove_triples import _short_double_turnarounds
    # Verify complexity scales dd_dk_d_ (mid) and kd_dk_d_ (high) on A5 turnarounds
    low_dbl = _short_double_turnarounds(0.10, 0.35)
    mid_dbl = _short_double_turnarounds(0.50, 0.35)
    high_dbl = _short_double_turnarounds(0.85, 0.35)
    assert [_D, _D, 0, _D, _K, 0, _D, 0] in mid_dbl
    assert [_K, _D, 0, _D, _K, 0, _D, 0] in high_dbl

    # Verify Beat 1/2/3 quads NEVER appear before a rest on the following downbeat (s+4 == 0)
    measures, cands = _make_rock_measures(12, bpm=155.0)
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.80,
            groove_quad_density=0.90,
            groove_triple_complexity=0.80,
            groove_triple_style="full_phrases",
            groove_phrase_cadence="escalate_4bar",
        )
        for i in range(12)
    ]
    out = apply_groove_triples(measures, cands, plans, "oni")
    for m in out:
        for s in (0, 4, 8):
            if all(m.notes[s + k] in _HITS for k in range(4)):
                assert m.notes[s + 4] in _HITS, f"Dangling quad at slot {s} in bar {m.measure_idx}: {m.notes}"


def test_doubles_stay_at_phrase_ends_only():
    measures, cands = _make_rock_measures(8, bpm=165.0)
    plans = [
        MeasurePlan(
            measure_idx=i,
            follow_mode="drums",
            difficulty="oni",
            groove_triple_density=0.0,
            groove_double_density=1.0,
            groove_quad_density=0.0,
            groove_triple_complexity=0.85,
            groove_triple_style="hybrid",
            groove_phrase_cadence="call_resp_8bar",
        )
        for i in range(8)
    ]
    out = apply_groove_triples(measures, cands, plans, "oni")
    for m_idx, m in enumerate(out):
        # Beat 1..2 (first 8 slots) must NEVER be replaced by standalone doubles
        assert m.notes[:8] == measures[m_idx].notes[:8]
        # Non-phrase-end bars remain untouched when doubles-only
        if m_idx % 4 != 3:
            assert m.notes == measures[m_idx].notes


def test_roundtrip_source_paths_section_font_and_tail_bar_labels(tmp_path):
    from pathlib import Path
    from taikolab.song_setup import write_build_manifest
    import json

    audio = tmp_path / "OriginalTrack.mp3"
    audio.write_bytes(b"0")
    midi = tmp_path / "OriginalTab.mid"
    midi.write_bytes(b"0")
    m_path = write_build_manifest(
        tmp_path,
        song_id="orig",
        artist="Artist",
        title="Title",
        preset="taiko_auto",
        audio_source=audio,
        midi_source=midi,
        metadata_source="manual",
        status="complete",
    )
    manifest = json.loads(m_path.read_text(encoding="utf-8"))
    assert manifest["audio_source_path"] == str(audio)
    assert manifest["midi_source_path"] == str(midi)

    wizard_js = Path("src/taikolab/ui/static/wizard.js").read_text(encoding="utf-8")
    assert "summary.source_audio_path" in wizard_js
    assert "summary.audio_path" not in wizard_js

    styles = Path("src/taikolab/ui/static/styles.css").read_text(encoding="utf-8")
    assert ".section-list-header strong {" in styles and "font-family: inherit;" in styles

    app_js = Path("src/taikolab/ui/static/app.js").read_text(encoding="utf-8")
    assert "After Bar #${info.lastKeptBar} (at #${info.barIdx})" in app_js


def test_matrix_no_circular_difficulty_rules_and_trimmed_barline_warps():
    from pathlib import Path
    from taikolab.arranger.quantizer import MeasureSlot, _apply_barline_times_to_slots
    from taikolab.schemas import SongOverrides

    app_js = Path("src/taikolab/ui/static/app.js").read_text(encoding="utf-8")
    assert "difficulty_rules: _dropRules" in app_js
    assert "sanitizeOverridesForClone" in app_js

    slots = [
        MeasureSlot(measure_idx=i, start_sec=i * 1.5, end_sec=(i + 1) * 1.5, bpm=160.0, numerator=4, denominator=4, grid_size=16)
        for i in range(5)
    ]
    ov = SongOverrides(
        song_id="trim_warp",
        trim_end_sec=4.5,
        barline_times=[0.0, 1.4, 2.9, 4.5],
    )
    warped = _apply_barline_times_to_slots(slots, ov)
    assert warped[0].end_sec == 1.4
    assert warped[1].end_sec == 2.9
    assert warped[2].end_sec == 4.5
    assert warped[3].start_sec == 4.5


def test_list_songs_excludes_saved_projects_draft_tja(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from taikolab.ui import server as srv

    cfg_root = tmp_path / "repo"
    ws = cfg_root / "workspace"
    (ws / "saved_projects").mkdir(parents=True)
    (ws / "saved_projects" / "my-song.draft.tja").write_text("TITLE:Draft\n", encoding="utf-8")
    (ws / "_backups" / "old").mkdir(parents=True)
    (ws / "_backups" / "old" / "old.tja").write_text("TITLE:Old\n", encoding="utf-8")
    (ws / "real-song").mkdir(parents=True)
    (ws / "real-song" / "analysis.json").write_text("{}", encoding="utf-8")

    class _Settings:
        workspace_dir = str(ws)
        opentaiko_songs_dir = ""

    class _Cfg:
        root_dir = cfg_root
        settings = _Settings()

    monkeypatch.setattr(srv, "load_config", lambda *a, **kw: _Cfg())
    client = TestClient(srv.create_app())
    resp = client.get("/api/songs")
    assert resp.status_code == 200
    data = resp.json()
    assert [s["song_id"] for s in data["songs"]] == ["real-song"]
    assert data["tja_charts"] == []
