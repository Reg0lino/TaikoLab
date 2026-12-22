# TaikoLab — handover and next-session prompt
## December 22, 2026 | Unreleased | MusicXML development branch

**Instructions for the new AI:** This is a continuation of a mature, working Windows application, not a new project. Read this document in full, then inspect actual current source and the companion dated changelog. Older canonical HANDOVER.md, TODO.md, README.md, CHANGELOG.md and docs/MIDI_ALIGNMENT_RESEARCH.md remain useful for architecture/history. Where older roadmap instructions conflict, this checkpoint takes precedence. Do not start over or reapply previous patches. The owner (Regs) has just approved the latest fast triple-chain result and is pausing because of usage limits. Preserve that baseline. The user may return with new feature priorities; do not autonomously initiate unrelated work.

## 1. Project, repository and user environment

- TaikoLab turns audio plus matching MIDI/Guitar Pro into original playable TJA charts for rock, punk, hardcore, metal, mathcore and alternate styles. It also edits/imports existing charts. Main simulator YataiDON, OpenTaiko secondary.
- Repository: https://github.com/Reg0lino/TaikoLab. Local checkout: `C:\!CODE\TaikoLab`. Current branch is the existing MusicXML/alignment refinement branch (do not guess its exact name). Regs explicitly wants to stay on it, to work on MusicXML further. No merge/tag/release without asking.
- Local FastAPI backend, browser/WebView2 frontend (Auto Builder/Wizard and Customization Console/Chart Builder). Windows PowerShell in VS Code, Python 3.12 in project `.venv`, uv/local caches. Hardware GTX 1080 8GB and secondary RTX 3050; CPU Standard path must work without GPU. Optional existing drum transcription models, no huge new dependencies.
- Source matching MIDI + GP is effectively mandatory for Regs's workflow; GP may be essential for advanced structure recognition but older/cache/no-GP and audio-only paths must fail gracefully. MusicXML optional when available from matching score (Songsterr user export); do not require a paid service for app functionality. No FL Studio stem workflow. HPSS / mix onset features are not true stems.
- Typical local chart folders: `workspace/<song-id>[-vN]`, cache `analysis.json`, staged input audio, `input.mid`, `input.gp`, optional MusicXML, `audio_clean.wav`, TJA and configuration/drafts. Simulator root `I:\YataiDON-Windows`; generated output `I:\YataiDON-Windows\Songs\00 _TaikoLab AutoCharts`.
- Archives: `workspace\_backups`, simulator `I:\YataiDON-Windows\_TaikoLabBackups`. Keep the user's gitignored release draft `releasedraft1.txt` intact. Do not commit caches, archives, user recordings or generated song assets.

### First action on return

Confirm what Regs wants to work on and whether all patches are applied/pushed. Ask for these short outputs if the current working tree is not directly accessible:

```powershell
git branch --show-current
git status --short
git branch -vv
git log -8 --oneline
git rev-parse HEAD
```

Prefer current repository source through an available connector or a local checkout. GitHub may lag the Windows checkout. If incomplete, request only the relevant current files (or a small source-only zip) and exact build report, not the entire workspace or private audio. Full previous sprint code snapshots are not the live Windows repository. The exact latest commit, package version, full test count and current branch name were not verified at handoff. Previous documented package version was 0.2.2; no new version is authorized.

## 2. How to work with Regs (important)

Regs is a technically capable PM, drummer and playtester. He cares about real musical feel over good-looking metrics. He can identify many incorrect time signatures, subdivided fills, wrong drum mappings and chart transitions by ear. He uses Windows and applies patches himself. Avoid unsolicited long lectures when he wants a simple answer.

- Follow small incremental sprints. Discuss/plan first when requested; if he says “don't code,” do not create a patch. If he asks to proceed, implement the chosen scope.
- Usual delivery is **one downloadable guarded Python patch script** per sprint (or a small zip only when genuinely useful). He downloads it into repo root, runs it using `.\.venv\Scripts\python.exe .\Apply_TaikoLab_...py`, and checks results locally. No remote edits/pushes unless requested. If direct coding access is granted, still use small reversible changes.
- Preflight all source anchors against CURRENT code before modifying anything. Handle CRLF and legitimate surrounding formatting. Require unique anchors or identify the actual function/structure. Validate staged source syntax, stage all changes before write, use `.taikolab_patch_backup/<sprint>-<timestamp>`, all-or-nothing application, clearly list modified files, support safe reapplication/check where feasible. Never silently replace unknown user changes. A previous Multi Measure script failed on a nonmatching schema literal and did nothing; corrected v2 was needed. Do not repeat anchor guessing.
- He is sensitive to the shared usage allowance: do not run dozens of backend tests for every UI change, do not repeatedly inspect entire repos or rerun audio inference. Use one narrowly focused test file or a few synthetic cases on the latest code, then let him test the app; full regression suite later at checkpoint/release. Be honest about tests not run. Only run intensive research/experiments with a reason.
- For arrangement work use cached locked rebuild instead of decoding/transcribing/re-aligning every time, unless the actual ingest is changing. Keep the same source analysis, course, preset, output bars and one controlled variable for A/B. Report exact changes to recommended sliders. If a user reports a source MIDI problem, stop testing that import, not endlessly adjust offsets.
- Supply concrete PowerShell commands and interpretation (what counts prove and do not prove); ask for minimal logs or Build Report, not screenshots plus long server logs by default. Make outputs copyable.
- Do not silently choose new defaults for all profiles or remove stored user customizations. Regs asked to remove obsolete **legacy built-in** profiles, and wants many defaults to have hats/ride off; he will also experiment manually. Preserve custom user profiles.
- User likes minimal explanatory inline text only for unclear controls; strong, accurate tooltips everywhere. Values should increase the named effect, not act in opposite directions due to old threshold semantics. UI consistent deep-black / light text and sharp corners, no forced grey or rounded cards. Green Dark, Red Dark, Blue Dark have black background, corresponding accent/text theme. Compact but not cramped; independent zoom; 1440p/125% common; retain 144Hz highway performance.
- His bar/note symbols: `d`=Don or often kick in source descriptions, `k`=Kat/Ka or snare, hyphens=rests/space. “Triple” means three consecutive fast hits (often sixteenths); NOT necessarily a musical triplet. Actual tuplets, such as Anthem Part Two fills, must preserve correct subdivisions.

## 3. Where development is RIGHT NOW

Last applied sprint: `Apply_TaikoLab_Creative_Groove_Chains.py`. The user said: **“that worked better for sure. i see a lot of triples with breathing room. well done. i will continue to experiment using different slider values.”** Treat this as the first solid checkpoint for fast-punk multi-measure arrangement. Latest final per-course diagnostic numbers were not provided. Do not present earlier failed reports as the final outcome. This is not a released feature or a guarantee every song works.

The central discovery: fast punk needs whole-phrase design, not a random added triple per bar and not literal kick/snare copying. Retain a familiar source-groove response, make a musical call with consecutive triple groups and real recovery, repeat/variation over GP-defined sections. The original chart reference was Silent Jealousy's fast first half (not the guitar solo); use general design principles only, generate original motifs rather than copying chart data.

User wants:
- Hard: many single-color triple phrases, few doubles/quads, approachable rest intervals. Example original motif concepts `ddd-ddd-ddd-d---` or `kkk-kkk-kkk-k---`, occasional `ddd-kkk-ddd-k---`, increased complexity only when sliders ask. These are illustrative shapes, not mandatory every bar.
- Oni: more phrases, more rhythm/color diversity, double+triple and triple+triple combinations, longer streams when suitable, recovery still matters. Ura: adds difficulty and variation instead of merely duplicating Oni or forcing improbable color changes. User is Hard 8 / Oni 7 player; evaluate course separation, not only total notes.
- Fast sections: 2–4 contiguous bars of deliberate calls with rests followed by 2–4 bars of real beat (or simplified beat on Hard). Not every bar; aim for phrase contrast. Rest placement is musical, not indiscriminate thinning. Use real kick/snare backbeat and section phases as anchors.
- The ubiquitous straight/broken gallops (`d-k-dd-k-`, `d-kd-dk--`, `d-k--dk--`, `d-k-d-k`, `ddk-ddk-`) are candidates when supported by source pattern repetition. Do not assume single fixed kick signature. Midtempo driving and fast pulse need different treatments.
- Doubles almost never sit isolated, especially at the start of a bar. Favor end-of-measure doubles with punctuating singles, double-double or double-triple, intentional call contexts; protect real authored fill doubles in strict mode. Quad/stream combinations also need resolution/punctuation, not orphan bursts.
- For slower punk, retain middle triple and adjacent rolling anchor (`d--k-ddd-d-k--` concept). Some classic `d-d-k--ddd-k--` patterns fine but not all the time. Do not remove existing pleasant classic phrasing.
- Strict drum Oni is a separate contract: preserve representable authored core hits including fast fills; do not force creative invented patterns or destructive recovery in strict mode. Ura additions only when policy allows. Preferred drums is the proper policy for creative drum rearrangements.

## 4. Modes and latest implementation

Inspect current source for exact schema names/labels. Known working snapshots contain:

| UI style | Internal key | Behavior |
|---|---|---|
| Classic Phrases + Pockets (formerly Hybrid / Both) | hybrid | Strong general rhythm grammar; default fallback for normal groove styles; section motif refinement reduces random placement. |
| Anchored Motifs (formerly Musical Hybrid) | musical_hybrid | Separate anchored engine; user explicitly does NOT want it as fallback. |
| Groove-Aware (Shape Hits) | groove_aware | Conservative shaping of existing events only, no new timings; too slow/sparse in No Cigar test for harder courses. |
| Groove-Aware (Add Bursts) | groove_expanded | Native connected creative bursts around supported drum hits; strong midtempo result, prior fast results mixed. |
| Groove-Aware (Multi-Measure Calls) | groove_blocks | Latest experimental fast triple-chain mode; rest/source-response sections, no fallback bursts in unsafe or unrecognized regions. |

Classic selection is not a failure if intentionally chosen. “Fallback” means a groove engine could not confidently arrange specific bars and used classic instead (except block mode, which keeps source for unsafe/non-fast/response bars). A recognized family is not the same as selected/applied patterns.

Latest module map (check real repo paths before edits):
- `src/taikolab/arranger/difficulty.py`: arrangement orchestration, source mapping, pattern pipeline and per-course plans. Do not add another disconnected pipeline.
- `groove_aware.py`, `groove_recognition.py`: repeated groove runs, source/GP features and backbeat evidence; early-downbeat recognition-only adjustments. Recognition must not shift actual notes.
- `groove_expansion.py`, `groove_connectivity.py`, `groove_recovery.py`, `groove_fallback.py`: non-block groove proposal, connected bursts, recovery and classic fallback.
- `groove_triples.py`, `rolling_triples.py`: classic phrase/pocket grammar and rolling triple improvements.
- `section_motifs.py`, `groove_memory.py`: GP label normalization, repeated compatible phase alignment and motif reuse.
- `musical_tempo_audit.py`, `arrangement_pace.py`, `paced_patterns.py`: musical pulse and logical arrangement grouping separate from actual meter/timing.
- `fast_punk_phrases.py`: earlier compound spacing proposals. `groove_doublepace.py`: logical recognition of dense slow-notated bars without modifying physical geometry.
- `groove_blocks.py`: `call_geometry`, `chain_bar`, `arrange_chunk`. Latest successful mode schedules repeated fast calls using section-relative phases and commits only consecutive safe sequences. Each candidate can omit/recolor ordinary source drum notes, while preserving protected provenance, downbeat timing, accents, actual fills, rolls and manual/strict policy. Its goal is whole-phrase performance, not a one-to-one drum transcription.
- `build_report.py`, `drum_coverage.py`, exporter `diagnostics.py`, `chart_dna.py`, `tja_writer.py`: diagnostic and chart export tools.
- `src/taikolab/schemas.py`: persisted config and style enums (GrooveTripleStyle etc). `ui/server.py`, `ui/static/app.js`, `wizard.html`, `index.html`, `build-report.js`: UI routes/controls and report. Inspect wizard JS/config prefs and profiles if applicable; both pages must agree. MusicXML path memory is separate.

### Precise block mode details in latest patch snapshot

- Eight-bar cadence with triple intensity >=0.70: four calls / four responses. >=0.30: two/two. >=0.15: two/eight cycle; below that but positive: two/16. Zero: no calls. Other cadence thresholds differ (>=0.45 two/four, >=0.20 two/eight, lower two/16). These are experimental implementation defaults, not immutable product rules.
- Calls must contain at least two neighboring accepted bars. No isolated successful bar salvaged as an orphan call. Non-fast and protected cases preserve source.
- `chain_bar` in latest snapshot uses native/logical 4/4 fast tempo 172–<250 BPM, grid divisible by 16, minimum physical spacing max(55ms, configured min gap, 15/triple BPM cap seconds), density/NPS/max hits constraints, source kick/snare evidence, accent and color protection. Doublepace route can arrange on logical units and map back without physical edits. Inspect current actual implementation rather than changing limits blindly.
- Colors driven by complexity and phrase phase; Hard remains simpler. Current mode deliberately ignores independent doubles/quads/streams target sliders. More complex compound patterns under those controls are a next sprint, not something already proven.
- Important: older engineering config may have Hard min gap ~80ms and max NPS 6.8. At 200 BPM sixteenths are ~75ms. That is a plausible gating condition; verify current values in each plan and report before deciding, do not silently weaken all safety limits. A controlled trial at ~65ms / 9 NPS may be useful if explicitly chosen. Sliders cannot overcome incompatible physical spacing.

### Recommended starting test preset (not purported exact saved user preset)
Regs's last screenshot confirmed Adaptive (Phrase-Aware), Drums Lead, Groove-Aware (Multi-Measure Calls), 8-Bar Call & Response, Source variety 0%, Ending Ramp 55%, selective section blending ON, Highway Speed 210. Retain this phrasing setup as baseline. Full final slider values not supplied.
- Hard: drums Preferred, density ~100%, triples ~90%, complexity ~15%, color variety 0%, doubles/quads/streams 0.
- Oni: drums Preferred, density ~115%, triples ~100%, complexity ~40%, color variation ~15%, doubles/quads/streams 0.
- Ignore ride and hi-hat (or restrictive mode if no explicit off exists), Big Notes off during baseline. Confirm triples ceiling is above the actual/logical fast tempo and physical constraints permit sixteenths. Keep Ura automatic for now. These are suggested values for isolating triple-chain scheduling, not an official universal preset or verified exact settings. Adjust one thing at a time.

## 5. Diagnostics, validation and song benchmark set

### How to confirm actual behavior
Look for the stored Build Report for the exact chart variant and difficulty (use latest source to locate its artifact/API). Build and rebuild must expose report without a terminal full of HTTP messages. Navigation must not run the arranger unless the user explicitly builds/rebuilds or opts into preview.
- `recognition.feature_rejections` and feature families: why source bars passed or failed; `runs`, `recognized_bars`, `eligible_bars` are different things. Easy/Normal may report recognized runs without actually applying groove-specific patterns.
- `changed`, `selected_patterns`, `added`, `removed` and `expanded` show changes; `fallback_engine`, `fallback_eligible`, `fallback_changed`, `fallback_skipped` show separate fallback. In block mode, source-preserved skips are intentional.
- Block diagnostics: `groove_blocks.scheduled_calls`, `committed_calls`, `call_bars`, `response_bars`, `blocks`, `patterns` (e.g. 3+3+3, 3+3), `rejection_reasons`, `rejection_samples`. If runs are recognized but no calls committed, inspect scheduling, consecutive safety and spacing/NPS/accents rather than loosening all recognition.
- Section Motifs log: status active vs no_compatible_repeats; repeated_sections, compatible_phases, reused_choices, exact_motifs, rhythm_motifs, shifted selections/phrases, rolling_triples. Zero reuse means labels alone did not materially affect note output.
- Use final chart pattern breakdown / histogram and user's playtest. Count runs of fast hits, recovery gap distributions, recurring section motifs and color complexity by difficulty, not merely total NPS. Needed: report mode/version and actual effective settings, store per-bar engine provenance, concise overview plus expandable detailed report and export.

Known commands (run from repo root with current workspace IDs; verify CLI for any new option):

```powershell
.\.venv\Scripts\python.exe -m taikolab.arranger.drum_coverage `
    workspace/slipknot-eyeless-auto `
    workspace/blink182-anthem-part-two-auto-v3 `
    --course oni --strict-drums

.\.venv\Scripts\python.exe -m taikolab.arranger.drum_coverage `
    workspace/blink-182-pathetic-auto --course oni

.\.venv\Scripts\python.exe -m taikolab.arranger.arrangement_pace `
    workspace/blink-182-don-t-leave-me-auto

.\.venv\Scripts\python.exe -m taikolab.arranger.musical_tempo_audit `
    workspace/blink-182-don-t-leave-me-auto
```

Actual workspace ID can differ; use `Get-ChildItem .\workspace -Directory` (or UI exact ID). Never blindly pick newest variant as best. Read only from backups for diagnostic comparison; avoid rerunning ingest or overwriting a favorite chart.

| Song / target | Use and status |
|---|---|
| blink-182 — Pathetic | Primary fast punk gallop, some half-time parts. Source-only rendition was accurate, prior creative failures, latest triple-chain result positive. Pin exact successful workspace/preset/report before changes. |
| Millencolin — No Cigar | Primary slower punk (~158 BPM, 107 measures), excellent controlled case. Nine runs / 72 recognized / 66 eligible; classic+GP reuse active (Oni 13 reused choices, nine exact, three rhythm); rolling triple Oni 13 bars. Preserve feel and improve Hard/Oni separation; don't redo alignment. |
| blink-182 — Dumpweed | Fast chorus + midtempo transitions; recognition improved from zero to 3 short runs/12 bars. Not a pure fast-groove benchmark. |
| blink-182 — Don't Leave Me | Double-time grid correction ~290 to 145 arrangement pace, 71 logical pairs. Plays better now; alternate cleaner matching MIDI due to odd hat/ride source. |
| blink-182 — Dammit | Previously wrong-feeling BPM/patterns, ~219 source pace no pairs, older cache no GP/retained spans. Needs fresh valid GP/MIDI; not solved. Backup `workspace/_backups/blink-182-dammit-auto_deleted_ccbbecf89bd947d6bde116fe919a19a3`. |
| AFI — Silver and Cold | 3/4 source representation ~270, likely compound-feel issue; old cache 335 bars, no retained spans. Backup `workspace/_backups/afi-silver-and-cold-auto_20261205_181445_921229`. |
| System Of A Down — Toxicity | Correct 6/8 marker control, 144 bars, ~114–127 source tempo. Don't “correct” it into straight 4/4. |
| Slipknot — Eyeless | Strict-drum fidelity, dense triplets/fills, double bass, dynamic slowdowns. 1450/1450 occupied core cells post-fix, 19 residual distinct-onset collisions. User said pulse basically correct. |
| blink-182 — Anthem Part Two | Triplet fills, cymbal hits and strict source, correct ~206 musical feel; 952/952 core v3, three residual collisions. |
| SOAD — Question!, Suite-Pee, Radio/Video | Mixed/odd meter and complex rhythm / previous positive alignment results. Useful holdouts for over-aggressive punk heuristics. |
| NOFX — Linoleum, 180 Degrees, Lori Meyers | DO NOT spend repeated sprints on current bad MIDI/alignment versions. Regs owns extensive NOFX catalog through Coaster; select clean matching sources for future uninterrupted fast punk tests. Old manually edited 180 Degrees not an automatic benchmark. |
| QOTSA — A Song For The Dead | User explicitly abandoned ongoing timing adjustment; structure benefits from XML but not enough audio timing confidence. Do not make this default test. |
| blink-182 — Aliens Exist | Pickup/first downbeat deferred editor/ingest issue; not a groove test candidate. |

## 6. Ordered development TODO

### P0 — Stabilize and capture the successful checkpoint
1. Identify current branch, exact patch version, successful Pathetic variant and complete saved settings. Get Build Report for Hard/Oni/Ura. Save As or keep archived version of accepted chart. Add commit locally when user ready. Compare on same cached analysis, not new ingestion.
2. Run focused tests for creative chains and block mode, plus doublepace if touched. Latest patch snapshot contains `tests/test_creative_groove_chains.py`, `tests/test_groove_blocks.py`, `tests/test_groove_doublepace.py`. A suitable minimal command, when these files exist locally:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest tests/test_creative_groove_chains.py tests/test_groove_blocks.py -q
   ```
   Don't assert a full suite passed. Test 0 triples, protected bars, untouched response, contiguous multi-bar selection, actual physical gap, strict no-op, repeated rebuild determinism.
3. Confirm Build Report available on both UIs, correct course/variant and no re-arrangement when switching windows. Make navigation/report bugs the first fix if still present. Verify MusicXML input picker remembers its own last folder across opens/restarts and does not overwrite MIDI/audio/GP locations. Report status of installer separately.
4. One low-cost controlled playtest using latest Pathetic and No Cigar. If it fails, use diagnostics to locate exact phase, not a new general detector rewrite.

### P1 — Improve groove quality without breaking this result
1. Tune multi-measure call density and color behavior, especially differentiation Hard/Oni/Ura. Test meaningful range of slider settings rather than hardcoding all charts to one style. Preserve high-intensity 2–4 call/2–4 response contrast and stable resting points. Low-density changes must remain musical; don't reintroduce coarse per-bar randomness.
2. Extend block grammar with connected doubles/triples/quad/stream compounds **only after confirming triple baseline**. Respect slider targets and course limits. Avoid start doubles and orphan doubles/quads; punctuation, paired groups, note continuity and room to breathe. Actual drum fills get priority and can truncate a generated phrase. Genuine authored doubles are never editorial mistakes in strict drums.
3. Intensify Oni without merely increasing raw notes: longer connected phrases, controlled color variation; Ura alternate rhythms/complexity with respect to user policy. Hard most often mono-color grouped triples and simple recovery, few long streams. Review difficulty/star estimates only after quality; stars are descriptive, not the primary generation objective.
4. GP-aware section repetition: improve fuzzy label handling (case, slash, hyphen, numbering, abbreviations/misspelling, labels like Main Riff, Verse Variation, accelerando, numbered bridges, repeated tag synonyms). Keep pre/post chorus, break vs breakdown, intro/outro, solo distinct. Don't equate all generic numbered parts or “Verse/Vocals” inferred UI labels with authored GP sections. For unnamed or badly labeled files, use repeated source kick/snare signatures plus rhythm/density/instrument context, compare relative phrase phases with controlled tolerance. Avoid blindly grouping musically different verse/chorus sections or repeating across fills/tempo changes. Support unequal-length/repeated GP performance mapping; unsafe mapping should not invent labels.
5. Better phrase selection for Classic Phrases + Pockets as well as Add Bursts and block mode: shared motif grammar and section identity, deterministic repeat/reprise with mild variation and different phase positions by role (verse bars 2/4 vs chorus 1/3 illustrative, not universal). Avoid randomly shifting entire phrases. Keep classic fallback quality and midtempo rolling triple result.
6. Improve backbeat and gallop coverage cautiously using aligned/original MIDI timing; reduce false negatives for broken gallop and half-time bars without classifying dense fills, compound meters, irregular/mathcore changes, breakdowns as straight repeating punk. Use independent source signature + compatible repeated windows; recognition-only tolerance must not move the source/reference.
7. New fast-punk case with accurate MIDI + GP if necessary; retain No Cigar as mid-tempo control. Do not require Aliens Exist, QOTSA or failed Lori Meyers/180 Degrees/Linoleum sources.

### P2 — MusicXML extraction and musical metadata (user specifically wants to retain branch for this)
Discuss with Regs when resuming; this can be next if he prioritizes it instead of more pattern tuning. Current XML already protects score geometry and reconciles performed bars/GP written mapping, validates onset agreement and hashes. It has NOT solved general recording alignment. Separate **musical extraction**, **source geometry**, and **audio timing**.
1. Inspect current MusicXML parser, performed navigation (repeats, endings, jumps), MIDI tick identities and GP reconciliation artifact. Source corpus is matching MIDI+GP+XML. Respect alternate endings, repeats, pickup and empty terminal measures; retain stable raw/written/performed bar IDs; decline unsafe geometry without breaking MIDI-only. Reconciliation should report precisely what was usable.
2. Read-only extraction/audit first for authored percussion, tuplets (actual time modifications), subdivisions, rest lengths, accented articulations, written/pitched tom or unpitched drum semantics, cymbal distinctions, fill boundaries, rehearsal markers and dynamics where reliably encoded. No guarantee XML includes useful hints; test known source and compare against MIDI. No timing mutation for this audit.
3. Use only verified new information when useful: protect fast subdivisions/tuplet fills, select isolated cymbals as part of fill, section endings/repeated phrase identity, optional expression. MIDI is the main strike source; preserve strict exact source rule. Dedupe simultaneous hits and do not manufacture note events from ambiguous directions. Protect existing source choices.
4. Validate against Eyeless and Anthem Part Two (known fast authored fills), then a compound meter and controlled midtempo. No Cigar useful geometry reference (107 authored vs 108 MIDI with empty tail). Existing Question! success should remain. XML unavailable/invalid should preserve existing workflow (not error or silently reinterpret).
5. Investigate meaningful timing refinement only with trustworthy anchors and demonstrable improvement. XML confirms where score events belong, not when real recorded onsets occur. No need to rerun QOTSA; user doesn't want hours of manual readjustment. If inadequate evidence, offer review-only suggestions and stop.
6. Deferred pickup feature: “Set First Downbeat” should change interpretation of authored pickup and musical measure origin while retaining grid-relative subdivisions and note identities, unlike global-offset displacement. Need separate explicit opt-in timing transaction and undo; test pickup anacrusis, first-note-before-downbeat, audio lead-in, offsets, meter, cross-course/export. Not an automatic heuristic for every MIDI. Aliens Exist can test when/if Regs chooses.

### P3 — Drum instrument mapping and profiles / remaining UI
- Intelligent cymbal selection: user increasingly wants ride/hats ignored by default across many built-in profiles; update carefully with explicit profile intent and preservation of custom presets. Choose isolated cymbal accents that musically matter (especially in fills/endings) with source evidence; no indiscriminate mid-gallop hats. Explicit full cymbal policies override adaptive suppression; off must mean off for those policy-controlled hits (confirm intended crash behavior separately). Audit mapping provenance. Tom pitch/color mapping remains color-only; do not introduce extra hits via selector. Preserve authored fast fills and collision-aware grids.
- Improve residual strict coverage distinct-onset collisions where representable; Eyeless spans up to ~65ms and Anthem ~36ms remain although cell occupancy is complete. Audit source collisions vs simultaneous kit hits, avoid inventing double hits for simultaneity. Test true flam and authored fast pairs. Keep meter/timing unchanged.
- Big note and roll embellishment should be intentional and safe: isolated accents with appropriate surrounding gap, not dense stream clutter. Blast-beat rolls opt-in, do not fold authored strict core notes destructively. Keep existing valid rolls and boundaries.
- Profile presets/cleanup, ensure descriptions accurate, legacy built-ins removed not custom entries; controls normalized across wizard and rebuild, same values same effective behavior. Decide if distinct Ura course card is warranted; current auto checkbox and output differ between modes, inspect derivation rather than assumptive Oni+X.
- UI maintenance only where needed: tooltips for ambiguous control semantics, concise inline text for conceptually difficult options, verify black/dark variants and compact tom controls, section matrix layout, independent zoom, selected project persistence, chart-builder action placement and no stale reopen. Improve report/diagnostic visibility as above. Preserve user-approved metronome and highway performance. Consider project/version labels and build comparison so user can identify exact variant rather than guessing from auto-vN.
- Retry installer/deployment packaging; audit runtime/assets/dependency inclusion, fresh Windows install on supported PC, user-data preservation, no large ML download by default. No release until current branch tested and owner approves.

### P4 — Longer-term engineering roadmap retained from Dec 20
- Trusted alignment benchmark: manual verified anchors across representative good/bad/holdout songs, report true absolute/signed residuals; earlier 94-workspace raw draft-proxy audit is not ground truth. Reusable evidence/cache, bounded multi-state time/rate solver and local class-aware acceptance if still justified. Confidence overlays, review/repair with pin sync and undo, actual TJA timing audit, avoid forced alignment in ambiguous repeated bars. Existing TODO.md T1–T5 remains historical design reference; don't blindly restart T2.1 which already had implementation.
- Recover orphaned projects/drafts and simulator exports with explicit review, restore paths/versioning/archive organization; ensure no data loss across naming/version changes.
- More complete chart DNA/performance/ergonomic profile diagnostics; optional original music-oriented pattern templates generated from rules, not copies of official charts.
- Optional synchronized lyrics with validated engine format, user-supplied text/timings, cue editor, round-trip metadata. Park until user asks.
- Audio-only improvements and optional research later; no FL Studio stems or paid dependency as requirement; retain CPU Standard path.
- Full regression, headless/API and real Windows packaging verification before release. Update canonical repo docs and local release draft once approved. No branch merge yet.

## 7. Non-regression contracts from earlier work

- Immutable score geometry separated from performance timing and arrangement; raw MIDI bar/tick membership, retained output spans, exact editor/export grids when available. Never realign or resplit source measure geometry for a creative phrase. Logical musical pulse can differ from source quarter BPM; 6/8 pulse is dotted-quarter when appropriate and needs meter-aware rules rather than universal divide-by-two. Don't change metronome/grid tempo to make pattern generator work.
- The user was happy with timing in several songs. Rolling Viterbi DP and rescue retain legacy fallback; logs include pooled nearest-hit but also class-aware ordered one-to-one ±20/35ms, precision/recall, matched p95 and read-only phase alternatives. These are evidence from transcription not truth. Don't claim a repeated beat match proves correct whole-bar phase or that XML onset agreement proves audio sync.
- Grid-locked Chart Builder: cached analysis rebuild respects current bar times, meter and offsets, section boundaries; choose active/all courses; preserve compatible manual edits or explicitly replace with recovery. Timing edits (pins, global offset, straighten etc.) do not regenerate chart. Chart Builder transaction: slider/profile staging only, explicit preview or optional live preview, Apply one undo checkpoint, discard safe, stale preview invalidated; navigating or opening project never rebuilds/exports.
- Manual note/roll edits remain intact unless explicitly replaced. Strict source cannot be weakened by creative fallback, density caps or phrase plans. Cymbal policy still determines how many cymbals become notes. Actual authored fast notes/tuplets protected. Distinct simultaneous kit events may legitimately map to one chart hit. Occupied target cells ≠ all distinct events preserved.
- Exact chart snapshots for Save As, drafts/metadata, backup-before-replacement. Full original audio preserved unless separately rendered derived trim/fade under explicit instruction. Shared chart tail across courses, optional empty outro bars; retain valid cross-bar rolls, reject invalid direct manual roll requests as appropriate.
- Preserve simulator TJA background/video/header metadata independently of SCENEPRESET. Rebase relative media paths only when necessary, never touch unrelated VideoLibrary. Safe grouped project picker/default Oni, archive game/workspace/linked drafts independently; no silent overwrite/re-export. Existing file safety/recovery features must continue.
- UI: independent reference and chart ticks/music, metronome good now, alignment/calibration controls; 144Hz highway previous measurements ~143 rAF FPS, avoid rerender/regeneration cost on every tick/window switch. Dark theme with crisp styling and consistent controls.

## 8. Suggested first message to Regs next session

“I read the handover and changelog. The latest Creative Groove Chains build is the baseline: Multi-Measure Calls finally produced consecutive triples with breathing room. I will stay on the current MusicXML branch and preserve it. Before changing anything, let's confirm the branch/latest files and capture the successful preset/report if available. We can either refine connected fast-groove compounds/GP motif reuse or resume the MusicXML extraction work without reopening the failed timing cases. Which is your priority today?”

If Regs already clearly authorizes a particular next sprint, follow that instead of asking again. Acknowledge what is verified versus proposed, and do not spend his allowance retesting the whole development history.
