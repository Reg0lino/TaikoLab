"""TaikoLab command-line interface."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from taikolab.arranger.engine import arrange_song
from taikolab.config import apply_chart_controls_to_config, load_config
from taikolab.exporters.diagnostics import format_chart_report
from taikolab.exporters.tja_writer import export_to_opentaiko, write_tja_file
from taikolab.schemas import SongAnalysis, SongOverrides
from taikolab.song_setup import find_staged_gp_input


def _cmd_analyze(args: argparse.Namespace) -> None:
    from taikolab.ingest.pipeline import analyze_song_dir

    cfg = load_config(args.preset)
    song_dir = cfg.song_dir(args.song)
    analyze_song_dir(
        song_id=args.song,
        song_dir=song_dir,
        title=args.title,
        artist=args.artist,
        device=args.device,
        demucs_model=getattr(args, "demucs_model", "htdemucs"),
        gp_path=Path(args.gp) if getattr(args, "gp", None) else find_staged_gp_input(song_dir),
    )


def _cmd_import_tab(args: argparse.Namespace) -> None:
    from taikolab.ingest.tab_sync import AudioDecodeError, import_midi_aligned
    from taikolab.ingest.alignment.alignment_stage_cache import configure

    cfg = load_config(args.preset)
    configure(cfg.root_dir, not getattr(args, "no_alignment_cache", False))
    song_dir = cfg.song_dir(args.song)
    use_stems = bool(getattr(args, "use_stems", False))
    ingest_mode = getattr(args, "ingest_mode", None)
    if ingest_mode is None and use_stems:
        ingest_mode = "gpu_full"
    try:
        import_midi_aligned(
            song_id=args.song,
            song_dir=song_dir,
            midi_path=Path(args.tab),
            title=args.title,
            artist=args.artist,
            manual_offset_sec=args.offset,
            use_stems=use_stems,
            ingest_mode=ingest_mode,
            demucs_model=getattr(args, "demucs_model", "htdemucs"),
            gp_path=Path(args.gp) if getattr(args, "gp", None) else find_staged_gp_input(song_dir),
            **({"musicxml_path": Path(args.musicxml)} if getattr(args, "musicxml", None) else {}),
            **({"edge_refine": True} if getattr(args, "edge_refine", False) else {}),
            **({"targeted_repair": args.alignment_engine} if getattr(args, "alignment_engine", "legacy") in ("targeted_compare", "targeted_geometry", "targeted_drift") else {}),
            **({"phase_repair": args.alignment_engine} if getattr(args, "alignment_engine", "legacy") in ("phase_compare", "phase_guarded", "phase_seeded", "phase_seeded_compare") else {}),
            **({"automatic_alignment": args.alignment_engine} if getattr(args, "alignment_engine", "legacy") in ("automatic", "automatic_compare") else {}),
        )
    except AudioDecodeError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2) from None
    # Experimental alignment is invoked only after an explicit MIDI import.
    if getattr(args, "alignment_engine", "legacy") != "legacy" and args.offset is not None:
        print("[TaikoLab Alignment] Explicit manual offset protected; experimental pass skipped.", flush=True)
    elif getattr(args, "alignment_engine", "legacy") not in ("legacy", "targeted_compare", "targeted_geometry", "targeted_drift", "phase_compare", "phase_guarded", "phase_seeded", "phase_seeded_compare", "automatic", "automatic_compare"):
        try:
            from taikolab.ingest.alignment.experimental_alignment import run_pipeline_alignment
            run_pipeline_alignment(song_dir, cfg.root_dir, args.alignment_engine)
        except Exception as exc:
            print(f"[TaikoLab Experimental Alignment] Fallback: {exc}", flush=True)
    _cmd_arrange(args)


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _cmd_arrange(args: argparse.Namespace) -> None:
    _configure_utf8_stdio()
    cfg = load_config(args.preset)
    song_dir = cfg.song_dir(args.song)
    analysis_path = song_dir / "analysis.json"
    if not analysis_path.exists():
        raise FileNotFoundError(
            f"Missing {analysis_path}. Run `analyze --song {args.song}` or `import-tab` first!"
        )

    analysis = SongAnalysis.model_validate_json(analysis_path.read_text(encoding="utf-8"))
    if not analysis.energy_curve:
        from taikolab.ingest.vocal_riff_tracker import ensure_energy_curve

        if ensure_energy_curve(analysis, song_dir=song_dir):
            analysis_path.write_text(analysis.model_dump_json(indent=2), encoding="utf-8")

    overrides: SongOverrides | None = None
    overrides_path = song_dir / "overrides.json"
    if overrides_path.exists():
        overrides = SongOverrides.model_validate_json(overrides_path.read_text(encoding="utf-8"))
        if overrides.preset and not args.preset:
            cfg = load_config(overrides.preset)
        apply_chart_controls_to_config(cfg, overrides)

    auto_sec = (
        overrides.auto_section_on_build
        if overrides and overrides.auto_section_on_build is not None
        else bool(analysis.gp_hints and analysis.gp_hints.sections)
    )
    if auto_sec and (overrides is None or not overrides.sections):
        from taikolab.arranger.quantizer import build_measure_slots
        from taikolab.arranger.section_builder import auto_build_sections

        auto_secs = auto_build_sections(analysis, build_measure_slots(analysis, overrides), overrides)
        if auto_secs:
            if overrides is None:
                overrides = SongOverrides(
                    song_id=args.song,
                    title=analysis.title,
                    artist=analysis.artist,
                    preset=cfg.preset.name,
                )
            overrides.sections = auto_secs
            overrides_path.write_text(overrides.model_dump_json(indent=2), encoding="utf-8")

    chart = arrange_song(analysis, cfg, overrides=overrides)
    # A new Auto Builder chart keeps the 2s default; explicit legacy/workspace
    # preferences survive future pipeline builds. Do not change arrangement
    # inputs merely to initialize an export preference.
    if overrides is None:
        overrides = SongOverrides(song_id=args.song, title=analysis.title,
                                  artist=analysis.artist, preset=cfg.preset.name)
    if overrides.startup_preroll_sec is None:
        overrides.startup_preroll_sec = 2
    overrides_path.write_text(overrides.model_dump_json(indent=2), encoding="utf-8")
    tja_path = song_dir / f"{args.song}.tja"
    write_tja_file(
        chart,
        tja_path,
        bpm_deadzone=cfg.settings.smooth_bpm_deadzone,
        normalize_scroll=cfg.settings.normalize_scroll_on_bpm_change,
        target_highway_speed=cfg.settings.target_highway_speed,
        target_highway_speed_by_course=cfg.settings.target_highway_speed_by_course,
        startup_preroll_sec=overrides.startup_preroll_sec,
    )
    print(format_chart_report(chart))
    print(f"\n[TaikoLab] Wrote chart -> {tja_path}")

    audio_file = song_dir / analysis.audio_path
    from taikolab.exporters.audio_duration_guard import workspace_full_duration
    duration_report = workspace_full_duration(song_dir, audio_file, analysis.duration_sec)
    copied = export_to_opentaiko(tja_path, audio_file, cfg.settings.opentaiko_songs_dir,
                                 folder_name=args.song, startup_preroll_sec=overrides.startup_preroll_sec,
                                 protect_audio_tail=True, duration_report=duration_report)
    if copied:
        print(f"[TaikoLab] Exported to Simulator -> {copied}")


def _cmd_build(args: argparse.Namespace) -> None:
    cfg = load_config(args.preset)
    song_dir = cfg.song_dir(args.song)
    analysis_path = song_dir / "analysis.json"
    if args.force or not analysis_path.exists():
        _cmd_analyze(args)
    _cmd_arrange(args)


def _cmd_serve(args: argparse.Namespace) -> None:
    import threading
    import webbrowser
    import uvicorn
    from taikolab.ui.server import create_app

    url = f"http://{args.host}:{args.port}"
    print(f"[TaikoLab] Launching Director's Console at {url}")
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="info")


def main() -> None:
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(prog="taikolab", description="TaikoLab Chart Generator")
    sub = parser.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="Analyze song stems/audio into cached analysis.json")
    p_an.add_argument("--song", required=True, help="Folder name inside workspace/")
    p_an.add_argument("--title", default=None)
    p_an.add_argument("--artist", default="Unknown")
    p_an.add_argument("--preset", default=None)
    p_an.add_argument("--device", default="cuda")
    p_an.add_argument("--demucs-model", default="htdemucs", choices=("htdemucs", "mdx_q"))
    p_an.add_argument("--gp", default=None, help="Optional Guitar Pro (.gp) file for section & accent hints")
    p_an.set_defaults(func=_cmd_analyze)

    p_tab = sub.add_parser("import-tab", help="Align MIDI tab to song audio & build .tja")
    p_tab.add_argument("--song", required=True)
    p_tab.add_argument("--tab", required=True, help="Path to .mid / .midi file")
    p_tab.add_argument("--title", default=None)
    p_tab.add_argument("--artist", default="Unknown")
    p_tab.add_argument("--preset", default=None)
    p_tab.add_argument("--offset", type=float, default=None, help="Optional manual lag override in seconds")
    p_tab.add_argument("--use-stems", action="store_true", help="Run Demucs stem separation before MIDI alignment")
    p_tab.add_argument("--ingest-mode", default=None, choices=("cpu_hpss", "gpu_anchors", "gpu_full"))
    p_tab.add_argument("--demucs-model", default="htdemucs", choices=("htdemucs", "mdx_q"))
    p_tab.add_argument("--gp", default=None, help="Optional Guitar Pro (.gp) file for section & accent hints")
    p_tab.add_argument("--musicxml", default=None, help="Optional matching MusicXML score for structural protection")
    p_tab.add_argument("--edge-refine", action="store_true",
                       help="Experimental pitched-onset refinement of the intro and outro")
    p_tab.add_argument("--alignment-engine", default="automatic",
                       choices=("automatic", "automatic_compare", "legacy", "adaptive", "combined", "harmonic", "percussion", "compare", "local_geometry", "local_audio", "local_guarded", "local_drift", "local_compare", "targeted_compare", "targeted_geometry", "targeted_drift", "phase_compare", "phase_guarded", "phase_seeded", "phase_seeded_compare"),
                       help="Automatic guarded MIDI alignment by default; legacy and comparison modes remain available")
    p_tab.add_argument("--no-alignment-cache", action="store_true", help="Recompute expensive audio-only alignment stages instead of reusing results")
    p_tab.set_defaults(func=_cmd_import_tab)

    p_ar = sub.add_parser("arrange", help="Generate .tja quickly from cached analysis.json")
    p_ar.add_argument("--song", required=True, help="Folder name inside workspace/")
    p_ar.add_argument("--preset", default=None)
    p_ar.set_defaults(func=_cmd_arrange)

    p_bu = sub.add_parser("build", help="Analyze (if uncached) and generate .tja")
    p_bu.add_argument("--song", required=True)
    p_bu.add_argument("--title", default=None)
    p_bu.add_argument("--artist", default="Unknown")
    p_bu.add_argument("--preset", default=None)
    p_bu.add_argument("--device", default="cuda")
    p_bu.add_argument("--demucs-model", default="htdemucs", choices=("htdemucs", "mdx_q"))
    p_bu.add_argument("--gp", default=None, help="Optional Guitar Pro (.gp) file for section & accent hints")
    p_bu.add_argument("--force", action="store_true")
    p_bu.set_defaults(func=_cmd_build)

    p_ui = sub.add_parser("serve", help="Launch Director's Console Web UI")
    p_ui.add_argument("--host", default="127.0.0.1")
    p_ui.add_argument("--port", type=int, default=8765)
    p_ui.add_argument("--no-browser", action="store_true")
    p_ui.set_defaults(func=_cmd_serve)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()