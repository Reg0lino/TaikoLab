# TaikoLab — Branch regression checklist
**Checkpoint: Sprint 13C.3 | December 27, 2026**

This is a PC acceptance checklist, not a claim that every item has already passed. It covers Sprint 12A–13C.3 (the recent rhythm/editor branch), plus the surrounding Sprint 5–11 workflows that are easy to regress. Earlier alignment and groove benchmarks are included at the end. Exact Git branch ancestry was not available in this session, so the coverage is intentionally broader than the branch boundary.

## Testing workflow
- [ ] In VS Code/PowerShell, confirm the intended branch and clean/understood Git status before installing: `git branch --show-current`, `git status --short`.
- [ ] Start from the current working build. Keep the last stable commit and the patch backups. Never overwrite your only manually corrected workspace for a test.
- [ ] Use a disposable version or backup recovery for destructive tests; keep original audio/MIDI/GP/MusicXML files unchanged.
- [ ] Restart TaikoLab after applying the latest script. Test with both existing workspaces and new configurations.
- [ ] Log PASS / FAIL / N/A per item. For a failure capture the song, preset, difficulty, relevant bar range, settings, expected vs observed result and unified log.
- [ ] Save user tests for the actual Windows GUI and YataiDON; the lightweight patch checks do not replace those tests.
- [ ] Before a release merge, run the installed test suite once (e.g. `python -m pytest -q` if pytest is installed) and record results. Avoid full-suite runs for every small patch.

## 1. Priority smoke tests (run first)
- [ ] Start TaikoLab and open an existing editable workspace. No JavaScript error; charts visible.
- [ ] Switch Customizer → Builder → Customizer three times; no unsaved changes silently discarded, no automatic groove rerun, no missing functions.
- [ ] Select a group of notes with Ctrl+drag; drag one selected note and verify the **entire selection** moves, spaced identically.
- [ ] Undo the move and ensure viewport and difficulty restore correctly.
- [ ] In Timing, select Scan Timing; jump to a flagged window; verify timing, chart and file state do not change.
- [ ] Rebuild an existing song with explicitly different Oni/Ura settings. Check printed arrangement limits and quantified Oni/Ura differences.
- [ ] Export a test song and play in YataiDON; ensure startup, grid, meter, note hits and ending are synchronized.
- [ ] Save, close and reopen. Manual edits, timing, profiles and chart identity should persist.

## 2. New timing issue review — Sprint 13C.3
- [ ] Open Timing sidebar → Timing issue review. Scan only when explicitly requested.
- [ ] Scan a well-aligned chart. Review windows include supported regions; don't expect perfect agreement with detected audio.
- [ ] Scan a song with known local timing drift. Check whether problem windows rank as Weak / Review / Offset candidate.
- [ ] Scan a quiet or drumless intro. Mark as Low evidence, not definitive misalignment.
- [ ] Verify different filters: Review issues, All windows, Weak match, Offset candidate, Review, Low evidence, Supported.
- [ ] Previous/Next navigate in chronological order within filtered results. First/last remain bounded.
- [ ] Select a result and Jump; seek to correct highway bar, leave the existing pin unchanged.
- [ ] Jump & Pin sets the temporary barline pin only. It must not create a persistent lock or change notes.
- [ ] Verify colored highway strip, toggle off/on; no interference with hit selection, MIDI ghost or course ghost.
- [ ] Switch difficulties; compare issue locations on shared timing.
- [ ] Change a barline, offset, meter or notes after scanning. Stale review is invalidated conservatively; scan again.
- [ ] Switch songs during scan. Old results must never populate the new workspace.
- [ ] Scan a paired-meter or trimmed song; confirm mapping is verified and incomplete tail is not treated as strong evidence.
- [ ] Open TJA-only chart; timing review should be disabled because it lacks verified source analysis.
- [ ] Verify older chart without raw MIDI sidecar either uses labeled captured MIDI phases or rejects an unverifiable grid; no invented alignment.
- [ ] Inspect candidate offsets (+/- milliseconds); nothing is applied automatically.
- [ ] Confirm no chart edits, undo entries, save/export, groove engine or source-file modifications occur during scan or navigation.
- [ ] Check diagnostics identify source evidence and note that flux is a proxy, not ground truth.
- [ ] After manual pin/realignment use a fresh scan and listen to both versions; never treat numeric match alone as proof.

## 3. Highway navigation and advanced selection — Sprint 13C.1
- [ ] Zoom in/out across the expanded range, including full song; controls remain usable at typical 120–125% UI zoom.
- [ ] Fit Selection: include selected hits and complete rolls.
- [ ] Fit Section: include selected section boundaries and rests.
- [ ] Fit Song: whole chart/audio duration visible without excessive lag.
- [ ] Return to 100% lane zoom; normal editing scale works as before.
- [ ] Wheel scroll and Shift/modified scrolling as shown in current tooltips; verify horizontal movement is smooth and bounded.
- [ ] Middle-button drag pans; stops on release or focus loss, does not edit notes, works at multiple zoom levels.
- [ ] Ctrl+wheel zoom, standard wheel pan and chart scrollbar remain synchronized.
- [ ] Verify all filters in Selection Inspector (All, Don, Ka, small/big, specific colors, doubles/triples/quads/streams, rolls/balloons, every Nth).
- [ ] Try filter scope Active Course, Current Section, Visible Highway, Current Selection.
- [ ] Invert scope; don't select notes outside chosen scope.
- [ ] Burst grids 1/8, 1/12, 1/16, 1/24, 1/32, 1/48, 1/64 classify appropriate groups; partial selections don't invent a burst.
- [ ] Empty scope or no matching notes safely returns empty selection, does not modify the chart.
- [ ] Free-timing and odd-meter measures don't get misleading straight-grid burst classification.
- [ ] Use right-click shortcuts for fit/advanced selection and compare with sidebar buttons.

## 4. Difficulty comparison, Selection DNA and motif repeat — Sprint 13C.2
- [ ] Select Hard ghost while editing Oni, then Ura ghost; ghost is read-only and on a different row from source MIDI.
- [ ] Ghost notes/rolls align to accepted shared clock, including offset, variable BPM and section scroll.
- [ ] Change active course; no self-ghost. Change songs; ghost selection must not leak unexpectedly.
- [ ] Ghost overlay hidden during staged chart preview; appears again when appropriate.
- [ ] Ghost Off hides the comparison completely without changing chart or selection.
- [ ] Analyze selection: count ordinary hits, rolls, big notes, Ka%, duration, avg NPS and peak one-second NPS.
- [ ] Verify complete double/triple/quad/stream counts at selected burst grid.
- [ ] Select only part of a burst; it is excluded from complete-group counts.
- [ ] Empty selection and single hit produce sensible results (no misleading average NPS).
- [ ] Update selection, edit or grid divisor; prior Selection DNA becomes stale rather than describing old data.
- [ ] Repeat ordinary hit motif from 2–4 bars to next bars, 1 copy, 0% variation.
- [ ] Repeat with explicit first target bar (**1-based**), 2–4 copies, 25% variation. Verify timing and sizes retained.
- [ ] Repeat with 0%, 50% and 100% variation; only color changes in copies, deterministic for identical input.
- [ ] With Replace target bars off, reject nonempty target. Cancel confirmation even for empty targets; no writes.
- [ ] With Replace target bars on, confirmation describes full-bar overwrite; old notes in silent destination positions must be removed.
- [ ] Verify source bars and every other difficulty are untouched; one Undo fully restores target; Redo repeats exact result.
- [ ] Reject destination overlapping source, beyond end, mismatched meter or free timing.
- [ ] Reject rolls/balloons in selected source or crossing destination; don't truncate or alter counts.
- [ ] Test a fine-grid motif whose destination has a different exact subdivision. No rounding/truncated placements; reject if exact grid cannot be represented.
- [ ] Reopen old workspace and switch UIs after using these tools; no `overwriteSelectionSignature is not defined`.
- [ ] Test a source with an explicit silent selection range; if older overwrite-range helper is unavailable, repetition uses hit-based bar span only (no false claim of retaining extra selected rests).

## 5. Groove generation and difficulty differentiation — Sprint 12A–12D, 13C.2 repair
Use one fixed set of verified local song inputs for comparisons. Keep all settings identical except the one under test. Do not use a known bad MIDI/audio pairing as a playability benchmark.

### Independent courses and logs
- [ ] Ura builder card exists; settings persist individually for Easy/Normal/Hard/Oni/Ura.
- [ ] Build with Ura enabled and Oni/Ura clearly different sliders. Verify `rule_course`, NPS, gap and variation per course in logs.
- [ ] Rebuild only Ura via Quick Arrangement while preserving the existing grid; verify Oni is byte-for-byte note-equivalent before/after.
- [ ] Rebuild Oni only; Ura remains unchanged unless deliberately linked in Course Manager.
- [ ] If deliberately using a course-copy link, verify independent rebuild detaches it when requested; ordinary copy remains intentional.
- [ ] Strict drums-only or identical settings may legitimately yield identical maps; no forced meaningless differences.
- [ ] `Oni/Ura differences` reports timing/placement bars, color/size bars, Ura-only/Oni-only hits and recolors; review rather than relying on DISTINCT alone.
- [ ] High Ura NPS ceiling with source density far below it should not invent notes by itself.
- [ ] Increasing triple/complexity settings on suitable source should increase opportunities; verify actual placement and playability, not just note count.
- [ ] Big notes disabled stays disabled except any explicitly retained source/manual behavior; note any surprising big hits with log and profile.
- [ ] No arrangement diagnostics print again on UI navigation or normal chart viewing.

### Compound pulse (3/4, 6/8, 9/8, 12/8)
- [ ] Compare Rhythm Test - Drum Reference against Compound Pulse 4-Bar and 8-Bar.
- [ ] Generated double families disabled on non-4/4 bars; authentic source doubles/fills remain.
- [ ] 4/4 doubles remain available when enabled. Odd-meter neighbors don't inherit accidental double placements.
- [ ] Compound engine claims eligible bars only when relevant triple settings opt in; no artificial triples at zero.
- [ ] Check source-backed triple pockets on appropriate pulses, no invented downbeats, no orphan clusters.
- [ ] 4-bar cadence retains recovery bars and meaningful repetition; 8-bar cadence retains response/recovery.
- [ ] Protected rolls, gaps, source accents, tremolo, fills, manual notes and strict-source bars remain intact.
- [ ] Hard stays relatively simple; Oni/Ura have appropriate increased complexity while retaining breathing room.
- [ ] Check `Meter Pockets` eligible/changed/added/recovery and rejection counts; compare motif matches/reuse and GP coverage.
- [ ] Matching GP or local repeated sections reuse safe rhythm motifs, with controlled color changes when applicable.
- [ ] Unnamed sections do not induce unrelated cross-section motifs.
- [ ] High-density Ura repair: repeat One Armed Scissor with Compound Pulse 4-Bar. Compare `ura_extra_candidates`, `ura_extra_changed`, `ura_extra_added` and rejections.
- [ ] Verify secondary Ura 4/4 pockets preserve previously successful phrases and source/recovery bars. No changes when Ura density or complexity below the trigger.
- [ ] Compare Hard, Oni and Ura by playing, not just rating. Ura should be meaningfully more interesting where safe.
- [ ] Test other odd meters (5/4, 7/8, etc.) for conservative source retention and no unsupported forced compound rules.

### Fast punk / gallop calls and motif memory
- [ ] Select Rhythm Test - Fast Punk Short Calls; expected two-bar calls/two-bar responses on confirmed fast runs.
- [ ] Select Long Calls; expected four-bar calls/four-bar responses where supported. Verify recovery, not relentless triples.
- [ ] Try regular and half-notated fast pulses; verify logical double-pace recognition does not change physical grid.
- [ ] Test Kick/Snare gallop and broken gallop recognition on a verified source; reject unstable backbeats and fills.
- [ ] Hard favors straightforward mono-color triples; limited alternation, not constant random color sequences.
- [ ] Oni uses repeated consecutive triple chains and moderate color combinations; Ura increases variation selectively.
- [ ] Doubling/streams should not create beginning-of-measure orphan doubles or wipe good playable source beats.
- [ ] Similar phrase positions in repeated sections rhyme rather than reshuffle randomly; GP labels help only when musical evidence agrees.
- [ ] Test transitions from fast to halftime and through breaks; no full calls crossing protected boundary.
- [ ] If no native run recognized, fallback policy is Phrases + Pockets where permitted; confirm actual fallback changes and skip reasons.
- [ ] Fixed preset and source inputs generate deterministic patterns on rerun.
- [ ] Existing midtempo rolling triples and connected bursts remain enjoyable and retain original downbeats/backbeats and breathing room.
- [ ] Varied density values change output reasonably without turning every measure into a busy pattern.

## 6. Built-in rhythm test profiles
- [ ] Drum Reference — strict timing/source baseline, no added pattern families.
- [ ] Classic Motifs — compare recurring verse/chorus phases, rolling triples and 4/4 doubles.
- [ ] Connected Bursts — midtempo pockets, punctuated doubles/triples, no isolated awkward bursts.
- [ ] Fast Punk Short Calls — shorter triple calls and recovery.
- [ ] Fast Punk Long Calls — longer 4-bar calls and recovery.
- [ ] Compound Pulse 4-Bar — conservative pulse-anchored pockets, verify Ura repair.
- [ ] Compound Pulse 8-Bar — longer call/response, mixed meter and fast 4/4.
- [ ] Hi-hat/ride off as intended for new test profiles; preserve explicit user mapping and existing custom profiles.
- [ ] Profiles load their actual per-course values, including explicit zeros; slider values and descriptions match.
- [ ] Load/save a custom profile, reopen Builder and Quick Arrangement, verify per-course pattern/source/Hori values.
- [ ] Switching profiles without building does not modify an accepted chart.
- [ ] Empty or legacy settings retain documented defaults; no surprise boost or unwanted copy of Oni.

## 7. Meter conversion and fine grid — Sprint 11A–C / 12A
- [ ] Preview whole-song 3/4 → paired 6/8; paired bars halve quarter BPM, preserve elapsed times and exact note positions.
- [ ] Preview selected section only; outside bars unchanged.
- [ ] Odd remaining 3/4 bar becomes appropriate 3/8 at half BPM; no stragglers printed at incorrect duration.
- [ ] Highway visual speed remains equivalent to before conversion; no abrupt speed halving/doubling at remainder or mixed-meter boundary.
- [ ] Check existing per-section scroll multipliers, variable BPM and note timing remain unchanged.
- [ ] Correction checkbox for doubled legacy scroll: use only on known old conversion; one-time correct result, not repeated halving. Preview/cancel and undo.
- [ ] All courses share converted meter/grid; original notes, rolls, balloon counts and chart tail protected.
- [ ] Save/reopen/export converted song; correct TJA meter/BPM/scroll and same sound timing.
- [ ] Grid-locked rebuild of paired song recognizes pulse, keeps accepted grid and reasonable pattern printing.
- [ ] Single bar meter change recalculates BPM while preserving duration and note phases on all courses.
- [ ] Supported meter dropdown includes 2/4, 3/4, 4/4, larger quarter meters and odd/compound eighth meters offered.
- [ ] Grid dropdown fine/triplet and meter-aware subdivisions (including 1/48, 1/64, 1/96 and any finer options actually present) snap accurately.
- [ ] Quantize obeys chosen subdivision, not hardcoded 4/4. Test 3/4, 6/8, 7/8, 9/8, mixed meters.
- [ ] Quantize selected notes only; no collision silently removes/recolors other notes.
- [ ] Metronome first Play works; accents in 4/4, 3/4, 6/8, 7/8 and mixed meter match grid, even after seek, playback speed changes and loop.
- [ ] Rebuild/write TJA after fine-grid edits; exact timings retained, no crash from large subdivision arrays.
- [ ] Play the converted Silver and Cold benchmark only with known-good matching audio/MIDI; use another odd-meter song as an independent control.

## 8. Persistent anchors and guided alignment — Sprint 11E–G / 13B
- [ ] Jump/pin numbered highway bar using zero-based highway number displayed.
- [ ] Bare grid pin is temporary; Lock Pin as Anchor locks its **current audio time**, not arbitrary playhead.
- [ ] Move Pin to Playhead sets correct position first, then lock. Repeat for a later bar.
- [ ] Multiple locked anchors list shows correct source identities after meter pairing; stale source identity rejected with explanation.
- [ ] Save/reopen anchors; locks persist, existing source association intact.
- [ ] Jump to anchor seeks exact audio point; unlock one/all leaves notes and grid intact; undo restores locks.
- [ ] Local Polish preview from selected anchor; check starting lock and intro bars unchanged.
- [ ] Raw MIDI Reseed uses verified source tempo, not the previously warped grid alone.
- [ ] With two locks choose To Next Lock: only interior boundaries change; both endpoints and everything outside interval remain exactly unchanged.
- [ ] To Song End: earlier intro and all later locked bars preserved; tail handled consistently.
- [ ] Preview cancel/discard produces no mutation; apply one undo step; redo identical.
- [ ] Grid edits/rebuild attempting to move a locked bar reject rather than silently unlocking.
- [ ] Note slots, colors, rolls/balloon counts, meter and all courses preserved by timing-only changes.
- [ ] No source hash or analysis rewrite during review; source missing/mismatch, free-timing, unsafe geometry or incompatible locks reject safely.
- [ ] Check heuristic one-to-one audit before/after and regressed windows; candidate materially worsening good areas not applied.
- [ ] Use pinned starting point after a silent intro; compare current timing to audio and check downstream drift separately.
- [ ] Test global offset and Shift All with locked points; ensure warning and exact lock preservation.
- [ ] Save/export after realignment; reopen and verify same source-time anchor and accepted chart times.

## 9. Export, audio preroll, backups and recovery — Sprint 9, 11D, 13A
- [ ] Test abrupt-start songs with editor audio unchanged and simulator audio containing configured startup preroll.
- [ ] Apply 2-second startup preroll in Timing sidebar; verify preview/export, saved workspace preference, compensated TJA OFFSET and DEMOSTART.
- [ ] Existing song with startup clipping now plays first note reliably in YataiDON without relying on F1 restart.
- [ ] Apply again, change amount or remove preroll; no accumulated silence or offset, no unnecessary alignment or audio regeneration.
- [ ] Reopen workspace and verify saved/exported preroll values; distinguish global chart offset from simulator audio padding.
- [ ] Test export with/without video. Preroll may require video re-sync (known limitation); original video asset remains intact.
- [ ] Export TJA with notes/roll/balloon count validation, multiple difficulties and correct title/artist/WAVE.
- [ ] Save draft vs export intentionally: draft should preserve local editing state; export publishes intended accepted chart.
- [ ] Build existing workspace as new version; archive-and-replace flow warns and protects old files.
- [ ] Confirm original sources, published TJA, simulator assets and workspace files preserved in backup locations.
- [ ] Recovery Manager lists backup date, workspace and simulator versions; preview correct archived files.
- [ ] Restore full backup as **new** workspace; open and play with historical chart/analysis/overrides and local assets.
- [ ] TJA-only recovery opens in Customizer without inventing source analysis or wrong source files.
- [ ] Recover multiple versions; no ID/name collision, no accidental overwrite of current workspace.
- [ ] Cancel recovery confirmation; no files written.
- [ ] Missing or inconsistent archived data rejects gracefully; no misleading success.
- [ ] On a disposable export only, simulate destination lock/failure using a test folder. Ensure failed publish does not destroy earlier usable workspace/export. Inspect rollback and error details.
- [ ] Do not attempt symlink/junction tests against your real music library. On disposable paths only, verify unsafe/linked destinations are guarded.
- [ ] Export recovered chart again; original workspaces and backup files not overwritten.
- [ ] Chart Tail visible by default, Use Highway Bar selects pinned/current barline as appropriate; no selection falls back to highway position.
- [ ] Trim chart only vs optional audio fade/trim: all difficulties share cutoff, audio treatment only if requested, undo/reopen works.
- [ ] Compare exported TJA against actual game playback from first hit to end including mixed meters, timing shifts and preroll.
- [ ] Open exported TJA independently; ensure filename/source identity correct and no stale old audio reference.

## 10. Editor selections, clipboard, merge and undo — earlier regressions
- [ ] Ctrl+drag works in every note tool (select/grid/Don/Ka/roll/erase) and Shift adds/extends selection.
- [ ] Ctrl+right-click deletes the ordinary note under cursor, not an entire unintended range; plain right-click opens menu.
- [ ] Click+drag selected group; preserve relative spacing/colors/sizes, no accidental duplicates. Test across measure boundaries, different subdivisions and odd meters.
- [ ] Move selected group with both small and large shifts; undo exact; boundary protection avoids corruption.
- [ ] Select Section picks all appropriate notes/rolls in chosen range; Select All and clear work.
- [ ] Copy/paste same difficulty at new playhead; original remains unchanged, destination behaves as advertised.
- [ ] Overwrite Difficulty from button, context menu and Selection Inspector; same absolute range on target, not current cursor.
- [ ] Select range including rests and copy across difficulty. Confirm old target notes in gaps are removed; no old notes remain.
- [ ] Transfer complete section with rolls/balloons; verify counts, no broken roll edges.
- [ ] Partial source/destination roll boundary rejects, range outside target rejects, meter/timing mismatch rejects.
- [ ] Source and unrelated target notes outside replacement range untouched; undo restores destination difficulty and focus.
- [ ] Merge Prev in Section Builder and any overwrite/rebuild actions remove superseded notes rather than retaining old notes.
- [ ] Section Matrix edits apply/discard atomically; no unwanted cross-course mutation.
- [ ] Selection rhythm slider 50% neutral, lower simplifies, higher enriches; test 0%, 100%, and finer subdivisions toggle.
- [ ] Enrich on actual safe gaps; don't get spurious “no eligible pockets” after simplify when good pockets exist.
- [ ] Complexity keeps rests, endpoints, rolls and unselected notes protected.
- [ ] Ka balance adjusts desired Don/Ka ratio without moving notes; Shuffle Colors changes colors without timing or size changes.
- [ ] Set Don/Ka/Big Don/Big Ka and Make Small from buttons/context/sidebar; test all.
- [ ] Remove Big Notes from selection, active course, all courses, Section Builder and Section Matrix; no roll markers altered.
- [ ] Undo/Redo restores edited region and correct difficulty; not merely the chart currently shown.
- [ ] Undo after course transfer, merge, meter change, grid adjustment, profile rebuild, and chart-tail edit.
- [ ] Saving and switching songs: unsaved-change prompt, cancel/save/discard behavior correct; no false prompt for harmless navigation.
- [ ] Existing undo history/logs reflect actions accurately; no undo checkpoint from viewing diagnostics.

## 11. UI, shortcuts and workflow — earlier regressions
- [ ] Black theme unified; important indicators visible at 120–125% zoom; difficulty colors distinct, readable tooltips.
- [ ] Difficulty buttons immediately above highway switch correctly and sync with top dropdown; Ura only appears when available.
- [ ] SHIFT ALL prominent, gray when not Grid, active amber only when enabled, synchronized with sidebar; grid drag shifts later barlines without truncating at audio end.
- [ ] Space globally plays/pauses even after sidebar controls used; doesn't toggle focused checkbox/button accidentally; normal text editing/modal behavior retained.
- [ ] 1/2 cycle left/right through Select → Grid → Don/Ka → rolls/balloons → Erase as intended; don't hijack numeric text fields.
- [ ] Hotkey popup readable and closeable; common shortcuts still work (Ctrl+Z/Y, Ctrl+C/V, Delete, selection nudge).
- [ ] Sidebars open/dock/undock/close without overlapping menu bar. Dock preference remains across tools; width may change per panel.
- [ ] Clicking outside undocked sidebar retracts it; selecting notes does not force it open.
- [ ] Selecting a section opens appropriate adjustments; no awkward wrapping when opening note color/size controls.
- [ ] Section Builder Sources, Patterns & Density (including chart effects), mapping/timing controls organized and functional.
- [ ] In/Out, Split Here, From Selection, Snap Bars, Merge Prev and section label editing work as before.
- [ ] Quick Arrangement close visible inside widget; stage Preview/Apply/Discard, no settings applied on slide/navigation alone.
- [ ] Full Arrangement Rebuild card separate, explicit keep current grid vs re-align options and confirmation; source files/errors visible.
- [ ] Existing-workspace dropdown in Builder defaults New Song, then repopulates source files correctly when selecting an existing workspace.
- [ ] MusicXML file picker remembers directory like MIDI/GP/audio; test switching file dialog types.
- [ ] Existing workspace changes warn before replacement; retain gridlines explicitly when requested.
- [ ] Clean title/version tag behavior; no forced autov0.2 suffix on new titles; versions unique and metadata sensible.
- [ ] Diagnostics visible at bottom and in sidebar, both show builder/editor/history events; exported log stored under TaikoLab/logs.
- [ ] Nonfatal SyntaxWarning doesn't falsely imply build failed. Long alignment rescue has progress/elapsed feedback.
- [ ] Hori Advanced Playability fields independent per difficulty (NPS, minimum gap); reset individual/all, profile save, rebuild and defaults.
- [ ] Hori burst threshold/min roll duration settings are respected; distinguish density scaling from max NPS.
- [ ] Course Manager can intentionally make/remove/copy Ura; redundant Auto Builder Copy Oni to Ura absent.

## 12. Alignment / source and musical playback regressions
Use only your own matching local sources. Some earlier song examples had bad MIDI/recording geometry; mark those inputs unsuitable if not resolved.
- [ ] Fresh import with MIDI + GP + MusicXML: verified MusicXML bar protection and source mapping where possible. Failure falls back safely with review, no invented beats.
- [ ] GP fuzzy/normalized labels (Verse 1, Verse II, Pre-Chorus, Chorus, Main Riff, Interlude, Bridge, Breakdown, Intro/Outro) match compatible musical phases.
- [ ] Numbered or custom section labels and no GP markers: recognize appropriate local repetition without assigning fake semantic sections.
- [ ] Strict drum source mode through builder, Quick Arrangement, Section Builder; no unexplained vocal/guitar leakage.
- [ ] Preferred/automatic modes balance sources when allowed and never silently override strict choice.
- [ ] Source-policy, hi-hat/ride, tom mapping, cymbal accents and authored tuplets remain intact; compare exact MIDI ghost and playable chart.
- [ ] Imported mixed meter grid and authored dense bar geometry stable; no spurious double-time splitting.
- [ ] Manual grid repair remains intact on grid-locked rebuild; explicit realignment is opt-in.
- [ ] Check first drum onset after nonpercussive intro and long pauses, mid-song tempo changes and quiet sections.
- [ ] Verify density, star ratings, stream spacing, breathers and reasonable course progression by actual play.
- [ ] Compare no-pattern strict drum reference to creative chart; distinguish alignment errors from chart arrangement quality.
- [ ] Run known difficult chart scenarios with alternate source recording only if explicitly verifying source mismatch; do not assume bad chart = algorithm defect.

## 13. Suggested test-song matrix
These are workflow benchmarks from prior testing, not claims that any recording/MIDI version will align or that charts should mimic existing protected charts.

| Local song | Primary test | Suggested starting profile |
|---|---|---|
| Millencolin – No Cigar | Midtempo connected bursts; GP phrase recurrence; rolling triples | Classic Motifs / Connected Bursts |
| blink-182 – Pathetic | Fast gallops; shorter calls and recovery | Fast Punk Short Calls |
| blink-182 – Dumpweed | Fast chorus and tempo-dependent detection; fallback coverage | Fast Punk Long Calls |
| NOFX – 180 Degrees | Verified fast/half-time transitions if locally corrected source is usable | Fast Punk Short Calls |
| NOFX – Linoleum | Only if a matching MIDI/recording is available; fast runs | Fast Punk Long Calls |
| At the Drive-In – One Armed Scissor | Mixed 4/4 and 3/4, Ura differentiation | Compound Pulse 4-Bar |
| AFI – Silver and Cold | 3/4 pairing and scroll, only with matching recording/MIDI | Drum Reference → Compound Pulse |
| System of a Down – Question! | Mixed meters, pairing and anchor/timing review | Drum Reference |
| System of a Down – Radio/Video | Strict drum fidelity | Drum Reference |
| System of a Down – Suite-Pee | Alignment rescue and source checks | Drum Reference |
| Tool – Schism | Odd/mixed meter, long alignment run, nonfatal warning handling | Drum Reference |
| Slipknot – Eyeless | Non-drum intro, tempo change, double bass and authored fills | Drum Reference |
| blink-182 – Anthem Part Two | Authored compound/triplet fill in straight meter | Connected Bursts |
| Queens of the Stone Age – A Song for the Dead | Source geometry and retained bar mapping | Drum Reference |
| The Prodigy – Firestarter | Immediate-start audio/preroll | Existing chart, no rebuild needed |
| System of a Down – B.Y.O.B. | Immediate-start audio/preroll, optional video sync | Existing chart, no rebuild needed |

Pick 5–6 clean sources for the first pass, then expand to the entire matrix. Use legacy/manual backup workspaces separately for recovery and editor tests.

## 14. Deployment and stability gates
- [ ] Fresh GitHub ZIP install on second PC using START_TAIKOLAB.bat. Confirm Python/venv installation and optional ML bootstrap work.
- [ ] Both GPU-equipped and CPU fallback paths start with existing dependencies. No new mandatory dependencies from this sprint.
- [ ] Update existing install without deleting workspace, custom profiles, logs or user config.
- [ ] Export and playback on target Windows installs, including actual external drive paths.
- [ ] Stress test with long/dense songs, zoomed out, multiple difficulty switches and docked sidebars; check responsiveness and no recurring exceptions.
- [ ] Check log files and backup directories are ignored by Git, as intended. No private music assets accidentally committed.
- [ ] Run full suite on actual branch, record failure names; don't ignore new regressions merely because GUI appears okay.
- [ ] Only merge/tag after priority smoke, source safety, recovery and simulator gates pass.

## Failure report template
```text
Sprint / feature:
Song / workspace / version:
Inputs: same recording + MIDI + GP/XML? (yes/no/unknown)
Preset / difficulty / relevant slider values:
Highway bar range / meter:
Steps:
Expected:
Observed:
Undo / reopen result:
Relevant unified log (including effective limits or diagnostics):
Screenshot if helpful:
```

## Not implemented by this checkpoint
- Playable in-app test mode; advanced scroll/overlap and branching effects preview.
- Further MusicXML navigation/articulation extraction and independent alignment benchmark calibration.
- Advanced selective quantization strength/displacement preview and cross-section automatic motif transfer.
- Timing review does not provide independent ground truth, automatic phase shifts, or a dedicated issue-range loop button. Jump/Pin feeds the existing manual/anchor workflow; use current playback controls to listen.
- Broader project/version auditing and optional timed lyrics.
- Ura differentiation remains conditional on safe musical opportunities; a strict-source or sparse arrangement can still legitimately match Oni.
