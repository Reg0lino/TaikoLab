# TaikoLab — Comprehensive Engineering Handover & System Architecture

**Last Updated:** December 2026  
**Active Release Baseline:** `v0.1.0` (`e336350`) / Local Branch: `feat/gaming-pc-deployment` (`4644eeb`+)  
**Target Platform:** Windows 10/11 x64 (Validated on NVIDIA GTX 1080 8GB Pascal & RTX 3050 Laptop 4GB)  
**Runtime:** Python 3.12 (managed via project-local `uv` / `.venv`), PyTorch 2.10.0+cu126, Microsoft Edge WebView2  
**Test Suite Status:** **217+ passing tests, 0 failures** (`.\scripts\run_tests.ps1`)  
**Primary Output:** Authentically formatted, microsecond-aligned `.tja` charts for **OpenTaiko / YataiDON** tailored for physical Hori drumsticks.

---

## 1. High-Level Architecture & Lifecycle

TaikoLab transforms raw audio and tablature into commercial-arcade-quality Taiko charts via 4 connected stages:

```text
[Audio (.wav/.mp3/.flac) + MIDI / GP Tab]
                 │
                 ▼  Stage 1: Audio Ingest & Microsecond Alignment (src/taikolab/ingest/)
          analysis.json (Beats, Onsets, DrumHits, 5ms Percussive Flux, GP Hints)
                 │
                 ▼  Stage 2: Quantization, Phrasing & Ergonomics (src/taikolab/arranger/)
          TaikoChart IR (Measures, Notes, Barlines, Rolls, Gimmicks, Sections)
                 │
                 ▼  Stage 3: Auto Builder & Customization Console (src/taikolab/ui/)
          FastAPI + Microsoft Edge WebView2 (Dual Web UI, Live Canvas, Real-time overrides.json)
                 │
                 ▼  Stage 4: Lossless TJA Export & Staging (src/taikolab/exporters/)
          .tja Chart + audio_clean.wav ──► Staged to YataiDON/OpenTaiko "00 _TaikoLab AutoCharts/"
```

---

## 2. Core Modules & Technical Mechanisms

### A. Stage 1: Audio Ingest & Microsecond Alignment (`src/taikolab/ingest/`)
* **`tab_sync.py`:**
  * **Joint `(Rate, Lag)` Pre-Lock (`_find_global_rate_and_offset`):** Scans a 2D grid (`rate: 0.92x–1.08x`, `lag: ±45s`) upfront to match live recordings playing faster/slower than tab BPM before DTW.
  * **5ms Two-Band Percussive Flux:** Computes a 200 Hz onset envelope from `drums.wav` or CPU HPSS split into Sub-Bass Kick (35–145 Hz) and Mid-Band Snare/Crash (200–4500 Hz).
  * **Rolling Viterbi DP Bar Tracker (`_solve_bars_rolling_dp`):** Solves continuous barlines $t_0 < t_1 < \dots < t_N$ against percussive flux with a rate-continuity penalty. Tracks natural live tempo breathing without 133–202 BPM rubber-banding.
  * **Multi-Pass `< 75%` Broken-Island Rescue:** Partitions songs into healthy ($\ge 70\%$) and broken ($< 60\%$) spans. Re-solves broken spans using `Beat This!` neural beat anchors, Harmonic HPSS priors, and wide-rate DP searches (`0.48x–2.06x`) with a capped Huber transition penalty.
  * **Auto-Sync Between Pins:** Re-solves barlines strictly constrained between two pinned markers against 5ms flux transients.
* **`drum_transcriber.py` & `drum_dsp.py`:** Hybrid ADTOF-pytorch transcription combined with a 3-band transient filter and leading-edge snapping (`snap_drum_hits_to_leading_edge`).
* **`stem_loader.py`:** Pascal GPU safety guard (`sm_61` / GTX 1080) automatically selects safe 0 MB VRAM CPU HPSS to prevent CUDA driver TDR timeouts while supporting CUDA Demucs on modern cards.

### B. Stage 2: Quantization, Phrasing & Ergonomics (`src/taikolab/arranger/`)
* **`quantizer.py`:**
  * **Grid Selection & Triplet Auto-Detection:** Evaluates note timing against binary (`16/32`) and ternary (`24/48`) grids. Automatically upgrades shuffle/triplet feel bars (e.g., System of a Down) to 24 slots (or 48 slots for mixed 16ths/triplets).
  * **Score & Meter Integrity:** Always trusts score/section time signatures (never guesses random meters).
* **`groove_triples.py`:**
  * **Strict 0% Triple Shutoff:** Guarantees that when Triples = `0%`, zero artificial triples (`DDD` / `KKK`) are injected across `4/4`, `3/4` (*Silver and Cold*), `6/8`, or compound bars, even if Doubles > `0%`.
  * **Don-Heavy Pocket Weighting:** Prioritizes downbeat/mid-bar triple Dons (`ddd__k__d_d__k__` and `d__k_ddd_d_d_k__` surf/punk pockets) over upbeat triple Kas (`d__kkk__d_d__k__`).
  * **Decoupled Doubles:** Double frequency (0–100%) independently injects turnaround tags (`kk_kk_k_`, `dd_kk_d_`).
  * **Boundary Guard:** Strict isolation prevents neighboring sections from bleeding triples across section lines.
* **`hori_filter.py` & `mapper_drums.py`:**
  * **Hands-Over-Feet Rule:** In dense 16th streams ($\ge 4$ hits), hand voices (snare/tom) strictly override foot kicks on offbeats.
  * **Fill Rolls & Balloons:** Adaptive density scaling (0–100%) enforcing `_MIN_ROLL_SPACING_MEASURES = 4`.
  * **Shaking Ball / Kusudama (Code 9):** `kusudama_density` places Code 9 bursting balls on climax fills.
  * **Free Timing (Off-Grid Sections):** Skips metric beat-bonus biasing, ranking hits strictly by raw audio priority and Hori ergonomics (`min_gap_ms`).

### C. Stage 3: UI Architecture (Migrated Away from Tkinter)
The application has completely moved away from Tkinter dialogs to an integrated Web UI served by FastAPI (`server.py`) and hosted in a native Windows WebView2 shell (`desktop.py`):

1. **Page 1: Auto Chart Builder (`wizard.html` + `wizard.js`):**
   * Default root route (`http://localhost:8000/` or native window).
   * **Left Panel (480px):** Paired 2-column input controls (Audio, MIDI, GP, GPU/HPSS Mode, Stem Model, Version Tag, Song Title, Artist, Audiometa, Scene Preset, Songs Folder, and Arcade Build CTA).
   * **Right Panel (Chart Controls Studio):** 4 clean categorized tabs with **all 35+ sliders/dropdowns** restored from the original Tkinter app:
     * *Tab 1: Phrasing & Sources* (Blend, Lead, Selective, 4 Course Follow modes, Phrase Variety + Reset).
     * *Tab 2: Density & Highway* (Highway Speed, Big Notes, Blasts, 4 Densities up to 250%, 2 Repeat Variations + Resets).
     * *Tab 3: Groove Triples, Doubles & Rolls* (All 4 courses for Triples, all 4 courses for Doubles, 3 Complexities, Rolls/Balloons, Kusudama, Max BPM, Ramp, Max Hits + Resets).
     * *Tab 4: Stem Thresholds & Intro* (Quiet Guitar, Quiet Intro, Vocal Min, Guitar Min, Cymbal Sens, Ride Mode + Resets).
   * **Bottom Panel:** Full-width live pipeline monitor with real-time streaming logs and Copy Log button.
   * **Session Persistence:** Remembers Title, Artist, File Paths, and Slider settings between visits.
2. **Page 2: Customization Console (`index.html` + `app.js`):**
   * Accessible via `/console` or `Open Customization Console →`.
   * **Header Banner:** Normalized height (~52px) with centered mascots (`header_left.png`, `header_right.png`) and calligraphy logo (`header_title.png`).
   * **Controls Toolbar:** Dedicated row directly above the playfield for Song, Stem Audio, Course, Star Rating, Scene, and Management buttons.
   * **Balanced 3-Column Section Inspector:** Eliminates row wrapping and black voids on 1080p displays (Col 1: Sources & Timing; Col 2: Pattern & Density; Col 3: Thresholds, Actions & Output).
   * **Speed-Aware Lane Canvas:** Renders notes, rolls, barlines, and ghost MIDI hits with continuous velocity integration (`Effective Speed = Target Highway Speed × Section Multiplier`).
   * **Universal Off-Grid Free Placement:**
     * `Off-Grid (Free)` toggle button (or `S`) activates 240 micro-slots per bar (~6–8ms resolution) across **any** time signature (`4/4`, `7/8`, `17/8`).
     * Measures in a Free Section automatically display `FREE (OFF-GRID)` and hide grid clutter.
3. **Theming & Typography:**
   * **Taiko Dark (Arcade Festival Night):** `#11141a` base, `#181d26` cards, `#F74828` Don vermilion, `#68C0C0` Kat cyan, `#ffd06b` gold accents.
   * **Taiko Light (Washi Festival Day):** `#f5f3ec` washi base, `#ffffff` cards, rich `#F74828` headers, `#1b9393` cyan accents.
   * **Two-Way Synchronization:** Topbar Theme and Zoom controls sync across both pages via `localStorage` and `/api/ui-preferences`.
   * **Dom Casual (`assets/font/DomCasualD*.ttf`):** Registered via `@font-face` and applied across all major titles, buttons, and section headers.

### D. Stage 4: TJA Serialization & Simulator Export (`src/taikolab/exporters/`)
* **`tja_writer.py`:**
  * **Mathcore & Slow-Pickup Safe (`_MIN_TJA_BPM = 20.5`, `_MAX_TJA_BPM = 495.0`):** Handles extreme meter changes and slow pickup bars (e.g., Dillinger Escape Plan *Milk Lizard* 1/8 bar at 10.7 BPM) by emitting clean `#DELAY` commands instead of clamping and drifting.
  * **Lossless Serializer:** Emits `#BPMCHANGE`, `#MEASURE`, `#SCROLL`, `#GOGOSTART`/`#GOGOEND`, `#BARLINEOFF`/`#BARLINEON`, `BALLOON:` hit lists (combining code 7 and 9 in chronological order), and friendly `SCENEPRESET:`.
* **`tja_editor.py` & `difficulty.py`:**
  * **960-Slot Safe Resampling:** When fractional off-grid edits on odd meters (`17/8` with 34 slots) would push `lcm` beyond `4096`, measures cleanly resample to 960 slots (~1ms precision) without throwing 422 errors.
  * Lossless round-trip preservation for imported community `.tja` charts.

---

## 3. Strict Development Rules & Gotchas for Future AIs

1. **Windows `torch` DLL Import Order:**  
   `import torch` **MUST** occur before importing `numpy`, `soundfile`, or `librosa` in entry points and test files to prevent `c10.dll` (WinError 1114) initialization crashes on Windows.
2. **Dataclass & Model Schema Parity:**  
   When adding any new field (like `free_timing: bool = False`), keep `SectionOverride`, `SectionDifficultyRule`, `MeasurePlan`, and `ChartMeasure` in sync across `schemas.py`, `section_builder.py`, `difficulty.py`, and `hori_filter.py`.
3. **Test Assertion Contracts in HTML/CSS:**  
   Existing tests assert specific strings in `styles.css` and `index.html`. Never delete:
   * CSS classes: `.menubar`, `.swatch-kusudama`, `.matrix-blend-cell`, `body[data-theme="obsidian"]`, `crimson`, `emerald`.
   * HTML elements: `menuFile`, `menuEdit`, `menuView`, `menuSettings`, `menuUndo`, `menuRedo`, `undoHistoryLimitInput`, `uiScaleSelect`, `uiThemeSelect`, `btnSnapLaneZoom100`, `lblActualSpeedHud`, `secBigNoteThresh`, `secMaxNps`, etc.
4. **All Tests Must Pass:**  
   Always verify with `.\scripts\run_tests.ps1` before finishing any task. Maintain $\ge 217$ passing tests with 0 failures.

---

## 4. Current State & Remaining Roadmap Items

### Completed in Recent Sessions:
* [x] Pipeline 500 error on build resolved.
* [x] Replaced Tkinter UI with native WebView2 Auto Chart Builder (`wizard.html`) and Customization Console (`index.html`).
* [x] Restored all 35+ Tkinter controls (Doubles, Triples, Densities, Fills, Complexities, Audio Thresholds) with individual Reset buttons.
* [x] Implemented 6 built-in descriptive slider profiles in `server.py` with optgroup rendering in both UIs.
* [x] Fixed `0%` triple bleed-through on `3/4` (*Silver and Cold*) and across section boundaries.
* [x] Re-weighted groove pockets to strongly favor triple Dons (`ddd`) and mid-bar surf/punk pockets.
* [x] Fixed *Milk Lizard* `tja_writer.py` 1.792s drift error via widened BPM range and `#DELAY` emission.
* [x] Implemented Universal Off-Grid / Free Placement (`240` micro-slots/bar) for both manual editing and per-section rebuilding (`free_timing: bool`).
* [x] Integrated `DomCasual` font family and normalized header banners across both UIs.
* [x] Added Title/Artist session persistence and expanded max density scale to **250%** for extreme mathcore (Converge).

### Next Pending Tasks (Pinned for Future Work):
1. **Bulk / Semi-Randomized TJA Scene Preset Script:**  
   Standalone CLI script to batch-write valid YataiDON `SCENEPRESET:` tags across existing `.tja` collections (supporting fixed batch mode, semi-randomized mode from verified scenes, dry-run preview, and overwrite/skip flags).
2. **Startup Auto-Update Checker:**  
   Lightweight startup check against a hosted release JSON endpoint (GitHub Releases) with an in-app download notification prompt.
