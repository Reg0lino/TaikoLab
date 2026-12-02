# TaikoLab Development Master TODO

## Phase 1 & 2: Core Engine, Rhythmic Precision & Timing Overhaul (Completed)
- [x] Pascal GPU Safety Guard (GTX 1080 / sm_61 auto CPU HPSS fallback).
- [x] Hands-Over-Feet Drum Fills & Snare/Tom stream priority.
- [x] Multi-Step Undo/Redo Engine (5–100 snapshots) with cross-difficulty switching and slider pre-drag capture.
- [x] Desktop Menu Bar (`File`, `Edit`, `View`, `Settings`) & UI Scaling (`100%`, `80%`, `60%`).
- [x] 4 Selectable Dark Themes (*Midnight Blue*, *Obsidian Slate*, *Crimson Arcade*, *Emerald Studio*).
- [x] Adaptive Versioning (`v1`, `v2`, `v3` auto-incrementing) & persistent clean suffix box.
- [x] Rolling Viterbi DP & 5ms 2-Band Percussive Flux Alignment (`tab_sync.py`).
- [x] Multi-Pass `< 75%` Broken-Island Rescue with `Beat This!` neural beat anchors & Harmonic HPSS priors.
- [x] Downbeat-Anchored Groove Triples & Decoupled Double Frequency sliders (0–100%).
- [x] Shaking Ball / Kusudama (Note Code `9`) full tool, parser, writer, and canvas support.
- [x] 6/8, 3/4 & 24/48-Slot Triplet Grid Auto-Detection (`quantizer.py`).
- [x] Complete Section Editor & Matrix Parity with `0.10x–5.00x` speed tricks, `#GOGOSTART`, and `#BARLINEOFF`.
- [x] OpenTaiko / YataiDON `SCENEPRESET:` editable dropdown with 35+ skins (default `MARIO`).
- [x] GoPlayAlong-Style "Auto-Sync Between Pins" API & Grid button.
- [x] Transport HUD: 100% Zoom Snap button + live Actual Highway Speed readout.

## Phase 3: Pre-Built Genre Profiles & Music Intelligence (Next Focus)
- [ ] **Curated Pre-Built Genre Profiles (`configs/presets/`, `wizard.py`, `app.js`):** Add built-in starter profiles (*Fast Skate Punk / Hardcore*, *Double-Kick Metal*, *Alt-Rock / Vocal Ballad*, *6/8 & Math-Rock Groove*) directly to the Saved Profile dropdown.
- [ ] **Auto-Genre Detection Prompt:** Optional prompt suggesting a matching slider profile when audio metadata/tempo matches a known genre.

## Phase 4: Visualizers, Looping Videos & Beta Release
- [ ] **Looping BG Visualizers & `.mp4` Video Support (`BGMOVIE:` / `MOVIEOFFSET:`):** Built-in looping visualizers + per-song `.mp4` attachment in Wizard & Editor.
- [ ] **Startup Update Checker:** Lightweight startup check against a hosted release JSON endpoint (GitHub / Firebase) prompting users with a download link when a new build is available.
- [ ] **Beta Release Polish:** Final verbiage check across buttons, wizards, and prompts.