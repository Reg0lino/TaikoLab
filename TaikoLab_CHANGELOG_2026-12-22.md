# TaikoLab changelog — development checkpoint, December 22, 2026

**Status:** Unreleased, current MusicXML/alignment development branch. This is a development record, not a release announcement or version bump. The previous documented package version was 0.2.2. Confirm current branch, commit, local changes and package version from Regs's Windows checkout. This record combines applied-patch history, posted logs, available sprint code snapshots and user playtesting; it is not a fresh verification of the full live repository.

## December 22 — Creative multi-measure grooves and musical structure

### Latest accepted direction: Creative Groove Chains
- Introduced the opt-in Groove-Aware (Multi-Measure Calls) phrase style (internal `groove_blocks`). Its objective is musical call/response for fast punk/metal, not embellishment of every bar.
- Reworked the failed native compound-burst approach into whole-bar triple-chain proposals spanning consecutive safe bars. Calls can replace ordinary mapped drum hits with musical patterns and rests; response bars retain the source groove. No source timing or meter alteration.
- At high triples setting with 8-bar cadence, aim for four call bars then four response bars; medium settings shorten the call cycle. Lower intensities space calls further apart. No triples at zero. A contiguous call requires at least two accepted bars; unsafe or protected bars interrupt it, not bridge it.
- Original generic triple-chain shapes include repeated groups of three sixteenth-note strikes with intervening rests, ending with shorter punctuation and recovery. Hard favors homogeneous color patterns; Oni/Ura may vary colors when complexity permits. Sliders still influence selection and limits; double, quad and stream controls are deliberately not active in this experimental triple-chain mode. Other modes remain available.
- Added rejection analysis: scheduled vs committed calls, call/response bars, selected compound patterns, rejected bars, reasons and sample physical gap/NPS/grid budgets. This is essential: a recognized groove does not guarantee a usable phrase.
- Retains actual fills, manual edits, strict-source policies, protected accents, rolls/tremolo, non-drum provenance and explicitly requested cymbal-full modes. Creative calls may omit/recolor ordinary drum notes in non-strict authorized arrangements.
- **Latest user test:** after applying the Creative Groove Chains change, Regs reported substantially better results, lots of triples with breathing room, and intends to experiment with sliders. This is qualitative acceptance, not confirmation of full-song statistics or universal recognition. Do not revert to previous failed per-bar patterns.
- Relevant delivery: `Apply_TaikoLab_Creative_Groove_Chains.py`. Preceded by `Apply_TaikoLab_Fast_Punk_Phrase_Spacing.py`, corrected `Apply_TaikoLab_Multi_Measure_Groove_Calls_v2.py` and `Apply_TaikoLab_Double_Pace_Groove_And_MusicXML_Folder.py`. The original Multi Measure patch failed a schema anchor and wrote nothing; do not reapply it.

### Fast-groove development history and lessons
- Initial native fast-driving/gallop patterns produced too many disconnected doubles, random triples, no space and excessive color switching. Particularly undesirable at measure openings. Lower slider values alone did not fix phrasing.
- Initial multi-measure implementation sometimes scheduled calls but rejected every proposal. Source note preservation and physical timing limits made desired triple chains impossible when treated as edits to an intact dense beat.
- Added logical double-pace recognition for slow-notated dense grooves; distinguish arrangement pulse from source quarter BPM. Preserve source bars, meter and playback times. Do not confuse this with actual alignment or rewrite the score to obtain a preferred tempo.
- Pathetic (blink-182) is the key fast-punk/half-time transition benchmark with known usable source drums. Prior reports showed eight recognized runs, 54 recognized bars/50 eligible, but little or no consecutive triples; one block run had eight scheduled calls, zero committed calls, 28 rejected bars and 22 response bars. Latest creative change addresses that bottleneck; acquire a new report to quantify it.
- NOFX Lori Meyers was rejected in practice as a groove benchmark: 56 output bars, source base BPM 96.5 (81–384), GP/MIDI/output 57/58/56, weak matching and zero passed feature bars (40 below 100 BPM, 14 no backbeat, one tom fill, one off straight grid), no fallback because block mode preserved source. User confirmed MIDI was wrong. Do not use this to tune thresholds globally.
- NOFX Linoleum and 180 Degrees had troublesome source timing (Linoleum intro/long pause, 180 Degrees initial timing). The old manually repaired 180 Degrees chart is useful as a subjective reference only, not a clean automatic-pipeline benchmark.
- Silent Jealousy was reviewed as a reference for general chart-design qualities in the fast first half: triple chains, contrasting straight sections, recovery, color progression. Do not transcribe/copy its chart. The later guitar solo was excluded from the musical design discussion.

### GP section motifs and rolling triples
- Added fuzzy normalization of authored GP section labels and compatible-phase matching across repeat sections: verse, chorus, pre/post-chorus, interlude, main riff, bridge, break, breakdown, solo, outro, numbered instances and label variants. Section labels are evidence, not proof of identical music; matching drum signatures and protected-bar checks still matter.
- Motif selection aims to repeat or rhyme similar rhythmic positions in successive verses/choruses, with modest variation, instead of independent random placement. Explicitly keep different section roles distinct and respect source-play order, fills, unequal-length sections and unresolved mappings.
- Section Motifs first recognized labels but returned `no_compatible_repeats` with zero reused choices. Follow-up refined compatibility. On No Cigar latest posted classic run: 11 markers, 0 unresolved, three repeated-section matches, 25 compatible phases, five candidate section pairs, 44 phase pairs. Oni reused 13 choices, nine exact motifs, three rhythm motifs. Hard reused 13 choices/12 exact motifs. Easy had no reused choices. User noticed repetition and variation.
- Added rolling middle-triple refinement, preserving useful surrounding beat anchors/punctuation rather than indefinitely adding isolated bursts. No Cigar classic run reported 11 changed rolling-triple bars Hard, 13 Oni, 12 Ura. Protected/authored bursts and incompatible pockets remain excluded.
- User-approved example concept for a midtempo punk beat: connect a middle triple to nearby hits so it rolls onward (e.g. `d--k-ddd-d-k--`, variable spacing/colors), rather than repeatedly placing `d-d-k--ddd-k--`. Doubles and quads need contextual punctuation/another group rather than orphans. A rest is still desirable when it serves a phrase.
- Deliveries: `Apply_TaikoLab_Connected_Bursts_Build_Report.py`, `Apply_TaikoLab_GP_Section_Motifs.py`, `Apply_TaikoLab_Rolling_Triples_Motif_Refinement.py`.
- No Cigar (Millencolin) became the successful slower-punk benchmark. On consistent audio/MIDI/GP/XML: 107 output measures, approximately 158 BPM, nine confirmed repeating runs (eight fast-driving/one gallop), 72 recognized bars, 66 eligible on Hard/Oni/Ura. Earlier Add Bursts gave 942 Oni / 967 Ura in a successful build; classic+section-motif/rolling-triple result 889 Hard / 911 Oni / 923 Ura with good feel. These runs have different settings/engines; counts are not controlled A/B scores.
- Shape Hits deliberately cannot invent new hit times; its output on No Cigar was too slow and sparse for this user's Hard/Oni preferences (808 Oni / 822 Ura, zero native additions). Useful as a conservative option, not the preferred creative default. Classic is musically good but historically random; retain it as fallback and improve section-based placement.

## December 21–22 — Groove recognition, rhythm generation and musical BPM

- Added source-aware groove families (gallop, fast-driving, midtempo rock), sustained repeating-run recognition, backbeat evidence, course-aware density/recovery, native shaping and connected creative expansion.
- Fallback for normal groove modes changed to **Classic Phrases + Pockets** (formerly Hybrid / Both (Phrases + Pockets), internal `hybrid`). Do not substitute Musical Hybrid / Anchored Motifs (`musical_hybrid`): user prefers classic's pattern grammar. Multi-Measure Calls intentionally preserves source in unsafe or unrecognized passages instead of cluttering the response with fallback bursts.
- Renamed confusing phrase modes, kept original mode semantics and section/manual protections. Recognition first rejected nearly everything, causing grooves to fall back; backbeat and early-downbeat recognition improvements helped. Logs distinguish recognition, eligibility, changes, native versus fallback, protection and course restrictions.
- Dumpweed: 121 output bars, first pass zero recognized runs despite musical chorus; later audit identified three fast-driving chorus runs, bars 44–47, 76–79, 84–87 (12 recognized), approximately 203–208 BPM. Useful mixed-tempo transition/recognition benchmark, not the best uninterrupted fast-groove example.
- Navigating between Builder/Customizer previously triggered repeated arrangement logs; added navigation-safe cached reads rather than rerunning the arranger. Verify new arrangement only happens on deliberate build/rebuild/preview. Added build-report support so GUI users do not have to infer behavior from server HTTP messages; verify reports on both pages and persisted build provenance.
- Musical tempo audit evaluates 0.5x/1x/2x candidates without changing analysis; direct backbeat scoring alone missed Don't Leave Me. Arrangement pace audit pairs compatible adjacent 4/4 source bars into logical units, then pattern pace uses those units without changing source grid/reference/export. Don't Leave Me audit: 173 source bars → 102 logical units, 71 pairs in fast regions; approx. 281–298 source BPM → 140–149 logical BPM. User confirmed a more playable result, though groove upbeats could feel half-time; one MIDI had inconsistent hi-hat/ride evidence.
- Do not treat all fast source BPM as erroneous. Actual fast rock at ~200 can be correct (Anthem Part Two, Eyeless, Pathetic). Double/half-time notation, performance feel, section-level groove pulse, and audio alignment are separate concerns.
- Dammit old backup: 151 source bars, ~219 BPM, zero pace pairs, no retained spans and no GP hints; still unresolved. Silver and Cold old backup: 335 source bars, GP 334, MIDI/GP 3/4, common source tempo 270; musically often compound-feeling, not safe to divide blindly. Toxicity is correctly represented in 6/8 (144 source bars and GP bars, retained spans 144, tempo ~114–127); use as compound-meter control. Do not force compound time into 4/4 or halve its tempo by default.
- Key deliveries: Musical Tempo Audit, Arrangement Pace Audit, Logical Phrase Pace, Groove Aware Sprints 1–3, Groove Fallback Fix, Chart Navigation Classic Fallback, Backbeat Groove Recognition, Groove Recovery Space (all Apply_TaikoLab_* scripts).

## December 21 — Drum fidelity and chart controls

### Strict drum fidelity
- Added cached per-stage drum coverage tool, reports occupied core cells vs distinct source hit targets, shared simultaneous hits and multi-onset collisions separately. Stage chain: mapper, source_fusion, roll_pool, spacing, density, phrase_priority, ergonomic, patterns, final. JSON/CSV saved to workspace. Counts of occupied targets are not counts of separate output notes.
- Strict Oni should preserve as many representable authored kick/snare/tom and relevant crash/unknown onsets as possible; density/phrase simplification must not delete authored core fills because a low note budget was expected. Ura adds challenge only when source policy permits. Cymbal policy still controls hat/ride.
- Eyeless improved from 1440/1450 core cells (10 missing kick targets after flam merging) to 1450/1450; 2153 occupied core hit targets; no worst bars. Anthem Part Two v3 improved from 951/952 core cells to 952/952; 1135 occupied core hit targets, no worst bars. Prior Anthem versions varied: v2/test3 full 951 cells, older base lost one at patterns or ten more final; v3 previously lost one at spacing.
- Authored pair preservation, flam handling, strict fidelity guards and collision-aware local subdivisions. Collision refinement patch preserved original meter/time boundaries, strict Oni/Ura only; reported 18 tests and five subtests passed. Actual audits showed no grid refinements on these two caches, residual core collisions remained: Eyeless 19 (seven >=35ms, several ~65ms), Anthem three (~36ms). Do not claim the collision issue is completely resolved or conflate simultaneity with dropped cells.
- Intelligent isolated cymbal inclusion remains work: do not include a repetitive hat/ride in the middle of gallops merely because MIDI has it; meaningful cymbals at fill boundaries may be appropriate if authorized. User wants many profiles to default hat/ride off.

### UI / profiles
- Reorganized Chart Controls Studio to group phrasing & arrangement, expression/limits, source detection and intro treatment, drum mapping. Removed obsolete “stem thresholds” terminology where mix/onset analysis is used; clarified tooltips and more-is-more slider directions where applicable, preserving mapping to backend values. Inline helpers only when useful.
- Grouped tom voicing/color balance/alternation, cymbal inclusion, ride and hi-hat policies. Tom pitch mapping changes color, not density; visible low-to-high pitch preview. Compact tom reset icon near K, shorter section-matrix tom layout, highway speed placed with phrasing. Theme consistency (no forced gray tom background); black-based green/red/blue dark variants. User approved compact changes.
- Profiles reworked toward meaningful arrangements and documented tooltips; user requested legacy profiles removed. Verify effective persisted values and per-course consistency before further default edits. New Ura is currently automatic/checkbox, not a full per-course card; actual derivation needs inspection.
- Chart Rebuilder metronome adjusted; user confirmed metronome good. Preserve accepted timing/editor state and audio settings. Chart DNA improvements, pattern-intelligence controls, tom voicing and profile catalog were earlier increments on this branch.
- MusicXML input browser folder remembered independently (latest double-pace/folder patch); live Windows verification remains desirable. Installer/package retry was requested; current final packaging success is not confirmed. Do not mark release ready.

## December 20–21 — Alignment and MusicXML foundations

- Source alignment moved toward explicit raw MIDI bar/tick geometry, retained output spans, GP mapping/reconciliation, exact bar references, class-aware one-to-one audits, phase diagnostics, local drift refinements and safe fallback. Untrusted raw/output index correspondence no longer silently overrides time signatures.
- MusicXML optional sidecar used to protect authored measure geometry and prevent unwarranted double-time bar splitting; validates performed navigation/geometry and onset agreement, stores SHA256 and verification. GP written-to-performed mapping verified when possible. E.g. No Cigar 107 authored bars, MIDI 108 (one empty tail), XML 100%/100% onset agreement; Dumpweed 121 authored, MIDI 122 (one empty tail), 100%/99.2%. When navigation unresolved, MusicXML protection declines gracefully.
- Initial protected-opening and edge anchoring explored for QOTSA A Song For The Dead, including 14 opening measures, preserving authored bars and locating drum entry. Final MX4b protected 210 authored bars, retained two dense bars, 100%/98.3% onset agreement; user judged overall timing not good enough to justify adjusting the entire song again. Park this case. XML agreement proves score correspondence, not recording alignment.
- Song examples: Eyeless much improved by ear (turntable intro, drums, double bass, slower breakdown; slight drift still possible); Anthem Part Two authored triplet fills improved; Question! time signatures and main sync improved; Suite-Pee tested; Radio/Video was good under strict drums. Aliens Exist pickup is a separate deferred “set first downbeat” grid issue, not a MusicXML test candidate.
- DP uses audio HPSS/percussive transcription in CPU path, optionally existing rescue (BeatThis!, harmonic HPSS, broken islands) on weak DP lock; class-aware one-to-one precision/recall and error percentiles reported alongside legacy nearest-hit/flux metrics. Phase audit searches nearby bar alternatives read-only; repeated drums can produce ambiguous matches. No alternative is not proof of good sync. Do not treat detected percussion as ground truth or claim global alignment targets without trusted audio anchors.
- MusicXML timing experiments yielded some structural benefits, not reliable universal audio alignment gains. User chose to pause deeper XML timing work while improving chart quality; now retains branch specifically for further MusicXML work later. Next XML extraction should target authored musical information (tuplets, fills, cymbal mapping, repeats/section geometry/dynamics where useful), not rerun endless timing adjustments.
- User uses matching MIDI+GP regularly; GP practically essential to section-aware workflow, MusicXML optional when available (Songsterr export). No new heavyweight ML/stem dependencies; HPSS is not a true stem. No FL Studio stem workflow.

## Validation / release status
- Latest positive user playtest is the new baseline, not a formal completion of all groove styles. Capture exact current commit and settings first. Full latest regression suite and installer release not confirmed. Prior focused successes are not proof against later regressions.
- Keep current branch until Regs elects to merge. Preserve accepted charts and archived versions; never delete the original audio or exported media to retest.
- Follow the companion handover for priorities, reproducible settings, diagnostic commands, remaining TODO, engineering workflow and invariants.

---

# Historical changelog (previous checkpoint, retained verbatim below)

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
