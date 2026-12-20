"""Dark local desktop wizard for creating automatic Taiko charts."""

from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from urllib.parse import quote

from taikolab.config import load_config, load_wizard_preferences, save_wizard_preferences
from taikolab.metadata import (
    MetadataLookupError,
    TrackSuggestion,
    get_saved_audiometa_api_key,
    read_audio_tags,
    save_audiometa_api_key,
    search_audiometa_tracks,
    suggest_title_artist_from_filename,
)
from taikolab.schemas import ChartControlSettings, DifficultyRuleOverride, SongOverrides
from taikolab.song_setup import (
    detect_next_version,
    estimate_audio_midi_durations,
    make_song_id,
    normalize_songs_directory,
    stage_song_inputs,
    write_build_manifest,
)
from taikolab.ui.embedded_server import EmbeddedEditorServer

_BACKGROUND = "#11161c"
_SURFACE = "#1a222c"
_FIELD = "#0e1319"
_FOREGROUND = "#e7edf5"
_MUTED = "#a3b0bf"
_ACCENT = "#54a6ff"


def _read_install_edition() -> str:
    """Read the shared installation profile."""
    from taikolab.edition import get_install_edition

    return get_install_edition()


_THEMES: dict[str, dict[str, str]] = {
    "midnight": {
        "label": "Midnight Blue",
        "bg": "#11161c",
        "surface": "#1a222c",
        "field": "#0e1319",
        "fg": "#e7edf5",
        "muted": "#a3b0bf",
        "accent": "#54a6ff",
        "btn_active": "#273546",
        "btn_accent": "#1c5f9e",
        "btn_accent_active": "#2878bf",
        "border": "#354353",
        "scale_bg": "#334255",
        "select_bg": "#285b87",
    },
    "obsidian": {
        "label": "Obsidian Slate",
        "bg": "#101014",
        "surface": "#1a1a21",
        "field": "#09090c",
        "fg": "#f0f0f5",
        "muted": "#9c9ca8",
        "accent": "#9d8cff",
        "btn_active": "#2a2a36",
        "btn_accent": "#52449e",
        "btn_accent_active": "#6b5ac4",
        "border": "#363645",
        "scale_bg": "#2c2c38",
        "select_bg": "#483d8b",
    },
    "crimson": {
        "label": "Crimson Arcade",
        "bg": "#141012",
        "surface": "#21191d",
        "field": "#0d0a0c",
        "fg": "#f5ebee",
        "muted": "#b8a0a8",
        "accent": "#ff5c6c",
        "btn_active": "#36252c",
        "btn_accent": "#9e2432",
        "btn_accent_active": "#bf3040",
        "border": "#4a3239",
        "scale_bg": "#3b2830",
        "select_bg": "#872430",
    },
    "emerald": {
        "label": "Emerald Studio",
        "bg": "#0f1513",
        "surface": "#17221e",
        "field": "#0a0f0d",
        "fg": "#e8f5ef",
        "muted": "#98b5a8",
        "accent": "#3ddc84",
        "btn_active": "#22362e",
        "btn_accent": "#197543",
        "btn_accent_active": "#229657",
        "border": "#2d453b",
        "scale_bg": "#243830",
        "select_bg": "#1e6e42",
    },
}

_SCALES: dict[str, dict[str, int | str]] = {
    "140": {"label": "140%", "font": 14, "section_font": 15, "title": 24, "win_w": 1200, "win_h": 1100, "ed_w": 2000, "ed_h": 1200},
    "120": {"label": "120%", "font": 12, "section_font": 13, "title": 21, "win_w": 1100, "win_h": 1000, "ed_w": 1780, "ed_h": 1020},
    "100": {"label": "100%", "font": 10, "section_font": 11, "title": 18, "win_w": 920, "win_h": 880, "ed_w": 1480, "ed_h": 880},
    "80": {"label": "80%", "font": 8, "section_font": 9, "title": 14, "win_w": 760, "win_h": 700, "ed_w": 1220, "ed_h": 720},
    "60": {"label": "60%", "font": 7, "section_font": 8, "title": 12, "win_w": 640, "win_h": 560, "ed_w": 1020, "ed_h": 600},
}
_DEFAULT_PRESET = "taiko_auto"
_DEFAULT_DENSITY_PERCENT = 100.0
_DEFAULT_PHRASE_VARIATION = {"hard": 0.0, "oni": 0.0}
_DEFAULT_FILL_ROLLS_BY_COURSE = {"easy": 1, "normal": 3, "hard": 0, "oni": 0}
_DEFAULT_FILL_ROLL_DENSITY_BY_COURSE = {"easy": 15.0, "normal": 35.0, "hard": 0.0, "oni": 0.0}
_DEFAULT_GROOVE_TRIPLE_DENSITY_BY_COURSE = {"easy": 0.0, "normal": 15.0, "hard": 45.0, "oni": 70.0}
_DEFAULT_GROOVE_DOUBLE_DENSITY_BY_COURSE = {"easy": 0.0, "normal": 0.0, "hard": 0.0, "oni": 35.0}
_DEFAULT_GROOVE_TRIPLE_COMPLEXITY_BY_COURSE = {"normal": 15.0, "hard": 25.0, "oni": 80.0}
_DEFAULT_KUSUDAMA_DENSITY = 20.0
_SCENE_PRESETS = (
    "MARIO", "(Auto / None)", "TOHO", "MIKU", "IA", "GUMI",
    "IMAS", "IMAS_CG", "IMAS_ML", "IMAS_SIDEM", "LOVELIVE",
    "YOKAI", "YOKAI_MATSURI", "YOKAI_HATSUKOI", "YOKAI_TOKOROTEN", "YOKAI_YOUGOTA",
    "MH3RD", "MH3G", "DQ10", "PZD", "ANIMAL", "FUNASSYI", "KUMAMON",
    "KOBAYASHI", "MOMOCLO", "GMT", "A3", "BUTTOBURST", "TONKATSUDJ",
    "TOUKEN", "TT", "YMCK", "I7ID7", "I7NATSU", "I7REV", "I7TRI",
    "OSHIRI", "GB", "CLOUDS",
)
_DEFAULT_GROOVE_TRIPLE_RAMP = 50.0
_DEFAULT_GROOVE_TRIPLE_MAX_BPM = 235.0
DEV_CHART_VERSION = "v0.2"


def _style_dark(
    root: tk.Tk,
    theme: dict[str, str] | None = None,
    font_size: int = 10,
    title_size: int = 18,
    section_size: int = 11,
) -> None:
    t = theme or _THEMES["midnight"]
    bg = t["bg"]
    surface = t["surface"]
    field = t["field"]
    fg = t["fg"]
    muted = t["muted"]
    accent = t["accent"]
    border = t["border"]

    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")

    style.configure(".", background=bg, foreground=fg, font=("Segoe UI", font_size))
    style.configure("TFrame", background=bg)
    style.configure("Surface.TFrame", background=surface)
    style.configure("TLabel", background=bg, foreground=fg, font=("Segoe UI", font_size))
    style.configure("Muted.TLabel", background=bg, foreground=muted, font=("Segoe UI", max(8, font_size - 1)))
    style.configure("Title.TLabel", font=("Segoe UI Semibold", title_size), foreground=fg, background=bg)
    style.configure("Section.TLabel", font=("Segoe UI Semibold", section_size), foreground=accent, background=surface)
    style.configure(
        "TCheckbutton",
        background=surface,
        foreground=fg,
        indicatorcolor=field,
        font=("Segoe UI", font_size),
    )
    style.map(
        "TCheckbutton",
        background=[("active", surface)],
        foreground=[("disabled", muted)],
        indicatorcolor=[("selected", accent)],
    )
    style.configure(
        "TButton",
        background=surface,
        foreground=fg,
        bordercolor=border,
        lightcolor=surface,
        darkcolor=surface,
        padding=(10, 6),
        font=("Segoe UI", font_size),
    )
    style.map(
        "TButton",
        background=[("active", t["btn_active"]), ("disabled", bg)],
        foreground=[("disabled", muted)],
    )
    style.configure("Accent.TButton", background=t["btn_accent"], foreground="#ffffff", font=("Segoe UI", font_size))
    style.map("Accent.TButton", background=[("active", t["btn_accent_active"])])
    style.configure(
        "TEntry",
        fieldbackground=field,
        foreground=fg,
        insertcolor=fg,
        bordercolor=border,
        lightcolor=border,
        darkcolor=border,
        padding=6,
        font=("Segoe UI", font_size),
    )
    style.configure(
        "TCombobox",
        fieldbackground=field,
        background=surface,
        foreground=fg,
        arrowcolor=fg,
        bordercolor=border,
        lightcolor=border,
        darkcolor=border,
        padding=5,
        font=("Segoe UI", font_size),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", field), ("disabled", surface)],
        foreground=[("readonly", fg), ("disabled", muted)],
        selectbackground=[("readonly", field)],
        selectforeground=[("readonly", fg)],
    )
    style.configure(
        "TScrollbar",
        background=surface,
        troughcolor=field,
        bordercolor=bg,
        arrowcolor=fg,
    )
    style.configure(
        "Horizontal.TProgressbar",
        background=accent,
        troughcolor=field,
        bordercolor=bg,
    )
    root.option_add("*TCombobox*Listbox.background", field)
    root.option_add("*TCombobox*Listbox.foreground", fg)
    root.option_add("*TCombobox*Listbox.selectBackground", t["select_bg"])
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
    root.option_add("*TCombobox*Listbox.relief", "flat")


class ToolTip:
    def __init__(self, widget: tk.Widget, text: str) -> None:
        self.widget = widget
        self.text = text
        self.window: tk.Toplevel | None = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")

    def _show(self, _event: tk.Event) -> None:
        if self.window is not None:
            return
        x = self.widget.winfo_rootx() + 12
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        self.window.wm_geometry(f"+{x}+{y}")
        ttk.Label(
            self.window,
            text=self.text,
            justify="left",
            wraplength=420,
            padding=8,
            style="Muted.TLabel",
        ).pack()

    def _hide(self, _event: tk.Event) -> None:
        if self.window is not None:
            self.window.destroy()
            self.window = None


class TaikoWizard:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.cfg = load_config(_DEFAULT_PRESET)
        preferences = load_wizard_preferences(self.cfg.root_dir)
        chart_controls = ChartControlSettings.model_validate(
            preferences.get("chart_controls", {})
        )
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.audio_path = tk.StringVar()
        self.midi_path = tk.StringVar()
        self.gp_path = tk.StringVar()
        self.last_audio_directory = self._saved_picker_directory(
            preferences.get("last_audio_directory")
        )
        self.last_midi_directory = self._saved_picker_directory(
            preferences.get("last_midi_directory"),
            fallback=self.last_audio_directory,
        )
        self.last_gp_directory = self._saved_picker_directory(
            preferences.get("last_gp_directory"),
            fallback=self.last_midi_directory,
        )
        self.title = tk.StringVar()
        self.artist = tk.StringVar()
        self.songs_directory = tk.StringVar(value=self.cfg.settings.opentaiko_songs_dir)
        self.highway_speed = tk.DoubleVar(
            value=chart_controls.target_highway_speed
            if chart_controls.target_highway_speed is not None
            else self.cfg.settings.target_highway_speed
        )
        self.big_note_threshold = tk.DoubleVar(
            value=chart_controls.big_note_threshold
            if chart_controls.big_note_threshold is not None
            else self.cfg.preset.big_note_threshold
        )
        self.quiet_guitar_threshold = tk.DoubleVar(
            value=chart_controls.quiet_guitar_rms_threshold
            if chart_controls.quiet_guitar_rms_threshold is not None
            else self.cfg.settings.quiet_guitar_rms_threshold
        )
        self.quiet_guitar_behavior = tk.StringVar(
            value={
                "downbeat": "One downbeat",
                "empty": "Leave empty",
            }.get(chart_controls.quiet_guitar_behavior or "downbeat", "One downbeat")
        )
        self.fill_roll_densities = {
            difficulty: tk.DoubleVar(
                value=(
                    chart_controls.fill_roll_density_by_course[difficulty] * 100.0
                    if difficulty in chart_controls.fill_roll_density_by_course
                    else (
                        min(100.0, chart_controls.fill_rolls_by_course[difficulty] * 15.0)
                        if difficulty in chart_controls.fill_rolls_by_course
                        else (
                            min(100.0, chart_controls.fill_rolls_per_course * 15.0)
                            if chart_controls.fill_rolls_per_course is not None
                            else _DEFAULT_FILL_ROLL_DENSITY_BY_COURSE[difficulty]
                        )
                    )
                )
            )
            for difficulty in ("easy", "normal", "hard", "oni")
        }
        self.groove_triple_densities = {
            difficulty: tk.DoubleVar(
                value=(
                    chart_controls.groove_triple_density_by_course[difficulty] * 100.0
                    if difficulty in chart_controls.groove_triple_density_by_course
                    else _DEFAULT_GROOVE_TRIPLE_DENSITY_BY_COURSE[difficulty]
                )
            )
            for difficulty in ("easy", "normal", "hard", "oni")
        }
        self.groove_triple_complexities = {
            difficulty: tk.DoubleVar(
                value=(
                    chart_controls.groove_triple_complexity_by_course[difficulty] * 100.0
                    if difficulty in chart_controls.groove_triple_complexity_by_course
                    else (
                        chart_controls.groove_triple_complexity * 100.0
                        if chart_controls.groove_triple_complexity is not None
                        else _DEFAULT_GROOVE_TRIPLE_COMPLEXITY_BY_COURSE[difficulty]
                    )
                )
            )
            for difficulty in ("normal", "hard", "oni")
        }
        self.groove_double_densities = {
            difficulty: tk.DoubleVar(
                value=(
                    chart_controls.groove_double_density_by_course[difficulty] * 100.0
                    if difficulty in chart_controls.groove_double_density_by_course
                    else _DEFAULT_GROOVE_DOUBLE_DENSITY_BY_COURSE[difficulty]
                )
            )
            for difficulty in ("easy", "normal", "hard", "oni")
        }
        self.scene_preset = tk.StringVar(
            value=chart_controls.scene_preset if chart_controls.scene_preset is not None else "MARIO"
        )
        self.kusudama_density = tk.DoubleVar(
            value=(
                chart_controls.kusudama_density * 100.0
                if chart_controls.kusudama_density is not None
                else _DEFAULT_KUSUDAMA_DENSITY
            )
        )
        self._triple_style_labels = {
            "pockets": "Single Accents (Pockets)",
            "full_phrases": "Full-Measure Phrases (Rhythmic)",
            "hybrid": "Hybrid / Both (Phrases in Fast Grooves + Pockets)",
            "universal": "Universal (Any Repeating Beat)",
        }
        self._triple_label_to_style = {v: k for k, v in self._triple_style_labels.items()}
        _saved_t_style = chart_controls.groove_triple_style or "pockets"
        self.groove_triple_style = tk.StringVar(
            value=self._triple_style_labels.get(_saved_t_style, "Single Accents (Pockets)")
        )
        self.groove_triple_ramp = tk.DoubleVar(
            value=(
                chart_controls.groove_triple_ramp * 100.0
                if chart_controls.groove_triple_ramp is not None
                else _DEFAULT_GROOVE_TRIPLE_RAMP
            )
        )
        self.groove_triple_max_bpm = tk.DoubleVar(
            value=(
                chart_controls.groove_triple_max_bpm
                if chart_controls.groove_triple_max_bpm is not None
                else _DEFAULT_GROOVE_TRIPLE_MAX_BPM
            )
        )
        self.groove_triple_max_hits = tk.DoubleVar(
            value=(
                chart_controls.groove_triple_max_hits
                if chart_controls.groove_triple_max_hits is not None
                else 6
            )
        )
        self.section_phrase_variety = tk.DoubleVar(
            value=(
                chart_controls.section_phrase_variety * 100.0
                if chart_controls.section_phrase_variety is not None
                else 35.0
            )
        )
        self.auto_section_on_build = tk.BooleanVar(
            value=True if chart_controls.auto_section_on_build is None else bool(chart_controls.auto_section_on_build)
        )
        self.enable_big_notes = tk.BooleanVar(
            value=True if chart_controls.enable_big_notes is None else bool(chart_controls.enable_big_notes)
        )
        self.fold_blasts_to_rolls = tk.BooleanVar(
            value=False if chart_controls.fold_blasts_to_rolls is None else bool(chart_controls.fold_blasts_to_rolls)
        )
        self._ride_mode_labels = {
            "accents_and_solo": "Solo & Phrase Accents",
            "full_kat": "Full Ride as Ka",
            "ignore": "Ignore Ride",
        }
        self._ride_label_to_mode = {v: k for k, v in self._ride_mode_labels.items()}
        _saved_ride = chart_controls.ride_cymbal_mode or "accents_and_solo"
        self.ride_cymbal_mode = tk.StringVar(value=self._ride_mode_labels.get(_saved_ride, "Solo & Phrase Accents"))
        self.vocal_min_strength = tk.DoubleVar(
            value=chart_controls.vocal_min_strength if chart_controls.vocal_min_strength is not None else 0.36
        )
        self.guitar_min_strength = tk.DoubleVar(
            value=chart_controls.guitar_min_strength if chart_controls.guitar_min_strength is not None else 0.58
        )
        self.cymbal_sensitivity = tk.DoubleVar(
            value=(
                chart_controls.cymbal_sensitivity * 100.0
                if chart_controls.cymbal_sensitivity is not None
                else 100.0
            )
        )
        self.saved_profiles = dict(preferences.get("slider_profiles") or {}) if isinstance(preferences.get("slider_profiles"), dict) else {}
        self.selected_slider_profile = tk.StringVar()
        self.density_scales = {
            difficulty: tk.DoubleVar(
                value=(
                    chart_controls.difficulty_overrides[difficulty].density_scale * 100
                    if difficulty in chart_controls.difficulty_overrides
                    and chart_controls.difficulty_overrides[difficulty].density_scale is not None
                    else _DEFAULT_DENSITY_PERCENT
                )
            )
            for difficulty in ("easy", "normal", "hard", "oni")
        }
        self.phrase_variations = {
            difficulty: tk.DoubleVar(
                value=(
                    chart_controls.difficulty_overrides[difficulty].phrase_variation * 100
                    if difficulty in chart_controls.difficulty_overrides
                    and chart_controls.difficulty_overrides[difficulty].phrase_variation is not None
                    else _DEFAULT_PHRASE_VARIATION[difficulty]
                )
            )
            for difficulty in ("hard", "oni")
        }
        self._blend_mode_labels = {
            "simultaneous": "Simultaneous (Layered)",
            "alt_2bar": "Alternating 2-Bar (Call & Resp)",
            "alt_4bar": "Alternating 4-Bar (Call & Resp)",
            "adaptive": "Adaptive (Phrase-Aware)",
        }
        self._blend_label_to_mode = {v: k for k, v in self._blend_mode_labels.items()}
        _saved_blend = chart_controls.default_blend_style or "simultaneous"
        self.default_blend_style = tk.StringVar(
            value=self._blend_mode_labels.get(_saved_blend, "Simultaneous (Layered)")
        )
        self._lead_source_labels = {
            "auto": "Auto",
            "vocals": "Vocals Lead",
            "drums": "Drums Lead",
            "instruments": "Instruments Lead",
        }
        self._lead_label_to_mode = {v: k for k, v in self._lead_source_labels.items()}
        _saved_lead = chart_controls.default_phrasing_lead or "auto"
        self.default_phrasing_lead = tk.StringVar(
            value=self._lead_source_labels.get(_saved_lead, "Auto")
        )
        self.selective_phrase_parts = tk.BooleanVar(
            value=bool(chart_controls.selective_phrase_parts)
            if chart_controls.selective_phrase_parts is not None
            else False
        )
        source_labels = {
            "auto": "Automatic",
            "drums": "Drums",
            "hybrid": "Balanced",
            "drums_vocals": "Drums + Vocals",
            "vocals_guitar": "Vocals + Inst",
            "all_balanced": "All Balanced",
            "vocals": "Vocals",
            "guitar": "Guitar",
        }
        default_source_modes = {
            "easy": self.cfg.preset.normal_follow_mode,
            "normal": self.cfg.preset.normal_follow_mode,
            "hard": self.cfg.preset.hard_follow_mode,
            "oni": self.cfg.preset.oni_follow_mode,
        }

        def source_mode_label(difficulty: str) -> str:
            rule = chart_controls.difficulty_overrides.get(difficulty)
            mode = (
                rule.follow_mode
                if rule and rule.follow_mode is not None
                else default_source_modes[difficulty]
            )
            return source_labels.get(mode, "Automatic")

        self.source_policies = {
            difficulty: tk.StringVar(value=(chart_controls.difficulty_overrides.get(difficulty).source_policy
                if chart_controls.difficulty_overrides.get(difficulty) else None) or "strict")
            for difficulty in ("easy", "normal", "hard", "oni")
        }
        self.source_modes = {
            difficulty: tk.StringVar(
                value=source_mode_label(difficulty)
            )
            for difficulty in ("easy", "normal", "hard", "oni")
        }
        self.ml_features_enabled = _read_install_edition() == "ML"
        _saved_demucs = bool(preferences.get("use_demucs_stems", False))
        _saved_ingest = str(preferences.get("ingest_mode") or ("gpu_full" if _saved_demucs else "cpu_hpss"))
        if not self.ml_features_enabled:
            _saved_demucs = False
            _saved_ingest = "cpu_hpss"
        try:
            from taikolab.ingest.stem_loader import is_pascal_or_older_gpu
            _is_pascal, _ = is_pascal_or_older_gpu()
            if _is_pascal and _saved_ingest in ("gpu_anchors", "gpu_full"):
                _saved_ingest = "cpu_hpss"
        except Exception:
            pass
        if _saved_ingest not in ("cpu_hpss", "gpu_anchors", "gpu_full"):
            _saved_ingest = "gpu_full" if _saved_demucs else "cpu_hpss"
        self._ingest_mode_labels = {
            "cpu_hpss": "Fast CPU (MIDI + HPSS — CPU-only)",
        }
        if self.ml_features_enabled:
            self._ingest_mode_labels.update({
                "gpu_anchors": "Balanced GPU (Anchor Stems 3x12s — GTX 1080 safe)",
                "gpu_full": "Full GPU Stems (GTX-1080 Paced — stems + solo preview)",
            })
        self._ingest_label_to_mode = {v: k for k, v in self._ingest_mode_labels.items()}
        self.ingest_mode_label = tk.StringVar(value=self._ingest_mode_labels[_saved_ingest])
        self.demucs_model = tk.StringVar(
            value=str(preferences.get("demucs_model") or "htdemucs")
            if preferences.get("demucs_model") in ("htdemucs", "mdx_q")
            else "htdemucs"
        )
        self.use_demucs_stems = tk.BooleanVar(value=_saved_ingest == "gpu_full")
        self._syncing_ingest = False

        def _on_demucs_bool(*_a: object) -> None:
            if self._syncing_ingest:
                return
            self._syncing_ingest = True
            try:
                if self.ml_features_enabled and self.use_demucs_stems.get():
                    self.ingest_mode_label.set(self._ingest_mode_labels["gpu_full"])
                elif self._ingest_label_to_mode.get(self.ingest_mode_label.get()) == "gpu_full":
                    self.ingest_mode_label.set(self._ingest_mode_labels["cpu_hpss"])
            finally:
                self._syncing_ingest = False

        def _on_ingest_label(*_a: object) -> None:
            if self._syncing_ingest:
                return
            self._syncing_ingest = True
            try:
                mode = self._ingest_label_to_mode.get(self.ingest_mode_label.get(), "cpu_hpss")
                self.use_demucs_stems.set(mode == "gpu_full")
            finally:
                self._syncing_ingest = False

        self.use_demucs_stems.trace_add("write", _on_demucs_bool)
        self.ingest_mode_label.trace_add("write", _on_ingest_label)

        self.append_version_tag = tk.BooleanVar(value=bool(preferences.get("append_version_tag", True)))
        saved_suffix = str(preferences.get("title_append_text", ""))
        self.title_append_text = tk.StringVar(value=saved_suffix)
        if "append_version_tag" in preferences:
            self.append_version_tag.set(bool(preferences.get("append_version_tag")))
        else:
            self.append_version_tag.set(True)
        self.api_key = tk.StringVar(value=get_saved_audiometa_api_key() or "")
        self.metadata_status = tk.StringVar(value="Audio tags and filename suggestions are local.")
        self.output_preview = tk.StringVar()
        self.suggestions: list[TrackSuggestion] = []
        self.metadata_source = "manual"
        self._build_running = False
        self.last_built_song_id: str | None = None
        self.editor_server = EmbeddedEditorServer()
        self.editor_view: ttk.Frame | None = None
        self.editor_webview: tk.Widget | None = None
        self.editor_title_label: ttk.Label | None = None
        self._com_initialized = False

        self._tk_scales: list[tk.Scale] = []
        self._theme_key_to_label = {k: v["label"] for k, v in _THEMES.items()}
        self._theme_label_to_key = {v["label"]: k for k, v in _THEMES.items()}
        self._scale_key_to_label = {k: str(v["label"]) for k, v in _SCALES.items()}
        self._scale_label_to_key = {str(v["label"]): k for k, v in _SCALES.items()}

        saved_theme = str(preferences.get("ui_theme") or "midnight")
        if saved_theme == "taiko-dark":
            saved_theme = "midnight"
        if saved_theme not in _THEMES:
            saved_theme = "midnight"
        raw_scale = str(preferences.get("ui_scale") or "100")
        scale_map = {"compact": "80", "standard": "100", "comfortable": "100", "large": "100"}
        saved_scale = scale_map.get(raw_scale, raw_scale)
        if saved_scale not in _SCALES:
            saved_scale = "100"

        self.ui_theme = tk.StringVar(value=self._theme_key_to_label[saved_theme])
        self.ui_scale = tk.StringVar(value=self._scale_key_to_label[saved_scale])

        root.title("TaikoLab Auto Chart Builder")
        root.minsize(580, 480)
        self._build_widgets()
        self._apply_theme_and_scale(resize_window=True)
        # Refocus Tk controls because the embedded WebView2 surface owns a native child window.
        root.bind_all("<Button-1>", self._focus_editor_control, add="+")
        root.protocol("WM_DELETE_WINDOW", self._close_app)
        self._update_output_preview()
        self.title.trace_add("write", self._on_song_identity_changed)
        self.artist.trace_add("write", self._on_song_identity_changed)
        self.append_version_tag.trace_add("write", self._update_output_preview)
        self.title_append_text.trace_add("write", self._update_output_preview)
        root.after(100, self._drain_events)

    def _build_widgets(self) -> None:
        container = ttk.Frame(self.root)
        container.pack(fill="both", expand=True)
        self.main_container = container
        canvas = tk.Canvas(container, background=_BACKGROUND, highlightthickness=0)
        self.scroll_canvas = canvas
        scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        outer = ttk.Frame(canvas, padding=(22, 18))
        canvas_window = canvas.create_window((0, 0), window=outer, anchor="nw")

        def update_scroll_region(event: tk.Event) -> None:
            del event
            canvas.configure(scrollregion=canvas.bbox("all"))

        def on_canvas_configure(event: tk.Event) -> None:
            max_w = min(1040, max(760, event.width - 32))
            offset_x = max(0, (event.width - max_w) // 2)
            canvas.coords(canvas_window, offset_x, 0)
            canvas.itemconfigure(canvas_window, width=max_w)

        outer.bind("<Configure>", update_scroll_region)
        canvas.bind("<Configure>", on_canvas_configure)
        canvas.bind_all(
            "<MouseWheel>",
            lambda event: canvas.yview_scroll(int(-event.delta / 120), "units"),
        )
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(8, weight=1)

        header_row = ttk.Frame(outer)
        header_row.grid(row=0, column=0, sticky="ew")
        header_row.columnconfigure(0, weight=1)
        ttk.Label(header_row, text="TaikoLab Auto Chart Builder", style="Title.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.top_editor_button = ttk.Button(
            header_row,
            text="Open Manual Editor",
            command=self._open_last_editor,
        )
        display_bar = ttk.Frame(header_row)
        display_bar.grid(row=0, column=1, sticky="e", padx=(0, 10))
        ttk.Label(display_bar, text="Size", style="Muted.TLabel").pack(side="left", padx=(0, 4))
        size_box = ttk.Combobox(
            display_bar,
            textvariable=self.ui_scale,
            values=tuple(self._scale_key_to_label.values()),
            state="readonly",
            width=8,
        )
        size_box.pack(side="left", padx=(0, 8))
        size_box.bind("<<ComboboxSelected>>", lambda _e: self._on_display_pref_changed())
        ttk.Label(display_bar, text="Theme", style="Muted.TLabel").pack(side="left", padx=(0, 4))
        theme_box = ttk.Combobox(
            display_bar,
            textvariable=self.ui_theme,
            values=tuple(self._theme_key_to_label.values()),
            state="readonly",
            width=14,
        )
        theme_box.pack(side="left")
        theme_box.bind("<<ComboboxSelected>>", lambda _e: self._on_display_pref_changed())
        self.top_editor_button.grid(row=0, column=2, sticky="e")
        ToolTip(
            self.top_editor_button,
            "Open the last built chart, or open the editor now and choose an existing .tja file. "
            "No new chart build is required to edit an existing file.",
        )
        ttk.Label(
            outer,
            text="Choose the audio and optional MIDI. The wizard stages the sources, builds four courses, and exports them.",
            style="Muted.TLabel",
            wraplength=850,
        ).grid(row=1, column=0, sticky="w", pady=(5, 14))

        files = ttk.Frame(outer, style="Surface.TFrame", padding=14)
        files.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        files.columnconfigure(1, weight=1)
        ttk.Label(files, text="1  Source files", style="Section.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8)
        )
        ttk.Label(files, text="Audio (required)").grid(row=1, column=0, sticky="w", padx=(0, 10))
        ttk.Entry(files, textvariable=self.audio_path).grid(row=1, column=1, sticky="ew", padx=(0, 8))
        ttk.Button(files, text="Browse…", command=self._browse_audio).grid(row=1, column=2)
        ttk.Label(files, text="MIDI (recommended)").grid(row=2, column=0, sticky="w", padx=(0, 10), pady=(8, 0))
        ttk.Entry(files, textvariable=self.midi_path).grid(row=2, column=1, sticky="ew", padx=(0, 8), pady=(8, 0))
        ttk.Button(files, text="Browse…", command=self._browse_midi).grid(row=2, column=2, pady=(8, 0))
        ttk.Label(files, text="Guitar Pro (.gp optional)").grid(row=3, column=0, sticky="w", padx=(0, 10), pady=(8, 0))
        ttk.Entry(files, textvariable=self.gp_path).grid(row=3, column=1, sticky="ew", padx=(0, 8), pady=(8, 0))
        ttk.Button(files, text="Browse…", command=self._browse_gp).grid(row=3, column=2, pady=(8, 0))
        ingest_row = ttk.Frame(files, style="Surface.TFrame")
        ingest_row.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        ingest_row.columnconfigure(1, weight=1)
        if self.ml_features_enabled:
            ttk.Label(ingest_row, text="Alignment / GPU Mode").grid(row=0, column=0, sticky="w", padx=(0, 10))
            ttk.Combobox(
                ingest_row,
                textvariable=self.ingest_mode_label,
                values=tuple(self._ingest_mode_labels.values()),
                state="readonly",
            ).grid(row=0, column=1, sticky="ew", padx=(0, 10))
            ttk.Label(ingest_row, text="Stem Model").grid(row=0, column=2, sticky="w", padx=(0, 6))
            ttk.Combobox(
                ingest_row,
                textvariable=self.demucs_model,
                values=("htdemucs", "mdx_q"),
                state="readonly",
                width=11,
            ).grid(row=0, column=3, sticky="e")
        else:
            ttk.Label(ingest_row, text="Analysis Mode").grid(row=0, column=0, sticky="w", padx=(0, 10))
            ttk.Label(
                ingest_row,
                text="CPU · Beat tracking + drum transcription + HPSS (no CUDA required)",
                style="Muted.TLabel",
            ).grid(row=0, column=1, columnspan=3, sticky="w")
        tag_row = ttk.Frame(files, style="Surface.TFrame")
        tag_row.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Checkbutton(
            tag_row,
            text="Append version",
            variable=self.append_version_tag,
            command=self._on_append_version_toggled,
        ).pack(side="left")
        self.title_append_entry = ttk.Entry(tag_row, textvariable=self.title_append_text, width=16)
        self.title_append_entry.pack(side="left", padx=(8, 6))
        self.title_append_entry.bind("<FocusOut>", lambda _e: self._persist_title_append())
        ttk.Button(tag_row, text="Clear Tag", command=self._clear_title_tag).pack(side="left", padx=(0, 8))
        ttk.Label(tag_row, text="(auto-increments v1, v2, v3... or clear for final title)", style="Muted.TLabel").pack(side="left")
        self._sync_title_tag_state()
        ttk.Checkbutton(
            files,
            text="Auto-section song on build (uses .gp section markers or audio/MIDI structure)",
            variable=self.auto_section_on_build,
        ).grid(row=6, column=0, columnspan=3, sticky="w", pady=(4, 0))

        metadata = ttk.Frame(outer, style="Surface.TFrame", padding=14)
        metadata.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        metadata.columnconfigure(1, weight=1)
        ttk.Label(metadata, text="2  Song details", style="Section.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 8)
        )
        ttk.Label(metadata, text="Title").grid(row=1, column=0, sticky="w", padx=(0, 10))
        ttk.Entry(metadata, textvariable=self.title).grid(row=1, column=1, columnspan=2, sticky="ew")
        ttk.Label(metadata, text="Artist").grid(row=2, column=0, sticky="w", padx=(0, 10), pady=(8, 0))
        ttk.Entry(metadata, textvariable=self.artist).grid(
            row=2, column=1, sticky="ew", padx=(0, 8), pady=(8, 0)
        )
        self.lookup_button = ttk.Button(metadata, text="Look up Audiometa", command=self._lookup_metadata)
        self.lookup_button.grid(row=2, column=2, pady=(8, 0))
        self.suggestion_box = ttk.Combobox(metadata, state="readonly")
        self.suggestion_box.grid(row=3, column=1, columnspan=2, sticky="ew", pady=(8, 0))
        self.suggestion_box.bind("<<ComboboxSelected>>", self._select_suggestion)
        ttk.Label(metadata, textvariable=self.metadata_status, style="Muted.TLabel", wraplength=800).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(8, 0)
        )
        ttk.Label(
            metadata,
            text="Audiometa receives only the artist/title search text over HTTPS, never the audio or MIDI files.",
            style="Muted.TLabel",
            wraplength=800,
        ).grid(row=5, column=0, columnspan=3, sticky="w", pady=(3, 0))

        key_row = ttk.Frame(metadata)
        key_row.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        key_row.columnconfigure(1, weight=1)
        ttk.Label(key_row, text="Audiometa key").grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.api_key_entry = ttk.Entry(key_row, textvariable=self.api_key, show="•")
        self.api_key_entry.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        self.show_key = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            key_row,
            text="Show",
            variable=self.show_key,
            command=self._toggle_key_visibility,
        ).grid(row=0, column=2, padx=(0, 8))
        ttk.Button(key_row, text="Save securely", command=self._save_api_key).grid(row=0, column=3)

        scene_row = ttk.Frame(metadata, style="Surface.TFrame")
        scene_row.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        scene_row.columnconfigure(1, weight=1)
        ttk.Label(scene_row, text="Scene (YataiDON)").grid(row=0, column=0, sticky="w", padx=(0, 10))
        ttk.Combobox(
            scene_row,
            textvariable=self.scene_preset,
            values=_SCENE_PRESETS,
            width=26,
        ).grid(row=0, column=1, sticky="w")
        ttk.Label(scene_row, text="(pick or type any SCENEPRESET tag)", style="Muted.TLabel").grid(row=0, column=2, sticky="w", padx=(8, 0))

        options = ttk.Frame(outer, style="Surface.TFrame", padding=14)
        options.grid(row=4, column=0, sticky="ew", pady=(0, 10))
        options.columnconfigure(1, weight=1)
        ttk.Label(options, text="3  Chart controls and destination", style="Section.TLabel").grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 8)
        )
        prof_row = ttk.Frame(options, style="Surface.TFrame")
        prof_row.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(0, 8))
        ttk.Label(prof_row, text="Saved Slider Profile").pack(side="left", padx=(0, 8))
        self.slider_profile_box = ttk.Combobox(
            prof_row,
            textvariable=self.selected_slider_profile,
            values=sorted(self.saved_profiles.keys()),
            width=24,
        )
        self.slider_profile_box.pack(side="left", padx=(0, 6))
        ttk.Button(prof_row, text="Load", command=self._load_slider_profile).pack(side="left", padx=(0, 4))
        ttk.Button(prof_row, text="Save", command=self._save_slider_profile).pack(side="left", padx=(0, 4))
        ttk.Button(prof_row, text="Delete", command=self._delete_slider_profile).pack(side="left")

        # --- Drawer 1: Phrasing, Blend & Course Sources (Expanded by default) ---
        sec_phrasing = self._make_collapsible_section(
            options, row=2, title="Phrasing, Blend & Course Sources", expanded=True
        )
        ttk.Label(sec_phrasing, text="Default phrasing blend").grid(row=0, column=0, sticky="w", padx=(0, 10))
        ttk.Combobox(
            sec_phrasing,
            textvariable=self.default_blend_style,
            values=tuple(self._blend_mode_labels.values()),
            state="readonly",
            width=30,
        ).grid(row=0, column=1, columnspan=2, sticky="w")
        ttk.Label(sec_phrasing, text="Default lead source").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=(4, 0))
        ttk.Combobox(
            sec_phrasing,
            textvariable=self.default_phrasing_lead,
            values=tuple(self._lead_source_labels.values()),
            state="readonly",
            width=22,
        ).grid(row=1, column=1, sticky="w", pady=(4, 0))
        ttk.Checkbutton(
            sec_phrasing,
            text="Selective parts (alternate Verses/Breaks, keep Choruses dense & layered)",
            variable=self.selective_phrase_parts,
        ).grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 4))
        self._add_slider(
            sec_phrasing,
            3,
            "Section phrase variety (stem rotation)",
            self.section_phrase_variety,
            0,
            100,
            5,
            "{:.0f}%",
            default_value=35.0,
        )
        ttk.Label(sec_phrasing, text="Source followed by each course", style="Muted.TLabel").grid(
            row=4, column=0, columnspan=4, sticky="w", pady=(8, 2)
        )
        for idx_c, difficulty in enumerate(("easy", "normal", "hard", "oni"), start=5):
            ttk.Label(sec_phrasing, text=difficulty.title()).grid(
                row=idx_c, column=0, sticky="w", padx=(0, 10), pady=1
            )
            ttk.Combobox(
                sec_phrasing,
                textvariable=self.source_modes[difficulty],
                values=(
                    "Automatic",
                    "Drums",
                    "Balanced",
                    "Drums + Vocals",
                    "Vocals + Inst",
                    "All Balanced",
                    "Vocals",
                    "Guitar",
                ),
                state="readonly",
                width=18,
            ).grid(row=idx_c, column=1, sticky="w", pady=1)

            ttk.Combobox(
                sec_phrasing, textvariable=self.source_policies[difficulty],
                values=("strict", "preferred", "automatic"), state="readonly", width=12,
            ).grid(row=idx_c, column=2, sticky="w", pady=1)

        # --- Drawer 2: Density, Highway & Big Notes (Collapsed by default) ---
        sec_density = self._make_collapsible_section(
            options, row=3, title="Density, Highway & Big Notes", expanded=False
        )
        self._add_slider(
            sec_density,
            0,
            "Highway speed",
            self.highway_speed,
            70,
            280,
            1,
            "{:.0f}",
            default_value=self.cfg.settings.target_highway_speed,
        )
        self._add_slider(
            sec_density,
            1,
            "Big-note sensitivity (higher = fewer big notes)",
            self.big_note_threshold,
            0.6,
            0.98,
            0.02,
            "{:.2f}",
            default_value=self.cfg.preset.big_note_threshold,
        )
        toggles_row = ttk.Frame(sec_density, style="Surface.TFrame")
        toggles_row.grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 4))
        ttk.Checkbutton(toggles_row, text="Enable Big Notes (3/4)", variable=self.enable_big_notes).pack(side="left", padx=(0, 16))
        ttk.Checkbutton(toggles_row, text="Fold blast beats into drumrolls (off = keep fast notes)", variable=self.fold_blasts_to_rolls).pack(side="left")
        ttk.Label(sec_density, text="Maximum density by difficulty", style="Muted.TLabel").grid(
            row=3, column=0, columnspan=4, sticky="w", pady=(6, 0)
        )
        for idx_d, difficulty in enumerate(("easy", "normal", "hard", "oni"), start=4):
            self._add_slider(
                sec_density,
                idx_d,
                difficulty.title(),
                self.density_scales[difficulty],
                50,
                150,
                5,
                "{:.0f}%",
                default_value=_DEFAULT_DENSITY_PERCENT,
            )
        ttk.Label(
            sec_density,
            text="Repeat color variation (changes existing Don/Ka hits only)",
            style="Muted.TLabel",
        ).grid(row=8, column=0, columnspan=4, sticky="w", pady=(8, 0))
        for idx_v, difficulty in enumerate(("hard", "oni"), start=9):
            self._add_slider(
                sec_density,
                idx_v,
                difficulty.title(),
                self.phrase_variations[difficulty],
                0,
                100,
                5,
                "{:.0f}%",
                default_value=_DEFAULT_PHRASE_VARIATION[difficulty],
            )

        # --- Drawer 3: Groove Triples & Gameplay Rolls (Collapsed by default) ---
        sec_triples = self._make_collapsible_section(
            options, row=4, title="Groove Triples & Gameplay Rolls", expanded=False
        )
        ttk.Label(sec_triples, text="Triple phrase style").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=(0, 4))
        ttk.Combobox(
            sec_triples,
            textvariable=self.groove_triple_style,
            values=tuple(self._triple_style_labels.values()),
            state="readonly",
            width=30,
        ).grid(row=0, column=1, columnspan=2, sticky="w", pady=(0, 4))
        ttk.Label(sec_triples, text="Gameplay fill-roll & balloon density (0-100% by course)", style="Muted.TLabel").grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(4, 0)
        )
        for idx_r, difficulty in enumerate(("easy", "normal", "hard", "oni"), start=2):
            self._add_slider(
                sec_triples,
                idx_r,
                difficulty.title(),
                self.fill_roll_densities[difficulty],
                0,
                100,
                5,
                "{:.0f}%",
                default_value=_DEFAULT_FILL_ROLL_DENSITY_BY_COURSE[difficulty],
            )
        self._add_slider(
            sec_triples,
            6,
            "Shaking Ball (9) climax share",
            self.kusudama_density,
            0,
            100,
            5,
            "{:.0f}%",
            default_value=_DEFAULT_KUSUDAMA_DENSITY,
        )
        ttk.Label(
            sec_triples,
            text="Groove triple-stroke density (0-100% by course)",
            style="Muted.TLabel",
        ).grid(row=7, column=0, columnspan=4, sticky="w", pady=(8, 0))
        for idx_t, difficulty in enumerate(("easy", "normal", "hard", "oni"), start=8):
            self._add_slider(
                sec_triples,
                idx_t,
                difficulty.title(),
                self.groove_triple_densities[difficulty],
                0,
                100,
                5,
                "{:.0f}%",
                default_value=_DEFAULT_GROOVE_TRIPLE_DENSITY_BY_COURSE[difficulty],
            )
        ttk.Label(
            sec_triples,
            text="Groove double-stroke frequency (0-100% turnaround doubles by course)",
            style="Muted.TLabel",
        ).grid(row=12, column=0, columnspan=4, sticky="w", pady=(8, 0))
        for idx_db, difficulty in enumerate(("easy", "normal", "hard", "oni"), start=13):
            self._add_slider(
                sec_triples,
                idx_db,
                difficulty.title(),
                self.groove_double_densities[difficulty],
                0,
                100,
                5,
                "{:.0f}%",
                default_value=_DEFAULT_GROOVE_DOUBLE_DENSITY_BY_COURSE[difficulty],
            )
        ttk.Label(
            sec_triples,
            text="Groove triple complexity by course (same-color vs alternating)",
            style="Muted.TLabel",
        ).grid(row=17, column=0, columnspan=4, sticky="w", pady=(8, 0))
        for idx_tc, difficulty in enumerate(("normal", "hard", "oni"), start=18):
            self._add_slider(
                sec_triples,
                idx_tc,
                f"{difficulty.title()} complexity",
                self.groove_triple_complexities[difficulty],
                0,
                100,
                5,
                "{:.0f}%",
                default_value=_DEFAULT_GROOVE_TRIPLE_COMPLEXITY_BY_COURSE[difficulty],
            )
        self._add_slider(
            sec_triples,
            21,
            "Groove triple max BPM",
            self.groove_triple_max_bpm,
            120,
            300,
            5,
            "{:.0f}",
            default_value=_DEFAULT_GROOVE_TRIPLE_MAX_BPM,
        )
        self._add_slider(
            sec_triples,
            22,
            "Groove triple ending ramp",
            self.groove_triple_ramp,
            0,
            100,
            5,
            "{:.0f}%",
            default_value=_DEFAULT_GROOVE_TRIPLE_RAMP,
        )
        self._add_slider(
            sec_triples,
            23,
            "Groove triple max hits/bar (dense beats)",
            self.groove_triple_max_hits,
            4,
            10,
            1,
            "{:.0f}",
            default_value=6,
        )

        # --- Drawer 4: Stem Thresholds & Quiet Intro (Collapsed by default) ---
        sec_stems = self._make_collapsible_section(
            options, row=5, title="Stem Thresholds & Quiet Intro", expanded=False
        )
        self._add_slider(
            sec_stems,
            0,
            "Quiet-guitar threshold",
            self.quiet_guitar_threshold,
            0.1,
            0.8,
            0.05,
            "{:.2f}",
            default_value=self.cfg.settings.quiet_guitar_rms_threshold,
        )
        ttk.Label(
            sec_stems,
            text="Higher threshold simplifies more quiet guitar-only measures",
            style="Muted.TLabel",
        ).grid(row=1, column=1, columnspan=3, sticky="w")
        ttk.Label(sec_stems, text="Quiet intro treatment").grid(
            row=2, column=0, sticky="w", padx=(0, 10), pady=(4, 0)
        )
        ttk.Combobox(
            sec_stems,
            textvariable=self.quiet_guitar_behavior,
            values=("One downbeat", "Leave empty"),
            state="readonly",
        ).grid(row=2, column=1, sticky="w", pady=(4, 0))
        self._add_slider(
            sec_stems,
            3,
            "Vocal onset threshold (lower = more notes)",
            self.vocal_min_strength,
            0.15,
            0.85,
            0.03,
            "{:.2f}",
            default_value=0.36,
        )
        self._add_slider(
            sec_stems,
            4,
            "Guitar onset threshold (lower = more riffs)",
            self.guitar_min_strength,
            0.20,
            0.90,
            0.03,
            "{:.2f}",
            default_value=0.58,
        )
        self._add_slider(
            sec_stems,
            5,
            "Cymbal inclusion / sensitivity",
            self.cymbal_sensitivity,
            0,
            150,
            5,
            "{:.0f}%",
            default_value=100.0,
        )
        ttk.Label(sec_stems, text="Ride cymbal mode").grid(row=6, column=0, sticky="w", padx=(0, 10), pady=(4, 0))
        ttk.Combobox(
            sec_stems,
            textvariable=self.ride_cymbal_mode,
            values=tuple(self._ride_mode_labels.values()),
            state="readonly",
        ).grid(row=6, column=1, sticky="w", pady=(4, 0))

        ttk.Label(options, text="Output folder").grid(row=6, column=0, sticky="w", padx=(0, 10), pady=(10, 0))
        ttk.Entry(options, textvariable=self.songs_directory).grid(
            row=6, column=1, columnspan=2, sticky="ew", padx=(0, 8), pady=(10, 0)
        )
        ttk.Button(options, text="Choose folder…", command=self._browse_songs_folder).grid(
            row=6, column=3, pady=(10, 0)
        )
        ttk.Button(options, text="Choose OpenTaiko / YataiDON.exe…", command=self._browse_game_executable).grid(
            row=7, column=1, sticky="w", pady=(8, 0)
        )
        ttk.Label(
            options,
            textvariable=self.output_preview,
            style="Muted.TLabel",
            wraplength=800,
        ).grid(row=8, column=0, columnspan=4, sticky="w", pady=(10, 0))

        ttk.Label(outer, text="4  Build progress", style="Section.TLabel").grid(
            row=5, column=0, sticky="w", pady=(2, 6)
        )
        self.progress = ttk.Progressbar(outer, mode="indeterminate")
        self.progress.grid(row=6, column=0, sticky="ew", pady=(0, 8))
        self.log = ScrolledText(
            outer,
            height=8,
            wrap="word",
            bg=_FIELD,
            fg=_FOREGROUND,
            insertbackground=_FOREGROUND,
            selectbackground="#285b87",
            selectforeground="#ffffff",
            relief="flat",
            borderwidth=1,
            font=("Consolas", 9),
        )
        self.log.grid(row=8, column=0, sticky="nsew")
        self.log.configure(state="disabled")
        buttons = ttk.Frame(outer)
        buttons.grid(row=9, column=0, sticky="ew", pady=(12, 0))
        buttons.columnconfigure(0, weight=1)
        self.editor_button = ttk.Button(
            buttons,
            text="Open Manual Editor",
            command=self._open_last_editor,
        )
        self.editor_button.grid(row=0, column=1, padx=(0, 8), sticky="e")
        ToolTip(
            self.editor_button,
            "Open the last built chart, or open the editor now and choose an existing .tja file. "
            "No new chart build is required to edit an existing file.",
        )
        self.build_button = ttk.Button(
            buttons,
            text="Build and export chart",
            style="Accent.TButton",
            command=self._start_build,
        )
        self.build_button.grid(row=0, column=2, sticky="e")
        ToolTip(
            self.build_button,
            "Analyze the selected audio and optional MIDI, generate all four courses, "
            "and export the chart to the selected OpenTaiko / YataiDON Songs folder.",
        )

    def _active_scale_spec(self) -> dict[str, int | str]:
        key = self._scale_label_to_key.get(self.ui_scale.get(), "100")
        return _SCALES.get(key, _SCALES["100"])

    def _active_theme_spec(self) -> dict[str, str]:
        key = self._theme_label_to_key.get(self.ui_theme.get(), "midnight")
        return _THEMES.get(key, _THEMES["midnight"])

    def _apply_theme_and_scale(self, *, resize_window: bool = True) -> None:
        theme = self._active_theme_spec()
        scale = self._active_scale_spec()
        _style_dark(
            self.root,
            theme=theme,
            font_size=int(scale["font"]),
            title_size=int(scale["title"]),
            section_size=int(scale["section_font"]),
        )
        self.root.configure(background=theme["bg"])
        if hasattr(self, "scroll_canvas"):
            self.scroll_canvas.configure(background=theme["bg"])
        if hasattr(self, "log"):
            self.log.configure(
                bg=theme["field"],
                fg=theme["fg"],
                insertbackground=theme["fg"],
                selectbackground=theme["select_bg"],
                font=("Consolas", max(8, int(scale["font"]) - 1)),
            )
        for sc in self._tk_scales:
            sc.configure(
                background=theme["scale_bg"],
                foreground=theme["fg"],
                troughcolor=theme["field"],
                activebackground=theme["accent"],
                highlightbackground=theme["border"],
                highlightcolor=theme["accent"],
            )
        if resize_window and self.editor_view is None:
            try:
                sw = max(800, self.root.winfo_screenwidth())
                sh = max(600, self.root.winfo_screenheight())
                w = min(int(scale["win_w"]), max(580, sw - 40))
                h = min(int(scale["win_h"]), max(480, sh - 80))
                self.root.geometry(f"{w}x{h}")
            except tk.TclError:
                pass

    def _on_display_pref_changed(self) -> None:
        scale_key = self._scale_label_to_key.get(self.ui_scale.get(), "100")
        theme_key = self._theme_label_to_key.get(self.ui_theme.get(), "midnight")
        self._apply_theme_and_scale(resize_window=True)
        try:
            save_wizard_preferences(self.cfg.root_dir, ui_scale=scale_key, ui_theme=theme_key)
        except (OSError, ValueError):
            pass

    def _make_collapsible_section(
        self,
        parent: ttk.Frame,
        row: int,
        title: str,
        *,
        expanded: bool = False,
    ) -> ttk.Frame:
        wrapper = ttk.Frame(parent, style="Surface.TFrame")
        wrapper.grid(row=row, column=0, columnspan=4, sticky="ew", pady=(6, 2))
        wrapper.columnconfigure(0, weight=1)

        is_open = tk.BooleanVar(value=expanded)
        btn_text = tk.StringVar(value=f"{'▾' if expanded else '▸'}  {title}")
        body = ttk.Frame(wrapper, style="Surface.TFrame", padding=(12, 6, 4, 6))
        body.columnconfigure(1, weight=1)
        if expanded:
            body.grid(row=1, column=0, sticky="ew")

        def toggle() -> None:
            next_state = not is_open.get()
            is_open.set(next_state)
            if next_state:
                btn_text.set(f"▾  {title}")
                body.grid(row=1, column=0, sticky="ew")
            else:
                btn_text.set(f"▸  {title}")
                body.grid_remove()

        ttk.Button(wrapper, textvariable=btn_text, command=toggle).grid(row=0, column=0, sticky="w")
        wrapper._toggle_fn = toggle  # type: ignore[attr-defined]
        wrapper._is_open_var = is_open  # type: ignore[attr-defined]
        wrapper._body_frame = body  # type: ignore[attr-defined]
        return body

    def _add_slider(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        variable: tk.DoubleVar,
        minimum: float,
        maximum: float,
        resolution: float,
        value_format: str,
        default_value: float,
    ) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 10))
        scale = tk.Scale(
            parent,
            from_=minimum,
            to=maximum,
            resolution=resolution,
            orient="horizontal",
            variable=variable,
            showvalue=False,
            background="#334255",
            foreground=_FOREGROUND,
            troughcolor="#1e2735",
            activebackground="#54a6ff",
            highlightthickness=1,
            highlightbackground="#3d4f66",
            highlightcolor="#54a6ff",
            borderwidth=1,
            sliderrelief="raised",
        )
        if not hasattr(self, "_tk_scales"):
            self._tk_scales = []
        self._tk_scales.append(scale)
        scale.grid(row=row, column=1, sticky="ew", padx=(0, 8))
        value_label = ttk.Label(parent, style="Muted.TLabel", width=8, anchor="e")
        value_label.grid(row=row, column=2, sticky="e")
        ttk.Button(
            parent,
            text="Reset",
            command=lambda var=variable, value=default_value: var.set(value),
        ).grid(row=row, column=3, sticky="e", padx=(8, 0))

        def update_value(*_args: object) -> None:
            value_label.configure(text=value_format.format(variable.get()))

        variable.trace_add("write", update_value)
        update_value()

    def _browse_audio(self) -> None:
        selected = filedialog.askopenfilename(
            title="Choose song audio",
            initialdir=self._picker_initial_directory(
                self.audio_path.get(),
                self.last_audio_directory,
            ),
            filetypes=[
                ("Supported audio", "*.mp3 *.ogg *.wav *.flac"),
                ("All files", "*.*"),
            ],
        )
        if not selected:
            return
        path = Path(selected)
        if path.suffix.lower() not in (".mp3", ".ogg", ".wav", ".flac"):
            messagebox.showerror("Unsupported audio", "Choose an MP3, OGG, WAV, or FLAC audio file.")
            return
        self.audio_path.set(str(path))
        self.last_audio_directory = str(path.parent)
        self._remember_picker_directory(audio_directory=path.parent)
        self._prefill_metadata(path)
        self._check_audio_midi_mismatch()

    def _prefill_metadata(self, path: Path) -> None:
        self.suggestions = []
        self.suggestion_box.set("")
        self.suggestion_box.configure(values=[])
        tag_error: str | None = None
        try:
            title, artist = read_audio_tags(path)
        except MetadataLookupError as exc:
            title, artist = "", ""
            tag_error = str(exc)
        if title or artist:
            self.metadata_source = "audio tags"
            self.metadata_status.set("Prefilled from local audio tags. Review or edit these fields.")
        else:
            title, artist = suggest_title_artist_from_filename(path)
            self.metadata_source = "filename suggestion" if artist else "manual"
            error_message = f"Could not read audio tags: {tag_error}. " if tag_error else ""
            self.metadata_status.set(
                f"{error_message}Suggested from the filename. Confirm both fields before building."
                if artist
                else f"{error_message}No reliable tags found. Enter the song title and artist."
            )
        self.title.set(title)
        self.artist.set(artist)

    def _browse_midi(self) -> None:
        selected = filedialog.askopenfilename(
            title="Choose MIDI tab",
            initialdir=self._picker_initial_directory(
                self.midi_path.get(),
                self.last_midi_directory,
            ),
            filetypes=[("MIDI files", "*.mid *.midi"), ("All files", "*.*")],
        )
        if selected:
            self.midi_path.set(selected)
            self.last_midi_directory = str(Path(selected).parent)
            self._remember_picker_directory(midi_directory=Path(selected).parent)
            self._check_audio_midi_mismatch()

    def _browse_gp(self) -> None:
        selected = filedialog.askopenfilename(
            title="Choose optional Guitar Pro file (for section & accent hints)",
            initialdir=self._picker_initial_directory(
                self.gp_path.get(),
                self.last_gp_directory,
            ),
            filetypes=[("Guitar Pro files", "*.gp *.gpx *.gp5 *.gp4 *.gp3"), ("All files", "*.*")],
        )
        if selected:
            self.gp_path.set(selected)
            self.last_gp_directory = str(Path(selected).parent)
            self._remember_picker_directory(gp_directory=Path(selected).parent)

    def _sync_title_tag_state(self) -> None:
        if hasattr(self, "title_append_entry"):
            self.title_append_entry.configure(
                state="normal" if self.append_version_tag.get() else "disabled"
            )

    def _on_append_version_toggled(self) -> None:
        self._sync_title_tag_state()
        if self.append_version_tag.get():
            cur = self.title_append_text.get().strip()
            if not cur or re.fullmatch(r"v\d+", cur, re.IGNORECASE):
                self._refresh_adaptive_version()
        self._persist_title_append()
        self._update_output_preview()

    def _clear_title_tag(self) -> None:
        self.append_version_tag.set(False)
        self.title_append_text.set("")
        self._sync_title_tag_state()
        self._persist_title_append()
        self._update_output_preview()

    def _on_song_identity_changed(self, *_args: object) -> None:
        self._refresh_adaptive_version()
        self._update_output_preview()

    def _detect_next_version(self, base_id: str) -> int:
        workspace_dir = self.cfg.song_dir(base_id).parent
        songs_text = self.songs_directory.get().strip() if hasattr(self, "songs_directory") else ""
        sim_dirs: list[Path] = []
        if songs_text:
            sd = Path(songs_text).expanduser()
            sim_dirs.append(sd)
            try:
                from taikolab.exporters.tja_writer import resolve_opentaiko_box_dir
                box_d = resolve_opentaiko_box_dir(str(sd))
                if box_d is not None:
                    sim_dirs.append(box_d)
            except Exception:
                pass
        return detect_next_version(base_id, workspace_dir, tuple(sim_dirs))

    def _refresh_adaptive_version(self) -> None:
        if not hasattr(self, "title_append_text") or not self.append_version_tag.get():
            return
        cur = self.title_append_text.get().strip()
        # Preserve explicit custom tags (e.g. "[Custom]") that aren't auto vN tags
        if cur and not re.fullmatch(r"v\d+", cur, re.IGNORECASE):
            return
        if not self.title.get().strip() or not self.artist.get().strip():
            return
        try:
            base_id = make_song_id(self.artist.get(), self.title.get())
        except ValueError:
            return
        next_ver = self._detect_next_version(base_id)
        target_tag = f"v{next_ver}"
        if cur != target_tag:
            self.title_append_text.set(target_tag)

    def _persist_title_append(self) -> None:
        if hasattr(self, "title_append_text"):
            txt = self.title_append_text.get()
            try:
                save_wizard_preferences(
                    self.cfg.root_dir,
                    title_append_text=txt,
                    append_version_tag=bool(self.append_version_tag.get()),
                )
            except (OSError, ValueError):
                pass

    def _check_audio_midi_mismatch(self) -> tuple[float, float, float] | None:
        audio_txt = self.audio_path.get().strip()
        midi_txt = self.midi_path.get().strip()
        if not audio_txt or not midi_txt:
            return None
        audio_p, midi_p = Path(audio_txt), Path(midi_txt)
        if not audio_p.is_file() or not midi_p.is_file():
            return None
        a_dur, m_dur = estimate_audio_midi_durations(audio_p, midi_p)
        if not a_dur or not m_dur:
            return None
        diff = abs(a_dur - m_dur)
        pct = diff / max(1.0, a_dur)
        if diff >= 12.0 and pct >= 0.08:
            self.metadata_status.set(
                f"WARNING: Audio ({int(a_dur // 60)}:{int(a_dur % 60):02d}) vs MIDI ({int(m_dur // 60)}:{int(m_dur % 60):02d}) differ by {diff:.0f}s (possible Radio Edit vs Album cut)."
            )
            return a_dur, m_dur, diff
        return None

    @staticmethod
    def _saved_picker_directory(value: object, fallback: str | None = None) -> str:
        if isinstance(value, str):
            try:
                directory = Path(value).expanduser()
                if directory.is_dir():
                    return str(directory.resolve())
            except (OSError, ValueError):
                pass
        if fallback:
            try:
                directory = Path(fallback).expanduser()
                if directory.is_dir():
                    return str(directory.resolve())
            except (OSError, ValueError):
                pass
        return str(Path.home())

    @staticmethod
    def _picker_initial_directory(current_path: str, remembered_directory: str) -> str:
        if current_path:
            try:
                path = Path(current_path).expanduser()
                directory = path if path.is_dir() else path.parent
                if directory.is_dir():
                    return str(directory)
            except (OSError, ValueError):
                pass
        try:
            remembered = Path(remembered_directory).expanduser()
            if remembered.is_dir():
                return str(remembered)
        except (OSError, ValueError):
            pass
        return str(Path.home())

    def _remember_picker_directory(
        self,
        *,
        audio_directory: Path | None = None,
        midi_directory: Path | None = None,
        gp_directory: Path | None = None,
    ) -> None:
        try:
            save_wizard_preferences(
                self.cfg.root_dir,
                last_audio_directory=str(audio_directory) if audio_directory else None,
                last_midi_directory=str(midi_directory) if midi_directory else None,
                last_gp_directory=str(gp_directory) if gp_directory else None,
            )
        except (OSError, ValueError) as exc:
            messagebox.showwarning(
                "Folder preference not saved",
                f"The file was selected, but TaikoLab could not remember this folder:\n{exc}",
            )

    def _browse_songs_folder(self) -> None:
        selected = filedialog.askdirectory(title="Choose the OpenTaiko / YataiDON Songs folder")
        if selected:
            self._set_songs_directory(Path(selected))

    def _browse_game_executable(self) -> None:
        selected = filedialog.askopenfilename(
            title="Choose OpenTaiko.exe or YataiDON.exe",
            filetypes=[("Windows executable", "*.exe")],
        )
        if selected:
            self._set_songs_directory(Path(selected))

    def _set_songs_directory(self, selected: Path) -> None:
        try:
            songs_dir = normalize_songs_directory(selected)
        except (FileNotFoundError, ValueError) as exc:
            messagebox.showerror("Songs folder not found", str(exc))
            return
        self.songs_directory.set(str(songs_dir))
        try:
            save_wizard_preferences(self.cfg.root_dir, str(songs_dir))
            self.cfg = load_config()
        except (OSError, ValueError) as exc:
            messagebox.showerror("Could not save setting", str(exc))
            return
        self._update_output_preview()

    def _toggle_key_visibility(self) -> None:
        self.api_key_entry.configure(show="" if self.show_key.get() else "•")

    def _save_api_key(self) -> None:
        key = self.api_key.get().strip()
        if not key:
            messagebox.showerror("Missing key", "Enter your Audiometa API key first.")
            return
        try:
            save_audiometa_api_key(key)
        except MetadataLookupError as exc:
            messagebox.showerror("Could not store API key", str(exc))
            return
        self.metadata_status.set("Audiometa API key saved in the Windows credential store.")
        messagebox.showinfo("API key saved", "The key was saved securely and is not stored in project files.")

    def _lookup_metadata(self) -> None:
        key = self.api_key.get().strip() or get_saved_audiometa_api_key() or ""
        if not key:
            messagebox.showerror("Audiometa key required", "Enter and save your Audiometa API key first.")
            return
        if not self.title.get().strip() and not self.artist.get().strip():
            messagebox.showerror("Search text required", "Choose an audio file or enter a title/artist first.")
            return
        if self._build_running:
            return
        self.lookup_button.configure(state="disabled")
        query_artist = self.artist.get().strip()
        query_title = self.title.get().strip()
        threading.Thread(
            target=self._lookup_worker,
            args=(query_artist, query_title, key),
            daemon=True,
        ).start()

    def _lookup_worker(self, artist: str, title: str, api_key: str) -> None:
        try:
            results = search_audiometa_tracks(artist, title, api_key)
            self.events.put(("metadata", results))
        except MetadataLookupError as exc:
            self.events.put(("metadata_error", str(exc)))

    def _select_suggestion(self, event: tk.Event | None = None) -> None:
        del event
        index = self.suggestion_box.current()
        if 0 <= index < len(self.suggestions):
            selection = self.suggestions[index]
            self.title.set(selection.title)
            self.artist.set(selection.artist)
            self.metadata_source = "Audiometa"
            self.metadata_status.set(
                f"Selected Audiometa result {selection.track_id}. Review the title and artist before building."
            )

    @staticmethod
    def format_chart_title(
        raw_title: str,
        append_version: bool,
        custom_suffix: str | None = None,
    ) -> str:
        base = raw_title.strip()
        if custom_suffix is not None:
            if not append_version:
                return base
            cleaned = custom_suffix.strip()
            return f"{base} {cleaned}".strip() if cleaned else base
        suffix = f"--auto{DEV_CHART_VERSION}" if append_version else "-auto"
        return f"{base} {suffix}"
    def _update_output_preview(self, *_args: object) -> None:
        append_on = bool(self.append_version_tag.get())
        custom_tag = self.title_append_text.get().strip() if hasattr(self, "title_append_text") else ""
        if append_on and not custom_tag and self.title.get().strip() and self.artist.get().strip():
            try:
                custom_tag = f"v{self._detect_next_version(make_song_id(self.artist.get(), self.title.get()))}"
            except ValueError:
                pass
        suffix_desc = f"end in '{custom_tag}'" if (append_on and custom_tag) else "have no suffix"
        if not self.title.get().strip() or not self.artist.get().strip():
            self.output_preview.set(f"Folder and TJA will use artist-title-auto; in-game title will {suffix_desc}.")
            return
        try:
            song_id = make_song_id(self.artist.get(), self.title.get())
        except ValueError:
            self.output_preview.set("Enter a title and artist containing letters or numbers.")
            return
        chart_title = self.format_chart_title(
            self.title.get(),
            append_on,
            custom_suffix=custom_tag if append_on else "",
        )
        self.output_preview.set(
            f"Workspace: workspace\\{song_id}\\   |   TJA: {song_id}.tja   |   In-game title: {chart_title}"
        )

    def _choose_song_id(self) -> tuple[str, bool, bool] | None:
        base_id = make_song_id(self.artist.get(), self.title.get())
        songs_dir = Path(self.songs_directory.get()).expanduser()
        workspace_dir = self.cfg.song_dir(base_id).parent

        next_ver = self._detect_next_version(base_id)
        from taikolab.exporters.tja_writer import resolve_opentaiko_box_dir
        _box_dir = resolve_opentaiko_box_dir(str(songs_dir))

        def _exists_anywhere(sid: str) -> bool:
            return (
                (workspace_dir / sid).exists()
                or (songs_dir / sid).exists()
                or (_box_dir is not None and (_box_dir / sid).exists())
            )

        versioned_id = f"{base_id}-v{next_ver}"
        while _exists_anywhere(versioned_id):
            next_ver += 1
            versioned_id = f"{base_id}-v{next_ver}"

        if not _exists_anywhere(base_id):
            return base_id, False, self.append_version_tag.get()

        dialog = tk.Toplevel(self.root)
        dialog.title("Existing chart options")
        dialog.configure(background=_BACKGROUND)
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)

        result: dict[str, object] = {"choice": None}
        ver_var = tk.BooleanVar(value=self.append_version_tag.get())
        cur_tag = self.title_append_text.get().strip() if hasattr(self, "title_append_text") else ""
        if not cur_tag or re.fullmatch(r"v\d+", cur_tag, re.IGNORECASE):
            cur_tag = f"v{next_ver}"

        frame = ttk.Frame(dialog, style="Surface.TFrame", padding=18)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        ttk.Label(frame, text="Chart Already Exists", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            frame,
            text=f"'{base_id}' already exists in TaikoLab or your OpenTaiko / YataiDON Songs folder.\nChoose how to save this build:",
            style="TLabel",
            wraplength=460,
        ).pack(anchor="w", pady=(6, 10))
        ttk.Checkbutton(
            frame,
            text=f"Append version ({cur_tag}) to chart title (keeps separate '{versioned_id}' when keeping previous)",
            variable=ver_var,
        ).pack(anchor="w", pady=(0, 12))

        btn_row = ttk.Frame(frame, style="Surface.TFrame")
        btn_row.pack(fill="x")

        def choose(mode: str | None) -> None:
            result["choice"] = mode
            self.append_version_tag.set(ver_var.get())
            self._sync_title_tag_state()
            if ver_var.get() and hasattr(self, "title_append_text"):
                existing_txt = self.title_append_text.get().strip()
                if not existing_txt or re.fullmatch(r"v\d+", existing_txt, re.IGNORECASE):
                    self.title_append_text.set(cur_tag)
            dialog.destroy()

        ttk.Button(
            btn_row,
            text=f"Keep Previous & Write New Version ({cur_tag})",
            style="Accent.TButton",
            command=lambda: choose("new"),
        ).pack(fill="x", pady=(0, 6))
        ttk.Button(
            btn_row,
            text="Archive Previous & Replace Existing",
            command=lambda: choose("replace"),
        ).pack(fill="x", pady=(0, 6))
        ttk.Button(
            btn_row,
            text="Cancel",
            command=lambda: choose(None),
        ).pack(fill="x")

        dialog.protocol("WM_DELETE_WINDOW", lambda: choose(None))
        self.root.wait_window(dialog)

        choice = result["choice"]
        if choice is None:
            return None
        if choice == "new":
            return versioned_id, False, ver_var.get()
        return base_id, True, ver_var.get()

    def _save_slider_profile(self) -> None:
        name = self.selected_slider_profile.get().strip()
        if not name:
            messagebox.showerror("Profile name required", "Type a profile name in the Saved Slider Profile box first.")
            return
        self.saved_profiles[name] = self._chart_control_settings().model_dump(exclude_none=True)
        save_wizard_preferences(self.cfg.root_dir, slider_profiles=self.saved_profiles)
        self.slider_profile_box.configure(values=sorted(self.saved_profiles.keys()))
        self.metadata_status.set(f"Saved slider profile '{name}'.")

    def _load_slider_profile(self) -> None:
        name = self.selected_slider_profile.get().strip()
        raw = self.saved_profiles.get(name)
        if not isinstance(raw, dict):
            messagebox.showerror("Profile not found", "Select a saved slider profile to load.")
            return
        c = ChartControlSettings.model_validate(raw)
        if c.target_highway_speed is not None: self.highway_speed.set(c.target_highway_speed)
        if c.big_note_threshold is not None: self.big_note_threshold.set(c.big_note_threshold)
        if c.quiet_guitar_rms_threshold is not None: self.quiet_guitar_threshold.set(c.quiet_guitar_rms_threshold)
        if c.quiet_guitar_behavior is not None:
            self.quiet_guitar_behavior.set("One downbeat" if c.quiet_guitar_behavior == "downbeat" else "Leave empty")
        if c.section_phrase_variety is not None: self.section_phrase_variety.set(c.section_phrase_variety * 100.0)
        if c.auto_section_on_build is not None: self.auto_section_on_build.set(c.auto_section_on_build)
        if c.enable_big_notes is not None: self.enable_big_notes.set(c.enable_big_notes)
        if c.fold_blasts_to_rolls is not None: self.fold_blasts_to_rolls.set(c.fold_blasts_to_rolls)
        if c.ride_cymbal_mode is not None:
            self.ride_cymbal_mode.set(self._ride_mode_labels.get(c.ride_cymbal_mode, "Solo & Phrase Accents"))
        if c.vocal_min_strength is not None: self.vocal_min_strength.set(c.vocal_min_strength)
        if c.guitar_min_strength is not None: self.guitar_min_strength.set(c.guitar_min_strength)
        if c.cymbal_sensitivity is not None: self.cymbal_sensitivity.set(c.cymbal_sensitivity * 100.0)
        if c.groove_triple_max_bpm is not None: self.groove_triple_max_bpm.set(c.groove_triple_max_bpm)
        if c.groove_triple_max_hits is not None: self.groove_triple_max_hits.set(c.groove_triple_max_hits)
        if c.groove_triple_ramp is not None: self.groove_triple_ramp.set(c.groove_triple_ramp * 100.0)
        if c.groove_triple_style is not None:
            self.groove_triple_style.set(self._triple_style_labels.get(c.groove_triple_style, "Single Accents (Pockets)"))
        for d, den in c.fill_roll_density_by_course.items():
            if d in self.fill_roll_densities: self.fill_roll_densities[d].set(den * 100.0)
        for d, cap in c.fill_rolls_by_course.items():
            if d not in c.fill_roll_density_by_course and d in self.fill_roll_densities:
                self.fill_roll_densities[d].set(min(100.0, cap * 15.0))
        if c.scene_preset is not None and hasattr(self, "scene_preset"): self.scene_preset.set(c.scene_preset or "(Auto / None)")
        if c.kusudama_density is not None: self.kusudama_density.set(c.kusudama_density * 100.0)
        for d, den in c.groove_triple_density_by_course.items():
            if d in self.groove_triple_densities: self.groove_triple_densities[d].set(den * 100.0)
        for d, den in c.groove_double_density_by_course.items():
            if d in self.groove_double_densities: self.groove_double_densities[d].set(den * 100.0)
        for d, comp in c.groove_triple_complexity_by_course.items():
            if d in self.groove_triple_complexities: self.groove_triple_complexities[d].set(comp * 100.0)
        if c.default_blend_style is not None:
            self.default_blend_style.set(self._blend_mode_labels.get(c.default_blend_style, "Simultaneous (Layered)"))
        else:
            self.default_blend_style.set(self._blend_mode_labels["simultaneous"])
        if c.default_phrasing_lead is not None:
            self.default_phrasing_lead.set(self._lead_source_labels.get(c.default_phrasing_lead, "Auto"))
        else:
            self.default_phrasing_lead.set(self._lead_source_labels["auto"])
        if c.selective_phrase_parts is not None:
            self.selective_phrase_parts.set(bool(c.selective_phrase_parts))
        source_labels = {
            "auto": "Automatic",
            "drums": "Drums",
            "hybrid": "Balanced",
            "drums_vocals": "Drums + Vocals",
            "vocals_guitar": "Vocals + Inst",
            "all_balanced": "All Balanced",
            "vocals": "Vocals",
            "guitar": "Guitar",
        }
        for d, rule in c.difficulty_overrides.items():
            if d in self.density_scales and rule.density_scale is not None:
                self.density_scales[d].set(rule.density_scale * 100.0)
            if d in self.phrase_variations and rule.phrase_variation is not None:
                self.phrase_variations[d].set(rule.phrase_variation * 100.0)
            if d in self.source_modes and rule.follow_mode is not None:
                self.source_modes[d].set(source_labels.get(rule.follow_mode, "Automatic"))
            if d in self.source_policies:
                self.source_policies[d].set(rule.source_policy or "strict")
        self.metadata_status.set(f"Loaded slider profile '{name}'.")

    def _delete_slider_profile(self) -> None:
        name = self.selected_slider_profile.get().strip()
        if name in self.saved_profiles:
            del self.saved_profiles[name]
            save_wizard_preferences(self.cfg.root_dir, slider_profiles=self.saved_profiles)
            self.slider_profile_box.configure(values=sorted(self.saved_profiles.keys()))
            self.selected_slider_profile.set("")
    def _chart_control_settings(self) -> ChartControlSettings:
        source_modes = {
            "Automatic": "auto",
            "Drums": "drums",
            "Balanced": "hybrid",
            "Drums + Vocals": "drums_vocals",
            "Vocals + Inst": "vocals_guitar",
            "All Balanced": "all_balanced",
            "Vocals": "vocals",
            "Guitar": "guitar",
        }
        difficulty_overrides = {
            difficulty: DifficultyRuleOverride(
                follow_mode=source_modes[self.source_modes[difficulty].get()],
                source_policy=self.source_policies[difficulty].get(),
                density_scale=float(self.density_scales[difficulty].get()) / 100.0,
                phrase_variation=(
                    float(self.phrase_variations[difficulty].get()) / 100.0
                    if difficulty in self.phrase_variations
                    else 0.0
                ),
            )
            for difficulty in ("easy", "normal", "hard", "oni")
        }
        return ChartControlSettings(
            target_highway_speed=float(self.highway_speed.get()),
            big_note_threshold=float(self.big_note_threshold.get()),
            quiet_guitar_rms_threshold=float(self.quiet_guitar_threshold.get()),
            quiet_guitar_behavior=(
                "downbeat"
                if self.quiet_guitar_behavior.get() == "One downbeat"
                else "empty"
            ),
            fill_roll_density_by_course=(
                {
                    difficulty: float(self.fill_roll_densities[difficulty].get()) / 100.0
                    for difficulty in ("easy", "normal", "hard", "oni")
                }
                if hasattr(self, "fill_roll_densities")
                else {}
            ),
            fill_rolls_by_course=(
                {
                    difficulty: round(self.fill_roll_caps[difficulty].get())
                    for difficulty in ("easy", "normal", "hard", "oni")
                }
                if (not hasattr(self, "fill_roll_densities") and hasattr(self, "fill_roll_caps"))
                else {}
            ),
            groove_triple_density_by_course=(
                {
                    difficulty: float(self.groove_triple_densities[difficulty].get()) / 100.0
                    for difficulty in ("easy", "normal", "hard", "oni")
                }
                if hasattr(self, "groove_triple_densities")
                else {}
            ),
            groove_double_density_by_course=(
                {
                    difficulty: float(self.groove_double_densities[difficulty].get()) / 100.0
                    for difficulty in ("easy", "normal", "hard", "oni")
                }
                if hasattr(self, "groove_double_densities")
                else {}
            ),
            kusudama_density=(
                float(self.kusudama_density.get()) / 100.0
                if hasattr(self, "kusudama_density")
                else None
            ),
            scene_preset=(
                ("" if self.scene_preset.get().strip().lower() in ("", "none", "auto", "(auto / none)") else self.scene_preset.get().strip())
                if hasattr(self, "scene_preset")
                else None
            ),
            groove_triple_complexity_by_course=(
                {
                    difficulty: float(self.groove_triple_complexities[difficulty].get()) / 100.0
                    for difficulty in ("normal", "hard", "oni")
                }
                if hasattr(self, "groove_triple_complexities")
                else {}
            ),
            groove_triple_ramp=(
                float(self.groove_triple_ramp.get()) / 100.0
                if hasattr(self, "groove_triple_ramp")
                else None
            ),
            groove_triple_style=(
                self._triple_label_to_style.get(self.groove_triple_style.get(), "pockets")
                if hasattr(self, "groove_triple_style")
                else "pockets"
            ),
            groove_triple_max_hits=(
                round(self.groove_triple_max_hits.get())
                if hasattr(self, "groove_triple_max_hits")
                else 6
            ),
            groove_triple_max_bpm=(
                float(self.groove_triple_max_bpm.get())
                if hasattr(self, "groove_triple_max_bpm")
                else None
            ),
            section_phrase_variety=(
                float(self.section_phrase_variety.get()) / 100.0
                if hasattr(self, "section_phrase_variety")
                else 0.35
            ),
            auto_section_on_build=(
                bool(self.auto_section_on_build.get())
                if hasattr(self, "auto_section_on_build")
                else True
            ),
            enable_big_notes=(bool(self.enable_big_notes.get()) if hasattr(self, "enable_big_notes") else True),
            fold_blasts_to_rolls=(bool(self.fold_blasts_to_rolls.get()) if hasattr(self, "fold_blasts_to_rolls") else False),
            ride_cymbal_mode=(
                self._ride_label_to_mode.get(self.ride_cymbal_mode.get(), "accents_and_solo")
                if hasattr(self, "ride_cymbal_mode")
                else "accents_and_solo"
            ),
            vocal_min_strength=(float(self.vocal_min_strength.get()) if hasattr(self, "vocal_min_strength") else 0.36),
            guitar_min_strength=(float(self.guitar_min_strength.get()) if hasattr(self, "guitar_min_strength") else 0.58),
            cymbal_sensitivity=(float(self.cymbal_sensitivity.get()) / 100.0 if hasattr(self, "cymbal_sensitivity") else 1.0),
            default_blend_style=(
                None
                if self._blend_label_to_mode.get(self.default_blend_style.get(), "simultaneous") == "simultaneous"
                else self._blend_label_to_mode.get(self.default_blend_style.get(), "simultaneous")
            ) if hasattr(self, "default_blend_style") else None,
            default_phrasing_lead=(
                None
                if self._lead_label_to_mode.get(self.default_phrasing_lead.get(), "auto") == "auto"
                else self._lead_label_to_mode.get(self.default_phrasing_lead.get(), "auto")
            ) if hasattr(self, "default_phrasing_lead") else None,
            selective_phrase_parts=bool(self.selective_phrase_parts.get()) if hasattr(self, "selective_phrase_parts") else None,
            difficulty_overrides=difficulty_overrides,
        )

    def _start_build(self) -> None:
        if self._build_running:
            return
        audio = Path(self.audio_path.get().strip()) if self.audio_path.get().strip() else None
        midi_text = self.midi_path.get().strip()
        midi = Path(midi_text) if midi_text else None
        if audio is None or not audio.is_file():
            messagebox.showerror("Audio required", "Choose an existing MP3, OGG, WAV, or FLAC file.")
            return
        if midi is not None and (not midi.is_file() or midi.suffix.lower() not in (".mid", ".midi")):
            messagebox.showerror("MIDI not found", "Choose an existing .mid or .midi file, or clear that field.")
            return
        gp_text = self.gp_path.get().strip()
        gp_file = Path(gp_text) if gp_text else None
        if gp_file is not None and (not gp_file.is_file() or gp_file.suffix.lower() not in (".gp", ".gpx", ".gp5", ".gp4", ".gp3")):
            messagebox.showerror("Guitar Pro file not found", "Choose an existing .gp/.gpx/.gp5 file, or clear that field.")
            return
        if not self.title.get().strip() or not self.artist.get().strip():
            messagebox.showerror("Song details required", "Confirm both the song title and artist.")
            return
        if not self.songs_directory.get().strip():
            messagebox.showerror("Songs folder required", "Choose the OpenTaiko / YataiDON Songs folder.")
            return
        try:
            songs_dir = normalize_songs_directory(Path(self.songs_directory.get()))
        except (FileNotFoundError, ValueError) as exc:
            messagebox.showerror("Songs folder not found", str(exc))
            return
        self.songs_directory.set(str(songs_dir))

        try:
            selection = self._choose_song_id()
        except ValueError as exc:
            messagebox.showerror("Invalid song details", str(exc))
            return
        if selection is None:
            return
        song_id, replace_existing, use_version_tag = selection
        mismatch = self._check_audio_midi_mismatch()
        if mismatch is not None:
            a_dur, m_dur, diff_s = mismatch
            if not messagebox.askyesno(
                "Possible song version mismatch",
                f"Audio duration is {int(a_dur // 60)}:{int(a_dur % 60):02d}, while MIDI duration is {int(m_dur // 60)}:{int(m_dur % 60):02d} ({diff_s:.0f}s difference).\n\n"
                "They may be different cuts (e.g. Radio Edit vs Album Version), which can prevent alignment from locking.\n\n"
                "Continue building anyway?",
            ):
                return
        custom_tag = self.title_append_text.get().strip() if hasattr(self, "title_append_text") else ""
        if use_version_tag and not custom_tag:
            custom_tag = f"v{self._detect_next_version(make_song_id(self.artist.get(), self.title.get()))}"
            if hasattr(self, "title_append_text"):
                self.title_append_text.set(custom_tag)
        title = self.format_chart_title(self.title.get(), use_version_tag, custom_suffix=custom_tag if use_version_tag else "")
        m_ver = re.match(r"^v(\d+)$", custom_tag, re.IGNORECASE)
        version_num = int(m_ver.group(1)) if m_ver else self._detect_next_version(make_song_id(self.artist.get(), self.title.get()))
        artist = self.artist.get().strip()
        preset = _DEFAULT_PRESET
        metadata_source = self.metadata_source
        chart_controls = self._chart_control_settings()
        use_demucs = bool(self.use_demucs_stems.get())
        ingest_mode = self._ingest_label_to_mode.get(self.ingest_mode_label.get(), "cpu_hpss")
        demucs_model = self.demucs_model.get() or "htdemucs"
        try:
            save_wizard_preferences(
                self.cfg.root_dir,
                str(songs_dir),
                chart_controls=chart_controls.model_dump(exclude_none=True),
                use_demucs_stems=use_demucs,
                append_version_tag=use_version_tag,
                title_append_text=custom_tag,
                ingest_mode=ingest_mode,
                demucs_model=demucs_model,
            )
        except (OSError, ValueError) as exc:
            messagebox.showerror("Could not save setting", str(exc))
            return

        self._build_running = True
        self.build_button.configure(state="disabled")
        self.lookup_button.configure(state="disabled")
        self.progress.start(12)
        self._append_log(f"Starting {artist} - {title} with custom chart settings")
        threading.Thread(
            target=self._build_worker,
            args=(
                song_id,
                audio,
                midi,
                title,
                artist,
                preset,
                metadata_source,
                songs_dir,
                replace_existing,
                chart_controls,
                use_demucs,
                ingest_mode,
                demucs_model,
                gp_file,
                version_num,
            ),
            daemon=True,
        ).start()

    def _build_worker(
        self,
        song_id: str,
        audio_source: Path,
        midi_source: Path | None,
        title: str,
        artist: str,
        preset: str,
        metadata_source: str,
        songs_dir: Path,
        replace_existing: bool,
        chart_controls: ChartControlSettings | None = None,
        use_demucs: bool = False,
        ingest_mode: str = "cpu_hpss",
        demucs_model: str = "htdemucs",
        gp_source: Path | None = None,
        version_num: int | None = None,
    ) -> None:
        song_dir = self.cfg.song_dir(song_id)
        had_workspace = song_dir.exists()
        backup_path: Path | None = None
        failed_path: Path | None = None
        simulator_backups: list[tuple[Path, Path]] = []
        try:
            if replace_existing and song_dir.exists():
                backup_root = song_dir.parent / "_backups"
                backup_root.mkdir(parents=True, exist_ok=True)
                backup_path = backup_root / f"{song_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
                shutil.move(str(song_dir), str(backup_path))
                self.events.put(("log", f"Existing workspace folder backed up to {backup_path}"))

            from taikolab.exporters.tja_writer import resolve_opentaiko_box_dir
            _box_root = resolve_opentaiko_box_dir(str(songs_dir))
            _sim_candidates = [d for d in (_box_root / song_id if _box_root else None, songs_dir / song_id) if d and d.is_dir()]
            existing_simulator_dir = _sim_candidates[0] if _sim_candidates else (songs_dir / song_id)
            if replace_existing and existing_simulator_dir.is_dir():
                conflicts = [
                    existing_simulator_dir / f"{song_id}.tja",
                    existing_simulator_dir / f"audio{audio_source.suffix.lower()}",
                    existing_simulator_dir / "audio_clean.wav",
                ]
                conflicts = [path for path in conflicts if path.is_file()]
                if conflicts:
                    backup_root = songs_dir.parent / "_TaikoLabBackups" / song_id
                    backup_dir = backup_root / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                    backup_dir.mkdir(parents=True, exist_ok=True)
                    for conflict in conflicts:
                        backup = backup_dir / conflict.name
                        shutil.copy2(conflict, backup)
                        simulator_backups.append((conflict, backup))
                    self.events.put(("log", f"Existing simulator files backed up to {backup_dir}"))

            staged_audio, staged_midi = stage_song_inputs(song_dir, audio_source, midi_source, gp_source=gp_source)
            if chart_controls is not None:
                overrides = SongOverrides(
                    song_id=song_id,
                    title=title,
                    artist=artist,
                    preset=preset,
                    **chart_controls.model_dump(exclude_none=True),
                )
                (song_dir / "overrides.json").write_text(
                    overrides.model_dump_json(indent=2),
                    encoding="utf-8",
                )
            write_build_manifest(
                song_dir,
                song_id=song_id,
                artist=artist,
                title=title,
                preset=preset,
                audio_source=audio_source,
                midi_source=midi_source,
                gp_source=gp_source,
                metadata_source=metadata_source,
                version_num=version_num,
                status="building",
            )

            command = [
                sys.executable,
                "-u",
                "-m",
                "taikolab.cli",
                "import-tab" if staged_midi else "build",
                "--song",
                song_id,
                "--title",
                title,
                "--artist",
                artist,
                "--preset",
                preset,
            ]
            if staged_midi:
                command.extend(("--tab", str(staged_midi), "--ingest-mode", ingest_mode, "--demucs-model", demucs_model))
                from taikolab.song_setup import find_staged_gp_input
                staged_gp = find_staged_gp_input(song_dir)
                if staged_gp:
                    command.extend(("--gp", str(staged_gp)))
                if use_demucs or ingest_mode == "gpu_full":
                    command.append("--use-stems")
            else:
                command.extend(("--demucs-model", demucs_model, "--force"))
            self.events.put(("log", f"Staged audio: {staged_audio.name}"))
            self.events.put(("log", f"Staged MIDI: {staged_midi.name}" if staged_midi else "No MIDI selected; using local audio analysis."))
            self.events.put(("log", "Running TaikoLab build. No audio or MIDI is uploaded."))

            env = dict(os.environ)
            env["PYTHONUTF8"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            process = subprocess.Popen(
                command,
                cwd=self.cfg.root_dir,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
            if process.stdout is None:
                raise RuntimeError("Could not open the build process output stream.")
            for line in process.stdout:
                self.events.put(("log", line.rstrip()))
            return_code = process.wait()
            if return_code != 0:
                raise RuntimeError(f"TaikoLab build failed with exit code {return_code}.")

            write_build_manifest(
                song_dir,
                song_id=song_id,
                artist=artist,
                title=title,
                preset=preset,
                audio_source=audio_source,
                midi_source=midi_source,
                gp_source=gp_source,
                metadata_source=metadata_source,
                version_num=version_num,
                status="complete",
            )
            self.events.put(("complete", song_dir))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            recovery_errors: list[str] = []
            if backup_path and backup_path.exists():
                try:
                    if song_dir.exists():
                        failed_root = song_dir.parent / "_failed_builds"
                        failed_root.mkdir(parents=True, exist_ok=True)
                        failed_path = failed_root / f"{song_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
                        shutil.move(str(song_dir), str(failed_path))
                    shutil.move(str(backup_path), str(song_dir))
                except (OSError, shutil.Error) as recovery_exc:
                    recovery_errors.append(f"Could not restore the previous workspace folder: {recovery_exc}")
            for original, backup in simulator_backups:
                if backup.exists():
                    try:
                        shutil.copy2(backup, original)
                    except OSError as recovery_exc:
                        recovery_errors.append(f"Could not restore {original.name}: {recovery_exc}")
            failure_dir = failed_path if failed_path else (song_dir if not had_workspace else None)
            if failure_dir is not None and failure_dir.exists():
                try:
                    write_build_manifest(
                        failure_dir,
                        song_id=song_id,
                        artist=artist,
                        title=title,
                        preset=preset,
                        audio_source=audio_source,
                        midi_source=midi_source,
                        metadata_source=metadata_source,
                        status="failed",
                        error=str(exc),
                    )
                except OSError as manifest_exc:
                    recovery_errors.append(f"Could not write the failure manifest: {manifest_exc}")
            error_message = str(exc)
            if recovery_errors:
                error_message += "\nRecovery warning(s): " + "; ".join(recovery_errors)
            self.events.put(("build_error", error_message))
            if failed_path and failed_path.exists():
                self.events.put(("log", f"Failed build files preserved at {failed_path}"))

    def _drain_events(self) -> None:
        while True:
            try:
                event, value = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "log":
                self._append_log(str(value))
            elif event == "metadata":
                self.suggestions = value if isinstance(value, list) else []
                self.suggestion_box.configure(values=[item.display_text for item in self.suggestions])
                self.lookup_button.configure(state="normal")
                if self.suggestions:
                    self.suggestion_box.current(0)
                    self._select_suggestion(None)
                    self.metadata_status.set(
                        f"Found {len(self.suggestions)} Audiometa result(s). Confirm the selected match."
                    )
                else:
                    self.metadata_status.set("Audiometa found no track matches. Enter the details manually.")
            elif event == "metadata_error":
                self.lookup_button.configure(state="normal")
                self.metadata_status.set(str(value))
            elif event == "complete":
                self._finish_build()
                song_dir = Path(value)
                self.last_built_song_id = song_dir.name
                self.editor_button.configure(state="normal")
                if messagebox.askyesno(
                    "Chart ready",
                    f"Chart built and exported successfully.\n\nSong folder:\n{song_dir}\n\nOpen the Manual Chart Editor now?",
                ):
                    self._open_last_editor()
            elif event == "build_error":
                self._finish_build()
                messagebox.showerror(
                    "Build failed",
                    f"{value}\n\nSee the build log above. Existing files were restored when possible, "
                    "and partial output was retained separately.",
                )
        self.root.after(100, self._drain_events)

    def _append_log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _finish_build(self) -> None:
        self._build_running = False
        self.progress.stop()
        self.build_button.configure(state="normal")
        self.lookup_button.configure(state="normal")

    def _open_last_editor(self) -> None:
        self._show_editor(self.last_built_song_id or "")

    def _show_editor(self, song_id: str) -> None:
        if self.editor_view is not None:
            if self.editor_webview is None or self.editor_server.url is None:
                raise RuntimeError("The existing chart editor view is not connected to its local server.")
            self.editor_webview.navigate(f"{self.editor_server.url}/?song={quote(song_id)}")
            if self.editor_title_label is not None:
                self.editor_title_label.configure(
                    text=f"Manual Chart Editor — {song_id}" if song_id else "Manual Chart Editor"
                )
            self.editor_view.lift()
            return

        if sys.platform != "win32":
            messagebox.showerror(
                "Embedded editor unavailable",
                "The embedded editor currently requires Windows and the Microsoft Edge WebView2 Runtime.",
            )
            return

        try:
            from tkwebview import TkWebview
            from tkwebview.core import webview_exception

            base_url = self.editor_server.start()
        except (ImportError, OSError, RuntimeError, TimeoutError) as exc:
            messagebox.showerror("Could not open Manual Editor", str(exc))
            return

        self.main_container.pack_forget()
        scale = self._active_scale_spec()
        sw = max(1000, self.root.winfo_screenwidth())
        sh = max(640, self.root.winfo_screenheight())
        ed_w = min(int(scale["ed_w"]), max(960, sw - 40))
        ed_h = min(int(scale["ed_h"]), max(620, sh - 80))
        self.root.minsize(min(1000, ed_w), min(620, ed_h))
        self.root.geometry(f"{ed_w}x{ed_h}")
        self.editor_view = ttk.Frame(self.root)
        self.editor_view.pack(fill="both", expand=True)
        toolbar = ttk.Frame(self.editor_view, padding=(10, 6))
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Back to Builder", command=self._leave_editor).pack(side="left")
        ttk.Button(toolbar, text="Open Existing TJA…", command=self._open_existing_tja).pack(
            side="left", padx=(8, 0)
        )
        self.editor_title_label = ttk.Label(
            toolbar,
            text=f"Manual Chart Editor — {song_id}" if song_id else "Manual Chart Editor",
            style="Section.TLabel",
        )
        self.editor_title_label.pack(side="left", padx=12)
        try:
            self.editor_webview = TkWebview(self.editor_view)
            self.editor_webview.pack(fill="both", expand=True)
            self.editor_webview.navigate(f"{base_url}/?song={quote(song_id)}")
        except webview_exception as exc:
            if self.editor_webview is not None:
                self.editor_webview.destroy_webview()
                self.editor_webview = None
            self.editor_view.destroy()
            self.editor_view = None
            self.editor_title_label = None
            self.main_container.pack(fill="both", expand=True)
            self.root.minsize(580, 480)
            self._apply_theme_and_scale(resize_window=True)
            messagebox.showerror(
                "Could not open Manual Editor",
                f"{exc}\n\nConfirm that the Microsoft Edge WebView2 Runtime is installed.",
            )
            return

    def _open_existing_tja(self) -> None:
        selected = filedialog.askopenfilename(
            title="Open an existing Taiko chart",
            filetypes=[("Taiko chart files", "*.tja")],
        )
        if not selected or self.editor_webview is None:
            return
        path = Path(selected)
        try:
            import_id = self.editor_server.open_tja(path)
        except (OSError, RuntimeError, ValueError) as exc:
            messagebox.showerror("Could not open chart", str(exc))
            return
        if self.editor_server.url is None:
            messagebox.showerror("Could not open chart", "The local editor server is not running.")
            return
        has_audio = getattr(self.editor_server, "last_import_has_audio", True)
        wave_matched = getattr(self.editor_server, "last_import_wave_matched", has_audio)
        candidates = list(getattr(self.editor_server, "last_import_candidates", []) or [])

        if not wave_matched:
            chosen_audio: Path | None = None
            if candidates:
                cand = candidates[0]
                if messagebox.askyesno(
                    "Use audio found in folder?",
                    f"Found audio file '{cand.name}' in the same folder as {path.name}.\n\n"
                    "Use this track with the chart? (Choose No to browse for another file.)",
                ):
                    chosen_audio = cand
            if chosen_audio is None:
                if candidates or messagebox.askyesno(
                    "Attach audio to TJA",
                    f"No matching audio file was attached to {path.name}.\n\nBrowse for the corresponding audio file (.mp3/.ogg/.wav/.flac)?",
                ):
                    audio_sel = filedialog.askopenfilename(
                        title="Choose audio file for this TJA chart",
                        initialdir=str(path.parent),
                        filetypes=[("Supported audio", "*.ogg *.wav *.mp3 *.flac"), ("All files", "*.*")],
                    )
                    if audio_sel:
                        chosen_audio = Path(audio_sel)
            if chosen_audio is not None and (not has_audio or str(chosen_audio) != str(getattr(self.editor_server, "last_import_audio_path", ""))):
                try:
                    self.editor_server.attach_tja_audio(import_id, chosen_audio)
                except Exception as exc:
                    messagebox.showerror("Could not attach audio", str(exc))
        if self.editor_title_label is not None:
            self.editor_title_label.configure(text=f"Manual Chart Editor — {path.stem}")
        self.editor_webview.navigate(
            f"{self.editor_server.url}/?import_id={quote(import_id)}"
        )

    def _leave_editor(self) -> None:
        if self.editor_webview is not None:
            self.editor_webview.destroy_webview()
            self.editor_webview = None
        if self.editor_view is not None:
            self.editor_view.destroy()
            self.editor_view = None
            self.editor_title_label = None
        self.root.minsize(580, 480)
        self._apply_theme_and_scale(resize_window=True)
        self.main_container.pack(fill="both", expand=True)

    def _focus_editor_control(self, event: tk.Event) -> None:
        if self.editor_view is None:
            return
        try:
            event.widget.focus_force()
        except tk.TclError:
            pass

    def _close_app(self) -> None:
        try:
            if self.editor_webview is not None:
                self.editor_webview.destroy_webview()
                self.editor_webview = None
            self.editor_server.stop()
        except (OSError, RuntimeError) as exc:
            messagebox.showerror("Could not close cleanly", str(exc))
            return
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    TaikoWizard(root)
    root.mainloop()


if __name__ == "__main__":
    main()
