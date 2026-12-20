# TaikoLab: MIDI-to-recording alignment research and implementation plan
**Scope:** punk, hardcore, alternative rock and live-band recordings; MIDI is required. CPU-first; no new machine-learning dependency. December 19, 2026.

> **Historical research checkpoint:** This report was originally written December 19, 2026 against the unified-tail-trim branch. It is preserved for its source findings and research references. The later Chart Builder, timing-only edit and baseline utility are implemented as described in the current HANDOVER.md and CHANGELOG.md. The current ordered roadmap is TODO.md. The tab_sync.py blob cited here still matched the completed Chart Builder branch at the December 20 checkpoint. The 94-workspace T1 audit does not establish verified alignment accuracy; all solver proposals remain to be measured and implemented.

## Executive decision

Prioritize synchronization immediately after the naming, safety and Customizer sprints. TaikoLab is already a score-informed synchronizer, not merely a beat tracker. The highest-return change is to preserve the MIDI as a musical coordinate system and improve how the entire recorded performance is matched to it. Then reuse that alignment in the grid editor, every difficulty and exported TJA.

A drummer may speed up during a chorus, slow down in a breakdown, play ahead of the beat, or vary individual subdivisions without changing the underlying bar structure. We want to follow the real song, without making the chart jitter with every expressive hit. No new ML or GPU should be necessary for the proposed core. Existing isolated stems and existing model detections can remain optional evidence, but success must be demonstrated in a DSP-only baseline.

This report is based on direct reads of the pushed [fix/unified-tail-trim branch](https://github.com/Reg0lino/TaikoLab/tree/fix/unified-tail-trim), particularly [tab_sync.py](https://github.com/Reg0lino/TaikoLab/blob/fix/unified-tail-trim/src/taikolab/ingest/tab_sync.py) (blob 0adb352d224f842b04fa90992c5a0d042342bd30), and the sources cited below. It is a static research and engineering assessment, not a measured benchmark on Regs's recordings. No repository files were changed.

## 1. What we have today

The Wizard invokes the CLI import-tab path for MIDI-based builds. In `ingest/tab_sync.py`, `import_midi_aligned` decodes the recording as needed; parses the MIDI tempo, meter, drum, vocal and guitar tracks through mido; and optionally uses Guitar Pro hints. Audio evidence includes HPSS-based percussion, ADTOF plus DSP detection, and two-band percussive flux (~5 ms resolution). The GPU modes can add isolated drum evidence.

The alignment first estimates a global speed ratio and offset. It then calls `_solve_bars_rolling_dp`, a rolling Viterbi-style dynamic program that fits MIDI drum patterns to audio. Poor initial locks can trigger neural beat/harmonic priors and broken-island rescue. A fallback uses SyncToolbox chroma and onset DTW, drum repair, and piecewise regularization. The selected warp produces aligned drums, vocals, guitars and downbeats in `analysis.json`. The arranger/quantizer constructs the playable grid; the TJA writer emits commands and performs its own drift correction.

The CPU HPSS path is GPU-free but not necessarily ML-free: it calls ADTOF on CPU, and a rescue pass can invoke Beat This!. This distinction matters for a reproducible lightweight mode. Do not remove existing working modes; make the new DSP-only evidence path independently runnable.

The project already has substantial timing regression tests: `test_tab_sync.py`, `test_timing_overhaul.py`, and `test_sprint_d2_timing_audit.py` cover smooth drift, phase slips, fast punk, live tempo, breakdown rescue, onset leading-edge detection and export drift guards.

## 2. Highest-priority code findings

| Finding in pushed source | Why it matters | Proposed action |
|---|---|---|
| `sync_barlines_between_pins` can divide a span's hits into equal-count slices when the total divides by its number of bars. It uses the first hit of each slice as the template's time origin. | Real punk/hardcore bars have unequal hit counts, pickups, silence and fills. Even equal counts do not imply that each first hit is a downbeat. | Replace with immutable source MIDI measure identity and fractional beat positions, even if the current grid has already drifted. Add fill and offbeat-start counterexamples. |
| The rolling solver stores a single prior rate for each time state, while transition cost depends on prior rate. Its window is centered on the current best path. | Different tempo histories can arrive at the same time; discarding all but one can remove the correct solution. A wrong periodic lock can also center subsequent searches on the wrong position. | Maintain multiple time-and-rate states in a bounded beam, use both future and past anchors, and reopen uncertain windows. |
| Main DP acceptance is based on global percentages (including a >=56% hit-lock path). Local rescue is partly triggered by a <75% global score. | A mostly good song can hide an entirely shifted bridge or breakdown. | Evaluate every phrase and candidate with the same metrics; trigger repair based on local confidence and not only global averages. |
| Several DP scoring/audit paths measure nearest pooled kick/snare proximity. The same detected onset may count for multiple source hits; kick and snare can be confused. | A double-time repetitive groove may obtain a strong score despite an incorrect phase or missed events. | Use class-aware one-to-one, ordered matching with explicit unmatched-event penalties; use evidence quality and alternate-path margin. There is already a monotonic matcher in this file to build upon. |
| `_second_pass_flux_lock_and_audit` is defined and tested but has no production call in the inspected tab_sync module. | A tested repair tool may not be exercised by a normal rebuild. | Verify intended wiring, evaluate on real failures, and integrate behind a measured candidate acceptance rule rather than adding an unconditional pass. |
| The MIDI importer warps source events, then saves beats/regions rather than the raw bar-edge mapping. The quantizer can filter downbeats, split spans and infer the final measure. | A good alignment can be changed in a later stage. Manual local repair has less information than the original alignment pass. | Persist a canonical, source-identified timing map and make explicit MIDI boundaries authoritative in the MIDI route. Preserve general audio-derived heuristics for other routes. |
| GP meter hints are applied after splitting/clipping warped bars by output index. | Original GP bar identities may diverge after a split or skipped pickup. | Resolve hints against stable raw bar IDs before alignment and preserve source-to-output mappings. |
| The exporter simulates drift and changes BPM according to smoothing thresholds. | The editor and YataiDON can diverge even when the initial alignment is correct. | Compare exact intended note and measure timestamps with an independently reconstructed exported TJA timeline; report drift introduced at serialization. |
| The clean-audio reuse check only checks file existence and size. | A replaced source recording may accidentally reuse an older decoded WAV. | Key decoded PCM and features by source fingerprint, duration and decode settings. Validate playback/export against the same PCM. |

These are verifiable properties of the source, but their contribution to any particular song failure remains unmeasured.

## 3. Research-backed techniques, ranked for TaikoLab

| Technique | Value | Integration and limitation |
|---|---|---|
| Multiband positive spectral flux / SuperFlux | High | Expand the existing low/mid flux to overlapping low, body, attack and cymbal bands. SuperFlux can reduce pitch-modulation false positives; ringing cymbals and distorted guitars still need robust treatment. [1, 2] |
| HPSS and residual-aware masks | High | Already available. Compare raw mix, percussive component and harmonic component, with an optional drum stem. HPSS is not a true isolated drum track and can suppress useful guitar/drum attacks. Cache the features. [3] |
| FFT normalized cross-correlation of MIDI onset templates | High | Generate separate kick, snare, cymbal and guitar/bass activity templates; look for strong 4–16-bar correspondences at plausible tempo ratios. Retain top candidates, not just the strongest. Repetitive grooves can yield multiple nearly equal peaks. [4] |
| Multiscale chroma/onset DTW | High, already wired | SyncToolbox can efficiently match overall song structure. Use it as a coarse prior in ambiguous/drumless regions; don't mistake pitch-class alignment for exact drum onset timing. [5] |
| Local tempogram and predominant local pulse | Medium/high | Estimate local rhythmic periodicity; constrain plausible tempos and detect half/double-time alternatives using MIDI meter. Do not let a generic beat detector decide the bar phase on its own. [6] |
| Sparse ordered event matching | Very high | Match class-compatible MIDI events to distinct audio events, allow skipped score/audio hits, account for coincident kick/snare separately, and score signed residuals. Essential both for refinement and trustworthy diagnostics. [7] |
| Robust piecewise tempo fitting | Very high | Use Huber/soft-L1, adaptive knot spacing, monotonic times, feasible BPM bounds, smooth rate changes and hard user pins. Ignore isolated outliers, retain true changes at breaks. SciPy supports robust fitting; enforce monotonicity via a constrained parameterization. [8] |
| Repeated-section correspondence / self-similarity | High on suitable songs | Compare chorus/verse fingerprints and musical order for independent anchors. Repeated sections may differ in fills and tempo; accept matches only when additional evidence disambiguates them. |
| Structural jump alignment | High for mismatched versions, later | Allow penalized skips/repeats at plausible section boundaries, or flag a wrong recording/edit. Do not stretch a missing verse across neighboring bars. Research on score-performance jumps supports this approach. [9] |
| Score-informed spectral template matching / constrained NMF | Optional experimental | MIDI restricts what instruments are expected at a time. Derive local spectral templates from high-confidence matches; use nonnegative fitting to strengthen weak kick/snare evidence. This is numerical optimization, not a pretrained model. Benchmark only after core fixes because distorted guitars and changing drum timbre complicate separation. [10] |
| Complex-domain onset detection and leading-edge refinement | Medium | Compare phase-sensitive onset evidence and waveform leading edge where useful. Existing leading-edge code is a starting point. Calibrate frame timestamps/filter bias; finer sampling does not guarantee finer accuracy. [1, 2] |

No single feature is reliable across every punk or hardcore recording. The right architecture combines complementary evidence with a score-constrained optimizer.

## 4. Proposed MIDI-first alignment architecture

1. **Preserve the score.** Keep source MIDI tick positions, tempo events, meter, track identity, event ID, original measure ID and position within that measure. Preserve MIDI pickup/partial measures and any Guitar Pro section mappings.
2. **Build inexpensive shared features.** Decode the full mix to a fingerprinted PCM reference; cache band flux, HPSS, chroma, local pulse and detected candidates at documented time coordinates. Use supplied stems (including FL Studio stems) only after checking alignment, duration and origin against the mix. Existing ML detections are supplementary and not required for the new solver.
3. **Find global landmarks.** Search for the first reliable full-band entrance, distinctive fills, guitar riffs, breaks and transitions; use multiscale DTW and correlation for coarse alignment. Retain multiple candidates when a half-beat or whole-bar ambiguity exists.
4. **Solve a global path.** A bounded time-and-rate beam with coarse anchors in both directions, class-aware scoring and gap penalties follows live tempo. Adapt the search width when evidence is uncertain; allow tempo jumps at structural boundaries. Prefer measured evidence, not unnecessarily smooth BPM. Flag structural disagreements rather than silently forcing a match.
5. **Refine locally.** Use ordered same-class event matching and robust fitting, with beat-level knots only where justified. Match snare to snare and kick to kick, recognize genuine ghost notes, and separate recurring instrument-specific early/late offsets from overall grid movement. Do not stretch the grid for one late hit. Compare against baseline using independent or withheld evidence and reject poorer candidates.
6. **Persist the timing map.** One versioned alignment artifact with source hashes, raw-to-audio knots, exact measure edges, confidence, manual pins and scoring diagnostics. The aligned events and existing SongAnalysis remain downstream interfaces. All difficulties share the timing map. Preserve note identities and manual edits when applying a grid correction; chart-only trim and full audio stay separate.
7. **Validate export.** Reconstruct the actual TJA timing including OFFSET, BPMCHANGE, MEASURE, DELAY and slot subdivision; compare to intended absolute positions on the same decoded audio. Verify in YataiDON, not just the editor.

A two-level grid is important: the musical timing map tracks the performance's tempo, while note-specific placement can retain expressive groove. Changing the tempo map should not regenerate the arrangement unless explicitly requested.

## 5. Interface with the current pipeline

| Component | Planned change |
|---|---|
| `ingest/tab_sync.py` / `import_midi_aligned` | Orchestrate old and candidate solvers, compare results; do not replace baseline immediately. |
| `ingest/stem_loader.py`, `drum_dsp.py` | Decode/reference validation and reusable features; split extraction from classification. |
| Proposed `ingest/alignment/` modules | Small testable feature, candidate, matching, solver, refinement and audit modules; avoid expanding the existing large tab_sync file further. |
| `schemas.py`, `analysis.json` | Backward-compatible timing artifact and raw score references; existing projects work without migration until rescanned. |
| `arranger/quantizer.py` | Trust aligned score edges, preserve source bar IDs and avoid unintended reconstruction. |
| `arranger/engine.py` | Build all courses from same timing map; separate grid reflow from fresh arrangement. |
| `ui/server.py` + `app.js` | Reuse existing graph editor and pins; add whole-song audit, auto-repair candidate previews, targeted re-solve and exact undo. |
| `exporters/tja_writer.py`, `tja_editor.py` | Round-trip timing validation, preservation of external metadata and existing audio behavior. |
| `cli.py` | Later provide an opt-in timing-only comparison/repair command that uses cached score/features instead of restemming or exporting automatically. |

## 6. User workflow, designed around the graph editor

Import audio and MIDI once. The alignment runs automatically, produces a difficulty-independent grid, and opens the Customizer on Oni. The graph shows only questionable ranges by default, using green (supported), amber (review), gray (insufficient evidence) and red (likely structural/timing conflict). A Next Timing Issue shortcut jumps directly to a flagged region and loops a few measures. Show MIDI ghost notes, multiband transients, actual grid ticks, chart hits and optionally stem audio, with independent playback levels.

A proposed Auto Repair All action repairs only well-supported ranges; Compare toggles before/after timing on one unchanged arrangement. Lock trusted barlines through the existing pin interface. Resolve ambiguous regions manually and rerun between pins with the exact source score templates. No repeated song scan. Clicking Save Draft commits the selected alignment and recovery snapshot, not the export. Use a separate Export command after review. This needs only a small set of controls in the existing graph, not a new tab or a wholesale UI rewrite.

## 7. Benchmark and sprint order

A0: finish current Customizer/naming, migration utility, external metadata preservation, alphabetized grouped dropdown, playback defaults and explicit rebuild options. Keep current working tail trim behavior.

T1: instrument current system before changing synchronization. Build a repeatable local comparison script on the actual Windows PC. Select 6–10 existing legally held audio/MIDI pairs: steady punk, fast hardcore, double kick, live tempo drift, breakdown, guitar-only intro, repeated groove, different recording version and odd meter where available. Reserve a separate holdout set. Use manually trusted barline anchors sampled throughout and densely annotated troublesome windows. Existing successful charts and manually corrected drafts are helpful references, not automatic ground truth. Record user time spent, pins/drag operations and false positives.

T2: fix score membership in pin repair; persist the raw score map; replace the pooled audit with unique class-aware onset matching; add per-phrase residuals and ambiguity reporting. Verify raw MIDI -> aligned analysis -> editor -> TJA timing. Run synthetic tests for known offset, slow tempo ramp, abrupt breakdown, ± drum jitter, omitted/extra notes, offbeat first hit, gaps, repeated 4/4 patterns, 6/8 and pickups, plus source cache invalidation. Keep old tests and add end-to-end local cases.

T3: add multiband features and coarse phrase anchors; run current and candidate solver side by side. Compare accuracy and CPU/memory/time. Upgrade rolling solver to time-and-rate beam and selective robust refinement. Integrate successful candidate only after improvement is measured on the holdout songs.

T4: whole-song confidence-driven repair with cached features, exact pins, non-destructive previews and one-click graph issue traversal. Add optional band-isolated audition and grid metronome. Verify exported YataiDON playback.

T5: evaluate structural skip/jump detection and score-informed spectral templates only if remaining failures justify them.

### Acceptance criteria (proposed goals, not measured performance)
- Same or improved grid quality on previously successful songs; no bar-count/order regressions.
- On independently annotated high-confidence barlines, initially target median error <=15 ms and 95th percentile <=35 ms; track the maximum as well. Class-aware onset correspondence at 20/35/50 ms is separate from barline accuracy and must report unmatched events. Do not claim that a low residual from the fitting observations proves real accuracy.
- All pins remain exact, all boundaries strictly monotonic, all difficulties agree on the common grid.
- No silent acceptance of skipped/repeated passages; unknown evidence is visible.
- Editor-to-export error should ordinarily be within ~2–5 ms for representable timings, with exceptions reported rather than hidden. Test engine-specific limits and rounding.
- Target at least 70% reduction in manual timing work on the chosen evaluation set compared to baseline. This is a success criterion to test, not a promise.
- DSP-only profile has no required GPU or neural model, caches reusable data, and remains usable on the weaker PC. Record wall time and peak memory to choose practical search widths/hop rates.
- Preserve notes, drafts, source media, append tags, background paths and backup safety on timing-only edits.

## Research sources

1. Bello et al. (2005), A Tutorial on Onset Detection in Music Signals: https://doi.org/10.1109/TSA.2005.851998
2. Böck and Widmer (2013), SuperFlux / vibrato suppression; librosa implementation and multiband/onset backtracking: https://librosa.org/doc/0.11.0/onset.html and https://librosa.org/doc/latest/auto_tutorials/03-advanced/plot_superflux.html
3. Driedger, Müller and Disch (2014), Extending Harmonic-Percussive Separation of Audio Signals: https://zenodo.org/records/1415226
4. SciPy cross-correlation API: https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.correlate.html
5. Müller et al. (2021), Sync Toolbox, Journal of Open Source Software: https://doi.org/10.21105/joss.03434 and https://groupmm.github.io/synctoolbox/build/html/index.html
6. Ellis (2007), Beat Tracking by Dynamic Programming; time-varying tempo implementation: https://librosa.org/doc/0.11.0/auto_examples/plot_dynamic_beat.html
7. mir_eval onset evaluation: https://mir-eval.readthedocs.io/stable/api/onset.html
8. SciPy robust least squares: https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.least_squares.html
9. Fremerey, Müller and Clausen (2010), Handling Repeats and Jumps in Score-Performance Synchronization: https://www.audiolabs-erlangen.com/content/05_fau/professor/00_mueller/03_publications/2010_FremereyMuellerClausen_PartialSync_ISMIR.pdf
10. Ewert and Müller (2012), Score-Informed Source Separation for Music Signals: https://doi.org/10.4230/DFU.Vol3.11041.73

These publications support the candidate techniques. They do not establish an accuracy rate for TaikoLab on this user's punk/hardcore recordings. We need the local benchmark to know what works.
