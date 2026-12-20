# TaikoLab Development Handover

**Updated:** 2026-12-02 (Post-Timing Overhaul, 6/8 Triplet Grids, Kusudama 9, SCENEPRESET & Auto-Sync Pins)
**Target Environment:** Windows 10/11 x64 (Validated on GTX 1080 8 GB + RTX 3050 Laptop GPU 4 GB)
**Python Runtime:** CPython 3.12 (managed via `uv`), PyTorch 2.10.0+cu126
**Test Suite Status:** **179 passed, 3 warnings in ~42s** (`.\scripts\run_tests.ps1`)

---

## 1. Project Overview & Working Style
TaikoLab is a 100% local, automatic and manual `.tja` chart authoring pipeline designed specifically for physical Hori Taiko USB controllers on OpenTaiko / YataiDON.
- **Role Split:** User = Lead Designer & Playtester (physical drumsticks in OpenTaiko/YataiDON). AI = Expert Software Engineer.
- **Testing Rule:** Always keep all 179+ tests passing (`.\scripts\run_tests.ps1`).

---

## 2. Immediate Next Steps for Next Session
1. **Pre-Built Genre Pipeline Presets (`configs/presets/`, `wizard.py`, `app.js`):**
   - Populate built-in profiles in the Saved Profiles dropdown:
     - *Fast Skate Punk / Hardcore* (high speed, pure downbeat triples, 0% doubles, no blasts-to-rolls).
     - *Double-Kick Metal* (high NPS cap, 20% turnaround doubles, higher cymbal sensitivity).
     - *Alt-Rock / Vocal Ballad* (balanced vocals/drums, 15% fill rolls, downbeat quiet-guitar).
     - *6/8 & Math-Rock Groove* (24-slot triplet feel, universal phrase style, compound meter phrasing).
2. **Startup Auto-Update Checker (GitHub / Firebase free hosting):**
   - Lightweight version check against a hosted release JSON endpoint with a direct download prompt.
3. **Looping Background Visualizers / `.mp4` Video Attachment:**
   - Add `.mp4` video attachment support (`BGMOVIE:` / `MOVIEOFFSET:`) to both Wizard and Editor.

---

## 3. Comprehensive Summary of What Was Accomplished in This Session
1. **Rolling Viterbi DP & 5ms 2-Band Percussive Flux Alignment (`tab_sync.py`):**
   - Implemented sub-bass Kick flux (35–145Hz) + mid-band Snare/Crash flux (200–4500Hz) at 200Hz (5ms).
   - Replaced jagged 1-second DTW knot warps with a Rolling Viterbi DP solver that tracks live-tempo breathing and fast count-ins (*The Distillers - I Am A Revenant* improved from 53% to 84.2% lock within ±35ms, reducing tempo regions from 44 down to 12).
2. **Multi-Pass `< 75%` Broken-Island Rescue Engine:**
   - Detects desynced breakdown spans, pulls `Beat This!` neural beat anchors, and re-solves broken spans using wide tempo ranges (`0.48x–2.06x`) with a capped Huber transition penalty.
3. **Shaking Ball / Kusudama (Note Code `9`) Full Support:**
   - Added `TaikoNote.KUSUDAMA = 9` across data contracts, `.tja` parser/writer, canvas drawing tool (`Shift+B`), and pop-hit counter.
4. **Automatic 6/8, 3/4 & 24/48-Slot Triplet Grid Detection (`quantizer.py`):**
   - Automatically promotes `4/4` bars with triplet/shuffle feel onto `24`-slot triplet (or `48`-slot mixed) grids.
5. **Decoupled Double Frequency & Combinatorial Motifs (`groove_triples.py`):**
   - Decoupled Double Frequency (0–100%) from Triple Density across all courses and sections with guaranteed Beat 1 & Beat 3 starts.
6. **Full Section Editor & Customizer Matrix Parity:**
   - Added `0.10x–5.00x` scroll speed tricks, `#GOGOSTART`/`#GOGOEND`, `#BARLINEOFF`/`#BARLINEON`, and per-section slider controls.
7. **OpenTaiko / YataiDON `SCENEPRESET:` Selector & "Auto-Sync Between Pins":**
   - Editable combobox with 35+ arcade skins (default `MARIO`), plus a 2-click transient aligner between pinned barlines.