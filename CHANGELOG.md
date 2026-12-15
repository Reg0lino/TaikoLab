# TaikoLab Changelog

All notable changes to TaikoLab are documented here.

## [0.2.2] - 2026-12-15

### Added
- **Standard and ML installation profiles:** Standard is now the default CPU-only installation. The optional ML profile installs CUDA-enabled PyTorch and Demucs for GPU-powered stem-separation experiments.
- **Profile-aware Windows deployment:** Separate Standard and ML deployment packages can preselect their edition. Updates preserve the installed profile, and the installer clears its downloaded package cache after successful setup.
- **Artist/title audio export:** Simulator exports now use `Artist_Title.wav` based on the chart metadata and update the exported TJA's `WAVE:` field to match. Internal processing audio remains in the TaikoLab workspace.
- **Persistent Pipeline Build Monitor:** Build output remains available when moving between the Auto Builder and Customization Console, with Copy Log and Clear Log controls.

### Improved
- **CPU MIDI-to-audio alignment:** Standard mode uses CPU HPSS percussion analysis and MIDI alignment without requiring CUDA or Demucs.
- **Guitar Pro structural hints:** GP sidecar data contributes section markers, meter information, and musical cues used during chart generation.
- **Standard edition interface:** GPU stem-separation controls are hidden in Standard mode, while the ML profile retains its optional controls.
- **Stem Audio selector:** The selector is disabled when only the full mix is available.
- **Installation footprint:** Standard avoids the CUDA/NVIDIA and Demucs dependency stack. Dependency cache cleanup reclaims additional disk space after installation.
- **Deployment diagnostics and packaging:** Added CPU and GPU constraint files, profile-aware environment checks, and separate edition-aware archive generation.

### Documentation
- Clarified that audio is required, matching MIDI is strongly recommended for timing and placement, and Guitar Pro is recommended for sectioning and musical structure.
- Documented the Standard and ML profiles, installation, update behavior, and artist/title simulator audio naming.

## [0.2.1] - 2026-12-03

### Added
- **6/8 Triplet (24/48-Slot) Auto-Detection:** The rhythmic analyzer compares note timing against binary and ternary grids, promoting shuffle/triplet-feel bars to 24 slots or mixed 16th/triplet bars to 48 slots.
- **Compound and Odd-Meter Strong-Beat Alignment:** Backbeat big-note pairing, beat-bonus ergonomics, and color-variation protection support 6/8, 3/4, 5/8, and 7/8.
- **OpenTaiko / YataiDON Scene Preset Selector:** Editable `SCENEPRESET:` selection is preserved during TJA import and export.
- **Auto-Sync Between Pins:** Two-click alignment re-solves intermediate barlines using percussive audio flux.

### Fixed
- Fixed Windows `c10.dll` load-order initialization by preloading Torch.
- Fixed `TjaDocument` dataclass field ordering.
- Fixed template-hit slicing in `sync_barlines_between_pins` when processing drifted barlines.

## [0.2.0] - 2026-12-02

### Added
- **Rolling Viterbi DP and 2-Band Flux Alignment:** Dynamic-programming barline tracking combines sub-bass kick flux and mid-band snare/crash flux with continuous 4-bar refinement.
- **Multi-Pass Broken-Island Rescue:** Re-solves weak alignment spans using Beat This beat anchors, harmonic HPSS DTW priors, and wider tempo-rate searches.
- **Shaking Ball (Kusudama / Code 9) Support:** TJA round-trip preservation, Shift+B canvas drawing, pop-hit counter, and climax placement.
- **Automatic Triplet and Compound-Meter Detection:** Supports 6/8, 3/4 and mixed 24/48-slot rhythmic grids.
- **Decoupled Double Frequency and Combinatorial Motifs:** Independent double-frequency controls and expanded triple/double motif generation.
- **Expanded Section Editor:** Per-section chart controls, highway-speed multipliers, GOGO, barline toggles, and color inversion.
- **Scene Preset Selector:** Select and preserve OpenTaiko/YataiDON `SCENEPRESET:` values.
- **Transport HUD Improvements:** Lane zoom reset and live actual-highway-speed display.

### Fixed
- Corrected Guitar Pro bar-meter ordering so meter overrides are applied before beats and tempo regions are built.
- Improved timing stability on live recordings and reduced tempo-map drift.

## [0.1.0] - 2026-12-07

### Added
- Hybrid drum transcription using ADTOF-PyTorch and DSP transient filtering.
- SyncToolbox chroma and onset DTW with drum-clock regularization.
- Multi-step undo/redo and desktop menu bar.
- UI scaling and multiple dark themes.
- External community TJA import and loss-preserving editing.

### Notes
- The initial release included an optional GPU-powered stem-separation feature. Standard CPU mode is now the recommended default, with GPU stem separation available through the optional ML profile.