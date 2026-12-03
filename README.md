# TaikoLab

**TaikoLab** is a 100% local, automatic and manual `.tja` chart authoring pipeline designed specifically for real drumsticks on physical Hori Taiko USB controllers. It takes audio (MP3, WAV, FLAC, OGG), optional MIDI (`.mid`), and optional Guitar Pro (`.gp`, `.gpx`, `.gp5`) tabs, aligns them with microsecond accuracy to live human recordings, generates authentic 4-course Taiko charts (Easy, Normal, Hard, Oni), and exports them directly into **OpenTaiko / YataiDON**.

---

## Key Features

### 1. Advanced Ingest, Dual-Band Flux & Rolling Viterbi DP Alignment
- **Rolling Viterbi DP & 5ms 2-Band Percussive Flux:** Tracks live human tempo breathing, fast intro count-ins, and heavy metal breakdowns without bar-to-bar rubber-banding.
- **Multi-Pass `< 75%` Island Rescue Engine:** Automatically pinpoints desynced breakdown spans, pulls `Beat This!` neural beat anchors, and re-solves barlines with wide tempo ranges (`0.48x–2.06x`).
- **Harmonic-HPSS & Landmark Drop Snapping:** Leverages isolated harmonic guitar/bass chords during drumless sections and locks explosive chorus drops to prevent 1-bar-early phase errors.
- **Hybrid Drum Transcription & Pascal Safety Guard:** Blends `ADTOF-pytorch` with DSP waveform transient filters, leading-edge attack snapping, and safe CPU HPSS fallback for GTX 1080 / Pascal GPUs.

### 2. Rhythmic Phrasing, 6/8 Triplet Grids & Combinatorial Motifs
- **Downbeat-Anchored Triples & Decoupled Double Sliders:** Rhythmic phrases always begin on main beat subdivisions with $\le 1$ rest between hits. Triples and doubles are fully decoupled per course (`Easy`, `Normal`, `Hard`, `Oni`) and per section.
- **Automatic 6/8, 3/4 & 24/48-Slot Triplet Detection:** Detects shuffle/triplet feel under `4/4` headers and quantizes onto native `24`-slot triplet (or `48`-slot mixed) grids.
- **4 Phrasing Blend Styles:** Supports *Simultaneous (Layered)*, *Alternating 2-Bar*, *Alternating 4-Bar*, and *Adaptive (Phrase-Aware)* modes with natural vocal breathing room and silent-bar fallbacks.
- **Full Note Vocabulary (Including Shaking Ball / Kusudama Code 9):** Supports Don (`1`), Ka (`2`), Big Don (`3`), Big Ka (`4`), Drumrolls (`5`), Big Drumrolls (`6`), Balloons (`7`), and Shaking Balls (`9`).

### 3. Director’s Console, Visual Gimmicks & Real-Time Canvas Editor
- **Arcade Gimmicks & Highway FX:** Per-section `#SCROLL` multipliers (`0.10x` slow crawl to `5.00x` hyper-speed), `#GOGOSTART`/`#GOGOEND` fiery lanes, `#BARLINEOFF`/`#BARLINEON`, and an editable `SCENEPRESET:` dropdown with 35+ pre-populated YataiDON/OpenTaiko arcade skins (default `MARIO`).
- **GoPlayAlong-Style "Auto-Sync Between Pins":** Click 2 barlines in Grid (`G`) mode and auto-align all intermediate barlines to audio transients with one click.
- **Transport HUD & Zoom Snap:** Instant `100%` lane zoom snap button and real-time **Actual Highway Speed** readout (`Global Speed × Section Multiplier`).
- **Multi-Step Undo / Redo & Dark Themes:** 5–100 step history snapshots with cross-difficulty auto-switching, slider pre-drag capture, desktop menu bar (`File`, `Edit`, `View`, `Settings`), and 4 dark palettes (*Midnight Blue*, *Obsidian Slate*, *Crimson Arcade*, *Emerald Studio*).

---

## Getting Started & Installation

### Quick Launcher / Fresh PC Installation
1. Extract the deployment ZIP into a permanent folder on the gaming PC.
2. Double-click **`START_TAIKOLAB.bat`**.
   - This bootstrap installs Python 3.12 via `uv`, creates an isolated managed environment (`.venv`), installs the dependencies in `requirements.txt` (including PyTorch CUDA 12.6), checks the environment, and launches the application.

### Updating an Existing Deployment
- Close TaikoLab, then double-click **`UPDATE_TAIKOLAB.bat`**.
- The updater downloads the latest `feat/gaming-pc-deployment` branch, updates application files and dependencies, and preserves `.venv`, local settings, workspaces, imported MIDI, and deployment logs.
- The updater does not delete files removed from newer source versions. Keep regular backups of your `workspace` folder.

### Creating a Transfer ZIP
- Run `.\scripts\create_deployment_zip.ps1` from PowerShell to create a timestamped ZIP beside the repository.
- The ZIP contains the current source and deployment requirements, but excludes Git data, virtual environments, caches, personal media/workspaces, and local backups.
- Extract it on the other PC and run **`START_TAIKOLAB.bat`**. First installation and future updates require an internet connection.

### Manual Launch
- **Browser-based Auto Chart Builder:** `.\launch.ps1` (after installing dependencies; opens the local UI at `http://127.0.0.1:8000/`)
- **Desktop Wizard UI:** `run_app.bat` (or `python -m taikolab.ui.wizard`)
- **Director’s Console CLI:** `python -m taikolab.cli serve`
- **Test Suite:** `.\scripts\run_tests.ps1` (179+ tests passing)

---

## License & Contributing

TaikoLab is built for personal and open-source Taiko rhythm game authoring. Pull requests and bug reports are welcome via GitHub!