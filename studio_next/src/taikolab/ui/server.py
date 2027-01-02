"""FastAPI backend for TaikoLab Director's Console UI."""

from __future__ import annotations

import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import uuid
from datetime import datetime
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from taikolab.source_arrangement import SourceArrangementSettings, preflight_new_song, draft_midi_migration
from taikolab.arranger.rhythm_print import RhythmPrintRequest

from taikolab.arranger.engine import arrange_song
from taikolab.arranger.chart_rebuild import rebuild_locked_chart
from taikolab.exporters.tja_writer import simulator_storage_parent
from taikolab.exporters.tja_writer import (export_audio_name, game_tja_paths, export_target_tja,
    capture_background, inherited_background, background_summary)
from taikolab.ui.editor_files import archive, backup_files, confirm_files, delete_live, display_name, storage_id
from taikolab.config import (
    apply_chart_controls_to_config,
    load_config,
    load_wizard_preferences,
    save_wizard_preferences,
)
from taikolab.exporters.audio_preroll import inspect_preroll
from taikolab.exporters.diagnostics import analyze_course
from taikolab.exporters.chart_dna import analyze_chart_dna
from taikolab.schemas import ChartDifficulty
from taikolab.exporters.tja_writer import (
    export_to_opentaiko,
    resolve_opentaiko_box_dir,
    write_tja_file,
)
from taikolab.schemas import (
    ChartControlSettings,
    DifficultyLevel,
    DownbeatMarker,
    SavedProject,
    SectionOverride,
    SongAnalysis,
    SongOverrides,
    TaikoChart,
    TaikoNote,
)
from taikolab.ui.audio_edit import AudioEditError, render_tail_audio
from taikolab.ui.tja_editor import (
    TjaDocument,
    apply_tja_edits,
    load_tja,
    render_tja_edits,
    save_tja_edits,
    trim_chart_tail,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"

from taikolab.ui.chart_profiles import BUILTIN_PROFILES, PROFILE_INFO

BUILTIN_SLIDER_PROFILES = dict(BUILTIN_PROFILES)

def _planned_post_chart_fade(source_path, trim_end_sec, fade_duration_sec, global_offset_ms=0.0):
    if trim_end_sec is None or fade_duration_sec is None:
        return 0.0, 0.0
    from taikolab.exporters.audio_duration_guard import post_chart_fade_window
    try:
        return post_chart_fade_window(source_path, trim_end_sec + global_offset_ms / 1000.0, fade_duration_sec)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _render_trimmed_audio(
    source_path: Path,
    trim_end_sec: float | None,
    fade_duration_sec: float | None,
    global_offset_ms: float = 0.0,
    output_dir: Path | None = None,
    *,
    post_cutoff: bool = False,
) -> Path:
    if trim_end_sec is None:
        if fade_duration_sec is not None:
            raise HTTPException(status_code=422, detail="An audio fade requires a chart tail trim.")
        return source_path
    # A shared chart endpoint alone must leave the recording intact.
    if fade_duration_sec is None:
        return source_path
    end_sec = trim_end_sec + global_offset_ms / 1000.0
    if post_cutoff:
        end_sec, fade_duration_sec = _planned_post_chart_fade(
            source_path, trim_end_sec, fade_duration_sec, global_offset_ms)
        if fade_duration_sec <= 0:
            return source_path
    try:
        return render_tail_audio(
            source_path,
            end_sec,
            fade_duration_sec,
            output_dir=output_dir,
        )
    except AudioEditError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

def _effective_offset_delta_ms(base_offset_sec: float, global_offset_ms: float) -> float:
    requested_offset_sec = global_offset_ms / 1000.0
    return (max(0.0, base_offset_sec + requested_offset_sec) - base_offset_sec) * 1000.0


def _set_imported_wave_filename(document: TjaDocument, chart: TaikoChart, filename: str) -> None:
    chart.wave_filename = filename
    document.chart.wave_filename = filename
    if document.wave_line is not None:
        line = document.lines[document.wave_line]
        prefix, separator, _ = line.partition(":")
        document.lines[document.wave_line] = f"{prefix}{separator or ':'}{filename}"
    else:
        document.wave_line = min(len(document.lines), document.first_course_line)
        document.lines.insert(document.wave_line, f"WAVE:{filename}")


class ArrangeResponse(BaseModel):
    song_id: str
    analysis_summary: dict
    overrides: SongOverrides
    chart: dict
    diagnostics: list[dict]
    reference_hits: list[dict]
    exported_path: str | None = None


class SnapTapsRequest(BaseModel):
    taps: list[DownbeatMarker]
    window_ms: float = 45.0
    tap_latency_ms: float = 0.0


class StraightenTapsRequest(BaseModel):
    taps: list[DownbeatMarker]
    tolerance_pct: float = 5.5


class FillGapsRequest(BaseModel):
    taps: list[DownbeatMarker]


class AlignmentAnchorRequest(BaseModel):
    overrides: SongOverrides
    chart_snapshot: TaikoChart
    chart_bar_index: int


class TimingReviewRequest(BaseModel):
    overrides: SongOverrides
    chart_snapshot: TaikoChart


class GuidedAlignmentRequest(BaseModel):
    overrides: SongOverrides
    chart_snapshot: TaikoChart
    source_bar_index: int
    mode: str = "raw_midi_reseed"
    scope: str = "to_end"


class MeterPairRequest(BaseModel):
    overrides: SongOverrides
    chart_snapshot: TaikoChart
    section_range: tuple[float, float] | None = None
    repair_legacy_scroll: bool = False


class TimingGridRequest(BaseModel):
    overrides: SongOverrides
    measure_count: int


class SyncPinsRequest(BaseModel):
    barline_times: list[float]
    start_bar: int
    end_bar: int
    overrides: SongOverrides | None = None
    meters: list[tuple[int, int]] | None = None


class SaveAsSongRequest(BaseModel):
    new_song_id: str | None = None
    new_title: str
    overrides: SongOverrides
    chart_snapshot: TaikoChart | None = None
    export_to_sim: bool = True


class SongEditorExportRequest(BaseModel):
    overrides: SongOverrides
    chart_snapshot: TaikoChart


class RhythmPrintPreviewRequest(SongEditorExportRequest):
    request: RhythmPrintRequest


class RhythmPrintApplyRequest(RhythmPrintPreviewRequest):
    preview_token: str


class SourceMigrationRequest(BaseModel):
    overrides: SongOverrides
    blend_override: str | None = None
    development_strength: int = Field(default=0,strict=True,ge=0,le=100)
    carry_expression: bool = False


class LockedRebuildRequest(BaseModel):
    overrides: SongOverrides
    chart_snapshot: TaikoChart
    difficulties: list[DifficultyLevel] | None = None
    keep_manual_edits: bool = True
    recovery: bool = False
    recovery_overrides: SongOverrides | None = None
    section_ranges: list[tuple[float, float]] | None = None


class ImportedTjaExportRequest(SongOverrides):
    chart_snapshot: TaikoChart | None = None


class OpenTjaRequest(BaseModel):
    path: str


def _imported_chart_payload(
    import_id: str,
    document: TjaDocument,
    overrides: SongOverrides,
    exported_path: str | None = None,
    auto_heal_rolls: bool = False,
) -> ArrangeResponse:
    chart = apply_tja_edits(document, overrides)
    _validate_manual_rolls(chart, auto_heal=auto_heal_rolls)
    duration = max(
        (measure.end_sec for course in chart.courses for measure in course.measures),
        default=0.0,
    )
    return ArrangeResponse(
        song_id=import_id,
        analysis_summary={
            "title": chart.title,
            "artist": chart.subtitle,
            "duration_sec": duration,
            "source_offset_sec": document.chart.offset_sec,
            "audio_path": str(document.audio_path) if document.audio_path else "",
            "source_tja_path": str(document.path),
            "startup_preroll_exported_sec": inspect_preroll(document.path),
            "background": background_summary(document.path),
            "stems_available": ["mix"] if document.audio_path else [],
            "drum_hits": 0,
            "vocal_events": 0,
            "guitar_events": 0,
            "simulator_dir": load_config().settings.opentaiko_songs_dir,
        },
        overrides=overrides,
        chart=chart.model_dump(),
        diagnostics=[vars(analyze_course(course)) for course in chart.courses],
        reference_hits=[],
        exported_path=exported_path,
    )


def snap_taps_to_transients(
    taps: list[DownbeatMarker],
    analysis: SongAnalysis,
    window_ms: float = 45.0,
    tap_latency_ms: float = 0.0,
) -> tuple[list[DownbeatMarker], int]:
    """Shift taps by human latency compensation, then magnet-snap to nearest drum/guitar hit."""
    candidates: list[tuple[float, float]] = []
    for h in analysis.drum_hits:
        if h.drum_class in ("kick", "snare", "crash"):
            w = 1.15 if h.drum_class in ("kick", "crash") else 1.0
            candidates.append((h.time_sec, h.velocity * w))
    for g in analysis.guitar_events:
        if g.strength >= 0.5:
            candidates.append((g.time_sec, g.strength * 0.75))

    candidates.sort(key=lambda x: x[0])
    cand_times = np.array([c[0] for c in candidates], dtype=np.float64)
    cand_weights = np.array([c[1] for c in candidates], dtype=np.float64)

    win_sec = max(0.005, window_ms / 1000.0)
    shift_sec = tap_latency_ms / 1000.0
    snapped_count = 0
    out: list[DownbeatMarker] = []

    for m in sorted(taps, key=lambda x: x.time_sec):
        t_adj = max(0.0, m.time_sec + shift_sec)
        new_t = t_adj
        if len(cand_times) > 0:
            lo = int(np.searchsorted(cand_times, t_adj - win_sec))
            hi = int(np.searchsorted(cand_times, t_adj + win_sec))
            if hi > lo:
                # Pick strongest transient weighted gently by proximity
                best_idx = lo
                best_score = -1.0
                for idx in range(lo, hi):
                    dist = abs(float(cand_times[idx]) - t_adj)
                    score = float(cand_weights[idx]) * (1.0 - 0.35 * (dist / win_sec))
                    if score > best_score:
                        best_score = score
                        best_idx = idx
                new_t = float(cand_times[best_idx])
                snapped_count += 1

        out.append(
            DownbeatMarker(
                time_sec=round(new_t, 4),
                numerator=m.numerator,
                denominator=m.denominator,
                locked=m.locked,
            )
        )

    return out, snapped_count


def straighten_steady_taps(
    taps: list[DownbeatMarker],
    tolerance_pct: float = 5.5,
) -> list[DownbeatMarker]:
    """Flatten +/-5.5% human tap wobble inside steady runs into constant-BPM bar spacing."""
    sorted_m = sorted(taps, key=lambda x: x.time_sec)
    if len(sorted_m) < 4:
        return sorted_m

    durs = [sorted_m[i + 1].time_sec - sorted_m[i].time_sec for i in range(len(sorted_m) - 1)]
    tol = tolerance_pct / 100.0

    # Group consecutive bars with similar duration (minimum 3 bars)
    groups: list[tuple[int, int]] = []  # (start_bar_idx, end_bar_idx inclusive)
    g_start = 0
    g_durs = [durs[0]]
    for i in range(1, len(durs)):
        med = statistics.median(g_durs)
        if med > 0 and abs(durs[i] - med) / med <= tol:
            g_durs.append(durs[i])
        else:
            if (i - g_start) >= 3:
                groups.append((g_start, i - 1))
            g_start = i
            g_durs = [durs[i]]
    if (len(durs) - g_start) >= 3:
        groups.append((g_start, len(durs) - 1))

    out = [m.model_copy() for m in sorted_m]
    for s_idx, e_idx in groups:
        n_bars = e_idx - s_idx + 1
        t_start = out[s_idx].time_sec
        t_end = out[e_idx + 1].time_sec
        even_dur = (t_end - t_start) / float(n_bars)
        for k in range(1, n_bars):
            out[s_idx + k].time_sec = round(t_start + k * even_dur, 4)

    return out


def fill_missed_double_gaps(taps: list[DownbeatMarker]) -> tuple[list[DownbeatMarker], int]:
    """Detect ~2x bar gaps caused by a skipped Numpad-0 tap and split them cleanly at midpoint."""
    sorted_m = sorted(taps, key=lambda x: x.time_sec)
    if len(sorted_m) < 3:
        return sorted_m, 0

    durs = [sorted_m[i + 1].time_sec - sorted_m[i].time_sec for i in range(len(sorted_m) - 1)]
    med_dur = statistics.median(durs)
    if med_dur < 0.35:
        return sorted_m, 0

    out: list[DownbeatMarker] = [sorted_m[0].model_copy()]
    added = 0
    for i in range(len(durs)):
        cur_dur = durs[i]
        # Local reference around i
        near = durs[max(0, i - 3) : min(len(durs), i + 4)]
        ref = statistics.median([d for d in near if d <= med_dur * 1.65] or [med_dur])
        if 1.75 * ref <= cur_dur <= 2.35 * ref:
            mid_t = 0.5 * (sorted_m[i].time_sec + sorted_m[i + 1].time_sec)
            out.append(
                DownbeatMarker(
                    time_sec=round(mid_t, 4),
                    numerator=sorted_m[i].numerator,
                    denominator=sorted_m[i].denominator,
                )
            )
            added += 1
        out.append(sorted_m[i + 1].model_copy())

    return out, added


def auto_split_sections_from_analysis(analysis: SongAnalysis) -> list[SectionOverride]:
    """Segment song into bar-aligned musical sections using GP markers or audio/MIDI structure."""
    from taikolab.arranger.quantizer import build_measure_slots
    from taikolab.arranger.section_builder import auto_build_sections

    slots = build_measure_slots(analysis)
    return auto_build_sections(analysis, slots) or _default_sections_from_analysis(analysis)

def _default_sections_from_analysis(analysis: SongAnalysis) -> list[SectionOverride]:
    if not analysis.tempo_regions:
        return [SectionOverride(start_sec=0.0, end_sec=analysis.duration_sec, label="Full Song", follow_mode="auto")]

    merged: list[SectionOverride] = []
    for reg in analysis.tempo_regions:
        if merged and (reg.end_sec - reg.start_sec) < 4.0:
            merged[-1].end_sec = reg.end_sec
            continue
        merged.append(
            SectionOverride(
                start_sec=round(reg.start_sec, 3),
                end_sec=round(reg.end_sec, 3),
                label=f"Part {len(merged) + 1} ({reg.bpm:.0f} BPM {reg.numerator}/{reg.denominator})",
                follow_mode="auto",
            )
        )
    if merged:
        merged[0].start_sec = 0.0
        merged[-1].end_sec = round(analysis.duration_sec, 3)
    return merged


def _auto_heal_chart_rolls_and_balloons(chart, overrides: SongOverrides | None = None) -> None:
    """Cleanly resolve overlapping notes, unclosed rolls, and mismatched balloon counts."""
    from taikolab.exporters.tja_writer import _sanitize_measures_rolls

    for course in chart.courses:
        if course.measures:
            clean_grids = _sanitize_measures_rolls(course.measures)
            for m, grid in zip(course.measures, clean_grids):
                m.notes = grid
        balloon_total = sum(1 for m in course.measures for n in m.notes if n in (TaikoNote.BALLOON.value, TaikoNote.KUSUDAMA.value))
        while len(course.balloon_counts) < balloon_total:
            course.balloon_counts.append(10)
        if len(course.balloon_counts) > balloon_total:
            course.balloon_counts = course.balloon_counts[:balloon_total]
        if overrides and course.difficulty in overrides.balloon_counts_by_course:
            overrides.balloon_counts_by_course[course.difficulty] = list(course.balloon_counts)


def _validate_manual_rolls(chart, auto_heal: bool = False) -> None:
    if auto_heal:
        _auto_heal_chart_rolls_and_balloons(chart)
        return
    for course in chart.courses:
        active_roll = False
        balloon_total = 0
        for measure in course.measures:
            for note in measure.notes:
                if note in (
                    TaikoNote.DRUMROLL.value,
                    TaikoNote.BIG_DRUMROLL.value,
                    TaikoNote.BALLOON.value,
                    TaikoNote.KUSUDAMA.value,
                ):
                    if active_roll:
                        raise HTTPException(
                            status_code=422,
                            detail=f"{course.difficulty.title()} has overlapping roll markers",
                        )
                    active_roll = True
                    balloon_total += note in (TaikoNote.BALLOON.value, TaikoNote.KUSUDAMA.value)
                elif note == TaikoNote.END.value:
                    if not active_roll:
                        raise HTTPException(
                            status_code=422,
                            detail=f"{course.difficulty.title()} has an end marker without a roll",
                        )
                    active_roll = False

        if active_roll:
            raise HTTPException(
                status_code=422,
                detail=f"{course.difficulty.title()} has an unclosed roll or balloon",
            )
        if balloon_total != len(course.balloon_counts):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{course.difficulty.title()} has {balloon_total} balloon(s) but "
                    f"{len(course.balloon_counts)} balloon count(s)"
                ),
            )


def _build_chart_payload(song_id: str, overrides: SongOverrides | None = None, export_sim: bool = False, chart_snapshot: TaikoChart | None = None, *, preview_only: bool = False, check_export: bool = False, confirmation: str = "") -> ArrangeResponse:
    persist_overrides = overrides is not None
    loading_existing = preview_only and not persist_overrides and chart_snapshot is None and not export_sim
    cfg = load_config(overrides.preset if overrides else None)
    song_dir = cfg.song_dir(song_id)
    analysis_path = song_dir / "analysis.json"
    if not analysis_path.exists():
        raise HTTPException(status_code=404, detail=f"Missing analysis.json for '{song_id}'")

    analysis = SongAnalysis.model_validate_json(analysis_path.read_text(encoding="utf-8"))
    if not loading_existing and not analysis.energy_curve:
        from taikolab.ingest.vocal_riff_tracker import ensure_energy_curve

        if ensure_energy_curve(analysis, song_dir=song_dir):
            analysis_path.write_text(analysis.model_dump_json(indent=2), encoding="utf-8")

    overrides_path = song_dir / "overrides.json"
    if overrides is None:
        if overrides_path.exists():
            overrides = SongOverrides.model_validate_json(overrides_path.read_text(encoding="utf-8"))
            if not overrides.sections:
                overrides.sections = _default_sections_from_analysis(analysis)
        else:
            overrides = SongOverrides(
                song_id=song_id,
                title=analysis.title,
                artist=analysis.artist,
                preset=cfg.preset.name,
                global_offset_ms=cfg.settings.global_audio_offset_ms,
                sections=_default_sections_from_analysis(analysis),
            )
    cfg = load_config(overrides.preset or cfg.preset.name)
    # Existing workspaces made before this preference was introduced adopt the
    # actual simulator export state without changing anything simply by opening.
    if overrides.startup_preroll_sec is None:
        try:
            existing = game_tja_paths(cfg.settings.opentaiko_songs_dir, song_id)
            overrides.startup_preroll_sec = inspect_preroll(existing[0] if existing else None) or 0
        except (OSError, ValueError):
            overrides.startup_preroll_sec = 0
    apply_chart_controls_to_config(cfg, overrides)
    chart_source = "explicit_arrangement"
    if loading_existing:
        from taikolab.exporters.chart_snapshot import load_published_chart
        published = song_dir / f"{song_id}.tja"
        if not published.is_file():
            raise HTTPException(status_code=409, detail="No published chart yet. Build this song explicitly first.")
        try:
            chart, chart_source = load_published_chart(published, analysis, cfg, overrides)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=f"Existing chart could not be loaded: {exc}") from exc
        # Legacy TJA times include the exported offset. Avoid applying it twice.
        if chart_source == "legacy_tja_grid":
            overrides.global_offset_ms = 0.0
        elif chart_source == "legacy_grid_matched" and chart.courses and chart.courses[0].measures:
            shift = 1000.0 * (chart.offset_sec - chart.courses[0].measures[0].start_sec)
            if abs(shift - (overrides.global_offset_ms or 0.0)) > 1.0:
                overrides.global_offset_ms = shift
    elif chart_snapshot is not None:
        chart_source = "provided_snapshot"
        chart = chart_snapshot.model_copy(deep=True)
        if overrides.title:
            chart.title = overrides.title
        if overrides.artist:
            chart.subtitle = overrides.artist
        if overrides.scene_preset is not None:
            raw_scene = overrides.scene_preset.strip()
            chart.scene_preset = "" if raw_scene.lower() in ("", "none", "auto", "(auto / none)") else raw_scene
    else:
        chart = arrange_song(analysis, cfg, overrides=overrides)
    for course in chart.courses:
        if not loading_existing and course.difficulty in overrides.balloon_counts_by_course:
            counts = overrides.balloon_counts_by_course[course.difficulty]
            if chart_snapshot is None and len(counts) != len(course.balloon_counts):
                # A regenerated chart may contain fewer balloons than the saved
                # override. Keep the new valid generated counts in that case.
                overrides.balloon_counts_by_course[course.difficulty] = list(course.balloon_counts)
            else:
                course.balloon_counts = list(counts)
    if not loading_existing and chart_snapshot is None and overrides.trim_end_sec is not None:
        try:
            overrides.trim_end_sec = trim_chart_tail(chart, overrides.trim_end_sec)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not loading_existing and chart_snapshot is None:
        for course in chart.courses:
            if course.difficulty in overrides.balloon_counts_by_course:
                overrides.balloon_counts_by_course[course.difficulty] = list(course.balloon_counts)
    _validate_manual_rolls(chart)
    if not loading_existing and overrides.alignment_anchors:
        from taikolab.arranger.alignment_anchors import validate_anchors
        try:
            validate_anchors(analysis, overrides, chart)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    tja_path = song_dir / f"{song_id}.tja"
    audio_file = song_dir / analysis.audio_path
    if not loading_existing and audio_file.is_file() and (
        overrides.trim_end_sec is not None or (chart.wave_filename or "").startswith(".taikolab-edit-")
    ):
        audio_file = _render_trimmed_audio(
            audio_file,
            overrides.trim_end_sec,
            overrides.audio_fade_duration_sec,
            overrides.global_offset_ms or 0.0,
            output_dir=song_dir,
            post_cutoff=True,
        )
        chart.wave_filename = audio_file.name
    elif not loading_existing and overrides.audio_fade_duration_sec is not None:
        raise HTTPException(status_code=422, detail="Audio fade was requested, but no source audio is available.")
    if export_sim and overrides.startup_preroll_sec == 2 and not audio_file.is_file():
        raise HTTPException(422, "Startup preroll requires the original workspace audio.")
    if export_sim and check_export:
        storage_id(song_id)
        display_name(chart.title)
        if chart.subtitle:
            display_name(chart.subtitle)
        box = resolve_opentaiko_box_dir(cfg.settings.opentaiko_songs_dir)
        targets = [tja_path, overrides_path, song_dir / "chart_snapshot.json"]
        if box:
            try:
                target_tja = export_target_tja(cfg.settings.opentaiko_songs_dir, song_id, tja_path.name)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            dest = target_tja.parent
            targets += [target_tja, dest / export_audio_name(chart.subtitle or "", chart.title, song_id),
                        dest / "audio.wav", dest / "audio_clean.wav"]
        backup_files(confirm_files(targets, confirmation, note=f"Export {chart.title} — {chart.subtitle or ''}. Backups will be kept."))
    fade_tail_sec = 0.0
    if not preview_only and overrides.trim_end_sec is not None and overrides.audio_fade_duration_sec is not None:
        _, fade_tail_sec = _planned_post_chart_fade(
            song_dir / analysis.audio_path, overrides.trim_end_sec,
            overrides.audio_fade_duration_sec, overrides.global_offset_ms or 0.0)
        print(f"[TaikoLab Playback Tail] Explicit post-cutoff fade: {fade_tail_sec:.3f}s.")
    audio_duration_report = None
    from taikolab.exporters.publish_guard import workspace_publish_guard, atomic_write_bytes
    try:
        with workspace_publish_guard((tja_path, overrides_path, song_dir / "chart_snapshot.json"),
                                     enabled=not preview_only):
            # Opening or previewing never publishes or regenerates a missing chart.
            if not preview_only:
                if persist_overrides and overrides is not None:
                    atomic_write_bytes(overrides_path, overrides.model_dump_json(indent=2).encode("utf-8"))
                write_tja_file(
                    chart,
                    tja_path,
                    outro_bars=overrides.outro_bars if overrides.trim_end_sec and not overrides.audio_fade_duration_sec else 0,
                    fade_tail_sec=fade_tail_sec,
                    startup_preroll_sec=overrides.startup_preroll_sec,
                    bpm_deadzone=cfg.settings.smooth_bpm_deadzone,
                    normalize_scroll=cfg.settings.normalize_scroll_on_bpm_change,
                    target_highway_speed=cfg.settings.target_highway_speed,
                    target_highway_speed_by_course=cfg.settings.target_highway_speed_by_course,
                )

            exported_str = None
            if export_sim:
                try:
                    from taikolab.exporters.audio_duration_guard import workspace_full_duration
                    audio_duration_report = workspace_full_duration(song_dir, song_dir / analysis.audio_path,
                                                                   analysis.duration_sec)
                    audio_duration_report["explicit_fade"] = overrides.audio_fade_duration_sec is not None
                    copied = export_to_opentaiko(tja_path, audio_file, cfg.settings.opentaiko_songs_dir,
                                                 folder_name=song_id, startup_preroll_sec=overrides.startup_preroll_sec,
                                                 protect_audio_tail=overrides.audio_fade_duration_sec is None,
                                                 duration_report=audio_duration_report)
                except (OSError, ValueError) as exc:
                    raise HTTPException(422, str(exc)) from exc
                exported_str = str(copied) if copied else None
    except (OSError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    exported_preroll = None
    saved_preroll = None
    try:
        if overrides_path.is_file():
            saved_preroll = json.loads(overrides_path.read_text(encoding="utf-8")).get("startup_preroll_sec")
    except (OSError, ValueError, TypeError):
        pass
    try:
        existing_game = game_tja_paths(cfg.settings.opentaiko_songs_dir, song_id)
        exported_preroll = inspect_preroll(existing_game[0] if existing_game else None)
        background = background_summary(existing_game[0] if existing_game else None,
                                        inherited_background(song_dir) if not existing_game else None)
    except (OSError, ValueError) as exc:
        background = {"status": "error", "message": str(exc), "assets": []}

    diag = [vars(analyze_course(c)) for c in chart.courses]
    stems_avail = ["mix"]
    if analysis.stems.drums and Path(analysis.stems.drums).exists():
        stems_avail.append("drums")
    if analysis.stems.vocals and Path(analysis.stems.vocals).exists():
        stems_avail.append("vocals")
    if analysis.stems.instruments and Path(analysis.stems.instruments).exists():
        stems_avail.append("instruments")

    from taikolab.ui.source_recovery import resolve_sources, LABELS
    source_details = resolve_sources(song_dir, analysis.audio_path, root=cfg.root_dir, legacy=load_wizard_preferences(cfg.root_dir))
    source_audio_path = source_details["audio"]["path"]
    source_midi_path = source_details["midi"]["path"]
    source_gp_path = source_details["gp"]["path"]
    source_musicxml_path = source_details["musicxml"]["path"]
    source_warnings = [f"{LABELS[kind]}: {item['message']}" for kind, item in source_details.items()
                       if item["status"] in ("fallback", "decoded", "missing")]
    # Read-only reference geometry for selection filters. Never alter the chart.
    selection_source_spans = []
    selection_source_kind = "unavailable"
    if any(hit.source == "tab" for hit in analysis.drum_hits):
        try:
            from taikolab.arranger.quantizer import midi_grid_problem, _build_unwarped_measure_slots
            problem = midi_grid_problem(analysis)
            if problem is None:
                slots = analysis.midi_measure_spans
                selection_source_kind = "captured"
            elif problem == "no captured MIDI measure grid":
                slots = _build_unwarped_measure_slots(analysis, None)
                selection_source_kind = "legacy reconstructed"
            else:
                slots = []
            selection_source_spans = [
                {"start_sec": m.start_sec, "end_sec": m.end_sec,
                 "numerator": m.numerator, "denominator": m.denominator}
                for m in slots
            ]
        except Exception:
            selection_source_spans = []
            selection_source_kind = "unavailable"
    return ArrangeResponse(
        song_id=song_id,
        analysis_summary={
            "source_warnings": source_warnings,
            "source_details": source_details,
            "title": analysis.title,
            "artist": analysis.artist,
            "duration_sec": analysis.duration_sec,
            "audio_path": analysis.audio_path,
            "source_audio_path": source_audio_path,
            "source_midi_path": source_midi_path,
            "source_gp_path": source_gp_path,
            "source_musicxml_path": source_musicxml_path,
            "chart_source": chart_source,
            "alignment_id": analysis.alignment_id,
            "source_grid_count": len(analysis.midi_measure_spans or ()),
            "selection_source_spans": selection_source_spans,
            "selection_source_kind": selection_source_kind,
            "audio_duration_report": audio_duration_report,
            "startup_preroll_saved_sec": saved_preroll,
            "startup_preroll_exported_sec": exported_preroll,
            "background": background,
            "stems_available": stems_avail,
            "drum_hits": len(analysis.drum_hits),
            "vocal_events": len(analysis.vocal_events),
            "guitar_events": len(analysis.guitar_events),
            "simulator_dir": cfg.settings.opentaiko_songs_dir,
        },
        overrides=overrides,
        chart=chart.model_dump(),
        diagnostics=diag,
        reference_hits=[
            {
                "time_sec": hit.time_sec,
                "drum_class": hit.drum_class,
                "velocity": hit.velocity,
            }
            for hit in analysis.drum_hits
            if hit.source == "tab"
        ],
        exported_path=exported_str,
    )


def create_app() -> FastAPI:
    app = FastAPI(title="TaikoLab Director's Console")
    from taikolab.ui.studio_routes import install_routes
    from taikolab.ui.studio_isolation import isolated_tja
    install_routes(app)
    imported_tja: dict[str, TjaDocument] = {}
    uploaded_tja_ids: set[str] = set()
    build_jobs: dict[str, dict] = {}
    build_jobs_lock = threading.Lock()
    build_start_lock = threading.Lock()

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    def index(request: Request):
        # If song or import_id is requested, load Customization Console; otherwise default to Auto Chart Builder (Page 1)
        if request.query_params.get("song") or request.query_params.get("import_id") or request.query_params.get("console"):
            return FileResponse(str(STATIC_DIR / "index.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
        return FileResponse(str(STATIC_DIR / "wizard.html"))

    @app.get("/console")
    @app.get("/editor")
    def console_page():
        return FileResponse(str(STATIC_DIR / "index.html"), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

    @app.get("/wizard")
    def wizard_page():
        return FileResponse(str(STATIC_DIR / "wizard.html"))

    @app.get("/api/hori-defaults")
    def hori_defaults():
        hori = load_config().hori
        values = hori.model_dump()
        values["max_nps_ura"] = hori.max_nps_for("ura")
        values["min_gap_ms_ura"] = hori.min_gap_ms_for("ura")
        return values

    @app.post("/api/diagnostics/export")
    def export_diagnostics(payload: dict):
        text = payload.get("text")
        if not isinstance(text, str) or len(text.encode("utf-8")) > 8_000_000:
            raise HTTPException(422, "Diagnostic text must be at most 8 MB.")
        try:
            folder = load_config().root_dir / "logs"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (datetime.now().strftime("TaikoLab-Diagnostics-%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8] + ".txt")
            with path.open("x", encoding="utf-8") as stream:
                stream.write(text)
        except OSError as exc:
            raise HTTPException(500, f"Could not save diagnostics: {exc}") from exc
        return {"path": str(path)}

    @app.post("/api/chart-dna")
    def chart_dna_report(course: ChartDifficulty):
        # Analyze the accepted snapshot without writing anything.
        try:
            return analyze_chart_dna(course)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    def export_settings_state(cfg, prefs):
        from taikolab.exporters.tja_writer import box_metadata
        folder = Path(cfg.settings.opentaiko_songs_dir)
        ready = bool(prefs.get("opentaiko_songs_dir")) and folder.is_dir()
        try:
            metadata = box_metadata(folder)
        except (OSError, ValueError):
            metadata = {"enabled": False, "title": "", "subtitle": ""}
        return {"export_destination_saved": ready,
                "export_settings_open": not ready or prefs.get("export_settings_open", True),
                "box_metadata": metadata}

    @app.get("/api/wizard/state")
    def get_wizard_state():
        cfg = load_config()
        prefs = load_wizard_preferences(cfg.root_dir)
        controls = prefs.get("chart_controls") or {}
        from taikolab.ui.source_folders import remembered_folder
        workspace_root = cfg.song_dir("placeholder").parent
        from taikolab.metadata import get_saved_audiometa_api_key
        return {
            "songs_dir": cfg.settings.opentaiko_songs_dir,
            **export_settings_state(cfg, prefs),
            "source_libraries": __import__("taikolab.ui.source_recovery", fromlist=["library_roots"]).library_roots(cfg.root_dir),
            "audiometa_key_saved": bool(get_saved_audiometa_api_key()),
            "audio_directory": remembered_folder(cfg.root_dir, workspace_root, "audio", prefs),
            "midi_directory": remembered_folder(cfg.root_dir, workspace_root, "midi", prefs),
            "gp_directory": remembered_folder(cfg.root_dir, workspace_root, "gp", prefs),
            "musicxml_directory": remembered_folder(cfg.root_dir, workspace_root, "musicxml", prefs),
            "scene_preset": controls.get("scene_preset", "MARIO"),
            "chart_controls": controls,
            "edition": "Standard",
            "ingest_mode": "cpu_hpss",
            "append_version_tag": prefs.get("append_version_tag", False),
            "title_append_text": prefs.get("title_append_text", ""),
            "slider_profiles": prefs.get("slider_profiles", {}),
            "builtin_profiles": BUILTIN_SLIDER_PROFILES,
            "builtin_profile_info": PROFILE_INFO,
        }

    @app.post("/api/wizard/source-libraries")
    def save_source_libraries(payload: dict):
        from taikolab.ui.source_recovery import save_library_roots
        cfg=load_config()
        try:
            roots=save_library_roots(cfg.root_dir,cfg.song_dir("placeholder").parent,payload)
        except (ValueError,OSError) as exc:
            raise HTTPException(status_code=422,detail=str(exc)) from exc
        print(f"[TaikoLab Sources] Library folders saved: {roots}",flush=True)
        return roots

    @app.post("/api/wizard/settings")
    def save_wizard_settings(payload: dict):
        cfg = load_config()
        from taikolab.exporters.tja_writer import ensure_export_box
        prefs = load_wizard_preferences(cfg.root_dir)
        try:
            if "songs_dir" in payload:
                value = payload["songs_dir"]
                if not isinstance(value, str) or not value.strip():
                    raise ValueError("Choose an export destination folder.")
                folder = Path(value.strip()).expanduser()
                if not folder.is_absolute():
                    raise ValueError("Use an absolute folder path.")
                if not folder.exists():
                    if folder == cfg.root_dir / "exports" / "Songs":
                        folder.mkdir(parents=True)
                    else:
                        if not folder.parent.is_dir():
                            raise ValueError("Choose an existing parent folder before naming a new folder.")
                        folder.mkdir()
                if not folder.is_dir():
                    raise ValueError("Export destination must be a folder.")
                folder = folder.resolve()
                if payload.get("save_box") is True:
                    if str(folder) != str(Path(cfg.settings.opentaiko_songs_dir).resolve()):
                        raise ValueError("Save the destination before editing its box details.")
                    ensure_export_box(folder, title=payload.get("box_title"), subtitle=payload.get("box_subtitle"))
                save_wizard_preferences(cfg.root_dir, str(folder))
            elif isinstance(payload.get("export_settings_open"), bool):
                if prefs.get("opentaiko_songs_dir") and Path(cfg.settings.opentaiko_songs_dir).is_dir():
                    save_wizard_preferences(cfg.root_dir, export_settings_open=payload["export_settings_open"])
            else:
                raise ValueError("No export setting supplied.")
            cfg = load_config()
            return {"ok": True, "songs_dir": cfg.settings.opentaiko_songs_dir,
                    **export_settings_state(cfg, load_wizard_preferences(cfg.root_dir))}
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/wizard/browse")
    def browse_dialog(kind: str = Query("audio"), initialdir: str | None = None):
        import tkinter as tk
        from tkinter import filedialog

        from taikolab.metadata import read_audio_tags, suggest_title_artist_from_filename
        from taikolab.song_setup import normalize_songs_directory

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path_str = ""
        title = ""
        artist = ""
        start_dir = initialdir if initialdir and Path(initialdir).is_dir() else None
        from taikolab.ui.source_recovery import EXTENSIONS, inside
        cfg = load_config()
        workspace_root = cfg.song_dir("placeholder").parent
        from taikolab.ui.source_folders import initial_folder, remember_folder
        if kind in EXTENSIONS:
            prefs = load_wizard_preferences(cfg.root_dir)
            start_dir = initial_folder(cfg.root_dir, workspace_root, kind, prefs, start_dir)
            print(f"[TaikoLab Sources] {kind} Browse starts in: {start_dir}", flush=True)

        if kind == "audio":
            path_str = filedialog.askopenfilename(
                title="Choose song audio",
                filetypes=[("Audio files", "*.mp3 *.ogg *.wav *.flac"), ("All files", "*.*")],
                initialdir=start_dir,
            )
            if path_str:
                p = Path(path_str)
                try:
                    title, artist = read_audio_tags(p)
                except Exception:
                    pass
                if not title:
                    title, artist = suggest_title_artist_from_filename(p)
        elif kind == "midi":
            path_str = filedialog.askopenfilename(
                title="Choose MIDI tab",
                filetypes=[("MIDI files", "*.mid *.midi"), ("All files", "*.*")],
                initialdir=start_dir,
            )
        elif kind == "gp":
            path_str = filedialog.askopenfilename(
                title="Choose Guitar Pro file",
                filetypes=[("Guitar Pro files", "*.gp *.gpx *.gp5 *.gp4"), ("All files", "*.*")],
                initialdir=start_dir,
            )
        elif kind == "musicxml":
            path_str = filedialog.askopenfilename(
                title="Choose matching MusicXML score",
                filetypes=[("MusicXML scores", "*.musicxml *.xml *.mxl"), ("All files", "*.*")],
                initialdir=start_dir,
            )
        elif kind == "source_folder":
            print(f"[TaikoLab Sources] Opening folder picker: {start_dir}", flush=True)
            try:
                path_str = filedialog.askdirectory(parent=root, title="Search local source files",
                                                  initialdir=start_dir or str(Path.home()), mustexist=True)
            except Exception as exc:
                root.destroy()
                print(f"[TaikoLab Sources] Folder picker failed: {exc}", flush=True)
                raise HTTPException(status_code=500, detail=f"Folder picker failed: {exc}")
            print(f"[TaikoLab Sources] Folder picker: {path_str or 'cancelled'}", flush=True)
        elif kind == "folder":
            path_str = filedialog.askdirectory(title="Choose OpenTaiko / YataiDON Songs folder")
        elif kind == "exe":
            sel_exe = filedialog.askopenfilename(
                title="Choose OpenTaiko.exe or YataiDON.exe",
                filetypes=[("Windows executable", "*.exe")],
            )
            if sel_exe:
                try:
                    path_str = str(normalize_songs_directory(Path(sel_exe)))
                except Exception:
                    path_str = sel_exe

        remembered_directory = ""
        if path_str and kind in EXTENSIONS:
            directory = str(Path(path_str).parent)
            if not inside(directory, workspace_root):
                try:
                    remembered_directory = remember_folder(cfg.root_dir, workspace_root, kind, path_str)
                    if remembered_directory:
                        print(f"[TaikoLab Sources] {kind} Browse remembered: {remembered_directory}", flush=True)
                except (OSError, ValueError) as exc:
                    print(f"[TaikoLab Sources] Could not save {kind} browse directory: {exc}")
        root.destroy()
        return {"path": path_str, "title": title, "artist": artist,
                "remembered_directory": remembered_directory}

    @app.get("/api/editor/instrument-references/{song_id}")
    def instrument_references_api(song_id: str):
        from taikolab.ingest.instrument_reference import load_references
        cfg = load_config()
        folder = cfg.song_dir(song_id)
        if not song_id or Path(song_id).name != song_id or song_id.startswith((".", "_")) or folder.resolve().parent != cfg.song_dir("placeholder").parent.resolve():
            raise HTTPException(status_code=422, detail="Invalid workspace.")
        if not (folder / "analysis.json").is_file():
            raise HTTPException(status_code=404, detail="Workspace not found.")
        try:
            saved=folder/"overrides.json"
            arrangement=json.loads(saved.read_text(encoding="utf-8")).get("source_arrangement") if saved.is_file() else None
            if arrangement and arrangement.get("track_role_overrides"):
                settings=SourceArrangementSettings.model_validate(arrangement)
                from taikolab.arranger.midi_routing import arrangement_references
                result=arrangement_references(folder,settings)
            else:
                result = load_references(folder)
        except (OSError, ValueError, KeyError, TypeError, EOFError, ImportError) as exc:
            return {"status":"unavailable","tracks":[],"message":str(exc)}
        print(f"[TaikoLab Instrument Reference] {song_id}: {len(result['tracks'])} verified aligned tracks.", flush=True)
        return result

    @app.get("/api/songs/{song_id}/staged-midi-inventory")
    def staged_midi_inventory(song_id: str):
        from taikolab.ingest.midi_tracks import scan_midi
        try:
            storage_id(song_id)
            folder = load_config().song_dir(song_id)
            midi = next((folder / name for name in ("input.mid", "input.midi") if (folder / name).is_file()), None)
            if midi is None:
                raise ValueError("No staged MIDI; a full build is required.")
            result = scan_midi(midi)
            alignment = folder / "alignment.json"
            analysis = folder / "analysis.json"
            result["alignment_verified"] = False
            if alignment.is_file() and analysis.is_file():
                sidecar = json.loads(alignment.read_text(encoding="utf-8"))
                cached = json.loads(analysis.read_text(encoding="utf-8"))
                result["alignment_verified"] = bool(cached.get("alignment_id") and
                    cached["alignment_id"] == sidecar.get("alignment_id") and
                    result["sha256"] == sidecar.get("midi_sha256") and
                    result["ticks_per_beat"] == sidecar.get("ticks_per_quarter"))
            if not result["alignment_verified"]:
                result["warnings"].append("No verified captured MIDI alignment; source-guided locked rebuild unavailable.")
            return result
        except ImportError as exc:
            raise HTTPException(503, "MIDI scan requires mido.") from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/wizard/midi-tracks")
    def midi_tracks_api(payload: dict):
        from taikolab.ingest.midi_tracks import scan_midi
        path = payload.get("path")
        if not isinstance(path, str) or not path.strip():
            raise HTTPException(status_code=422, detail="Select a MIDI file.")
        try:
            result = scan_midi(path.strip())
        except ImportError as exc:
            raise HTTPException(status_code=503, detail="MIDI scan requires the existing mido dependency.") from exc
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Cannot scan MIDI: {exc}") from exc
        print(f"[TaikoLab MIDI Scan] {len(result['tracks'])} track/channel entries, {result['note_count']} attacks; SHA256={result['sha256']}", flush=True)
        return result

    @app.post("/api/wizard/source-candidates")
    def source_candidates_api(payload: dict):
        from taikolab.ui.source_recovery import EXTENSIONS, find_candidates, resolve_sources, read_json
        cfg = load_config()
        kind = str(payload.get("kind", ""))
        song_id = str(payload.get("song_id", ""))
        if kind not in EXTENSIONS or not song_id or Path(song_id).name != song_id or song_id.startswith((".", "_")):
            raise HTTPException(status_code=422, detail="Invalid source search request.")
        folder = cfg.song_dir(song_id)
        workspace = cfg.song_dir("placeholder").parent.resolve()
        if folder.resolve().parent != workspace or not (folder / "analysis.json").is_file():
            raise HTTPException(status_code=404, detail="Workspace not found.")
        analysis = read_json(folder / "analysis.json")
        details = resolve_sources(folder)
        original = details[kind]["original"]
        prefs = load_wizard_preferences(cfg.root_dir)
        directory = str(payload.get("directory") or "")
        from taikolab.ui.source_folders import remembered_folder
        from taikolab.ui.source_recovery import search_roots
        roots = [directory] if directory else search_roots(cfg.root_dir, workspace, kind, prefs, original)
        if directory and not Path(directory).is_dir():
            raise HTTPException(status_code=422, detail="Folder does not exist or is inaccessible.")
        artist = str(payload.get("artist") or analysis.get("artist") or "")
        title = str(payload.get("title") or analysis.get("title") or "")
        print(f"[TaikoLab Sources] {song_id} {kind}: searching {roots!r} for {artist} - {title}", flush=True)
        result = find_candidates(kind, roots, artist, title, float(analysis.get("duration_sec") or 0), workspace)
        print(f"[TaikoLab Sources] {song_id} {kind}: {len(result['results'])} candidates; {result['scanned']} entries; capped={result['limited']}", flush=True)
        return result

    @app.post("/api/wizard/search-metadata")
    def search_metadata_api(payload: dict):
        from taikolab.metadata import get_saved_audiometa_api_key, search_audiometa_tracks
        artist = payload.get("artist", "").strip()
        title = payload.get("title", "").strip()
        supplied_key = payload.get("key", "")
        if not isinstance(supplied_key, str):
            raise HTTPException(status_code=422, detail="Audiometa API key must be text.")
        api_key = supplied_key.strip() or get_saved_audiometa_api_key() or ""
        results = search_audiometa_tracks(artist, title, api_key)
        return {"results": [vars(r) for r in results]}

    @app.post("/api/wizard/save-api-key")
    def save_api_key_api(payload: dict):
        from taikolab.metadata import MetadataLookupError, save_audiometa_api_key
        key = payload.get("key", "")
        if not isinstance(key, str) or not key.strip():
            raise HTTPException(status_code=422, detail="Enter an Audiometa API key before saving.")
        try:
            # keyring.set_password replaces the existing value for this service/user pair.
            save_audiometa_api_key(key.strip())
        except MetadataLookupError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"ok": True}

    @app.get("/api/wizard/build-status/{job_id}")
    def get_build_status(job_id: str, offset: int = Query(0, ge=0)):
        with build_jobs_lock:
            job = build_jobs.get(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail="Build job not found.")
            logs = job["logs"]
            return {
                "job_id": job_id,
                "status": job["status"],
                "logs": logs[offset:],
                "next_offset": len(logs),
                "result": job["result"],
                "error": job["error"],
            }

    @app.post("/api/wizard/build-cancel/{job_id}")
    def cancel_build_api(job_id: str):
        # Serialize cancellation with child creation and final manifest publication.
        with build_jobs_lock:
            job = build_jobs.get(job_id)
            if job is None:
                raise HTTPException(404, "Build job not found.")
            if job["status"] == "cancelling":
                return {"status": "cancelling"}
            if job["status"] != "running":
                raise HTTPException(409, "Build has already finished or is finalizing.")
            process = job.get("process")
            if process is not None:
                if process.poll() is not None:
                    raise HTTPException(409, "Pipeline already exited; wait for finalization.")
                try:
                    if os.name == "nt":
                        killed = subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        if killed.returncode != 0:
                            raise OSError(killed.stdout.decode(errors="replace").strip() or "taskkill failed")
                    else:
                        import signal
                        os.killpg(process.pid, signal.SIGKILL)
                except (OSError, subprocess.SubprocessError) as exc:
                    raise HTTPException(409, f"Could not stop the entire build process: {exc}. No cancellation cleanup attempted.") from exc
            job["status"] = "cancelling"
            job["logs"].append("[BUILD CANCEL] Stop requested; waiting for pipeline to exit before removing staged output.")
            return {"status": "cancelling"}

    @app.post("/api/wizard/build")
    def build_chart_api(payload: dict):
        with build_start_lock:
            with build_jobs_lock:
                if any(j["status"] in ("running", "cancelling", "finalizing") for j in build_jobs.values()):
                    raise HTTPException(409, "A chart build is already active. Wait for it or cancel it first.")
            return _start_build_chart(payload)

    def _start_build_chart(payload: dict):
        import shutil

        from taikolab.song_setup import (
            MUSICXML_EXTENSIONS,
            detect_next_version,
            make_song_id,
            normalize_songs_directory,
            stage_song_inputs,
            write_build_manifest,
        )

        cfg = load_config()
        audio_value = payload.get("audio_path")
        title = str(payload.get("title", "")).strip()
        artist = str(payload.get("artist", "")).strip()
        songs_dir_value = cfg.settings.opentaiko_songs_dir
        if not isinstance(audio_value, str) or not audio_value.strip():
            raise HTTPException(status_code=422, detail="Choose an audio file.")
        if not title or not artist:
            raise HTTPException(status_code=422, detail="Song title and artist are required.")
        if not songs_dir_value:
            raise HTTPException(status_code=422, detail="Choose the OpenTaiko / YataiDON Songs folder.")

        audio_src = Path(audio_value)
        if not audio_src.is_file():
            raise HTTPException(status_code=422, detail="Audio file does not exist.")

        midi_value = payload.get("midi_path")
        gp_value = payload.get("gp_path")
        musicxml_value = payload.get("musicxml_path")
        musicxml_src = Path(musicxml_value.strip()).expanduser() if isinstance(musicxml_value, str) and musicxml_value.strip() else None
        midi_src = Path(midi_value) if isinstance(midi_value, str) and midi_value.strip() else None
        gp_src = Path(gp_value) if isinstance(gp_value, str) and gp_value.strip() else None
        if midi_src is not None and not midi_src.is_file():
            raise HTTPException(status_code=422, detail="MIDI file does not exist.")
        if gp_src is not None and not gp_src.is_file():
            raise HTTPException(status_code=422, detail="Guitar Pro file does not exist.")
        if musicxml_src is not None:
            if midi_src is None:
                raise HTTPException(status_code=422, detail="MusicXML requires a matching MIDI file.")
            if musicxml_src.suffix.lower() not in MUSICXML_EXTENSIONS:
                raise HTTPException(status_code=422, detail="Choose a MusicXML file (.musicxml, .xml, .mxl).")
            if not musicxml_src.is_file():
                raise HTTPException(status_code=422, detail="MusicXML file does not exist.")
        try:
            songs_dir = normalize_songs_directory(Path(songs_dir_value))
            chart_controls = ChartControlSettings.model_validate(payload.get("chart_controls") or {})
            source_arrangement = (SourceArrangementSettings.model_validate(payload["source_arrangement"])
                                  if payload.get("source_arrangement") is not None else None)
            routing = chart_controls.midi_routing
            if source_arrangement is not None:
                if midi_src is None:
                    raise ValueError("Source arrangement requires a MIDI file.")
                from taikolab.ingest.midi_tracks import scan_midi
                preflight_new_song(source_arrangement,scan_midi(midi_src))
            elif routing is not None:
                if midi_src is None:
                    raise ValueError("MIDI routing requires a MIDI file.")
                from taikolab.ingest.midi_tracks import scan_midi
                from taikolab.arranger.midi_routing import route_weight
                scanned = scan_midi(midi_src)
                if scanned["midi_type"] == 2 or routing.sha256 != scanned["sha256"]:
                    raise ValueError("MIDI routing source changed or has independent timelines. Scan the current MIDI.")
                if not set(routing.selected_ids) <= {t["id"] for t in scanned["tracks"]}:
                    raise ValueError("MIDI routing contains unavailable track IDs.")
                if not any(route_weight(routing,t)>0 for t in scanned["tracks"]):
                    raise ValueError("Select at least one MIDI track with non-zero inclusion.")
            song_id = make_song_id(artist, title)
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        version_tag = str(payload.get("version_tag", "")).strip()
        append_version = bool(payload.get("append_version", False))
        existing_action = payload.get("existing_action")
        if existing_action not in (None, "new_version", "replace"):
            raise HTTPException(status_code=422, detail="Invalid existing chart action.")

        source_provenance = {}
        previous_id = str(payload.get("source_workspace_id") or "")
        if previous_id and Path(previous_id).name == previous_id and not previous_id.startswith((".", "_")):
            previous_folder = cfg.song_dir(previous_id)
            if previous_folder.resolve().parent == cfg.song_dir("placeholder").parent.resolve():
                from taikolab.ui.source_recovery import carry_provenance
                source_provenance = carry_provenance(previous_folder, {
                    "audio": audio_src, "midi": midi_src, "gp": gp_src, "musicxml": musicxml_src})
        base_song_id = song_id
        box_root = resolve_opentaiko_box_dir(str(songs_dir))
        simulator_roots = tuple(dict.fromkeys(
            root.resolve()
            for root in (songs_dir, box_root)
            if root is not None
        ))
        workspace_dir = cfg.song_dir(base_song_id).parent
        next_version = detect_next_version(base_song_id, workspace_dir, simulator_roots)
        live_next_version = next_version
        def _historical_next_version(base_song_id, workspace_dir, songs_dir, simulator_roots, live_next):
            """Consider archived version names without renaming/deleting any outputs."""
            import re
            name = re.escape(base_song_id)
            live_pattern = re.compile(rf"^{name}-v([0-9]+)$", re.IGNORECASE)
            archive_pattern = re.compile(rf"^{name}-v([0-9]+)(?:_[0-9]{{8}}_[0-9]{{6}}(?:_[0-9]+)?|_deleted_[a-f0-9]+)?$", re.IGNORECASE)
            # Workspace archives have timestamp suffixes; simulator archive root is
            # keyed by the exact original song ID.
            seen = []
            folders=[(workspace_dir,live_pattern),
                     (workspace_dir/"_backups",archive_pattern),
                     (simulator_storage_parent(songs_dir)/"_TaikoLabBackups",live_pattern)]
            folders.extend((root,live_pattern) for root in simulator_roots)
            for folder,pattern in folders:
                try:
                    for child in folder.iterdir():
                        m=pattern.fullmatch(child.name)
                        if m and child.is_dir():
                            seen.append(int(m.group(1)))
                except OSError:
                    continue
            return max(2,live_next,max(seen,default=1)+1)
        
        next_version = _historical_next_version(base_song_id, workspace_dir, songs_dir,
                                                 simulator_roots, live_next_version)

        def output_exists(candidate_id: str) -> bool:
            return cfg.song_dir(candidate_id).exists() or any(
                (root / candidate_id).exists() for root in simulator_roots
            )

        if existing_action is None and output_exists(base_song_id):
            versioned_id = f"{base_song_id}-v{next_version}"
            while output_exists(versioned_id):
                next_version += 1
                versioned_id = f"{base_song_id}-v{next_version}"
            raise HTTPException(
                status_code=409,
                detail={
                    "type": "existing_chart",
                    "song_id": base_song_id,
                    "next_version_id": versioned_id,
                    "next_version_tag": f"v{next_version}",
                    "message": f"An existing chart was found for '{base_song_id}'.",
                },
            )

        if existing_action == "new_version":
            version_num = next_version
            song_id = f"{base_song_id}-v{version_num}"
            while output_exists(song_id):
                version_num += 1
                song_id = f"{base_song_id}-v{version_num}"
        else:
            song_id = base_song_id
            version_num = next_version
        replace_existing = existing_action == "replace"
        chart_title = f"{title} {version_tag}".strip() if append_version and version_tag else title
        song_dir = cfg.song_dir(song_id)
        backup_stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        workspace_backup: Path | None = None
        simulator_backups: list[tuple[Path, Path]] = []

        def restore_replaced_outputs() -> list[str]:
            recovery_errors: list[str] = []
            if workspace_backup and workspace_backup.exists():
                try:
                    if song_dir.exists():
                        failed_root = song_dir.parent / "_failed_builds"
                        failed_root.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(song_dir), str(failed_root / f"{song_id}_{backup_stamp}"))
                    shutil.move(str(workspace_backup), str(song_dir))
                except (OSError, shutil.Error) as recovery_exc:
                    recovery_errors.append(f"Could not restore the previous workspace folder: {recovery_exc}")
            for original, backup in reversed(simulator_backups):
                if not backup.exists():
                    continue
                try:
                    if original.exists():
                        failed_root = simulator_storage_parent(songs_dir) / "_TaikoLabFailedBuilds" / song_id
                        failed_root.mkdir(parents=True, exist_ok=True)
                        shutil.move(
                            str(original),
                            str(failed_root / f"{backup_stamp}_{backup.name}"),
                        )
                    original.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(backup), str(original))
                except (OSError, shutil.Error) as recovery_exc:
                    recovery_errors.append(f"Could not restore simulator output at {original}: {recovery_exc}")
            return recovery_errors

        try:
            if replace_existing:
                if song_dir.exists():
                    workspace_backup = song_dir.parent / "_backups" / f"{song_id}_{backup_stamp}"
                    workspace_backup.parent.mkdir(parents=True, exist_ok=True)
                    # The wizard may be using staged inputs from this very workspace.
                    # Resolve their archive locations before moving the directory.
                    def archived_source(path: Path | None) -> Path | None:
                        if path is None:
                            return None
                        try:
                            relative = path.resolve().relative_to(song_dir.resolve())
                        except ValueError:
                            return path
                        return workspace_backup / relative

                    moved_audio = archived_source(audio_src)
                    moved_midi = archived_source(midi_src)
                    moved_gp = archived_source(gp_src)
                    moved_musicxml = archived_source(musicxml_src)
                    shutil.move(str(song_dir), str(workspace_backup))
                    audio_src, midi_src, gp_src = moved_audio, moved_midi, moved_gp
                    musicxml_src = moved_musicxml
                simulator_backup_root = simulator_storage_parent(songs_dir) / "_TaikoLabBackups" / song_id / backup_stamp
                for index, root in enumerate(simulator_roots):
                    simulator_dir = root / song_id
                    if simulator_dir.is_dir():
                        simulator_backup = simulator_backup_root / f"output_{index + 1}"
                        simulator_backup.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(simulator_dir), str(simulator_backup))
                        simulator_backups.append((simulator_dir, simulator_backup))
            staged_audio, staged_midi = stage_song_inputs(
                song_dir, audio_src, midi_src, gp_source=gp_src,
                musicxml_source=musicxml_src,
            )
            if source_provenance:
                (song_dir / "source_provenance.json").write_text(
                    json.dumps(source_provenance, indent=2), encoding="utf-8")
        except (OSError, ValueError) as exc:
            recovery_errors = restore_replaced_outputs()
            detail = str(exc)
            if recovery_errors:
                detail += "\nRecovery warning(s): " + "; ".join(recovery_errors)
            raise HTTPException(status_code=422, detail=detail) from exc

        try:
            controls_dump = chart_controls.model_dump(exclude_none=True)
            # Replacing a workspace is still the same song. Keep its saved
            # startup preference even though the Auto Builder recreates overrides.
            previous_preroll = 2
            if workspace_backup:
                previous_overrides = workspace_backup / "overrides.json"
                if previous_overrides.is_file():
                    previous_value = json.loads(previous_overrides.read_text(encoding="utf-8")).get("startup_preroll_sec")
                    if previous_value in (0, 2):
                        previous_preroll = previous_value
            overrides = SongOverrides(
                song_id=song_id,
                startup_preroll_sec=previous_preroll,
                title=chart_title,
                artist=artist,
                editor_append_tag=version_tag if append_version else "",
                preset="taiko_auto",
                source_arrangement=source_arrangement,
                **controls_dump,
            )
            (song_dir / "overrides.json").write_text(
                overrides.model_dump_json(indent=2),
                encoding="utf-8",
            )
            write_build_manifest(
                song_dir,
                song_id=song_id,
                artist=artist,
                title=chart_title,
                preset="taiko_auto",
                audio_source=audio_src,
                midi_source=midi_src,
                gp_source=gp_src,
                musicxml_source=musicxml_src,
                metadata_source="manual",
                version_num=version_num,
                status="building",
            )
        except (OSError, ValueError) as exc:
            recovery_errors = restore_replaced_outputs()
            detail = f"Could not prepare the build workspace: {exc}"
            if recovery_errors:
                detail += "\nRecovery warning(s): " + "; ".join(recovery_errors)
            raise HTTPException(status_code=500, detail=detail) from exc

        try:
            save_wizard_preferences(
                cfg.root_dir,
                str(songs_dir),
                # Source browse folders are persisted only by explicit Browse actions.
                chart_controls={k:v for k,v in controls_dump.items() if k!="midi_routing"},
                append_version_tag=append_version,
                title_append_text=version_tag,
            )
        except (OSError, ValueError) as exc:
            recovery_errors = restore_replaced_outputs()
            detail = f"Could not save wizard settings: {exc}"
            if recovery_errors:
                detail += "\nRecovery warning(s): " + "; ".join(recovery_errors)
            raise HTTPException(status_code=500, detail=detail) from exc

        cmd = [
            sys.executable,
            "-u",
            "-m",
            "taikolab.cli",
            "import-tab" if midi_src else "build",
            "--song",
            song_id,
            "--title",
            chart_title,
            "--artist",
            artist,
            "--preset",
            "taiko_auto",
        ]
        if midi_src:
            cmd.extend((
                "--tab",
                str(staged_midi),
            ))
            if gp_src:
                cmd.extend(("--gp", str(song_dir / f"input{gp_src.suffix.lower()}")))
            if musicxml_src is not None:
                cmd.extend(("--musicxml", str(song_dir / f"input{musicxml_src.suffix.lower()}")))
            alignment_engine = str(payload.get("alignment_engine", "automatic"))
            if alignment_engine not in ("automatic", "automatic_compare", "legacy", "adaptive", "combined", "harmonic", "percussion", "compare", "local_geometry", "local_audio", "local_guarded", "local_drift", "local_compare", "targeted_compare", "targeted_geometry", "targeted_drift", "phase_compare", "phase_guarded", "phase_seeded", "phase_seeded_compare"):
                alignment_engine = "legacy"
            cmd.extend(("--alignment-engine", alignment_engine))
            if payload.get("reuse_alignment_cache", True) is False:
                cmd.append("--no-alignment-cache")
        else:
            cmd.append("--force")

        env = dict(os.environ)
        env["CUDA_VISIBLE_DEVICES"] = "-1"
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        if payload.get("background"):
            env["PYTHONUNBUFFERED"] = "1"
            job_id = uuid.uuid4().hex
            with build_jobs_lock:
                for previous_job_id in list(build_jobs):
                    if build_jobs[previous_job_id]["status"] not in ("running", "cancelling", "finalizing"):
                        del build_jobs[previous_job_id]
                build_jobs[job_id] = {
                    "status": "running",
                    "process": None,
                    "logs": [],
                    "result": None,
                    "error": None,
                }

            def append_build_log(message: str) -> None:
                with build_jobs_lock:
                    build_jobs[job_id]["logs"].append(message)

            def finish_build_job(status: str, result: dict | None = None, error: str | None = None) -> None:
                with build_jobs_lock:
                    build_jobs[job_id].update(status=status, result=result, error=error, process=None)

            def finish_cancelled_build() -> None:
                # Called only by the worker after its child has exited (or never started).
                errors = []
                targets = [song_dir] + [root / song_id for root in simulator_roots]
                for target in targets:
                    try:
                        if target.name != song_id or target.is_symlink() or getattr(target, "is_junction", lambda: False)():
                            raise ValueError(f"Unsafe cleanup target: {target}")
                        if target.is_dir():
                            shutil.rmtree(target)
                            append_build_log(f"[BUILD CANCEL] Removed partial output: {target}")
                        elif target.exists():
                            raise ValueError(f"Unexpected non-directory cleanup target: {target}")
                    except (OSError, ValueError) as exc:
                        errors.append(str(exc))
                errors.extend(restore_replaced_outputs())
                detail = "; ".join(errors) if errors else None
                if detail:
                    append_build_log(f"[BUILD CANCELLED] Cleanup/restore warnings: {detail}")
                else:
                    append_build_log("[BUILD CANCELLED] Partial build removed; any replaced workspace and simulator output restored.")
                finish_build_job("cancelled", error=detail)

            def claim_finalization() -> bool:
                with build_jobs_lock:
                    if build_jobs[job_id]["status"] == "cancelling":
                        return False
                    build_jobs[job_id]["status"] = "finalizing"
                    return True

            def start_child():
                with build_jobs_lock:
                    if build_jobs[job_id]["status"] == "cancelling":
                        return None
                    process = subprocess.Popen(
                        cmd, cwd=str(cfg.root_dir), env=env, stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                        encoding="utf-8", errors="replace", bufsize=1,
                        **({"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
                           if os.name == "nt" else {"start_new_session": True}),
                    )
                    build_jobs[job_id]["process"] = process
                    return process

            def run_build_in_background() -> None:
                if workspace_backup:
                    append_build_log(f"[TaikoLab] Archived workspace to {workspace_backup}.")
                for original, backup in simulator_backups:
                    append_build_log(
                        f"[TaikoLab] Archived simulator output from {original} to {backup}."
                    )
                append_build_log(f"[TaikoLab Version] base={base_song_id}; action={existing_action or 'new'}; "
                                 f"live_next={live_next_version}; historical_next={next_version}; selected={song_id}; "
                                 f"display_append={version_tag if append_version else '(none)'}.")
                append_build_log(f"[TaikoLab] Inputs staged in {song_dir}.")
                append_build_log("[TaikoLab] Starting pipeline; live output follows.")
                process = None
                try:
                    process = start_child()
                    if process is None:
                        finish_cancelled_build()
                        return
                    if process.stdout is None:
                        raise subprocess.SubprocessError("Pipeline output stream was not available.")
                    line_buffer = ""
                    previous_was_cr = False
                    while True:
                        character = process.stdout.read(1)
                        if not character:
                            break
                        if character == "\r":
                            append_build_log(line_buffer)
                            line_buffer = ""
                            previous_was_cr = True
                        elif character == "\n":
                            if not previous_was_cr:
                                append_build_log(line_buffer)
                            line_buffer = ""
                            previous_was_cr = False
                        else:
                            line_buffer += character
                            previous_was_cr = False
                    if line_buffer:
                        append_build_log(line_buffer)
                    returncode = process.wait()
                    process.stdout.close()
                except (OSError, subprocess.SubprocessError) as exc:
                    # A cancelled pipeline may close its output while being read.
                    if not claim_finalization():
                        if process is not None:
                            process.wait()
                            if process.stdout is not None: process.stdout.close()
                        finish_cancelled_build()
                        return
                    recovery_errors = restore_replaced_outputs()
                    detail = f"Could not run the pipeline build: {exc}"
                    if recovery_errors:
                        detail += "\nRecovery warning(s): " + "; ".join(recovery_errors)
                    append_build_log(f"[BUILD FAILED] {detail}")
                    finish_build_job("failed", error=detail)
                    return

                if not claim_finalization():
                    finish_cancelled_build()
                    return
                if returncode != 0:
                    try:
                        write_build_manifest(
                            song_dir,
                            song_id=song_id,
                            artist=artist,
                            title=chart_title,
                            preset="taiko_auto",
                            audio_source=audio_src,
                            midi_source=midi_src,
                            gp_source=gp_src,
                            musicxml_source=musicxml_src,
                            metadata_source="manual",
                            version_num=version_num,
                            status="failed",
                            error=f"TaikoLab build exited with code {returncode}.",
                        )
                    except OSError as exc:
                        recovery_errors = restore_replaced_outputs()
                        detail = f"Build failed, and its failure manifest could not be written: {exc}"
                        if recovery_errors:
                            detail += "\nRecovery warning(s): " + "; ".join(recovery_errors)
                        append_build_log(f"[BUILD FAILED] {detail}")
                        finish_build_job("failed", error=detail)
                        return
                    recovery_errors = restore_replaced_outputs()
                    detail = f"Pipeline exited with code {returncode}."
                    if recovery_errors:
                        detail += "\nRecovery warning(s): " + "; ".join(recovery_errors)
                    append_build_log(f"[BUILD FAILED] {detail}")
                    finish_build_job("failed", error=detail)
                    return

                try:
                    write_build_manifest(
                        song_dir,
                        song_id=song_id,
                        artist=artist,
                        title=chart_title,
                        preset="taiko_auto",
                        audio_source=audio_src,
                        midi_source=midi_src,
                        gp_source=gp_src,
                        musicxml_source=musicxml_src,
                        metadata_source="manual",
                        version_num=version_num,
                        status="complete",
                    )
                except OSError as exc:
                    recovery_errors = restore_replaced_outputs()
                    detail = f"Build completed, but its final manifest could not be written: {exc}"
                    if recovery_errors:
                        detail += "\nRecovery warning(s): " + "; ".join(recovery_errors)
                    append_build_log(f"[BUILD FAILED] {detail}")
                    finish_build_job("failed", error=detail)
                    return

                result = {
                    "song_id": song_id,
                    "output": "",
                    "staged_audio": staged_audio.name,
                    "archived_workspace": (
                        str(workspace_backup) if workspace_backup and workspace_backup.exists() else None
                    ),
                    "archived_simulator_outputs": [
                        str(backup) for _, backup in simulator_backups if backup.exists()
                    ],
                }
                append_build_log(f"[BUILD SUCCESS] Chart {song_id} created.")
                finish_build_job("complete", result=result)

            build_thread = threading.Thread(
                target=run_build_in_background,
                name=f"taikolab-build-{job_id[:8]}",
                daemon=True,
            )
            build_thread.start()
            return JSONResponse(status_code=202, content={"job_id": job_id, "status": "running"})

        try:
            res = subprocess.run(
                cmd,
                check=False,
                cwd=str(cfg.root_dir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except (OSError, subprocess.SubprocessError) as exc:
            recovery_errors = restore_replaced_outputs()
            detail = f"Could not run the pipeline build: {exc}"
            if recovery_errors:
                detail += "\nRecovery warning(s): " + "; ".join(recovery_errors)
            raise HTTPException(status_code=500, detail=detail) from exc
        if res.returncode != 0:
            try:
                write_build_manifest(
                    song_dir,
                    song_id=song_id,
                    artist=artist,
                    title=chart_title,
                    preset="taiko_auto",
                    audio_source=audio_src,
                    midi_source=midi_src,
                    gp_source=gp_src,
                    musicxml_source=musicxml_src,
                    metadata_source="manual",
                    version_num=version_num,
                    status="failed",
                    error=f"TaikoLab build exited with code {res.returncode}.",
                )
            except OSError as exc:
                recovery_errors = restore_replaced_outputs()
                detail = f"Build failed, and its failure manifest could not be written: {exc}"
                if recovery_errors:
                    detail += "\nRecovery warning(s): " + "; ".join(recovery_errors)
                raise HTTPException(status_code=500, detail=detail) from exc
            recovery_errors = restore_replaced_outputs()
            detail = f"Build failed:\n{res.stdout}\n{res.stderr}"
            if recovery_errors:
                detail += "\nRecovery warning(s): " + "; ".join(recovery_errors)
            raise HTTPException(status_code=500, detail=detail)

        write_build_manifest(
            song_dir,
            song_id=song_id,
            artist=artist,
            title=chart_title,
            preset="taiko_auto",
            audio_source=audio_src,
            midi_source=midi_src,
            gp_source=gp_src,
            musicxml_source=musicxml_src,
            metadata_source="manual",
            version_num=version_num,
            status="complete",
        )
        archived_workspace = str(workspace_backup) if workspace_backup and workspace_backup.exists() else None
        archived_simulator_outputs = [str(backup) for _, backup in simulator_backups if backup.exists()]
        return {
            "song_id": song_id,
            "output": res.stdout,
            "staged_audio": staged_audio.name,
            "archived_workspace": archived_workspace,
            "archived_simulator_outputs": archived_simulator_outputs,
        }


    @app.post("/api/import-tja")
    def import_tja(req: OpenTjaRequest):
        try:
            document = load_tja(isolated_tja(Path(req.path), load_config().root_dir))
        except (OSError, UnicodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        import_id = uuid.uuid4().hex
        imported_tja[import_id] = document
        return {
            "import_id": import_id,
            "title": document.chart.title,
            "has_audio": document.audio_path is not None,
            "wave_matched": document.wave_matched,
            "audio_path": str(document.audio_path) if document.audio_path else None,
            "candidate_audio_paths": [str(p) for p in document.candidate_audio_paths],
        }

    @app.post("/api/upload-tja")
    async def upload_tja(request: Request, filename: str = Query("chart.tja")):
        import tempfile
        orig_name = Path(filename).name
        if Path(orig_name).suffix.lower() != ".tja":
            raise HTTPException(status_code=400, detail="Choose a valid .tja file.")
        tmp_dir = Path(tempfile.mkdtemp(prefix="taikolab_tja_"))
        dest = tmp_dir / orig_name
        dest.write_bytes(await request.body())
        try:
            document = load_tja(dest)
        except (OSError, UnicodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        import_id = uuid.uuid4().hex
        imported_tja[import_id] = document
        uploaded_tja_ids.add(import_id)
        return {
            "import_id": import_id,
            "title": document.chart.title,
            "has_audio": document.audio_path is not None,
            "wave_matched": document.wave_matched,
            "audio_path": str(document.audio_path) if document.audio_path else None,
            "candidate_audio_paths": [],
        }

    @app.get("/api/imported/{import_id}")
    def get_imported_tja(import_id: str):
        document = imported_tja.get(import_id)
        if document is None:
            raise HTTPException(status_code=404, detail="This imported chart session has expired; open the TJA again.")
        overrides = SongOverrides(
            song_id=import_id,
            title=document.chart.title,
            artist=document.chart.subtitle,
            scene_preset=document.chart.scene_preset,
            balloon_counts_by_course={
                course.difficulty: course.balloon_counts
                for course in document.chart.courses
                if course.balloon_counts
            },
        )
        return _imported_chart_payload(import_id, document, overrides, auto_heal_rolls=True)

    @app.post("/api/imported/{import_id}/arrange")
    def arrange_imported_tja(import_id: str, overrides: SongOverrides):
        document = imported_tja.get(import_id)
        if document is None:
            raise HTTPException(status_code=404, detail="This imported chart session has expired; open the TJA again.")
        if overrides.song_id != import_id:
            raise HTTPException(status_code=422, detail="The edits do not match the opened TJA chart.")
        try:
            return _imported_chart_payload(import_id, document, overrides, auto_heal_rolls=True)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/imported/{import_id}/export")
    def save_imported_tja(import_id: str, overrides: ImportedTjaExportRequest, confirmation: str = "", review: bool = False):
        document = imported_tja.get(import_id)
        if document is None:
            raise HTTPException(status_code=404, detail="This imported chart session has expired; open the TJA again.")
        if overrides.song_id != import_id:
            raise HTTPException(status_code=422, detail="The edits do not match the opened TJA chart.")
        try:
            chart = apply_tja_edits(document, overrides)
            _validate_manual_rolls(chart)
            cfg = load_config()
            songs_dir_value = cfg.settings.opentaiko_songs_dir.strip()
            songs_root = None
            if songs_dir_value:
                songs_dir = Path(songs_dir_value).expanduser()
                if not songs_dir.is_absolute():
                    songs_dir = cfg.root_dir / songs_dir
                songs_root = songs_dir.resolve()
            source_path = document.path.resolve()
            source_in_songs = False
            if songs_root is not None:
                try:
                    source_path.relative_to(songs_root)
                    source_in_songs = True
                except ValueError:
                    pass

            target_path = source_path
            export_to_songs = import_id in uploaded_tja_ids
            if import_id in uploaded_tja_ids or (songs_root is not None and not source_in_songs):
                if songs_root is None or not cfg.settings.opentaiko_songs_dir.strip():
                    raise HTTPException(
                        status_code=422,
                        detail="Choose the OpenTaiko / YataiDON Songs folder in Auto Builder settings before exporting an uploaded TJA.",
                    )
                folder_name = re.sub(
                    r"[^a-z0-9._-]+",
                    "-",
                    source_path.stem.strip().lower(),
                ).strip("-") or "imported-chart"
                target_dir = resolve_opentaiko_box_dir(str(songs_root))
                if target_dir is None:
                    raise HTTPException(status_code=422, detail="The configured Songs folder is invalid.")
                existing_target = target_dir / folder_name / source_path.name
                target_path = existing_target
                export_to_songs = True

            if review:
                targets = [target_path]
                if document.audio_path and overrides.audio_fade_duration_sec is None:
                    destination = target_path.parent / document.audio_path.name
                    if document.audio_path.resolve() != destination.resolve():
                        targets.append(destination)
                confirm_files(targets, confirmation, "Save over these imported chart files?",
                              "Existing files will be backed up.")
            if target_path.is_file():
                backup_files([target_path])

            if document.audio_path is not None:
                audio_path = _render_trimmed_audio(
                    document.audio_path,
                    overrides.trim_end_sec,
                    overrides.audio_fade_duration_sec,
                    _effective_offset_delta_ms(
                        document.chart.offset_sec,
                        overrides.global_offset_ms or 0.0,
                    ),
                    output_dir=target_path.parent,
                )
                if audio_path.resolve().parent != target_path.parent.resolve():
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    copied_audio = target_path.parent / audio_path.name
                    if audio_path.resolve() != copied_audio.resolve():
                        if copied_audio.exists():
                            backup_files([copied_audio])
                        shutil.copy2(audio_path, copied_audio)
                    audio_path = copied_audio
                _set_imported_wave_filename(document, chart, audio_path.name)
            elif overrides.audio_fade_duration_sec is not None:
                raise HTTPException(
                    status_code=422,
                    detail="Audio fade was requested, but no source audio is available.",
                )

            if export_to_songs:
                target = export_to_opentaiko(
                    source_path,
                    None,
                    str(songs_root),
                    folder_name=folder_name,
                )
                if target is None:
                    raise HTTPException(status_code=422, detail="Could not resolve the configured Songs folder.")
                target_path = target

            document.path = target_path
            path = save_tja_edits(document, chart, overrides=overrides)
            document = load_tja(path)
            imported_tja[import_id] = document
            uploaded_tja_ids.discard(import_id)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        saved_overrides = SongOverrides(
            song_id=import_id,
            title=document.chart.title,
            artist=document.chart.subtitle,
            global_offset_ms=0.0,
            sections=overrides.sections,
            barline_times=[],
            course_sources={},
            disabled_courses=[],
            balloon_counts_by_course={
                course.difficulty: course.balloon_counts
                for course in document.chart.courses
                if course.balloon_counts
            },
        )
        return _imported_chart_payload(import_id, document, saved_overrides, str(path))

    @app.delete("/api/imported/{import_id}/archive")
    def archive_imported_chart(import_id: str, confirmation: str = ""):
        document = imported_tja.get(import_id)
        if document is None:
            raise HTTPException(404, "Imported chart session has expired.")
        cfg = load_config()
        if not cfg.settings.opentaiko_songs_dir.strip():
            raise HTTPException(422, "Configure the Songs directory before archiving a game TJA.")
        root = Path(cfg.settings.opentaiko_songs_dir).expanduser()
        if not root.is_absolute():
            root = cfg.root_dir / root
        root = root.resolve()
        path = document.path
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root):
            raise HTTPException(422, "Only the opened TJA inside the configured Songs folder can be archived here.")
        targets = confirm_files([path], confirmation, "Archive this exact game TJA?",
                                "Only the TJA moves. Sibling files and video library stay untouched.")
        backup = archive(targets, simulator_storage_parent(root) / "_TaikoLabBackups" / "imported-tja")
        imported_tja.pop(import_id, None)
        uploaded_tja_ids.discard(import_id)
        return {"backup": backup, "deleted": str(path)}

    @app.get("/api/imported/{import_id}/audio")
    def stream_imported_audio(
        import_id: str,
        trim_end_sec: float | None = Query(default=None, gt=0.0),
        fade_duration_sec: float | None = Query(default=None, gt=0.0, le=30.0),
        global_offset_ms: float = Query(default=0.0, ge=-60000.0, le=60000.0),
    ):
        document = imported_tja.get(import_id)
        if document is None:
            raise HTTPException(status_code=404, detail="This imported chart session has expired; open the TJA again.")
        if document.audio_path is None:
            raise HTTPException(status_code=404, detail="The TJA WAVE audio file was not found beside the chart.")
        target = _render_trimmed_audio(
            document.audio_path,
            trim_end_sec,
            fade_duration_sec,
            _effective_offset_delta_ms(document.chart.offset_sec, global_offset_ms),
        )
        return FileResponse(str(target))

    @app.post("/api/imported/{import_id}/attach-audio")
    def attach_imported_audio(import_id: str, req: OpenTjaRequest):
        import shutil

        document = imported_tja.get(import_id)
        if document is None:
            raise HTTPException(status_code=404, detail="This imported chart session has expired; open the TJA again.")
        src = Path(req.path).expanduser().resolve()
        if not src.is_file() or src.suffix.lower() not in (".mp3", ".ogg", ".wav", ".flac"):
            raise HTTPException(status_code=400, detail="Choose a valid MP3, OGG, WAV, or FLAC audio file.")
        dest = document.path.parent / src.name
        if src != dest and not dest.exists():
            shutil.copy2(src, dest)
        final_audio = dest if dest.exists() else src
        document.audio_path = final_audio
        if not document.chart.wave_filename or not document.wave_matched:
            document.chart.wave_filename = final_audio.name
            for idx, line in enumerate(document.lines):
                if line.strip().upper().startswith("WAVE:"):
                    document.lines[idx] = f"WAVE:{final_audio.name}"
                    break
            else:
                document.lines.insert(min(len(document.lines), document.first_course_line), f"WAVE:{final_audio.name}")
        return {"has_audio": True, "audio_path": str(final_audio), "wave_filename": final_audio.name}

    @app.post("/api/imported/{import_id}/upload-audio")
    async def upload_imported_audio(
        import_id: str,
        request: Request,
        filename: str = Query("audio.ogg"),
    ):
        document = imported_tja.get(import_id)
        if document is None:
            raise HTTPException(status_code=404, detail="This imported chart session has expired; open the TJA again.")
        orig_name = Path(filename).name
        if Path(orig_name).suffix.lower() not in (".mp3", ".ogg", ".wav", ".flac"):
            raise HTTPException(status_code=400, detail="Choose a valid MP3, OGG, WAV, or FLAC audio file.")
        dest = document.path.parent / orig_name
        body = await request.body()
        dest.write_bytes(body)
        document.audio_path = dest
        if not document.chart.wave_filename or not document.wave_matched:
            document.chart.wave_filename = dest.name
        return {"has_audio": True, "audio_path": str(dest), "wave_filename": dest.name}

    def _saved_projects_dir() -> Path:
        cfg = load_config()
        ws = Path(cfg.settings.workspace_dir)
        if not ws.is_absolute():
            ws = cfg.root_dir / ws
        proj_dir = ws / "saved_projects"
        proj_dir.mkdir(parents=True, exist_ok=True)
        return proj_dir

    @app.get("/api/projects")
    def list_projects():
        proj_dir = _saved_projects_dir()
        items = []
        for path in sorted(proj_dir.glob("*.taikolab.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                proj = SavedProject.model_validate_json(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            items.append({
                "project_id": path.name.removesuffix(".taikolab.json"),
                "project_name": proj.project_name,
                "mode": proj.mode,
                "song_id": proj.song_id,
                "source_tja_path": proj.source_tja_path,
                "active_difficulty": proj.active_difficulty,
                "saved_at": proj.saved_at,
            })
        return {"projects": items}

    @app.get("/api/editor/unlinked-exports")
    def unlinked_exports():
        cfg = load_config()
        box = resolve_opentaiko_box_dir(cfg.settings.opentaiko_songs_dir)
        ids = []
        if box and box.is_dir():
            for folder in box.iterdir():
                if (folder.is_dir() and not folder.is_symlink()
                        and not cfg.song_dir(folder.name).exists()
                        and (folder / f"{folder.name}.tja").is_file()):
                    ids.append(folder.name)
        return {"ids": sorted(ids)}

    @app.post("/api/projects/save")
    def save_project(project: SavedProject, confirmation: str = ""):
        proj_dir = _saved_projects_dir()
        slug = re.sub(r"[^a-z0-9._-]+", "-", project.project_name.strip().lower()).strip("-") or "project"
        if slug in {".", ".."} or slug.startswith((".", "_")) or Path(slug).is_reserved():
            slug = "draft-" + slug.strip("._")
        saved = project.model_copy(
            update={"saved_at": datetime.now().isoformat(timespec="seconds")}
        )
        proj_path = proj_dir / f"{slug}.taikolab.json"
        draft_path = proj_dir / f"{slug}.draft.tja"
        backup_files(confirm_files([proj_path, draft_path], confirmation, "Replace this saved draft?"))
        temporary = proj_path.with_suffix("." + uuid.uuid4().hex + ".tmp")
        temporary.write_text(saved.model_dump_json(indent=2), encoding="utf-8")
        os.replace(temporary, proj_path)

        # 2. Attempt to render companion draft .tja with auto-healing
        try:
            if saved.mode == "imported_tja" and saved.source_tja_path:
                doc = load_tja(Path(saved.source_tja_path))
                if saved.chart_snapshot is not None:
                    draft_chart = saved.chart_snapshot.model_copy(deep=True)
                    _validate_manual_rolls(draft_chart)
                else:
                    draft_chart = apply_tja_edits(doc, saved.overrides)
                    _auto_heal_chart_rolls_and_balloons(draft_chart, saved.overrides)
                draft_path.write_bytes(render_tja_edits(doc, draft_chart, overrides=saved.overrides))
            elif saved.song_id:
                cfg = load_config(saved.overrides.preset)
                analysis_path = cfg.song_dir(saved.song_id) / "analysis.json"
                if analysis_path.exists():
                    analysis = SongAnalysis.model_validate_json(analysis_path.read_text(encoding="utf-8"))
                    apply_chart_controls_to_config(cfg, saved.overrides)
                    if saved.chart_snapshot is not None:
                        draft_chart = saved.chart_snapshot.model_copy(deep=True)
                        _validate_manual_rolls(draft_chart)
                    else:
                        draft_chart = arrange_song(analysis, cfg, overrides=saved.overrides)
                        _auto_heal_chart_rolls_and_balloons(draft_chart, saved.overrides)
                    if saved.overrides.title:
                        draft_chart.title = saved.overrides.title
                    if saved.overrides.artist:
                        draft_chart.subtitle = saved.overrides.artist
                    write_tja_file(
                        draft_chart,
                        draft_path,
                        outro_bars=saved.overrides.outro_bars if saved.overrides.trim_end_sec and not saved.overrides.audio_fade_duration_sec else 0,
                        fade_tail_sec=_planned_post_chart_fade(
                            analysis_path.parent / analysis.audio_path,
                            saved.overrides.trim_end_sec, saved.overrides.audio_fade_duration_sec,
                            saved.overrides.global_offset_ms or 0.0)[1],
                        bpm_deadzone=cfg.settings.smooth_bpm_deadzone,
                        normalize_scroll=cfg.settings.normalize_scroll_on_bpm_change,
                        target_highway_speed=cfg.settings.target_highway_speed,
                        target_highway_speed_by_course=cfg.settings.target_highway_speed_by_course,
                    )
        except Exception:
            pass  # Project JSON is already safely saved

        return {
            "project_id": slug,
            "project_name": saved.project_name,
            "path": str(proj_path),
            "draft_tja_path": str(draft_path) if draft_path.exists() else None,
            "saved_at": saved.saved_at,
        }

    @app.post("/api/projects/{project_id}/open")
    def open_project(project_id: str):
        safe_id = Path(project_id).name
        proj_path = _saved_projects_dir() / f"{safe_id}.taikolab.json"
        if not proj_path.is_file():
            raise HTTPException(status_code=404, detail=f"Saved project '{project_id}' not found.")
        try:
            proj = SavedProject.model_validate_json(proj_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=f"Corrupt project file: {exc}") from exc

        if proj.mode == "imported_tja":
            if not proj.source_tja_path:
                raise HTTPException(status_code=422, detail="Saved project is missing source_tja_path.")
            try:
                document = load_tja(isolated_tja(Path(proj.source_tja_path), load_config().root_dir))
            except (OSError, UnicodeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            import_id = uuid.uuid4().hex
            imported_tja[import_id] = document
            updated_ov = proj.overrides.model_copy(update={"song_id": import_id})
            return {"project": proj.model_copy(update={"overrides": updated_ov}).model_dump(), "import_id": import_id}

        if proj.song_id and proj.chart_snapshot is None:
            cfg = load_config(proj.overrides.preset)
            analysis_path = cfg.song_dir(proj.song_id) / "analysis.json"
            companion = proj_path.with_name(proj_path.name.removesuffix(".taikolab.json") + ".draft.tja")
            if not analysis_path.is_file() or not companion.is_file():
                raise HTTPException(409, "Legacy draft has no saved chart. Explicitly rebuild the source song instead.")
            from taikolab.exporters.chart_snapshot import load_published_chart
            try:
                analysis = SongAnalysis.model_validate_json(analysis_path.read_text(encoding="utf-8"))
                apply_chart_controls_to_config(cfg, proj.overrides)
                chart, source = load_published_chart(companion, analysis, cfg, proj.overrides)
                if source == "legacy_tja_grid":
                    proj.overrides.global_offset_ms = 0.0
                elif source == "legacy_grid_matched" and chart.courses and chart.courses[0].measures:
                    proj.overrides.global_offset_ms = 1000.0 * (chart.offset_sec - chart.courses[0].measures[0].start_sec)
                proj = proj.model_copy(update={"chart_snapshot": chart})
            except (OSError, ValueError) as exc:
                raise HTTPException(422, f"Legacy draft could not be loaded: {exc}") from exc
        return {"project": proj.model_dump(), "import_id": None}

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: str, confirmation: str = ""):
        safe_id = storage_id(project_id)
        proj_dir = _saved_projects_dir()
        proj_path = proj_dir / f"{safe_id}.taikolab.json"
        draft_path = proj_dir / f"{safe_id}.draft.tja"
        if not proj_path.is_file():
            raise HTTPException(404, "Saved project already absent.")
        targets = confirm_files([proj_path, draft_path], confirmation, "Move this draft to backup?",
                                "The base song and exported chart will remain untouched.")
        return {"deleted": safe_id, "backup": archive(targets, proj_dir.parent / "_backups")}

    @app.get("/api/songs")
    def list_songs(labels: bool = False):
        cfg = load_config()
        ws = Path(cfg.settings.workspace_dir)
        if not ws.is_absolute():
            ws = cfg.root_dir / ws
        songs = []
        tja_charts = []
        if ws.exists():
            for d in sorted(ws.iterdir()):
                if not d.is_dir() or d.name == "saved_projects" or d.name.startswith("_"):
                    continue
                if (d / "analysis.json").is_file():
                    item = {"song_id": d.name, "has_overrides": (d / "overrides.json").exists(),
                            "recovered": (d / "recovery_provenance.json").is_file()}
                    if labels:
                        try:
                            if item["has_overrides"]:
                                meta = json.loads((d / "overrides.json").read_text(encoding="utf-8-sig"))
                                item["label"] = " — ".join(filter(None, (meta.get("title"), meta.get("artist"))))
                                item.update(title=meta.get("title"), artist=meta.get("artist"), tag=meta.get("editor_append_tag", ""))
                        except (ValueError, OSError, TypeError, AttributeError):
                            pass
                    songs.append(item)
                    continue
                tja_charts.extend(
                    {"song_id": d.name, "filename": tja_path.name}
                    for tja_path in sorted(d.glob("*.tja"))
                    if tja_path.is_file()
                )
        return {"songs": songs, "tja_charts": tja_charts}

    @app.get("/api/recovery/catalog")
    def recovery_catalog_api():
        from taikolab.ui.recovery import catalog
        try:
            return {"archives": catalog(load_config())}
        except (OSError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/recovery/inspect")
    def recovery_inspect_api(archive_id: str):
        from taikolab.ui.recovery import inspect_archive
        try:
            return inspect_archive(load_config(), archive_id, _validate_manual_rolls)
        except (OSError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/recovery/restore")
    def recovery_restore_api(payload: dict):
        from taikolab.ui.recovery import restore
        try:
            return restore(load_config(), str(payload.get("archive_id","")), str(payload.get("token","")),
                           str(payload.get("mode","")), _validate_manual_rolls)
        except (OSError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/editor/files/{song_id}")
    def editor_locations(song_id: str):
        cfg = load_config()
        key = storage_id(song_id)
        ws = cfg.song_dir(key)
        box = resolve_opentaiko_box_dir(cfg.settings.opentaiko_songs_dir)
        game_dirs = []
        roots = {}
        if box:
            songs = Path(cfg.settings.opentaiko_songs_dir)
            for folder in dict.fromkeys([box / key, songs / key]):
                if folder.is_dir() and any(p.suffix.lower() == ".tja" for p in folder.iterdir()):
                    game_dirs.append(str(folder))
            roots["YataiDON backups"] = str(simulator_storage_parent(songs) / "_TaikoLabBackups" / key)
        roots["Workspace backups"] = str(ws.parent / "_backups")
        drafts = [item for item in list_projects()["projects"] if item["song_id"] == key]
        problem = None
        try:
            game_tja_paths(cfg.settings.opentaiko_songs_dir, key)
        except ValueError as exc:
            problem = str(exc)
        return {"game": game_dirs, "workspace": str(ws) if ws.is_dir() else None,
                "drafts": drafts, "backups": roots, "game_problem": problem}

    @app.delete("/api/songs/{song_id}")
    def delete_song_api(song_id: str, confirmation: str = "", scope: str = "both"):
        cfg = load_config()
        box = resolve_opentaiko_box_dir(cfg.settings.opentaiko_songs_dir)
        return delete_live(cfg, song_id, box, _saved_projects_dir(), confirmation, scope)

    @app.get("/api/songs/{song_id}")
    def get_song(song_id: str):
        return _build_chart_payload(song_id, overrides=None, export_sim=False, preview_only=True)

    @app.post("/api/workspace-tja/{song_id}")
    def import_workspace_tja(song_id: str, filename: str = Query(...)):
        safe_id = Path(song_id).name
        safe_filename = Path(filename).name
        if safe_id != song_id or safe_filename != filename or Path(safe_filename).suffix.lower() != ".tja":
            raise HTTPException(status_code=400, detail="Invalid workspace TJA path.")

        cfg = load_config()
        ws = Path(cfg.settings.workspace_dir)
        if not ws.is_absolute():
            ws = cfg.root_dir / ws
        song_dir = (ws / safe_id).resolve()
        chart_path = (song_dir / safe_filename).resolve()
        if song_dir.parent != ws.resolve() or chart_path.parent != song_dir or not chart_path.is_file():
            raise HTTPException(status_code=404, detail="Workspace TJA chart not found.")
        try:
            document = load_tja(chart_path)
        except (OSError, UnicodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        import_id = uuid.uuid4().hex
        imported_tja[import_id] = document
        return {
            "import_id": import_id,
            "title": document.chart.title,
            "has_audio": document.audio_path is not None,
            "wave_matched": document.wave_matched,
            "audio_path": str(document.audio_path) if document.audio_path else None,
            "candidate_audio_paths": [str(path) for path in document.candidate_audio_paths],
        }

    def _source_workspace(song_id, overrides):
        storage_id(song_id)
        if overrides.song_id != song_id:
            raise ValueError("Source edit request does not match the workspace song.")
        cfg=load_config(overrides.preset)
        folder=cfg.song_dir(song_id)
        if folder.resolve().parent!=cfg.song_dir("placeholder").parent.resolve():
            raise ValueError("Invalid workspace.")
        path=folder/"analysis.json"
        if not path.is_file():
            raise HTTPException(404,"Cached analysis not found; source editing requires a generated song.")
        analysis=SongAnalysis.model_validate_json(path.read_text(encoding="utf-8"))
        if analysis.song_id!=song_id:
            raise ValueError("Cached analysis belongs to a different song.")
        return analysis,cfg,folder

    @app.post("/api/songs/{song_id}/source-arrangement/migration-draft")
    def source_migration_draft_api(song_id: str, req: SourceMigrationRequest):
        from taikolab.arranger.midi_routing import references
        try:
            _,_,folder=_source_workspace(song_id,req.overrides)
            data=references(folder)
            draft=draft_midi_migration(req.overrides,data["sha256"],data["tracks"],
                                       blend_override=req.blend_override,development_strength=req.development_strength,
                                       carry_expression=req.carry_expression)
            return {"source_arrangement":draft.model_dump(mode="json"),
                    "warnings":["This is an explicit source-selection draft, not an equivalent legacy chart.",
                                ("Active development, phrase awareness, sustain and handoff settings are carried into the new engine; output may differ. Inactive settings remain in the original route."
                                 if req.carry_expression else "Legacy development, phrasing, sustain and handoff controls are not migrated."),
                                "Section adjustments become complete source snapshots; legacy settings are retained."]}
        except (ValueError,OSError) as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.post("/api/songs/{song_id}/rhythm-print/preview")
    def rhythm_print_preview_api(song_id: str, req: RhythmPrintPreviewRequest):
        from taikolab.arranger.rhythm_print import preview_midi_rhythm_print
        from dataclasses import asdict
        try:
            analysis,cfg,_=_source_workspace(song_id,req.overrides)
            apply_chart_controls_to_config(cfg,req.overrides)
            result=preview_midi_rhythm_print(analysis,cfg,req.overrides,req.chart_snapshot,req.request)
            return {"preview_token":result.token,"changes":[asdict(c) for c in result.changes],"report":result.report}
        except (ValueError,OSError) as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.post("/api/songs/{song_id}/rhythm-print/apply")
    def rhythm_print_apply_api(song_id: str, req: RhythmPrintApplyRequest):
        from taikolab.arranger.rhythm_print import apply_midi_rhythm_print
        try:
            analysis,cfg,_=_source_workspace(song_id,req.overrides)
            apply_chart_controls_to_config(cfg,req.overrides)
            chart,overrides,report=apply_midi_rhythm_print(analysis,cfg,req.overrides,req.chart_snapshot,
                                                         req.request,req.preview_token)
            _validate_manual_rolls(chart)
            return {"chart":chart.model_dump(),"overrides":overrides.model_dump(),"report":report}
        except (ValueError,OSError) as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.post("/api/songs/{song_id}/rebuild-locked")
    def rebuild_locked_api(song_id: str, req: LockedRebuildRequest):
        # No pipeline, audio rendering, TJA writing, or overrides persistence.
        try:
            storage_id(song_id)
            if req.overrides.song_id != song_id or (
                req.recovery_overrides is not None and req.recovery_overrides.song_id != song_id
            ):
                raise ValueError("Rebuild request does not match the workspace song.")
            cfg = load_config(req.overrides.preset)
            folder = cfg.song_dir(song_id)
            path = folder / "analysis.json"
            if not path.is_file():
                raise HTTPException(404, "Cached analysis not found; rebuild requires a generated song.")
            analysis = SongAnalysis.model_validate_json(path.read_text(encoding="utf-8"))
            if analysis.song_id != song_id:
                raise ValueError("Cached analysis belongs to a different song.")
            if not req.keep_manual_edits and not req.recovery:
                raise ValueError("Replacing manual edits requires a recovery snapshot.")
            arrangement_diagnostics = []
            chart, overrides = rebuild_locked_chart(
                analysis, cfg, req.overrides, req.chart_snapshot,
                req.difficulties, req.keep_manual_edits, req.section_ranges,
                diagnostic_events=arrangement_diagnostics,
            )
            _validate_manual_rolls(chart)
            if overrides.alignment_anchors:
                from taikolab.arranger.alignment_anchors import validate_anchors
                validate_anchors(analysis, overrides, chart)
            recovery_path = None
            if req.recovery:
                backup = folder.parent / "_backups" / "chart-rebuilds" / song_id
                backup.mkdir(parents=True, exist_ok=True)
                recovery_path = backup / (datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:12] + ".taikolab.json")
                project = SavedProject(project_name="Before chart rebuild " + recovery_path.stem,
                    mode="song", song_id=song_id, overrides=req.recovery_overrides or req.overrides,
                    chart_snapshot=req.chart_snapshot,
                    active_difficulty=(req.difficulties or [req.chart_snapshot.courses[0].difficulty])[0])
                with recovery_path.open("x", encoding="utf-8") as stream:
                    stream.write(project.model_dump_json(indent=2))
            return {"chart": chart.model_dump(), "overrides": overrides.model_dump(),
                    "diagnostics": [vars(analyze_course(c)) for c in chart.courses],
                    "arrangement_diagnostics": arrangement_diagnostics,
                    "recovery_path": str(recovery_path) if recovery_path else None}
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/songs/{song_id}/arrange")
    def arrange_song_api(song_id: str, overrides: SongOverrides, preview_only: bool = False):
        return _build_chart_payload(song_id, overrides=overrides, export_sim=False, preview_only=preview_only)

    @app.post("/api/songs/{song_id}/export")
    def export_song_api(song_id: str, overrides: SongOverrides, confirmation: str = ""):
        return _build_chart_payload(song_id, overrides=overrides, export_sim=True, check_export=True, confirmation=confirmation)

    @app.post("/api/songs/{song_id}/export-editor")
    def export_song_editor_api(song_id: str, request: SongEditorExportRequest, confirmation: str = ""):
        return _build_chart_payload(
            song_id,
            overrides=request.overrides,
            export_sim=True, check_export=True, confirmation=confirmation,
            chart_snapshot=request.chart_snapshot,
        )

    @app.post("/api/songs/{song_id}/save-as")
    def save_as_song_api(song_id: str, req: SaveAsSongRequest):
        import shutil

        cfg = load_config()
        src_dir = cfg.song_dir(song_id)
        analysis_path = src_dir / "analysis.json"
        if not analysis_path.exists():
            raise HTTPException(status_code=404, detail=f"Missing analysis.json for '{song_id}'")

        analysis = SongAnalysis.model_validate_json(analysis_path.read_text(encoding="utf-8"))
        new_title = display_name(req.new_title or req.overrides.title or analysis.title)
        artist = (req.overrides.artist or analysis.artist or "").strip()
        if not req.new_song_id:
            from taikolab.song_setup import make_song_id
            try:
                base_new_id = make_song_id(artist, new_title)
            except ValueError:
                base_new_id = f"{song_id}-s"
        else:
            base_new_id = re.sub(r"[^a-z0-9._-]+", "-", req.new_song_id.strip().lower()).strip("-")
        storage_id(base_new_id)

        ws_root = src_dir.parent
        sim_root = resolve_opentaiko_box_dir(cfg.settings.opentaiko_songs_dir)
        candidate_id = base_new_id
        suffix_num = 2
        game_root = Path(cfg.settings.opentaiko_songs_dir) if sim_root is not None else None
        while (ws_root / candidate_id).exists() or (sim_root is not None and ((sim_root / candidate_id).exists() or (game_root / candidate_id).exists())):
            stem_base = re.sub(r"-s\d*$", "", base_new_id)
            candidate_id = f"{stem_base}-s{suffix_num}"
            suffix_num += 1

        try:
            game = game_tja_paths(cfg.settings.opentaiko_songs_dir, song_id)
            background = capture_background(game[0]) if game else inherited_background(src_dir)
        except (OSError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        dst_dir = cfg.song_dir(candidate_id)
        dst_dir.mkdir(parents=True, exist_ok=False)
        try:
            if background and background.get("rows"):
                (dst_dir / "background-inheritance.json").write_text(json.dumps(background, ensure_ascii=False), encoding="utf-8")
            copied_files: set[str] = set()
            for fname in (analysis.audio_path, "audio_clean.wav"):
                if not fname or fname in copied_files:
                    continue
                src_file = src_dir / fname
                if src_file.is_file():
                    shutil.copy2(src_file, dst_dir / fname)
                    copied_files.add(fname)

            cloned_analysis = analysis.model_copy(update={"song_id": candidate_id, "title": new_title, "artist": artist})
            (dst_dir / "analysis.json").write_text(cloned_analysis.model_dump_json(indent=2), encoding="utf-8")

            new_overrides = req.overrides.model_copy(update={"song_id": candidate_id, "title": new_title, "artist": artist})
            return _build_chart_payload(candidate_id, overrides=new_overrides, export_sim=req.export_to_sim, chart_snapshot=req.chart_snapshot, check_export=True)
        except Exception:
            shutil.rmtree(dst_dir, ignore_errors=True)
            raise

    @app.post("/api/songs/{song_id}/sections/auto-split")
    def auto_split_sections_api(song_id: str):
        cfg = load_config()
        analysis_path = cfg.song_dir(song_id) / "analysis.json"
        if not analysis_path.exists():
            raise HTTPException(status_code=404, detail="Song not found")
        analysis = SongAnalysis.model_validate_json(analysis_path.read_text(encoding="utf-8"))
        sections = auto_split_sections_from_analysis(analysis)
        return {"sections": [s.model_dump() for s in sections]}

    @app.post("/api/songs/{song_id}/taps/snap")
    def snap_taps_api(song_id: str, req: SnapTapsRequest):
        cfg = load_config()
        analysis_path = cfg.song_dir(song_id) / "analysis.json"
        if not analysis_path.exists():
            raise HTTPException(status_code=404, detail="Song not found")
        analysis = SongAnalysis.model_validate_json(analysis_path.read_text(encoding="utf-8"))
        snapped, count = snap_taps_to_transients(
            req.taps, analysis, window_ms=req.window_ms, tap_latency_ms=req.tap_latency_ms
        )
        return {"taps": [m.model_dump() for m in snapped], "snapped_count": count}

    @app.post("/api/songs/{song_id}/taps/straighten")
    def straighten_taps_api(song_id: str, req: StraightenTapsRequest):
        straight = straighten_steady_taps(req.taps, tolerance_pct=req.tolerance_pct)
        return {"taps": [m.model_dump() for m in straight]}

    @app.post("/api/songs/{song_id}/taps/fill-gaps")
    def fill_gaps_api(song_id: str, req: FillGapsRequest):
        filled, added = fill_missed_double_gaps(req.taps)
        return {"taps": [m.model_dump() for m in filled], "added_count": added}

    @app.post("/api/songs/{song_id}/alignment/anchor")
    def alignment_anchor_api(song_id: str, req: AlignmentAnchorRequest):
        from taikolab.arranger.alignment_anchors import make_anchor
        try:
            storage_id(song_id)
            if req.overrides.song_id != song_id:
                raise ValueError("Anchor request does not match the workspace.")
            cfg = load_config(req.overrides.preset)
            path = cfg.song_dir(song_id) / "analysis.json"
            if not path.is_file():
                raise HTTPException(404, "Cached MIDI analysis not found.")
            analysis = SongAnalysis.model_validate_json(path.read_text(encoding="utf-8"))
            if analysis.song_id != song_id:
                raise ValueError("Cached analysis belongs to another workspace.")
            anchor = make_anchor(analysis, req.overrides, req.chart_snapshot, req.chart_bar_index)
            return {"anchor": anchor.model_dump()}
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/songs/{song_id}/alignment/review")
    def timing_review_api(song_id: str, req: TimingReviewRequest):
        from taikolab.arranger.timing_review import timing_review
        try:
            storage_id(song_id)
            if req.overrides.song_id != song_id:
                raise ValueError("Review request does not match the workspace.")
            cfg = load_config(req.overrides.preset)
            folder = cfg.song_dir(song_id)
            path = folder / "analysis.json"
            if not path.is_file():
                raise HTTPException(404, "Cached MIDI analysis not found.")
            analysis = SongAnalysis.model_validate_json(path.read_text(encoding="utf-8"))
            if analysis.song_id != song_id:
                raise ValueError("Cached analysis belongs to another workspace.")
            audio = folder / analysis.audio_path
            if not audio.is_file():
                raise HTTPException(404, "Original decoded workspace audio not found.")
            return timing_review(analysis,req.overrides,req.chart_snapshot,audio,folder)
        except (ValueError,OSError) as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.post("/api/songs/{song_id}/alignment/guided-preview")
    def guided_alignment_api(song_id: str, req: GuidedAlignmentRequest):
        from taikolab.arranger.guided_alignment import guided_preview
        try:
            storage_id(song_id)
            if req.overrides.song_id != song_id:
                raise ValueError("Alignment request does not match the workspace.")
            cfg = load_config(req.overrides.preset)
            folder = cfg.song_dir(song_id)
            path = folder / "analysis.json"
            if not path.is_file():
                raise HTTPException(404, "Cached MIDI analysis not found.")
            analysis = SongAnalysis.model_validate_json(path.read_text(encoding="utf-8"))
            if analysis.song_id != song_id:
                raise ValueError("Cached analysis belongs to another workspace.")
            audio = folder / analysis.audio_path
            if not audio.is_file():
                raise HTTPException(404, "Original decoded workspace audio not found.")
            return guided_preview(analysis, req.overrides, req.chart_snapshot,
                                  req.source_bar_index, audio, folder=folder, mode=req.mode, scope=req.scope)
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/songs/{song_id}/grid/pair-meter")
    def pair_meter_preview(song_id: str, req: MeterPairRequest):
        from taikolab.arranger.meter_pairing import preview_pairing
        try:
            storage_id(song_id)
            if req.overrides.song_id != song_id:
                raise ValueError("Meter request does not match the active workspace.")
            cfg = load_config(req.overrides.preset)
            path = cfg.song_dir(song_id) / "analysis.json"
            if not path.is_file():
                raise HTTPException(404, "Cached analysis not found.")
            analysis = SongAnalysis.model_validate_json(path.read_text(encoding="utf-8"))
            if analysis.song_id != song_id:
                raise ValueError("Cached analysis belongs to another workspace.")
            if req.overrides.alignment_anchors:
                raise ValueError("Unlock alignment anchors before changing source meter mapping.")
            chart, ov, summary = preview_pairing(analysis, req.overrides, req.chart_snapshot, req.section_range, req.repair_legacy_scroll)
            _validate_manual_rolls(chart)
            return {"chart": chart.model_dump(), "overrides": ov.model_dump(), "summary": summary, "diagnostics": [vars(analyze_course(c)) for c in chart.courses]}
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/songs/{song_id}/grid/derive-timing")
    def derive_timing_grid(song_id: str, req: TimingGridRequest):
        from taikolab.arranger.quantizer import build_base_and_warped_slots

        try:
            storage_id(song_id)
            if req.overrides.song_id != song_id or req.measure_count < 1:
                raise ValueError("Timing request does not match the active chart.")
            cfg = load_config(req.overrides.preset)
            path = cfg.song_dir(song_id) / "analysis.json"
            if not path.is_file():
                raise HTTPException(404, "Cached analysis not found.")
            analysis = SongAnalysis.model_validate_json(path.read_text(encoding="utf-8"))
            if analysis.song_id != song_id:
                raise ValueError("Cached analysis belongs to a different song.")
            _, slots = build_base_and_warped_slots(analysis, req.overrides)
            if req.overrides.trim_end_sec is not None and slots:
                # A trimmed chart is a prefix of the source. Check the nearest
                # candidate boundary to the existing cutoff before taking that
                # prefix, so inserted/deleted taps cannot shift note bar indices.
                nearest = min(range(len(slots)), key=lambda i: abs(
                    slots[i].end_sec - req.overrides.trim_end_sec
                )) + 1
                slots = slots[:nearest]
            if len(slots) != req.measure_count:
                raise ValueError(
                    f"Proposed grid has {len(slots)} bars, but the chart has {req.measure_count}. "
                    "Timing-only edits cannot add or remove bars. Existing notes were not changed."
                )
            return {
                "barline_times": [slot.start_sec for slot in slots] + [slots[-1].end_sec],
                "meters": [[slot.numerator, slot.denominator] for slot in slots],
            }
        except (ValueError, OSError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/songs/{song_id}/grid/sync-between-pins")
    def sync_between_pins_api(song_id: str, req: SyncPinsRequest):
        from taikolab.arranger.quantizer import build_base_and_warped_slots
        from taikolab.ingest.alignment.artifact import load_alignment_artifact
        from taikolab.ingest.alignment.pin_repair import build_pin_templates, verify_pin_grid
        from taikolab.ingest.tab_sync import (
            _GM_DRUM_MAP, _AUX_PERCUSSION_KEYWORDS, sync_barlines_between_pins,
            sync_source_barlines_between_pins,
        )

        cfg = load_config()
        song_dir = cfg.song_dir(song_id)
        analysis_path = song_dir / "analysis.json"
        if not analysis_path.exists():
            raise HTTPException(status_code=404, detail="Song not found")
        analysis = SongAnalysis.model_validate_json(analysis_path.read_text(encoding="utf-8"))
        audio_file = song_dir / analysis.audio_path
        if not audio_file.is_file():
            raise HTTPException(status_code=404, detail=f"Audio missing: {audio_file}")
        mode = "legacy"
        reason = "No valid captured source map; legacy pin repair used."
        try:
            artifact = load_alignment_artifact(song_dir) if analysis.alignment_id else None
            if artifact is not None and req.overrides is not None and req.meters is not None:
                if analysis.song_id != song_id or req.overrides.song_id != song_id:
                    raise ValueError("Pin request does not match the active song.")
                if not 0 <= req.start_bar < req.end_bar < len(req.barline_times) or req.end_bar-req.start_bar < 2:
                    raise ValueError("Need at least 2 bars between pinned start and end barlines.")
                base, _ = build_base_and_warped_slots(analysis, req.overrides)
                count = len(req.barline_times)-1
                if count != len(base) and req.overrides.trim_end_sec is None:
                    raise ValueError("Chart measure count differs from its source grid.")
                verify_pin_grid(artifact, base, req.meters, count, req.start_bar, req.end_bar)
                templates = build_pin_templates(
                    artifact, req.start_bar, req.end_bar, _GM_DRUM_MAP, _AUX_PERCUSSION_KEYWORDS,
                )
                if len(templates) > 128:
                    raise ValueError("Select at most 128 measures for source-aware repair.")
                mode = "source"
                updated = sync_source_barlines_between_pins(
                    req.barline_times, req.start_bar, req.end_bar, templates, audio_file,
                    audio_offset_sec=(
                        req.overrides.global_offset_ms or 0.0) / 1000.0,
                )
                reason = ("Source-aware pin repair; two-band evidence improved."
                          if updated != req.barline_times else
                          "No supported improvement from the source-aware pin repair.")
            else:
                if artifact is not None:
                    reason = "Editor did not provide source grid metadata; legacy pin repair used."
                updated = sync_barlines_between_pins(
                    req.barline_times, req.start_bar, req.end_bar, analysis, audio_file
                )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"barline_times": updated, "alignment_mode": mode, "reason": reason,
                "changed": updated != req.barline_times}

    @app.get("/api/songs/{song_id}/audio")
    def stream_audio(
        song_id: str,
        stem: str = Query("mix"),
        trim_end_sec: float | None = Query(default=None, gt=0.0),
        fade_duration_sec: float | None = Query(default=None, gt=0.0, le=30.0),
        global_offset_ms: float = Query(default=0.0, ge=-60000.0, le=60000.0),
    ):
        cfg = load_config()
        song_dir = cfg.song_dir(song_id)
        analysis_path = song_dir / "analysis.json"
        if not analysis_path.exists():
            raise HTTPException(status_code=404, detail="Song not found")
        analysis = SongAnalysis.model_validate_json(analysis_path.read_text(encoding="utf-8"))

        target: Path | None = None
        if stem == "drums" and analysis.stems.drums:
            target = Path(analysis.stems.drums)
        elif stem == "vocals" and analysis.stems.vocals:
            target = Path(analysis.stems.vocals)
        elif stem == "instruments" and analysis.stems.instruments:
            target = Path(analysis.stems.instruments)
        else:
            target = song_dir / analysis.audio_path

        if not target or not target.exists():
            target = song_dir / analysis.audio_path
        if not target.exists():
            raise HTTPException(status_code=404, detail=f"Audio file missing: {target}")
        target = _render_trimmed_audio(
            target,
            trim_end_sec,
            fade_duration_sec,
            global_offset_ms,
            post_cutoff=True,
        )
        return FileResponse(str(target))

    @app.get("/api/slider-profiles")
    def list_slider_profiles():
        cfg = load_config()
        prefs = load_wizard_preferences(cfg.root_dir)
        profiles = prefs.get("slider_profiles") or {}
        return {"profiles": profiles if isinstance(profiles, dict) else {}, "builtin_profiles": BUILTIN_SLIDER_PROFILES, "builtin_profile_info": PROFILE_INFO}

    @app.post("/api/slider-profiles/{name}")
    def save_slider_profile(name: str, controls: dict):
        clean_name = name.strip()[:60]
        if not clean_name:
            raise HTTPException(status_code=422, detail="Profile name is required.")
        cfg = load_config()
        prefs = load_wizard_preferences(cfg.root_dir)
        profiles = dict(prefs.get("slider_profiles") or {})
        from taikolab.ui.profile_recipes import saved_profile
        try:
            profiles[clean_name] = saved_profile(controls, profiles.get(clean_name))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        save_wizard_preferences(cfg.root_dir, slider_profiles=profiles)
        return {"name": clean_name, "profiles": profiles}

    @app.delete("/api/slider-profiles/{name}")
    def delete_slider_profile(name: str):
        cfg = load_config()
        prefs = load_wizard_preferences(cfg.root_dir)
        profiles = dict(prefs.get("slider_profiles") or {})
        profiles.pop(name, None)
        save_wizard_preferences(cfg.root_dir, slider_profiles=profiles)
        return {"profiles": profiles}

    @app.get("/api/ui-preferences")
    def get_ui_preferences():
        cfg = load_config()
        prefs = load_wizard_preferences(cfg.root_dir)
        try:
            offset_ms = float(prefs.get("hit_click_offset_ms", 0.0))
        except (TypeError, ValueError):
            offset_ms = 0.0
        try:
            history_limit = int(prefs.get("undo_history_limit", 50))
        except (TypeError, ValueError):
            history_limit = 50
        raw_scale = str(prefs.get("ui_scale", "100"))
        scale_map = {"compact": "80", "standard": "100", "comfortable": "100", "large": "100"}
        ui_scale = scale_map.get(raw_scale, raw_scale)
        if ui_scale not in ("60", "80", "100", "120", "140"):
            ui_scale = "100"
        try:
            webview_zoom = float(prefs.get("ui_webview_zoom", int(ui_scale) / 100))
        except (TypeError, ValueError):
            webview_zoom = 1.0
        if not 0.25 <= webview_zoom <= 5.0:
            webview_zoom = 1.0
        def _specific_zoom(key: str) -> float:
            try:
                value = float(prefs.get(key, webview_zoom))
            except (TypeError, ValueError):
                return webview_zoom
            return value if 0.25 <= value <= 5.0 else webview_zoom

        ui_theme = prefs.get("ui_theme", "taiko-dark")
        if ui_theme == "midnight":
            ui_theme = "taiko-dark"
        if ui_theme not in ("taiko-dark", "taiko-light", "obsidian", "crimson", "emerald", "green-dark", "red-dark", "blue-dark"):
            ui_theme = "taiko-dark"
        return {
            "hit_click_offset_ms": max(-250.0, min(250.0, offset_ms)),
            "undo_history_limit": max(5, min(100, history_limit)),
            "ui_scale": ui_scale,
            "ui_webview_zoom": webview_zoom,
            "ui_builder_webview_zoom": _specific_zoom("ui_builder_webview_zoom"),
            "ui_editor_webview_zoom": _specific_zoom("ui_editor_webview_zoom"),
            "ui_theme": ui_theme,
        }

    @app.post("/api/ui-preferences")
    def save_ui_preferences_api(payload: dict):
        cfg = load_config()
        offset_ms = None
        history_limit = None
        ui_scale = None
        webview_zoom = None
        scoped_zooms = {}
        for key in ("ui_builder_webview_zoom", "ui_editor_webview_zoom"):
            if key not in payload:
                continue
            try:
                value = float(payload[key])
            except (TypeError, ValueError):
                raise HTTPException(status_code=422, detail=f"{key} must be a number")
            if not 0.25 <= value <= 5.0:
                raise HTTPException(status_code=422, detail=f"{key} must be between 0.25 and 5.0")
            scoped_zooms[key] = value
        ui_theme = None
        if "hit_click_offset_ms" in payload:
            try:
                offset_ms = max(-250.0, min(250.0, float(payload["hit_click_offset_ms"])))
            except (TypeError, ValueError):
                raise HTTPException(status_code=422, detail="hit_click_offset_ms must be a number")
        if "undo_history_limit" in payload:
            try:
                history_limit = max(5, min(100, int(payload["undo_history_limit"])))
            except (TypeError, ValueError):
                raise HTTPException(status_code=422, detail="undo_history_limit must be an integer")
        if "ui_scale" in payload:
            cand_scale = str(payload["ui_scale"])
            if cand_scale not in ("60", "80", "100", "120", "140"):
                raise HTTPException(status_code=422, detail="Invalid ui_scale (expected 60, 80, 100, 120, or 140)")
            ui_scale = cand_scale
        if "ui_webview_zoom" in payload:
            try:
                webview_zoom = float(payload["ui_webview_zoom"])
            except (TypeError, ValueError):
                raise HTTPException(status_code=422, detail="ui_webview_zoom must be a number")
            if not 0.25 <= webview_zoom <= 5.0:
                raise HTTPException(
                    status_code=422,
                    detail="ui_webview_zoom must be between 0.25 and 5.0",
                )
        if "ui_theme" in payload:
            cand_theme = str(payload["ui_theme"])
            if cand_theme == "midnight":
                cand_theme = "taiko-dark"
            if cand_theme not in ("taiko-dark", "taiko-light", "obsidian", "crimson", "emerald", "green-dark", "red-dark", "blue-dark"):
                raise HTTPException(status_code=422, detail="Invalid ui_theme")
            ui_theme = cand_theme
        save_wizard_preferences(
            cfg.root_dir,
            hit_click_offset_ms=offset_ms,
            undo_history_limit=history_limit,
            ui_scale=ui_scale,
            ui_webview_zoom=webview_zoom,
            ui_theme=ui_theme,
            **scoped_zooms,
        )
        return get_ui_preferences()

    @app.post("/api/client-log")
    def client_log_api(payload: dict):
        lvl = str(payload.get("level", "info")).upper()
        msg = str(payload.get("message", ""))
        stk = str(payload.get("stack", ""))
        line = f"[{datetime.now().isoformat(timespec='seconds')}] [TaikoLab UI {lvl}] {msg}"
        print(line, flush=True)
        if stk:
            print(stk, flush=True)
        try:
            cfg = load_config()
            log_dir = cfg.root_dir / "deployment-logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            with (log_dir / "runtime.log").open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
                if stk:
                    fh.write(stk + "\n")
        except Exception:
            pass
        return {"ok": True}

    return app
