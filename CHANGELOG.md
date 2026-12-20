# TaikoLab Changelog

All notable changes to TaikoLab are documented here.

## [Unreleased] — 2026-12-20 development checkpoint

Changes after the existing v0.2.2 release, through the completed Chart Builder/timing editor sprint and the T1 baseline utility. Package version remains 0.2.2; this is not a new release tag.

### Added

**Non-destructive tail editing**
- One shared chart-tail cutoff across all active difficulties; the editor can shorten the chart independently of the recording.
- Optional 0, 2, 4 or 8 empty outro measures for full-audio exports so the simulator has more time before the results screen. The simulator determines when playback stops.
- Explicit audio shortening and fade-to-silence option; derived audio is rendered separately instead of editing the source file.
- Shared cutoff persistence across generated charts, imported TJA editing, Save As, drafts and export.

**Project identity, naming and storage safety**
- Editable title, artist and optional user-entered append tag inside the Customization Console, independent of storage IDs and filenames.
- Saved project/draft handling that separates project identity, visible title and game export identity; saves exact chart snapshots and avoids exporting a draft just by opening it.
- Export/overwrite confirmation with conflict detection, review of affected paths and backup creation. Save As clones the working chart rather than silently rearranging it.
- Grouped, alphabetized project/song selection and Oni as the normal available default course for new editor sessions.
- Delete / Archive / Manage Files improvements with explicit review and independent choices for game export, workspace and entire project including linked drafts. Game-only archive leaves workspace and drafts usable.
- Recoverable workspace and simulator archives, numbered TJA/file backups, legacy simulator folder resolution, ambiguity checks, and basic reporting of unlinked exports. Full orphan recovery remains future work.
- Archive support for imported TJA without deleting unrelated audio or video media.

**Customizer usability and tracking (Sprint A)**
- In-app confirmation/review dialogs for the revised editor workflows; clearer destructive-action warnings, file paths, scope and tooltips.
- Independent audible MIDI reference clicks, configurable reference/music/chart-click levels, and playback click-offset calibration.
- Lower default music level (30%), stronger default chart clicks (200%), and separate reference click level (80%); saved user preferences can override defaults.
- Retention of existing target background video/image-related headers, independently from chosen scene. Save As inherits and safely rebases relative background paths where appropriate.
- Management dialogs show what will move to backup and where to find it; background paths with spaces and long relative paths are retained.

**Grid-locked Chart Builder (Sprint B)**
- Complete arrangement rebuild using cached analysis, without rerunning ingest/stemming or changing accepted measure times, meter, offsets or section boundaries.
- All-course or active-course rebuild scope, choice to preserve compatible manual edits or replace them within selected courses.
- Backend `rebuild_locked_chart` and `/api/songs/{song_id}/rebuild-locked` endpoint. Recovery snapshots for accepted rebuilds under `workspace/_backups/chart-rebuilds/<song-id>/`.
- Chart Builder sliders organized in six collapsible groups, with expand/collapse, scope, preview, discard and apply controls.
- Transactional draft/preview state, optional explicitly enabled Live Preview, one Undo checkpoint on Apply, and safe cancellation/discard without exporting.
- Final profile-selection behavior: selecting a profile stages its allowed arrangement fields, turns Live Preview off, invalidates any previous candidate, and does not rearrange the accepted chart. Scope and action buttons now sit below the collapsed slider groups.

**Timing-only editor transactions (Sprint B.3)**
- Grid/boundary adjustments, offset, reset, straighten, tap-derived timing and pin sync can update timing without invoking the arranger to regenerate notes.
- Shared grid changes across courses while preserving note/roll identities and per-measure slot contents; incompatible counts, meters or BPM ranges are rejected safely.
- Timing-only grid derivation endpoint and stale-response guards. Undo restores timing and chart state, not just slider values.
- Highway-speed control remains separate from musical timing. Explicit preview or apply is required before an unapplied speed change affects the accepted lane.

**Local development utilities (T1)**
- `Migrate_TaikoLab_Legacy_Audio_Names.py`: dry-run-first migration of eligible managed simulator export folders from `audio_clean.wav` to current artist/title naming, with exact WAVE-only edits, hash verification, backups and collision/shared-reference checks.
- `Audit_TaikoLab_Alignment_Baseline.py`: reads cached analyses and saved chart grids, exports local CSV/JSON/text measurements and a manual anchor-review template; no source audio reanalysis, chart mutation or export.

### Fixed

- Tail-trim audio renderer incorrectly returned the untouched source file after truncating its internal array; corrected the early-return check. Regression fixture now verifies an 8-second source rendered to the effective 2-second cutoff when audio trimming is explicitly requested.
- Generated and imported trim cutoff mismatches: snap backward to the latest shared barline, synchronize effective cutoff, reject impossible requests with HTTP 422.
- Export/Save As losing snapshot content or cutting the full mix unexpectedly; chart-only mode is default when fade is off. Optional empty outro bars address game playback ending on the final chart measure.
- Saved-version titles displaying a slug instead of user-visible TITLE and artist SUBTITLE; stale draft/storage identity causing delete failures; legacy output paths and mismatched folder identity.
- First-open generation versus draft-preview persistence, stale draft deletion of a base song, and deletion ambiguity when multiple simulator targets match.
- Background retention from the actual exported TJA (not just workspace metadata); preserve long relative paths, independent SCENEPRESET, and supported legacy encodings.
- Duplicated translucent region labels after undo or redraw, through controlled WaveSurfer region lifecycle and full chart/editor undo snapshots.
- Automatically applying unapplied sliders/profile selections or highway speed during a staged rebuild; candidate visibility and stale-request protection now distinguish accepted versus preview state. Cache version/no-store safeguards help prevent loading stale editor assets.
- Generated roll cleanup removes unpaired/conflicting start or end markers without deleting normal hits, regridding, or requiring the requested maximum number of rolls. Reconcile balloon/Kusudama counts by start position. Direct manual-authoring validation remains strict for malformed rolls (HTTP 422).
- Timing adjustments no longer silently regenerate notes; reset/drag/offset operations preserve meaningful chart data, and invalid grids are rejected rather than forced.
- Rebuild recovery captures the accepted chart and settings, not the candidate preview; unselected difficulties remain unchanged.

### Tests and verification

- Added/expanded coverage for tail trims, editor naming and file safety, archive/background handling, tracking, full undo snapshots, locked rebuilds, roll integrity, preview/region lifecycle, timing-only operations and profile staging.
- JavaScript event tests cover real control handlers, stale preview responses, explicit apply/discard, timing edits and region redraw behavior. Node is optional for these tests; the Python suite reports skips if unavailable.
- Historical user-reported full-suite checkpoints include 261 passed / 1 skipped, 263 / 1, 274 / 1, 277 / 1, 282 / 1 and later regression iterations. Do not use those old counts as the current test count. The final profile/layout utility was checked with 41 focused tests; local T1 utilities passed 7 self-tests plus synthetic integrations. The user confirmed the final changes and T1 output looked good and pushed the branch; the exact final full-suite count was not supplied.
- The first local T1 audit covered 94 cached song workspaces. Proxy differences exist, including multi-second cases; no independently verified anchor accuracy or improvement percentage has been established. The next sprint addresses the alignment engine itself.

### Documentation and scope

- Updated README, consolidated development handover, prioritized TODO, and continuation prompt. The previous historical handover is superseded (retained in Git history).
- The new MIDI alignment solver, raw score/alignment artifact, confidence-driven automatic repair, optional DSP-only alignment path, full orphan recovery, redesigned UI and lyrics are planned, not released features.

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
