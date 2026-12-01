# TaikoLab

**TaikoLab** is a 100% local, automatic and manual `.tja` chart authoring pipeline designed specifically for real drumsticks on physical Hori Taiko USB controllers. It takes audio (MP3, WAV, FLAC, OGG), optional MIDI (`.mid`), and optional Guitar Pro (`.gp`, `.gpx`, `.gp5`) tabs, aligns them with microsecond accuracy to live human recordings, generates authentic 4-course Taiko charts (Easy, Normal, Hard, Oni), and exports them directly into **OpenTaiko / YataiDON**.

---

## Key Features

### 1. Advanced Ingest & Microsecond Audio Alignment
- **Hybrid Drum Transcription:** Combines `ADTOF-pytorch` with a 3-band transient detection DSP filter (kick, snare, tom, crash) to catch fast double-kicks and overlapping notes accurately.
- **SyncToolbox DTW & Continuous Gaussian Drum Clock:** Aligns MIDI charts to audio via Chroma + Onset Dynamic Time Warping (DTW), regularized by a 9-point Gaussian kernel clock that locks hit markers to within $\pm 35\text{ms}$ with zero jagged BPM spikes.
- **Stem Discovery & GPU Safety:** Automatically discovers FL Studio or Demucs stems. Includes a Pascal GPU safety guard (`sm_61` / GTX 1080) to prevent CUDA driver TDR crashes by defaulting safely to 0 VRAM CPU HPSS while supporting full CUDA acceleration on modern RTX cards (RTX 3050+).

### 2. Intelligent Phrasing & Call-and-Response Blending
- **4 Blend Styles:** Go beyond dense walls of notes with *Simultaneous (Layered)*, *Alternating 2-Bar*, *Alternating 4-Bar*, and *Adaptive (Phrase-Aware)* modes.
- **Configurable Lead Sources & Selective Parts:** Choose whether Vocals, Drums, or Instruments lead each section, with a *Selective Parts* option to keep choruses dense while alternating verses and breaks.
- **Natural Breathing Room & Guardrails:** Protected vocal rests ensure rhythmic silence is respected, while the strict *no-dead-bars fallback* rule automatically fills silent vocal bars with rhythm notes.
- **Structured Full-Measure Punk Phrases:** Replaces repetitive gallop blocks with cohesive, multi-measure Taiko solo phrases anchored strictly on Beat 1.

### 3. Director’s Console & Real-Time Canvas Editor
- **Multi-Step Undo / Redo:** Robust full-state history snapshot engine (5–100 steps) supporting note edits, rolls, barlines, sections, and sliders with cross-difficulty auto-switching and pre-drag capture.
- **Section Customizer Matrix:** A Director's modal allowing live batch-editing of rhythm focus, relative speed (`0.25x–3.00x`), density %, triple density, and color inversion across any subset of courses.
- **Top Menu Bar & UI Scaling:** Compact desktop-style menu bar (`File`, `Edit`, `View`, `Settings`) paired with responsive UI scaling (`100%`, `80%`, `60%`) and 4 dark palettes (*Midnight Blue*, *Obsidian Slate*, *Crimson Arcade*, *Emerald Studio*).
- **External Community `.tja` Support:** Open and edit external `.tja` charts (numeric courses `0..4`, multi-line measures, code 7/9 balloons/rolls, inline comments) with automatic folder audio detection and prompt.

---

## Getting Started & Installation

### Quick Launcher / Fresh PC Installation
1. Clone or extract the repository.
2. Double-click **`START_TAIKOLAB.bat`**. 
   - This bootstrap script automatically installs isolated local Python 3.12 via `uv`, creates a managed virtual environment (`.venv`), installs PyTorch CUDA 12.6 and all runtime dependencies, validates your GPU, and launches the application.

### Manual Launch
- **Desktop Wizard UI:** `run_app.bat` (or `python -m taikolab.ui.wizard`)
- **Director’s Console CLI:** `python -m taikolab.cli serve`
- **Test Suite:** `.\scripts\run_tests.ps1` (Validated: 160+ tests passing)

---

## Repository Structure

```text
TaikoLab/
|-- START_TAIKOLAB.bat         Double-click bootstrap installer & launcher
|-- run_app.bat                Launch Desktop Wizard
|-- pyproject.toml             Core, audio, ml, ui, desktop, and tab dependencies
|-- configs/                   Global settings, Hori profiles, presets, & wizard preferences
|-- deployment/                GPU constraints & environment diagnostic scripts
|-- scripts/                   Setup, test execution, and launcher scripts
|-- src/taikolab/
|   |-- arranger/              Quantization, section builder, mappers, difficulty & hori filters
|   |-- exporters/             TJA serialization, scroll normalization, and simulator export
|   |-- ingest/                Audio ingest, beat tracker, stem loader, tab sync, and GP parser
|   |-- ui/                    Tkinter Wizard, FastAPI server, TJA editor, and Canvas static assets
|   |-- config.py              Settings and preference persistence
|   |-- schemas.py             Strict Pydantic data contracts
|   `-- song_setup.py          Filesystem song staging and build manifests
|-- tests/                     Comprehensive pytest regression test suite
`-- workspace/                 Working directory per song (audio, analysis.json, overrides.json)
```

---

## License & Contributing

TaikoLab is built for personal and open-source Taiko rhythm game authoring. Pull requests and bug reports are welcome via GitHub!