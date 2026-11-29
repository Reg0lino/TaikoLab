# TaikoLab Development TODO

## Phase 2: Pipeline Timing & Phrasing Accuracy (Current Focus)
- [x] **2A: Section Split Precision & Solo Drum-Fill Breakthrough** (`section_builder.py`, `mapper_drums.py`, `difficulty.py`, `app.js`)
- [ ] **2B: Fast Punk / Metal Timing Overhaul** (`tab_sync.py`, `drum_transcriber.py`, `quantizer.py`, `tja_writer.py`)
  - Leading-edge waveform transient snap (fixes "intros on beat, body/downbeats need pulling back" late peak bias).
  - Fix 2.0s even/odd knot bug in sliding-window drum clock + direct `drums.wav` 5ms envelope cross-correlation.
  - Weight crash cymbals & drum-entry boundaries to stop 1-beat / half-bar periodic aliasing on 200+ BPM punk gallops (*Baptists - Bereavement*, *Slipknot - Eyeless*).
  - Tighten `tja_writer.py` simulated drift cap (50ms -> 15ms) and fix clipped tail-bar BPM spikes (`354 BPM`).

## Phase 3: Musicality, 6/8 & 3/4 Meters, and Genre Presets
- [ ] **Upgraded Punk Triple & Double-Note Phrases (`groove_triples.py`):** Longer varied phrases (`kkk_k_kkk_k_ddd_d_dd_dd_d_kk_kk_k`, `ddd_ddd_ddd_d_d__d_ddd_d_ddd_d_d_`) alternating with groove bars.
- [ ] **6/8 & 3/4 Time Signature Accuracy (*BYOB*, *Toxicity*, Single-Bar 3/4 Fills):**
  - Fix `tab_sync.py` discarding `gp_hints.bar_meters` before building `TempoRegion`s.
  - Fix `quantizer.py` boundary rounding (`+0.02s`) and add Auto Triplet / 6-8 Sub-grid (`24`-slot) detection + single-bar `3/4` fill support.
- [ ] **Pre-Built Genre Slider Profiles & Instrument Rules (`configs/`, `wizard.py`, `mapper_fusion.py`):** Curated genre slider presets baked into Saved Profiles once timing is locked.

## Phase 4: Simulator Features, Visualizers & Future Polish
- [ ] **Variable Section Speeds (`#SCROLL`):** Playtest and fine-tune per-section speed multipliers in OpenTaiko / YataiDON.
- [ ] **YataiDON Nijiiro / OpenTaiko Scene Tags:** Default scene = `Mario`, plus dropdown of all working scene tags in the Wizard pre-build.
- [ ] **Looping BG Visualizers & `.mp4` Background Videos:**
  - 3-4 built-in looping visualizer options + dedicated song `.mp4` attachment (`BGMOVIE:` / `MOVIEOFFSET:`) selectable in both Wizard and Editor, with optional `ffmpeg` clip chopping/looping.
- [ ] **Robust Undo Edge Cases & Auto-Genre Detection Prompt:** Prompt user before switching slider profiles when audio/metadata API detects a genre.
