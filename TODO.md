# TaikoLab — Engineering Roadmap

**Checkpoint:** 2026-12-20, after `feat/chart-builder-rebuild` and T1 baseline collection.  
**Next branch:** `feat/midi-alignment-refinement` (create from merged `master` before starting work).  
**Owner:** Regs (product/design/playtesting); coding agent (implementation and regression protection).  
**Version:** currently 0.2.2; next release number/date not yet chosen.

This is the canonical active task list. See [HANDOVER.md](HANDOVER.md) for context, invariants, source locations and the exact continuation prompt; [docs/MIDI_ALIGNMENT_RESEARCH.md](docs/MIDI_ALIGNMENT_RESEARCH.md) for the original research and candidate methods. Check off a task only when code, regression tests and applicable local playtests are verified. Do not claim accuracy from proxy metrics.

## Priorities

| Order | Phase | State | Objective |
|---|---|---|---|
| 0 | A/B editor stability & file safety | User accepted; regression-protect | Preserve work and make editing explicit |
| 1 | T1 baseline capture | Utility complete, initial run done; truth set incomplete | Compare progress objectively |
| 2 | T2 canonical MIDI map, local scoring & pin repair | **Next coding sprint** | Correct known clock/score identity deficiencies without replacing everything |
| 3 | T3 DSP evidence, coarse anchors & solver refinement | Planned | Follow realistic live-band drift |
| 4 | T4 confidence-based correction & editor review | Planned | Minimize manual grid work |
| 5 | T5 difficult structural failures | Research only until justified | Handle missing/repeated material safely |
| 6 | Q/R/L recovery, UX, lyrics, release | Planned | Polish user workflow and robustness |

## Alignment refinement addendum — T2/T3 experiment order

Both MIDI and Guitar Pro accompany the recording in the primary workflow. Audio-only remains compatible, but is not the target of this sprint.

- [x] T2.1: pure immutable source-note/bar map and sparse class-aware one-to-one matcher; local Windows focused tests 16 passed, full suite 320 passed / 1 skipped. Production solver unchanged.
- [x] T2.2a: captured raw MIDI identity, selected legacy warp, file fingerprints and kept/split/clipped output lineage in local alignment.json; user reported tests passed (exact count not supplied).
- [ ] T2.2b1: source-aware two-pin repair on verified existing MIDI grids, exact pinned boundaries, immutable raw membership, preserve notes; ambiguous/clipped/padded selected bars reject, old/stale caches use labeled legacy path. Score-time fractions preserve source tempo inside bars. Full-mix evidence only; local confidence/class-aware transient acceptance is T2.3. Playtest on new import.
- [ ] T2.2b2: GP structure reconciliation and canonical quantizer geometry; prevent legacy output-index GP meter reassignment, keep deliberate overrides explicit and protect topology.
- [ ] T2.2: persist versioned score-to-audio map, exact source identities and source-to-output lineage. Reconcile MIDI/GP repeats, alternate endings, meter, role mappings and lead-ins before alignment. Preserve old caches and manual work. Unmarked pickups or mismatched structure must not be guessed.
- [ ] T2.2/T2.3: exact pins and authoritative MIDI geometry downstream; report local match coverage, residuals, alternate phase and uncertainty. Calibrate feature time coordinates (decode, FFT windows, filters, stems) with known signals. Finish T1 trusted anchors/holdout in parallel.
- [ ] T3.1: compare direct symbolic-to-audio alignment (Peter/Hu/Widmer 2026, https://arxiv.org/abs/2605.20014; Parangonar) with existing SyncToolbox/rolling DP in an isolated experiment; piano results are not rock validation. Use independent annotations and baseline/candidate diagnostics.
- [ ] T3.2: independent drum, bass and guitar evidence (optional vocal evidence if scored); estimate tuning/transposition, distinctive phrase/GP section landmarks, confidence-weight local sources, and use raw existing detector activations where useful.
- [ ] T3.3: bounded bidirectional time/rate search, exact constraints, robust monotone fitting; distinguish systematic instrument/attack timing from overall tempo drift. Candidate repair must win on withheld evidence and preserve accepted topology.
- [ ] T3.4: test recording-specific percussion templates seeded by strong matches; only consider constrained NMF or switching state-space/particle methods if cheaper alternatives fail. Never accept self-reinforcing unverified matches.
- [ ] T4: cached confidence review, selective repair, undo and independent TJA timing round-trip, as already planned.
- [ ] Resource budget: no new mandatory model or GPU install, no dataset downloads by the app, and no new dependencies for T2. Optional research packages belong in a separate environment until measured. Decode/cache only as needed; bounded sparse search, chunked features, selective fallback and measured wall time/peak memory/cache size on Standard CPU. Reject any major package-size increase without review. Use small opt-in subsets of public datasets plus synthetic fixtures and actual local rock recordings; no uploads or redistribution of the user's music.

This is a refinement of the existing roadmap, not a completed implementation or a measured accuracy claim.

## A/B — already implemented; retain as regression contracts

- [x] Shared tail cutoff across difficulties; chart-only trim with full original mix when fade unchecked, optional empty outro measures (0/2/4/8) for game playback, optional shortened/faded derivative.
- [x] Save As and export forward accepted chart snapshots; no unexpected arrangement rebuild.
- [x] Title, artist, arbitrary append tag; storage IDs separate from display names; artist/title WAV output with matching WAVE header.
- [x] Draft identity/save/open, overwrite confirmations, numbered backups and independent archive scopes. Basic unlinked-export detection. Full recovery is not done.
- [x] Preserve BGMOVIE/BGVIDEO/BGIMAGE and applicable offset metadata from the actual existing game TJA; keep SCENEPRESET selection independent and rebase relative paths for Save As.
- [x] Default preferred Oni, grouped/sorted project picker, custom dialogs for changed workflows, independent reference/music/hit mixers, click calibration.
- [x] Grid-locked full Chart Builder rebuild with cached analysis, course scope, keep/replace compatible manual edits, explicit preview/apply/discard and recovery.
- [x] Collapsible slider groups and footer actions; choosing slider profiles stages changes and disables live preview.
- [x] Region redraw/undo lifecycle, generated roll integrity and strict invalid manual-roll validation, balloon counts associated with original start positions.
- [x] Timing-only grid and offset edits do not regenerate notes. Existing note slots, rolls, shared geometry, undo and stale-response guards are protected.
- [x] Standalone optional migration for legacy game `audio_clean.wav` naming; dry run by default, backups, exact WAVE updates and conflict checks.
- [ ] Confirm and document the actual latest full-suite count and Windows/game smoke test on the merged commit. Older counts are historical, not current.
- [ ] Remaining targeted UI/metadata checks: ensure first-time append tag is intentionally optional/off if desired (Wizard currently has a checked default with v1 text); verify all remaining legacy dialogs before eventual redesign; review actual difference between slider profiles on diverse songs after alignment improves. Do not reopen these as broad sprints immediately.
- [ ] Review exporter legacy WAV cleanup with multi-chart folders; do not remove a media file still referenced by another chart. One-shot migration scopes references to the managed box, not the whole game library.
- [ ] Exclude generated benchmark reports, patch helpers, backups and local analysis data from release archives and normal tracked files. Do not delete local benchmark data. Already published history needs separate explicit authorization if ever purged.

## T1 — establish a trustworthy benchmark (finish alongside T2 preparation)

- [x] `Audit_TaikoLab_Alignment_Baseline.py` reads existing `analysis.json`, quantizer grid, overrides and draft snapshots. It emits `summary.csv`, `barlines.csv`, `baseline.json`, `anchor_review.csv`, `report.txt`. The first run audited 94 cached workspaces; raw grid proxy comparisons include substantial errors or structural differences, and no verified audio anchors yet. They are **not** measured true alignment errors. Duplicate versions/drafts are not independent samples.
- [ ] Preserve original baseline locally. Choose 6–10 distinct paired audio/MIDI recordings representative of straight punk, fast hardcore, double kick, live drift, breakdown/halftime, guitar-only intro, repeating grooves, mismatched version, and uneven/compound meter. Include successes and failures. Keep a few distinct holdout songs untouched by tuning.
- [ ] For each case record recording fingerprint, decoded PCM identity/sample rate/channel count, source MIDI/GP fingerprint, exact version, configuration, baseline commit, branch, hardware, and pipeline mode. Do not publish media, user paths, private session details or paid tab files.
- [ ] Annotate sparse trusted bar edges on the recording, with dense annotations only in problem sections. Use `anchor_review.csv` (zero-based boundary index; final index is last edge) and verify the actual downbeat, not the nearest drum event or current chart. Leave uncertain anchors blank. Source hashes in current audit reject stale cached analysis; T2 stable source IDs must support comparing the same anchor across alternative aligned analyses.
- [ ] Record manual correction count/time; not just note count. Collect baseline wall clock, peak memory, per-stage duration. Existing utility measures quantizer time, not full ingest runtime.
- [ ] Add a reproducible side-by-side benchmark runner (separate sandbox/workspace, no auto-export). Store raw/candidate timing, signed/absolute bar errors, holdout and per-section results, missing/extra source events, source/cache hashes, failure reason. Require baseline comparison even for rejected alternative candidates.
- [ ] Use lightweight synthetic fixtures with known warp/ground truth for automation, and locally held music for listening/engine tests. Never tune thresholds solely on the worst proxy in one song.

**Example T1 commands** (repo root, active venv):

```powershell
.\.venv\Scripts\python.exe .\Audit_TaikoLab_Alignment_Baseline.py
.\.venv\Scripts\python.exe .\Audit_TaikoLab_Alignment_Baseline.py --song "<workspace-song-id>" --every 4
# After independently filling trusted_audio_time_sec in a generated anchor_review.csv:
.\.venv\Scripts\python.exe .\Audit_TaikoLab_Alignment_Baseline.py --anchors "<path-to-reviewed-anchor_review.csv>"
```

The current baseline audit compares raw saved-grid times to raw reconstructed times and reports offsets separately; matching bar count/meter does not guarantee source identity. Do not infer causation from changes against saved drafts.

## T2 — next implementation sprint: immutable score geometry and truthful scoring

### T2.1 — inspect and isolate (small first patch)

- [ ] Re-read current `src/taikolab/ingest/tab_sync.py` from the new branch. The research inspected blob `0adb352d224f842b04fa90992c5a0d042342bd30` (also present at the 2026-12-20 checkpoint). Verify functions and tests before editing; don't rely on line numbers across revisions.
- [ ] Reproduce the pin-repair grouping flaw with synthetic MIDI bars of unequal hit counts, silence, late first hit, pickups, fills, 6/8, and a deliberately drifted output grid. Existing `sync_barlines_between_pins` can use equal-count hit slices or first-hit origins; neither reliably identifies a MIDI downbeat.
- [ ] Extract pure helpers for source score geometry and ordered event matching into e.g. `ingest/alignment/score_map.py` and `matching.py` rather than growing the monolithic importer further. Keep dependencies CPU-first using existing NumPy/SciPy where necessary, and pure tests where feasible.

### T2.2 — raw MIDI identity and versioned alignment artifact

- [ ] Capture source bar ID, score ticks (TPQ), start/end ticks, source meter, section/GP linkage and event identities as early as possible from MIDI. Assign musical fractions from score ticks, not from rounded audio times or current chart grid. Handle partial/pickup bars, tempo changes inside/at bars, variable meter, end clipping and silent bars. Keep explicit source-to-output one-to-many mapping when a source bar is split/clipped.
- [ ] Define versioned Pydantic schema and backwards-compatible serialized artifact (proposed `alignment.json` beside `analysis.json` or explicit optional field after evaluating storage/compatibility). Include source fingerprints, decoded reference identity, score events/edges, monotonic score→audio mapping knots, exact output bar edges, pin constraints, candidate diagnostics and solver/version parameters. Decide one source of truth; don't store contradictory clocks as authoritative.
- [ ] Resolve GP meter/section hints against raw score-bar IDs before output split/trim; stable mapping even with missing GP markers and offsets. MIDI and GP mismatch must be reported, not silently force meter changes.
- [ ] Integrate with `import_midi_aligned`, retaining existing fallback and cached `SongAnalysis` compatibility. Old projects without map can continue using legacy behavior marked as such; explicit reimport/recovery creates map when sources exist. Do not fake raw identities from warped hits.
- [ ] Keep source timing artifact immutable per analysis version. User pins stored separately as exact constraints; repaired mapping is a new candidate/version. `analysis.json` downstream aligned beats/regions/events must be consistent with selected mapping.
- [ ] Quantizer MIDI route: explicit source-identified accepted bar edges/meter authoritative; no unnecessary reconstruction or random meter inference; retain legacy audio-only heuristic. Add tests raw MIDI → analysis → quantizer → chart → TJA. Ensure all courses share grid and manual note slots/identities survive timing-only edits. If measure topology changes, report and require review rather than mapping blindly.
- [ ] Upgrade `sync_barlines_between_pins` to select exact source events per bar and match their fractional positions to audio; both pins hard constraints; empty/unreliable bars interpolate with uncertainty. Repeatedly repaired spans should not drift away from source bar membership. Old caches need explicit compatibility fallback, not invented certainty.

### T2.3 — metrics & candidate acceptance

- [ ] Replace or augment nearest-hit pooled kick/snare audits with class-aware **one-to-one ordered** match. Use existing monotonic matching helper as starting point. Separate simultaneous voices, allow missed score events/extra audio events with penalties, do not count the same transient twice. Kick-to-snare swaps must not score as correct. Report per-class precision/recall/hit match at 20/35/50 ms and signed residuals; distinguish jitter, systematic offset, and sustained drift.
- [ ] Per-bar/phrase confidence: match coverage, onset evidence strength, residual median/p95, competing-phase margin, local rate feasibility and missing evidence. Silence/ambiguous repeated rhythms must be unknown rather than successful.
- [ ] Inspect `_second_pass_flux_lock_and_audit`: previously defined/tested but no normal production call found. Evaluate behind candidate rejection rule; never wire as an unconditional extra pass. Replace global-only rescue triggers with local weak-window detection while retaining global sanity checks.
- [ ] Add deterministic synthetic tests: constant offset, smooth tempo ramp, abrupt change, local phase slip, same repeated rhythm with shifted bar, doubled kick events, omitted/extra hits, drumless intro, odd meter, pickup, section boundary/missing version, and outlier. Check strict monotonicity, exact pins, one-to-one match and reliable unknown classification.
- [ ] Candidate acceptance must compare old and new on the exact same feature evidence and independent anchors/withheld evidence where available. A candidate that fits its own scoring observations is not proof of beat accuracy. Never auto-accept a structural difference; preserve baseline candidate and diagnostics.

**Exit gate T2:** source IDs and pins survive import/rebuild, quantizer doesn't drift from valid accepted edges, no old regression failures, synthetic alignment and pin tests green, measured local comparison with explicit caveats. If old projects lack source data, safe fallback without destructive migration.

## T3 — no-new-ML evidence and robust live-tempo solver

### Evidence/cache
- [ ] Establish clearly named independent DSP-only alignment path. Standard (CPU) currently may invoke Beat This and ADTOF; do not describe Standard as ML-free. Maintain existing Standard/ML modes. Lazy imports and optional models must not become required for DSP-only alignment.
- [ ] Decode once to lossless reference PCM, cache by source content fingerprint plus decoder settings/rate/channels and duration. Detect replaced same-name source. Separate cache version from output filename; never silently reuse an old recording.
- [ ] Expand two-band 5 ms positive spectral flux to low kick, drum body, mid attack, high/cymbal and optional harmonic/guitar-bass activity. Compare full mix, HPSS and optional real drum stem; use per-band normalization/local noise floor, leading-edge onset refinement, SuperFlux where useful, silence handling. Preserve signed timing and avoid smearing short kick attacks.
- [ ] Add optional user-supplied separated stems (e.g. FL Studio) as distinct input/analysis assets with timing/length validation and clear audio source labels; analyze instrument-specific transients and vocals/bass/guitar contributions when useful. Do not normalize/mix them into the exported full mix by default. Test offset between stems and mixture, absent stems, decode/caching.
- [ ] Evaluate CPU HPSS versus real isolated drums, FFT features and optional Demucs on GTX 1080 / RTX 3050, recording quality and actual time/memory/VRAM. Keep safe 0-VRAM fallback; no new neural dependencies, no forced model download. Don't assume stem quality equals alignment quality.

### Coarse matching and solver
- [ ] Create multi-rate score templates per class/instrument and use FFT normalized cross-correlation over plausible 4–16-bar phrase/section windows. Retain several plausible candidates (not just top peak), especially repeated punk grooves; use musical order, meter, fills and harmonic onsets to disambiguate.
- [ ] Reuse SyncToolbox chroma/onset DTW as coarse structural prior and local tempogram/rhythm as tempo prior. Chroma is not exact drum timing. Handle half/double time explicitly from source meter and source identities.
- [ ] Upgrade rolling DP to bounded multi-hypothesis **time-and-rate state beam**, with anchors from future/past evidence, local rate continuity/smoothness only where justified, adaptive window and local recovery when weak. Existing solver collapses prior rate histories at each time state and follows current best center; can lose correct repetitive-phase alternatives.
- [ ] Use monotonic piecewise score→audio warp with exact pinned constraints, reasonable rate/tempo bounds, structural break flexibility. Robust Huber/soft-L1 residual fitting with local event class/deviation and optional beat-level knots only if evidence supports them. Do not chase every human expressive early/late drum hit with tempo jitter.
- [ ] Compare baseline vs candidate side-by-side; measure actual errors against annotated and withheld anchors plus alignment plausibility and computational cost. Keep fallback and reject unjustified changes. Make solver experimental/opt-in until it wins on holdout, then choose default deliberately.

## T4 — confidence-driven editor repair and export verification

- [ ] Build a lightweight alignment report endpoint reading cached timing/evidence. Overlay only questionable ranges on graph by default; labels for supported, review, insufficient evidence, structural conflict with reason and confidence.
- [ ] Add Next/Previous Timing Issue (jump/loop a few measures) and inspect error details: original/alternative candidate, bar count/meter, matching classes, signed residual, competing musical phase. Independent reference clicks, chart clicks and optional band/drum-stem audition.
- [ ] Add non-destructive Auto Repair All that repairs high-confidence spans only, previews before/after on an unchanged arrangement, keeps all previously locked pins, rejects ambiguous fits and preserves note/roll fractions and sections. Commit one Undo and recovery checkpoint; discard returns exact old chart. Never export automatically.
- [ ] Improve pin workflow: automatic suggested anchors, lock/unlock, local solve with exact boundary and optional nearby confidence; avoid asking user to drag every bar. Grid tool and highway should reflect same absolute audio timeline. Tempo map and musical phrase offsets remain distinct.
- [ ] Independent TJA timing reconstruction: parse OFFSET, BPM/BPMCHANGE, MEASURE, DELAY, slots, tempo changes and branch nuances; compare exported measure/note audio times against accepted chart and report serialization drift. Review current TJA writer smoothing and drift corrections; don't sacrifice intentional timing. Preserve unrelated headers/comments and imported unsupported commands.
- [ ] Validate in actual YataiDON/OpenTaiko, including leading silence, negative/positive offset, first note, last note, partial bars, early result screen, long-song drift, chart-only tail, fade audio sample alignment. Separate game playback latency/calibration from chart offsets.
- [ ] Only after T4 confidence and holdout accuracy, consider enabling improved solver by default for MIDI builds. Older projects keep known alignment until explicit migration/repair.

### Acceptance goals (targets, not measured promises)
- No bar-order/count regressions for recordings known to match; same or better performance on previously good songs.
- Independently annotated high-confidence barline median absolute error ≤15 ms, p95 ≤35 ms as initial targets, report max and low-confidence zones.
- Track one-to-one hit metrics within 20/35/50 ms separate from barline residual. Never omit bad windows or evaluate only fitting hits. Independently checked holdout count sufficient for conclusions.
- Pins exact, grids monotonic and identical across difficulties; accepted notes/manual edits, sections, source media and export metadata intact.
- Editor-to-export difference ordinarily ~2–5 ms for representable cases, report engine/format limits and exceptional cases instead of silently rounding.
- Target ≥70% reduction in hands-on alignment time versus baseline for selected tracks; record actual manual time rather than promising it. CPU/MEM runtime usable on weaker PC. No required new ML/GPU.

## T5 — optional research after T2–T4

- [ ] Detect structurally mismatched versions (missing or repeated verse, live intro, radio edit, half/double patterns) with penalized graph/skip/repeat alternatives only at musically plausible boundaries. Flag ambiguity or wrong recording; never stretch missing music over neighboring bars.
- [ ] Test repeated-section self-similarity independent anchors and constrained score-informed spectral templates/NMF if ambiguity remains. Numerical optimization, not pretrained ML. Do not add complexity unless holdout metrics justify it.
- [ ] Later revisit a viable audio-only fallback for accessible rhythm extraction; MIDI remains the primary workflow for the owner's live-band library. Never present audio-only accuracy as comparable without evidence.

## Q — project recovery, file safety and metadata

- [ ] Read-only orphan audit: classify valid workspace+draft+export, workspace-only, game-only, draft pointing to missing analysis, mismatched IDs, multiple matches, broken WAVE, unavailable external BG, and missing MIDI/cache. Use exact filesystem identity, safe encoding and unambiguous chart IDs; no title-only deletion. Existing unlinked-export endpoint is not the recovery system.
- [ ] Recovery workflow: review evidence, recreate a workspace from an exported TJA/audio only after confirmation (mark as imported/recovered; no fake original pipeline analysis if MIDI missing), restore from known backup or choose source. Reconnect draft only if identity matches; preserve chart notes/timing/metadata and original media. Generate fresh ID if collision, support cancel/dry run and audit trail.
- [ ] Backup browser: inspect dated workspace, chart-rebuild and game archives, restore one selected item with collision review, .bak version lineage, compare metadata (including background path) and chart contents. No accidental overwrites. Plan disk usage/retention with explicit user choice.
- [ ] Validate full media reference graph before renaming/deleting legacy WAVs or videos; preserve shared references and relative paths. Improve overwrite transaction atomicity, rollback and path checks (Windows junctions, case collisions, long/unicode paths, cp932/UTF-8 BOM, missing files, multiple TJAs). Keep external VideoLibrary untouched.
- [ ] Add asynchronous stale-result and unsaved-changes protection for project switches beyond current Chart Builder guard; prompt Save Draft / Discard / Cancel. Review every remaining native browser alert/confirm/prompt, replace with consistent app dialogs and keyboard/accessibility support.
- [ ] Unify naming, box.def and metadata in Wizard/editor/export; optional append text with no automatic title tag unless requested; stable internal IDs and filename collision suffix separate. Ensure alphabetical grouping and tooltips survive.
- [ ] Investigate residual slider profile effectiveness only after matching grid is improved. Add note count/pattern diagnostics to compare actual output profile changes by course, not merely slider numbers. Preserve existing profiles and section rules.

## R — long-term interface redesign, performance & release

- [ ] Observe actual graph/grid workflow first. Keep two distinct editing modes: Timing (calibration/grid/pins, no arrangement mutation) and Arrangement (notes/section/Chart Builder, explicit rebuild). Use collapsible categories and compact defaults; high-contrast dark palette, light text, clear outlines, restrained corners, tooltips, adjustable UI scale, keyboard navigation, persistent preferences, and responsive 1440p layout. No wholesale redesign until solver work stable.
- [ ] Auto Builder: logical input/identity/export/audio analysis/arrangement categories, sectioning source and MIDI/GP validation, collapsed advanced knobs, clear review before build/export. Reuse saved profiles and persistent build monitor. Distinguish stem model vs CPU HPSS vs no-ML DSP mode. Never silently change chart mid-selection.
- [ ] Section Builder: simpler selected-range display, collapsible Source/Timing/Patterns/Density/Thresholds, explicit builds and scope; keep Section Matrix advanced view and manually defined section boundaries. Clear on-page pending state, undo/redo, preserve sections on timing edits. 
- [ ] Graph-first: zoomable waveform, transient markers and MIDI ghost notes, density/meter/tempo overlays optional, pin-related gestures, section loop and issue navigation. Show conflicting evidence rather than clutter; compare candidate timings A/B.
- [ ] Review renderer performance at 144 Hz, cached event flattening/state invalidation, visual/audio scheduler drift, F8 FPS HUD, latency, region disposal, resize and long charts. Avoid changing working scheduling without tests. Test actual weak CPU and GPU modes.
- [ ] Get actual lyrics engine support, inspect existing user TJA editor feature gaps (e.g. measures, tempo/meter, scroll/gogo, branch support, style, lyrics) before implementing. Retain unsupported commands losslessly; never silently strip.
- [ ] Packaging: retain Standard/ML split, verify optional deps, clean installs/upgrades for both PCs, local Python 3.12/uv setup, WebView2, Windows Torch preload issue. Exclude all local artifacts (not merely gitignored): alignment_benchmarks, backup/archive dirs, one-off Apply_/Fix_/Prepare_ .py and .ps1 scripts, private media/logs/settings. Review both zip builder and updater exclusion lists. Test expected archive contents and update keeping workspace/drafts/preferences.
- [ ] Lightweight optional updater notification against GitHub Releases; no automatic install/overwrite; update only from stable user-selected channel. Existing UPDATE_TAIKOLAB.bat downloads master; avoid experimental branch in normal deployment.
- [ ] Preserve existing theme/UI scale, key shortcuts and user local release draft; version bump/tag only on explicit release decision with tested release notes and validation.

## L — synchronized lyrics in TJA (planned, not currently implemented)

- [ ] Identify exact lyric support in current YataiDON and OpenTaiko versions; inspect documented TJA lyric directives, external timed lyric references and actual engine parser/playback behavior, including supported encoding, timing granularity, multiline, empty/clear and course behavior. Use real small test fixtures written by the developer. Do not guess syntax or claim both engines implement identical features.
- [ ] Inspect current TJA import/export lyric preservation (unknown header/command behavior). Before writing lyrics, guarantee an edit or re-export does not drop existing lyric headers, directives, timing, external lyric references or unrelated metadata. Add round-trip tests, including encoding and relative paths.
- [ ] Add optional versioned `LyricCue`/lyric track model with text and absolute audio times, optional end time, language/source provenance; never store lyric contents in telemetry or public benchmark. Provide import from user-supplied .lrc, .srt, .vtt or pasted text/timed cue list. Validate encoding, timestamps, overlap/nonmonotonic cases and line breaks. Lyrics are optional, no mandatory ML or external paid service.
- [ ] Provide a timing UI in the graph/editor (cue markers, audition loop, tap/drag cue starts, text editor, snap to playback or beat optionally, nudge/offset, preview as displayed). Keep lyrics in audio coordinates independent of arrangement slider changes and chart-grid rebuilds. Support intentional global retiming only with explicit semantics; preserve timestamps when changing grid for the same recording. Clarify lyrics in relation to chart offset, full-audio tail vs trimmed/faded audio and intro/outro.
- [ ] Choose engine-compatible output (inline or external as actually verified), with independent serialization tests and cue timing reconstruction. Merge with BG/SCENEPRESET/other headers rather than strip. Use separate lyric sidecar filenames if needed, no overwrite without review/backup. Option to preserve existing lyrics, replace selected track, remove only explicitly.
- [ ] Future enhancements: align user-supplied lyrics to MIDI vocal phrasing/timing if available; optional cue suggestions from existing vocals/score structure, not a new mandatory speech-recognition dependency. No automatic fetching/distribution of copyrighted lyrics; local user-supplied text only unless appropriate permission/licensing. Separate optional lyric editor from core alignment sprint.
- [ ] Playtest at least one song with multiple cues, leading offset, blank/clear, tail/fade, special characters, and export/reimport in both engines where supported. Document unsupported behavior rather than invent compatibility.

## Current completion checklist

- [ ] Run full suite after merging and after every patch; exact count and skip rationale.
- [ ] Work on `feat/midi-alignment-refinement`, not master.
- [ ] Start T2.1: inspect authoritative source and write focused pure synthetic reproductions for immutable score membership and one-to-one matching. Do not start with a wholesale solver/UI rewrite.
- [ ] Keep documentation current, stop on failing tests, get user playtest where behavior matters, then commit/push the chosen incremental patch.

- [ ] T2.2b2: GP written-to-performed meter reconciliation, explicit simple-repeat candidates, safe source-to-output projection, no positional GP meter override when source map available. Uncertain GP section/articulation hints remain legacy-compatible and are flagged; no guessed structural correction. Read-only existing-song audit via taikolab.ingest.alignment.gp_reconciliation. Validate local full suite and odd-meter import before marking complete. Next: authoritative quantizer and structural/audio confidence.

- [ ] T2.2b3: persist accepted MIDI output spans in analysis, validate against downbeats/meter regions, bypass heuristic splitting/filtering/end extrapolation when valid. Explicit user overrides and legacy projects retain precedence. Structural audit now explains stale binding. No raw subdivision or solver changes yet. Validate odd-meter real-song regression and full suite before marking complete.

- [ ] T2.3a1: retain auxiliary onsets for alignment only; constrain unsupported pre-drum rescue rates, protect compressed prefix without moving its anchor, compare bounded earlier phase alternatives using class-aware independent whole-song/third scores at 35/15ms, log missing raw measures/note-ons. Validate Eyeless and Question! regression. This is not a full structural mismatch solver.

- [ ] T2.3a2: authored pre-drum opening constraints enforced at initialization, rolling DP, rescue and final export; full-mix onset seed, reject pre-zero/collapsed openings, retain first core bar, reject incompatible candidate instead of dropping source measures. Real-song regression Eyeless required; not a general structural edit solver.

- [ ] T2.3b1: bounded local hinge polish after warp selection (max 30ms, no topology changes, protected intro/outro, exact class-aware matching and independent flux improvement, reject global regression). One-to-one 20/35ms recall/precision, class counts and low coverage; audio detection is not ground truth. Next: structural phase/version mismatch alternatives and independent benchmark.

- [ ] T2.3b2: MIDI-supported mixed subdivisions; beat-relative evidence in fresh MIDI imports, require distinct ternary positions, retain compatible straight/ternary grids without meter or barline changes. Real-song validation: Anthem Part Two, straight and triplet fills.

- [ ] T2.5: read-only structural phase review; class-aware ±1..8 output-bar alternatives on four-bar windows, compatible retained meter/geometry, two-half corroboration and competing-phase margin; repeated/weak evidence is ambiguous or unknown, adjacent same-shift windows indicate review only. Optional structured phase_audit in alignment.json. No warp changes. Validate Song For The Dead / correct songs and benchmark before proposing correction.

## Pattern intelligence — sprint 1

- [ ] Validate Set Don/Ka, undo/redo, and read-only Chart DNA report in Windows.
- [ ] Confirm group metrics are stable under equivalent grid subdivisions; current grouping threshold is an eighth-note gap or closer, not a difficulty rating.
- [ ] Next: generator pattern families, phrase/fill-aware scoring, ergonomic density limits, then redesigned profiles and profile inspector.
- Keep MIDI/audio alignment, source policy, and existing generation settings unchanged in sprint 1.

## Pattern intelligence — sprint 2

- [ ] Validate opt-in Source-Locked Patterns, separate stream density, and optional Ura build/export.
- [ ] Next: phrase/fill-aware onset selection, physical strain scoring, and rebuilt profiles.

## Pattern intelligence — sprint 3

- [ ] Validate Evidence-Guided Phrases on Mutt and an odd-meter chart.
- [ ] Next: pattern transitions, stamina and playability scoring, then profiles.

## Pattern intelligence — sprint 4

- [ ] Validate Musical Hybrid and adaptive hats on Mutt; compare Chart DNA by course.
- [ ] Next: pattern transitions, stamina and playability scoring, then profiles.
- [x] Editor: independent chart-synced metronome, follows each authored BPM and meter, accent downbeat, audio toggle/volume, playback/seek/loop synchronization.

## Chart Rebuilder polish

- [x] Grid metronome, Half-time/Every beat, separate volume.
- [x] Chart Rebuilder labels and bounded pattern previews.
- [ ] Verify metronome live (variable BPM, loop, seek, speed, global offset) and preview layout.
- [ ] Next: default profile overhaul on successful Hybrid engine.

## Chart profile catalog

- [x] Eleven starter profiles, including eight-bar call and response; legacy and saved profiles retained.
- [x] Shared profile selectors in Auto Builder, Chart Rebuilder, Section Builder and Section Matrix.
- [ ] Play-test starter profiles and tune against user-authored profiles and Chart DNA.
- [ ] Future: promote selected user profiles, refine descriptions, and consider additional local-only controls.

## Tom voicing

- [x] Pitch-aware Don/Ka threshold, faithful/creative/legacy modes and alternating toms.
- [x] Global, profile and per-section editor controls.
- [ ] Validate on Toxicity, Chop Suey, Converge and Slipknot; compare retained MIDI tom pitches.
- [ ] Next: MX1 optional MusicXML parser and diagnostic.
