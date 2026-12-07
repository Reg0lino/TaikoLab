# TaikoLab Changelog

---

### `CHANGELOG.md`


# TaikoLab Changelog

All notable changes to the TaikoLab project are documented in this file.

## [0.2.1] - 2026-12-03

### Added
- **6/8 Triplet (24/48-Slot) Auto-Detection:** Rhythmic analyzer in `quantizer.py` inspects note timing against binary vs. ternary grids and promotes `4/4` shuffle/triplet feel bars to 24 slots (or 48 slots for mixed 16th/triplets).
- **Compound & Odd-Meter Strong-Beat Alignment:** Adapted backbeat big-note pairing, beat-bonus ergonomics, and color-variation protection for `6/8` (beats 0, 6), `3/4` (0, 4, 8), `5/8`, and `7/8`.
- **OpenTaiko / YataiDON `SCENEPRESET:` Selector:** Added an editable combobox in both the Wizard and Director's Console pre-populated with 35+ working arcade skin presets (default `MARIO`), fully preserved during `.tja` import and export.
- **GoPlayAlong-Style "Auto-Sync Between Pins":** 2-click alignment in the Director's Console Grid (`G`) tool to re-solve intermediate barlines between pinned markers using 5ms percussive audio flux.
- **Audio-Only Build Support & Staged GP:** Fixed `cli.py` and `pipeline.py` so audio-only builds without MIDI/GP files execute smoothly.

### Fixed
- Fixed `c10.dll` Windows load-order initialization failure by enforcing early `torch` preloading.
- Fixed `TjaDocument` dataclass field order in `tja_editor.py`.
- Fixed template hit slicing in `sync_barlines_between_pins` when processing drifted barlines.

---

## [0.2.0] - 2026-12-02

### Added
- **Rolling Viterbi DP & 5ms 2-Band Flux Alignment:** Dynamic programming barline tracker combining sub-bass kick flux (35–145 Hz) + mid-band snare/crash flux (200–4500 Hz) with 4-bar continuous hinge polishing.
- **Multi-Pass `< 75%` Island Rescue Engine:** Automatically partitions songs into healthy and broken spans; re-solves broken spans using `Beat This!` neural beat anchors, harmonic HPSS DTW priors, and wide-rate searches (`0.48x–2.06x`).
- **Shaking Ball (Kusudama / Code 9) Full Support:** Native round-trip preservation in `.tja` parser/writer, canvas drawing tool (`Shift+B`), pop-hit counter, and `kusudama_density` climax placement.
- **Decoupled Double Frequency & Combinatorial Motifs:** Separate Double Frequency sliders (0–100%) across all difficulties, downbeat-anchored phrasing, and a combinatorial motif generator with 24+ pure triple and 16+ double patterns.
- **Complete Section Editor & Customizer Matrix Parity:** Exposed all global chart controls per-section, including `0.10x–5.00x` highway speed tricks, `#GOGOSTART`/`#GOGOEND`, `#BARLINEOFF`/`#BARLINEON`, and color inversion.
- **Transport HUD Enhancements:** Quick `100%` Lane Zoom snap button and real-time **Actual Highway Speed** readout (`Global Speed × Section Multiplier`).

### Fixed
- Fixed Guitar Pro `bar_meters` ordering so meter overrides apply before `beats` and `tempo_regions` are created.
- Eliminated 133–202 BPM rubber-banding on live recordings (*The Distillers - I Am A Revenant* locked at 84.2% within ±35ms).

---

## [0.1.0] - Earlier Releases
- Hybrid drum transcription (ADTOF-pytorch + 3-band DSP transient filter).
- SyncToolbox Chroma + Onset DTW with Gaussian-regularized drum clock.
- Pascal GPU Safety Guard (`sm_61` / GTX 1080 CPU HPSS fallback).
- Multi-step undo/redo snapshot engine (5–100 steps) and desktop menu bar.
- UI scaling (`100%`, `80%`, `60%`) and 4 dark themes (*Midnight Blue*, *Obsidian Slate*, *Crimson Arcade*, *Emerald Studio*).
- External community `.tja` import and loss-free editing.




## [0.2.0] - 2026-12-02

### Added
- **Rolling Viterbi DP & 5ms 2-Band Flux Alignment:** Dynamic programming barline tracker combining sub-bass kick flux (35–145Hz) + mid-band snare/crash flux (200–4500Hz) with 4-bar continuous hinge polishing.
- **Multi-Pass `< 75%` Island Rescue Engine:** Automatically partitions songs into healthy and broken spans; re-solves broken spans using `Beat This!` neural beat anchors, harmonic HPSS DTW priors, and wide-rate searches (`0.48x–2.06x`).
- **Shaking Ball (Kusudama / Code 9) Support:** Full round-trip preservation in `.tja` parser/writer, canvas drawing tool (`Shift+B`), pop-hit counter, and `kusudama_density` climax placement.
- **Automatic 6/8, 3/4 & 24/48-Slot Triplet Detection:** Real-time analysis of hit timing against binary vs. ternary grids; promotes triplet-feel bars to 24 slots (or 48 slots for mixed 16th/triplets).
- **Decoupled Double Frequency & Combinatorial Motifs:** Separate Double Frequency sliders (0–100%) across all difficulties, downbeat-anchored phrasing, and a combinatorial motif generator with 24+ pure triple and 16+ double patterns.
- **Complete Section Editor & Customizer Matrix Parity:** Exposed all global chart controls per-section, including `0.10x–5.00x` highway speed tricks, `#GOGOSTART`/`#GOGOEND`, `#BARLINEOFF`/`#BARLINEON`, and color inversion.
- **OpenTaiko / YataiDON `SCENEPRESET:` Selector:** Editable combobox pre-populated with 35+ working arcade skin presets (default `MARIO`), fully preserved on export.
- **GoPlayAlong-Style "Auto-Sync Between Pins":** 2-click alignment between pinned barlines via the Director's Console Grid tool.
- **Transport HUD Enhancements:** Quick `100%` Lane Zoom snap button and real-time **Actual Highway Speed** readout.

### Fixed
- Fixed audio-only CLI builds when no MIDI/GP is supplied.
- Fixed Windows `c10.dll` load-order conflict across test runners.
- Fixed Guitar Pro `bar_meters` ordering so meter overrides apply before `beats` and `tempo_regions` are created.
- Eliminated 133–202 BPM rubber-banding on live recordings (*The Distillers - I Am A Revenant* locked at 84.2% within ±35ms).
- Fixed `TjaDocument` dataclass field ordering in `tja_editor.py`.