# TaikoLab — Current TODO
**Checkpoint: December 27, 2026 | Working roadmap | Next: Sprint 10**

This supersedes the older sprint ordering, not the engineering history. Keep the successful MIDI/GP/MusicXML, groove and editor baselines. Continue on the current working branch; verify actual Git status before applying patches. Do not change branches, release versions, or dependencies without an explicit decision.

## Completed / user-verified
- [x] Multiple-selection dragging, including global Ctrl+drag selection and group movement.
- [x] YataiDON audio startup fix: two-second simulator-only PCM preroll, compensated OFFSET/DEMOSTART. User confirmed playback works.
- [x] Preroll setting persists in workspace; Timing sidebar applies/removes it and saves/exports without regenerating notes.
- [x] Global Space play/pause across editor controls (retain actual text entry and modal keyboard behavior).
- [x] SHIFT ALL directly above highway beside Copy/Paste/Delete/Clear: disabled outside Grid, amber when active, synchronized with sidebar. User confirmed it works.
- [x] Grid-locked rebuilding, explicit preview/apply/discard; preserve manually corrected gridlines.
- [x] Unified diagnostics and dockable sidebars, shared history view.
- [x] Cross-difficulty selection/section transfers, selection rhythm/color tools, difficulty-aware undo/redo.
- [x] Existing workspace picker in Auto Builder, file safety/backups, shared cutoff and chart editing.
- [x] Fast multi-measure groove calls finally produced enjoyable triple chains with breathing room; keep this baseline.
- [x] GP section motif matching and rolling triples have shown actual reuse and playable midtempo results.

## Sprint 10 — Ura, UI cleanup, diagnostics (immediate)
- [ ] Trace why Oni and Ura frequently generate identical charts.
- [ ] Ensure the independent Ura Auto Builder course uses its own follow/source policy, density, groove sliders, complexity, variation and applicable settings through build and rebuild.
- [ ] Explicitly distinguish intentionally identical strict-source or identical-settings charts from accidental copying. Do not force differences where source policy forbids them.
- [ ] Remove Copy Oni to Ura from Auto Builder; retain intentional course duplication in Course Manager.
- [ ] Add internal Close button to Quick Arrangement.
- [ ] Save exported diagnostic logs to TaikoLab/logs instead of Downloads.
- [ ] Verify optional title tags and display names are clean; avoid renaming existing workspaces automatically.
- [ ] Classify nonfatal warnings versus genuine errors, e.g. Schism's synctoolbox SyntaxWarning.
- [ ] Give progress feedback during long alignment rescue operations; don't claim the observed warning caused the stall.
- [ ] Show actual per-course native groove/fallback, effective settings and, where available, section/bar provenance in build reports.
- [ ] Continue targeted tooltip fixes.

### Sprint 10A — Patch delivered, awaiting PC test
- Ura explicit Hori targets (13.5 NPS / 45 ms with stock YAML); legacy omitted values retain the former calculation.
- Creative built-in profiles receive separate Ura pattern and color variation starting points; fidelity presets keep disabled pattern families disabled; saved explicit user settings remain unchanged.
- Whole-course locked Ura rebuild detaches an old Course Manager source link; ordinary copy and reload remain intentional. Note layout comparison and effective limit diagnostics distinguish genuine matching results from source links.
- Removed redundant Auto Builder copy button, added guarded Quick Arrangement Close, local diagnostics export, warning classification and elapsed progress. Test on PC before marking complete.

### Sprint 10B — Advanced Hori/playability settings (new)
- Add a collapsed Advanced Playability card to Auto Builder and Quick Arrangement, with Easy / Normal / Hard / Oni / Ura columns and direct NPS target + minimum gap (ms) inputs.
- Preserve existing defaults (2.2 / 3.8 / 9.0 / 11.5 / 13.5 NPS and 240 / 135 / 65 / 55 / 45 ms). Expose blast BPM threshold (215) and minimum roll duration (0.35 s) as shared settings.
- Audit legacy min_note_gap_ms (55) and prefer_stick_alternation (true) before exposing either; current inspected arranger paths use per-course spacing instead and neither field is referenced outside the config model in the inspected files. Do not ship inert controls or impose a global 55 ms clamp on Ura.
- Persist per-song/profile overrides, show inherited defaults, support reset per field and all, and keep staged preview/apply/discard semantics. Separate baseline max NPS from percentage density and section overrides; expose effective values, not a misleading hard ceiling.
- Test extreme and conservative Ura settings, legacy workspaces, independent Oni and Ura rebuilds, strict sources and odd meters without re-alignment.

## Sprint 11 — Musical tempo / odd-meter support (high)
- [ ] Whole-song and range-based meter/pulse reinterpretation: fast 3/4 to appropriate 6/8, half/double-time; preview, undo, all courses.
- [ ] Distinguish perceived musical pulse from authored grid and actual quarter-note BPM. A 3/4 to 6/8 conversion at half the quarter BPM may require pairing bars to preserve elapsed time. Never silently shift authored note times or change physical grid just for groove recognition.
- [ ] Develop meter-specific pocket/phrase rules for 3/4, 6/8, 9/8, 12/8, 5/4, 7/8, irregular and mixed meters.
- [ ] Improve compound/odd-grouping recognition and transition protection.
- [ ] Verify quantizer subdivisions and metronome accents in odd/compound/mixed meters, including seek, loop, rate and timing edits.
- [ ] Test Silver and Cold, Toxicity, Question!, Schism where valid source material is available locally.

## Sprint 12 — Groove intelligence (high)
- [ ] Preserve working No Cigar midtempo and Pathetic fast-punk baseline, record exact presets/reports, validate on distinct matching source songs.
- [ ] Extend multi-measure calls with connected doubles/triples/quads/streams under slider and course constraints. Use 2–4 measure calls/responses where musically appropriate, retain source rhythms and breathing room.
- [ ] Avoid orphan bursts, awkward opening doubles; pair or punctuate doubles, roll through appropriate middle triples. Protect genuine source fills and truncate generated phrases when appropriate.
- [ ] Improve fast/broken gallop detection, half-time changes, repeated backbeat and logical pulse recognition without changing source timing or misclassifying fills.
- [ ] Improve GP fuzzy section labels and repeated MIDI signature matching for unnamed/ambiguous sections. Distinguish verse, pre-chorus, chorus, bridge, breaks, riffs and variations; require compatible musical evidence.
- [ ] Deterministic motif recurrence with controlled variation and relative phrase phase across repeated compatible sections, including Classic/Phrases + Pockets and Groove-Aware modes.
- [ ] Hard: simpler mono-color groups, moderate density and recovery. Oni: more connected patterns and controlled variety. Ura: alternate rhythm/color/complexity, not automatically a duplicate.
- [ ] Diagnostics: actual pattern distributions, accepted/rejected proposals, fallback reasons, native/call/response placements and recovery gap metrics.
- [ ] Keep Phrases + Pockets as the fallback; don't weaken strict drum mapping or blindly increase density.

## Sprint 13 — Drum mapping / profiles
- [ ] Favor hi-hat/ride off across suitable built-in profiles, preserve custom profiles and explicit user policies.
- [ ] Select isolated cymbal accents and useful tom colors with source evidence; protect authored fills.
- [ ] Improve distinct-onset collisions without inventing extra hits for simultaneous kit voices.
- [ ] Audit strict drums-only behavior, roll/blast treatment, big-note placement, physical strain/stamina, star ratings.
- [ ] Refine profile names, descriptions, representative examples, defaults and applicability; same settings should have the same effect in builder, rebuilders and section tools.

## Sprint 14 — MusicXML musical extraction
- [ ] Better written/performed measure reconciliation: repeats, alternate endings, pickups, navigation and empty terminal measures; stable score identity and safe MIDI-only fallback.
- [ ] Read-only audit of authored tuplets, rests, accents, articulation, percussion/tom identities, cymbal distinctions, fill boundaries, rehearsal marks and dynamics.
- [ ] Incorporate only verified musical metadata into arrangement while preserving MIDI source notes and accepted geometry.
- [ ] Validate known working odd-meter/fill cases (Eyeless, Anthem Part Two, Question!, No Cigar).
- [ ] Set First Downbeat: explicit musical-origin/pickup correction, separate from global audio offset. Preview and undo across all courses.

## Sprint 15 — Advanced alignment
- [ ] Independently annotated benchmark and untouched holdouts; record onset/barline residuals, manual correction count/time, versions, runtime and resources. Earlier proxy reports are not ground truth.
- [ ] Robust ordered one-to-one kick/snare matching, local confidence and competing whole-measure phase, independent source evidence, calibrated feature clocks.
- [ ] Improve abrupt tempo changes, pre-drum introductions, pauses, live-band drift, wrong recording versions/missing sections; do not guess structural edits.
- [ ] Research coarse phrase anchors, bounded time/rate solver and additional instrumental evidence only if measured improvements justify it; preserve known good alignment, exact pins and monotonic source identity.
- [ ] Timing sidebar: confidence overlays, Next/Previous Timing Issue, inspect alternatives, loop/audition, selectively repair high-confidence spans with undo and recovery.
- [ ] Independent TJA timing reconstruction and actual simulator round-trip tests including first/last note, offsets, meter, drift and trim.
- [ ] No new mandatory large ML dependencies, external stem workflow or destructive auto-migration.

## Sprint 16 — Advanced selection / productivity
- [ ] Select by color, size, pattern, every Nth note; invert and range/rest selection.
- [ ] Repeat selections with variation and transfer motifs to matching sections; cross-difficulty ghost overlays and selection Chart DNA.
- [ ] Zoom to selection/section/song, optional middle-mouse panning and overview navigation.
- [ ] Advanced quantization strength/displacement preview and collision handling; preserve rolls and unrelated notes.
- [ ] Further audit range overwrite/merge contracts, atomic undo and exact preservation of untouched material.

## Sprint 17 — Advanced chart effects
- [ ] Verify current YataiDON/OpenTaiko capabilities and actual command semantics first.
- [ ] Per-note/range scroll speed, advanced transitions, overlapping *visual* notes where supported, deliberate scroll tricks, Go-Go Time and branching research.
- [ ] Preserve the section In/Out controls until advanced region workflow is designed. Preview all effects; don't conflate overlapping visuals with overlapping audio or editable sections.
- [ ] Export/import losslessly where supported; warn about unsupported directives.

## Sprint 18 — Playable in-app preview (major)
- [ ] Dedicated Playtest Mode separate from the editing highway, using accepted chart data.
- [ ] Don/Ka input, timing judgments, combo, adjustable speed, practice loops, effect preview and latency calibration.
- [ ] Jump back into editor at problem measure; no need to export to simulator for every edit.

## Sprint 19 — Project recovery / version management
- [ ] Read-only orphan/asset audit: workspace-only, game-only, drafts, broken WAVE/BG and ambiguous IDs.
- [ ] Recover selected workspace from TJA/audio or known backups with explicit review (no invented source analysis when MIDI is absent).
- [ ] Browse dated backups, compare versions/metadata/grid/patterns, restore safely; improve provenance and naming.
- [ ] Validate shared asset references before rename/delete; Windows case/path/symlink safety, atomic export rollback, optional retention policy.
- [ ] Preserve source media, external video library, user edits and background metadata. Existing video may need remaking when audio preroll is applied; user accepted this.

## Sprint 20 — Optional synchronized lyrics
- [ ] Verify actual simulator lyric syntax/support, preserve existing cues and unknown commands.
- [ ] Import user-supplied timed lyric data; editable cue timeline, audition, drag/tap/nudge and optional source vocal phrasing alignment.
- [ ] Keep lyric timing independent of arrangement, account for export preroll/trim deliberately. No automatic fetching protected lyrics.

## Sprint 21 — Deployment and release
- [ ] Clean installs/upgrades on both Windows PCs; verify dependencies, optional ML, runtime/assets and local Python/uv setup.
- [ ] Verify deployment ZIP and updater exclude local source media, workspace, logs, caches, patch/backup scripts, benchmarks and private settings while preserving user data across updates.
- [ ] Review 144 Hz highway responsiveness and memory/runtime performance; avoid changing working scheduling casually.
- [ ] Full regression + actual Windows and simulator smoke tests before release; document exact counts and known limitations.
- [ ] Update README, CHANGELOG, TODO, HANDOVER and local release draft. Version/tag only when owner explicitly decides.

## Workflow / non-regression
- Regs prefers short focused patch scripts applied locally in PowerShell, anchor validation, backups, and concise user-run playtests. Avoid extensive background testing when allowance is limited.
- Keep original audio/MIDI/GP/XML and editor timeline intact; preroll is an export preference, not a grid offset. Keep source choices and manual edits unless expressly replaced.
- No arrangement reruns simply from navigation, opening another UI or inspecting diagnostics. Explicit build/rebuild/preview only.
- Don't force all charts to differ or loosen strict source constraints just to hit a density metric. Keep playable breathing room and repeated motifs.
- Keep the unified black sharp-corner UI; add useful tooltip and status cues rather than clutter. Independent zoom and saved settings must survive.
- Prioritize bug fixes, then meter/pulse foundations, groove quality, MusicXML/alignment, advanced editor, recovery and release. Check off only implemented and verified work.
