# Copilot Handoff Log

## Current task

The tail-trim feature described below is implemented and verified. The latest uncommitted iteration adds native editor WebView zoom controls and routes imported-TJA exports to the configured Songs area with backups and companion audio. See the latest handover addendum for implementation details, test results, deployment state, and next-sprint requirements.

## User requirements and decisions

- Tail trim is for the custom editor, across all difficulties.
- Place it near Song Sections.
- Trimming must not destroy the original section metadata; the section display should reflect the visible/trimmed chart.
- Ask whether to fade audio; fade is optional because some tracks do not need it.
- The operation must be safe and undoable.
- Preserve every existing section control, reorganize controls into boxes, prevent overlap/wrapping, and support global UI scale.
- User explicitly requested this handoff log for the next coding iteration.

## Repository state at task start

- Branch: `feat/section-editor-tail-trim`
- HEAD: `8248ff2` (`added some new timing rules. better sectioning better grid`)
- `origin` remains `https://github.com/Reg0lino/TaikoLab`; no GitHub fork or push has been done.
- Worktree was clean before this task's edits.
- Earlier completed features in this branch baseline: select-all notes, expanded lane zoom, and editable scene preset selection.

## Implementation notes

- `SongOverrides` is the natural persistent/undoable home for trim and fade settings. Undo snapshots already copy overrides and course snapshots.
- Chart measures are represented per difficulty. The trim implementation must validate the chosen time against each course's barlines and retain at least one measure in every course.
- Imported TJA chart measures are shifted by `global_offset_ms`; the user-facing cutoff is stored in chart-time coordinates. Imported chart trim therefore accounts for that shift, while generated charts use the stored cutoff directly. Audio rendering accounts for the global offset.
- Original audio must never be overwritten. A derived WAV beside the source/TJA (or in the export directory) will be used for preview/export.
- TJA export must physically remove tail measures while preserving the original file's other formatting and metadata. TJA `WAVE` should point to the derived WAV.
- Section metadata remains in `overrides.sections`; the section list, inspector range, region overlays, and loop endpoint honor the trim without shortening stored section objects.
- `SavedProject.lane_zoom` validation must match the lane slider's existing 90–1240 range.
- `soundfile` is optional under the project's `audio` extra; if it is unavailable or cannot decode an input, report an explicit error instead of silently pretending audio was edited.

## Progress

### Implemented

- Added validated `trim_end_sec` and optional `audio_fade_duration_sec` fields to `SongOverrides`; fade requires a trim. Saved-project lane zoom now validates 90–1240, matching the existing slider.
- Added `trim_chart_tail` for a shared barline cutoff across active courses. It keeps at least one measure, closes a roll that crosses the cutoff, and keeps balloon counts consistent.
- Imported TJA edits now apply the cutoff; TJA export removes discarded measure rows, updates the `WAVE` header when a derived file is used, and retains the original section overrides after save.
- Added `ui/audio_edit.py` to cut audio and optionally apply a linear fade-to-silence into a separate WAV. Original audio is never overwritten; missing/unsupported audio produces an explicit error.
- Audio preview routes accept trim/fade parameters for both generated songs and imported TJA. Imported offsets account for the actual clamped chart offset.
- Added a shared-barline picker, an explicit fade choice, confirmation, clear-trim action, and Undo integration. Section list/inspector/regions/looping honor the trim; selection moves to the last visible section if its old selection is fully trimmed.
- Reorganized the Section Inspector into responsive boxed groups, preserving existing control IDs and settings. The trim panel is adjacent to Song Sections and remains available in imported-chart mode.
- Added `tests/test_tail_trim.py` for shared-course trimming, crossing rolls, imported TJA export/API behavior, source-preserving audio fade, offset clamping, schema validation, and zoom bounds.

### Verification

- Full test suite: **185 passed, 1 skipped** (65.43s). Three existing `audioread` deprecation warnings were emitted.
- Ruff passed for changed Python files when excluding known pre-existing server/editor findings (`S110`, `BLE001`, `RUF046`).
- `node --check src\taikolab\ui\static\app.js` passed; `git diff --check` passed.
- Pylance reported no new errors. Existing warnings remain for two unused `song_id` parameters in `server.py` and `_NOTE_ROW` in `tja_editor.py`.
- Browser layout checked at 100%, 80%, and 60% UI scales at 1024px viewport width; measured document width matched viewport at all scales. Visual check at 100% and 60% showed no wrapped/overlapping inspector controls.
- Temporary local validation server was stopped.

### Handoff status

- All requested code changes are implemented and tested; the current branch remains `feat/section-editor-tail-trim`.
- No commit, push, or GitHub fork was created. `origin` remains the original repository.
- Earlier branch baseline already contained the select-all, expanded lane-zoom slider, and scene preset editor fixes.
- Review current `git status` before continuing; only this task's source/test/log changes should be present.

## Latest analysis: lane highway speed and star ratings (planning only)

No application code was changed for this analysis.

### Lane speed findings

- The custom editor currently maps chart time to x-position linearly using `laneZoom` as pixels per second. Measure/barline positions, slots, rolls, and notes all use this fixed time-based transform; `measure.scroll` does not affect their drawn x-coordinates.
- The HUD reports effective speed, but that is informational only. Generated charts report `target_highway_speed * measure.scroll`; imported TJA reports `bpm * scroll`.
- TJA export can normalize scroll as `(target_highway_speed * measure.scroll) / active_bpm`, so `BPM × SCROLL` represents the chosen target speed times the section multiplier (subject to export rounding/clamping).
- The current neutral reference is lane zoom `340` (displayed as 100%) and target highway speed `101.343`. A speed-aware view can retain lane zoom as an independent magnification and scale local horizontal velocity by `effective_speed / 101.343`.

### Suggested lane implementation

- Build a continuous, piecewise time-to-distance mapping from effective scroll velocity. Integrate across measures so section speed changes alter movement rate without making notes or barlines jump at boundaries.
- Use the same mapping for notes, grid/barlines, rolls, selection, hit-testing, dragging, and the visible-time window. Editing should use its inverse mapping; do not retain a time-linear hit-test while rendering with speed-aware coordinates.
- Preserve `laneZoom` as the user's magnification and keep the 340/100% position calibrated to the default highway speed. Verify global speed, section multipliers, offset previews, and measure timing changes.
- Imported TJA can contain zero or reverse scroll. Decide a clear policy for those cases before implementation, since a non-monotone time-to-x mapping makes pointer-to-time editing ambiguous. A safe first scope could support positive scroll exactly and retain/warn on the existing time-based editor for unsupported reverse-scroll spans.

### Star-rating findings

- Stars are already automatically estimated during chart construction, after generated notes and manual note edits are applied. The formula is a simple average-NPS heuristic: count Don/Ka (including big notes as one hit), divide by chart duration, multiply by 1.1, round, then apply difficulty-specific offsets and clamps (Easy 1–4, Normal 3–6, Hard 5–8, Oni/Ura 7–10).
- The wizard does not expose a manual star selector. The custom editor has a per-course LEVEL input; changing it stores a `DifficultyRuleOverride.star_rating`, which replaces the estimate. The TJA writer exports the result as `LEVEL:<stars>`.
- The heuristic does not account for peak density, bursts/pattern complexity, note-color changes, rolls/balloons, or other playability factors. Diagnostics calculate peak NPS, but the star estimator does not use it. Thus auto-rating exists, but it is a basic placeholder rather than a robust complexity model.
- The editor's “Reset course edits” action clears note edits and balloon counts, not the star override. A future auto-rating UI should make automatic vs. manual status explicit and offer a way to return to the estimate.

### Suggested star-rating plan

1. Keep the existing estimate as a baseline while defining transparent metrics: average and windowed/peak NPS, density distribution, burst/pattern complexity, and special-note contribution.
2. Derive a deterministic difficulty score from those metrics, with monotonic behavior across generated courses; calibrate thresholds against human-rated charts before replacing the current formula.
3. Keep manual LEVEL overrides, add an explicit “Automatic” reset/state, and test that edits recalculate only when automatic mode is active. Do not introduce ML unless a suitable, licensed, human-rated dataset is available.

## Key files

- `src/taikolab/schemas.py`: trim/fade fields and project zoom bounds.
- `src/taikolab/ui/tja_editor.py`: apply edits to imported TJA, preserve formatting on export, and remove trimmed course tails.
- `src/taikolab/ui/server.py`: build/export/audio routes for generated and imported charts.
- `src/taikolab/ui/static/index.html`: Song Sections and Section Inspector markup.
- `src/taikolab/ui/static/styles.css`: bottom-grid and scale-aware layout.
- `src/taikolab/ui/static/app.js`: trim controls, audio URL updates, section clipping, and undo integration.
- `tests/`: add focused tests for chart trimming, imported TJA export, audio fade/cut, and schema validation.

## If continuing in a later session

- Recheck `git status --short --branch` and review the current diff before making further changes.
- Preserve the original audio, section metadata, and the all-difficulty shared cutoff behavior.
- Do not commit or push unless explicitly requested.

## Implementation: speed-aware lane zoom

The user approved implementing the lane speed visualization and explicitly deferred difficulty-star work.

### Changes

- The lane now maps chart time to horizontal distance using effective highway speed, integrating each measure's speed so section changes affect note/grid spacing continuously.
- Generated charts use the stored `target_highway_speed` and per-measure `scroll`, including the TJA export's scroll clamp and three-decimal rounding. Imported TJA uses BPM times signed scroll.
- Notes, measure/barline grid, rolls, reference hits, and previews share the time-to-distance map. Pointer placement, dragging, barline movement, marquee selection, and wheel navigation use the corresponding screen-space transforms.
- Global highway speed remains adjustable and applies live while its slider is dragged. Its fractional pipeline value remains intact until the user edits it. The 100% lane zoom maps to the default highway speed (101.343); zoom remains an independent magnification.
- Updated the lane zoom/HUD tooltips to explain the 100% reference and section speed behavior.
- If a chart has no saved global speed override, its effective lane speed now uses the precise default (101.343), rather than the slider's integer-rounded value.
- Difficulty estimation was not changed.

### Verification

- `node --check src\taikolab\ui\static\app.js` passed.
- `git diff --check` passed.
- Browser check confirmed that, in a 2x section, doubling lane zoom produces the same note position as doubling global highway speed. At 340 zoom and the default speed, the test note was at x=211.997; both comparisons placed it at x=313.994.
- A browser reload showed the editor and controls; the only console message was a 404 for a nonessential resource. Navigated away after the synthetic check to clear its temporary in-page state.
- No commit, push, or GitHub fork was created.

## Follow-up: section time-signature choices

- Expanded the Section Inspector's `Time Signature Override` dropdown in `src/taikolab/ui/static/index.html`, grouping quarter-note and eighth-note meters for easier scanning.
- Added quarter-note meters from 2/4 through 7/4 and eighth-note choices from 3/8 through 16/8, including 5/4, 9/8, 11/8, 13/8, and 15/8.
- The existing override handler already parses the selected numerator/denominator and rebuilds the chart; the meter schema accepts numerators and denominators through 32, so no additional generation logic was needed.
- Verified JS syntax, `git diff --check`, and the required meter option values in the HTML. No commit or push was created.

## Follow-up: speed-only section control

- Moved the section highway speed multiplier from Pattern & Density to Timing & Meter, next to BPM and meter controls.
- Added `Apply Speed Only`. It updates only the selected section's scroll multiplier and matching in-memory measure scroll values, leaves notes and other settings unchanged, and is undoable without a chart rebuild. If the active difficulty already has a custom section rule, only that difficulty is changed; otherwise the shared section setting applies to all difficulties.
- The action is intentionally unavailable for imported TJA charts because their formatting-preserving export path does not currently persist section scroll-multiplier overrides.
- Browser verification confirmed the notes remain unchanged, the selected measure speeds update across the intended scope, and Undo restores the previous speed. JavaScript syntax and `git diff --check` passed.
- Go-Go Time marks a scoring-bonus segment and exports as `#GOGOSTART` / `#GOGOEND`. YataiDON's upstream TJA parser has handlers registered for both commands (`Yonokid/YataiDON`, `src/libs/parsers/tja.cpp`).

## Follow-up: extend the final chart boundary

- Fixed terminal-barline dragging: pointer-to-time conversion now extrapolates beyond the final measure using the screen geometry captured at drag start, so dragging the last line no longer saturates at the old chart end. The endpoint is capped at the song duration and remains subject to existing valid-measure BPM limits.
- When the final grid boundary moves, the last section is adjusted to cover the new chart end. Both the barline and section-end changes are captured in the same Undo snapshot.
- Browser verification simulated dragging a final boundary from 2.0s toward a 3.25s track end. The preview and saved barline reached 3.25s, the last section extended to 3.25s, notes were unchanged, and the Undo snapshot retained the original 2.0s values.
- The earlier waveform-region disappearance could not be reproduced separately; keeping the last section end aligned with an extended chart should cover the tail region in the relevant case.

## Follow-up: builder console and section layout

- Confirmed the Michael Jackson - Beat It replacement workspace was archived under `workspace/_backups/michael-jackson-beat-it-auto_20261203_103455_087011`; simulator output backups remain handled separately.
- The wizard now starts builds as background jobs and polls the build-status endpoint for incremental logs. Pipeline stdout and stderr are merged, Python output is unbuffered, and carriage-return progress updates are retained. The console is taller, auto-scrolls, and reports running/complete/failed states.
- Rebalanced the editor bottom grid to `0.98fr / 1.02fr`, placing the divider slightly left of center, and prevented paired sensitivity labels from wrapping awkwardly.
- Verification: full test suite **198 passed**, three existing `audioread` deprecation warnings; updated JavaScript syntax, selected Ruff checks, and `git diff --check` passed.
- The running desktop server was left untouched. Restart TaikoLab to load these changes.

## Follow-up: editor session persistence, layout, and first-barline adjustment

- Narrowed the Song Sections/Section Inspector grid to `0.88fr / 1.12fr` with 360px/520px minimums. Section list/header typography is now scoped to that module so the lane and waveform headings keep their normal size; inspector labels remain non-wrapping.
- Expanded the inspector's “Max NPS” label to “Max Notes/Second” and clarified its tooltip.
- Builder session state is saved locally even without a named profile: every range slider and the most recently selected audio, MIDI, and Guitar Pro paths are restored after wizard settings load.
- Custom-editor slider state is saved in local storage per song or imported TJA source. It includes the selected difficulty/section, range controls, and lane viewport position; switching charts flushes pending state first. Restoring values reapplies the chart controls and inspector state.
- First-barline dragging now maps pointer positions left of the first measure by extrapolating from its screen geometry, allowing an offset first measure to move earlier (but not before time zero).
- Verification: full test suite **198 passed** with three existing `audioread` deprecation warnings; focused layout/wizard tests passed; both frontend scripts passed `node --check`; first-barline leftward mapping check passed; `git diff --check` passed.
- The desktop server was not restarted. Restart TaikoLab to load the latest UI changes.

## Follow-up: source sensitivity label wrapping

- Fixed the Source Sensitivity & Thresholds inspector by separating each slider title from its value badge and putting both in a dedicated header row. The former label markup treated title text, embedded value spans, and closing punctuation as separate flex children, producing the stacked fragments seen in the UI.
- Applied the same structure to Drums, Vocal Min, Guitar Min, Cymbal Sensitivity, and Quiet-Guitar; the drum multiplier now displays its `x` suffix in the value badge. Clarified the Max Notes/Second tooltip.
- Verified in the live browser at 1250px viewport width after reload: titles and badges stay on one row and all sensitivity controls fit without fragmented wrapping. Full suite passed (**198 passed**, three existing audioread deprecation warnings); `node --check` and `git diff --check` passed.

## Follow-up: readable audio-decode failure

- The reported Sum 41 build failed while decoding `audio.flac`: libsndfile reported “flac decoder lost sync,” librosa's fallback had no backend, and no ffmpeg fallback succeeded. This points to damaged/truncated audio or a decoder/format issue; it does not prove which without testing the source file.
- Added a typed `AudioDecodeError` and narrow CLI handling for the import-tab pipeline. It now exits cleanly with an `INPUT AUDIO ERROR` explaining the likely cause, whether ffmpeg was available, how to replace/re-encode the input, and that chart generation stopped, rather than dumping a Python traceback. Other exceptions remain unchanged and visible.
- Added regression tests for lost-sync messaging and traceback-free CLI output. Focused audio tests passed (8 tests); full suite passed (**200 passed**, three existing audioread deprecation warnings).

## Handover addendum: deployment, editor refinements, zoom, and imported TJA saving

### Branch and deployment package

- Active branch is `feat/gaming-pc-deployment`, at pushed commit `597242d` (`Explain audio decode failures clearly`). The earlier `feat/section-editor-tail-trim` branch remains the preserved prior build; do not overwrite it.
- The latest verified gaming-PC package is `C:\!CODE\TaikoLab-Deployment-20261204-101348.zip`. It includes the current editor and Auto Builder zoom controls, friendly scene labels, imported-TJA export fixes, and the Windows taskbar icon configuration. The package builder verified that `src/taikolab/ui/static/assets/icon.ico` matches the workspace asset.
- Deployment support files are `requirements.txt`, `deployment/gpu-constraints.txt`, `scripts/create_deployment_zip.ps1`, `scripts/setup_deployment.ps1`, and `scripts/update_deployment.ps1`. The installer uses a project-local `uv`, Python 3.12, and a managed `.venv`; it installs declared requirements, checks WebView2, and runs environment diagnostics. The updater downloads the deployment branch and preserves local workspaces, settings, and unmanaged environments.
- The ZIP builder stages a clean copy, verifies required files, and excludes Git metadata, virtual environments, workspace/input data, settings, handover files, backups, logs, and secrets. Rebuild the ZIP before deploying these latest changes; the handover file itself is intentionally not packaged.

### Recent UI and workflow refinements already on the branch

- The Auto Builder build monitor runs builds in the background and streams console output as the pipeline proceeds. Export opens the console, and replacement builds retain the archive/replace prompt and backup workflow.
- The custom editor's Song Sections and Section Inspector layout is balanced at `0.88fr / 1.12fr` with 360px/520px minimum widths. Sensitivity headings and value badges use a single header row to prevent the fragmented wrapping seen earlier. The section heading is larger, and “Max NPS” is labeled “Max Notes/Second.”
- Builder sliders and last-selected audio/MIDI/Guitar Pro paths persist between sessions. Editor controls and viewport position persist per song or imported TJA in local storage.
- The first barline can be dragged left to correct charts whose timing does not start at the song's absolute beginning. The audio decode failure is now a clear stop message rather than an unexplained Python traceback.
- These refinements are recorded in the preceding follow-ups; restart TaikoLab after deployment to load changed files.

### Current uncommitted implementation

- Replaced the custom editor's fixed Scale dropdowns with − / + / Reset WebView zoom controls in the header and Settings menu. The Auto Builder now has the same controls and reads/writes the same `ui_webview_zoom` preference, so zoom is shared across both pages and app restarts. The old Builder scale dropdown is removed.
- The embedded desktop bridge updates WebView2's native `ICoreWebView2Controller.ZoomFactor` on the WebView UI thread and returns success/failure to JavaScript. Use controller vtable slot 8 for `put_ZoomFactor` (slots 0–2 are `IUnknown`; `get_ZoomFactor` is slot 7; slot 9 is `add_ZoomFactorChanged`). The supported range is 0.25–5.0. Standalone-browser mode falls back to CSS zoom.
- Imported TJA exports now go to the configured OpenTaiko/YataiDON Songs area rather than remaining in the upload temp directory. Uploaded or external charts are placed under `00 _TaikoLab AutoCharts/<sanitized source filename>/`; TJA files already inside the configured Songs root are saved in place. A new destination gets `.tja.bak` containing the imported original; when replacing an existing destination, its prior revision is preserved as `.bak` or as a timestamped backup if `.bak` already exists. Attached/trimmed audio is copied beside the exported chart and the TJA `WAVE` reference is updated. An uploaded TJA cannot be exported when no Songs folder is configured; the API gives a clear 422 instead of silently saving the edited result to temp.
- Imported-chart button text now says “Export to OpenTaiko / YataiDON” when a Songs folder is configured. Without one, it remains “Save TJA” for direct local-file saves.

### Verification and remaining validation

- Full suite: **210 passed**, with three pre-existing `audioread` deprecation warnings. Focused TJA/zoom tests and changed-file Ruff checks passed; `node --check` and `git diff --check` passed.
- Browser fallback validation on `/console`: clicking + changed 100% to 110% and stored `1.1`; Reset restored 100% and stored `1`. API writes were intercepted during this check, so no user preference was changed.
- A fake COM controller test verifies that the native setter invokes WebView2's `put_ZoomFactor` slot. A live TkWebview/WebView2 controller probe successfully set zoom to 1.2 and read back 1.2 (HRESULT 0). This verified the native setter path; restart TaikoLab to load the corrected implementation.
- Imported-TJA regression tests verify the Songs-folder destination, `.bak` contents, attached-audio copy and WAVE reference, unchanged uploaded source, and the missing-Songs-folder error.
- Current worktree contains the above uncommitted application/test changes. Preserve unrelated user edits to the UI assets (`banner1.png`, header images, `icon.ico`, `vs_robot.png`, and the added `vs_robot .png`). Do not stage, revert, or package them unintentionally without checking with the user.

### Shared zoom and scene labels (current uncommitted changes)

- The Auto Builder (`/wizard`) now uses the same − / + / Reset controls as `/console`. Both pages load and persist `ui_webview_zoom` using the shared preferences API and the `taikolab-webview-zoom` local-storage key; the old `ui_scale` dropdown is no longer used by the Auto Builder. WebView2 imposes a 25–500% range, so literal unlimited zoom is not available.
- The deployment launcher starts `taikolab.ui.wizard`; its Tk root now applies `static/assets/icon.ico` as both its window icon and default icon. The ZIP packager requires the icon file and verifies that it is present in the archive.
- Friendly scene labels now apply on both pages while the original scene tag values remain unchanged. Both Auto / None options display as `Auto / Default`; the editor Custom option displays as `Custom`. Both scene dropdowns and the editor's custom tag input have wider styles.
- The requested display-label mapping is:

  | Existing value | Display label |
  | --- | --- |
  | `(Auto / None)` / empty | Auto / Default |
  | `MARIO` | Super Mario |
  | `TOHO` | Touhou Project |
  | `MIKU` | Hatsune Miku |
  | `IA` | Virtual Singer IA |
  | `GUMI` | GUMI Vocaloid |
  | `IMAS` | THE iDOLM@STER |
  | `IMAS_CG` | iDOLiM@STER Cinderella Girls |
  | `IMAS_ML` | iDOLiM@STER Million Live |
  | `IMAS_SIDEM` | iDOLiM@STER SideM |
  | `LOVELIVE` | Love Live Franchise |
  | `YOKAI` | Yo-kai Watch |
  | `YOKAI_MATSURI` | Yo-kai Festival |
  | `YOKAI_HATSUKOI` | Yo-kai Hatsukoi |
  | `YOKAI_TOKOROTEN` | Yo-kai Tokoroten |
  | `YOKAI_YOUGOTA` | Yo-kai Yougota |
  | `MH3RD` | Monster Hunter Portable 3rd |
  | `MH3G` | Monster Hunter 3G |
  | `DQ10` | Dragon Quest X |
  | `PZD` | Puzzle & Dragons |
  | `BUTTOBURST` | Buttoburst Battle |
  | `TONKATSUDJ` | Tonkatsu DJ Agetarou |
  | `TOUKEN` | Touken Ranbu |
  | `TT` | Taiko TT |
  | `YMCK` | YMCK Chiptune |
  | `I7ID7` | IDOLiSH7 Unit |
  | `I7NATSU` | IDOLiSH7 Natsu |
  | `I7REV` | Re:vale Unit |
  | `I7TRI` | TRIGGER Unit |
  | `OSHIRI` | Butt Detective |
  | `GB` | Granblue / GB |
  | `CLOUDS` | Sky & Clouds |
  | `__custom__` / `Custom...` | Custom |

- Current dropdowns also contain `ANIMAL`, `FUNASSYI`, `KUMAMON`, `KOBAYASHI`, `MOMOCLO`, `GMT`, and `A3`. Do not remove these extras unless their availability is checked against the supported YataiDON/OpenTaiko scene tags; add friendly labels if they remain.
- Useful Ctrl+F landmarks:
  - `src/taikolab/ui/static/scene-presets.js`: search `SCENE_PRESET_LABELS` to update the display-name mapping. The shared script updates captions on both pages and does not change option values.
  - `src/taikolab/ui/static/wizard.html`: search `data-webview-zoom="out"` for the Auto Builder's zoom controls; search `id="scenePresetSelect"` for its scene option values.
  - `src/taikolab/ui/static/wizard.js`: search `loadDisplayPrefs`, `normalizeWebviewZoom`, and `applyWizardWebviewZoom` for Auto Builder zoom loading, native/browser zoom application, and persistence. Search `loadWizardSettings` for restoring the selected scene.
  - `src/taikolab/ui/static/index.html`: search `id="scenePresetInput"` for the editor's scene options; search `id="customScenePresetInput"` for the custom scene tag field.
  - `src/taikolab/ui/static/app.js`: search `applyEditorWebviewZoom`, `MIN_EDITOR_WEBVIEW_ZOOM`, and `taikolab-webview-zoom` for editor zoom behavior/persistence; search `setScenePresetControl` and `currentScenePresetValue` for scene selection semantics.
  - `src/taikolab/ui/static/styles.css`: search `.scene-preset-select` for the widened scene controls and `.top-zoom-control` for zoom button styling.
  - `src/taikolab/ui/server.py` and `src/taikolab/config.py`: search `ui_webview_zoom` for shared preference API validation and persistence. `src/taikolab/ui/wizard.py`: search `_SCENE_PRESETS` (around line 126) and `values=_SCENE_PRESETS` (around line 825) if the legacy Tkinter scene control also needs matching labels.
- No commit, push, or deployment ZIP rebuild has been made for the current uncommitted changes.

### Manual balloon 422 follow-up

- The reported server logs contained only HTTP status codes, not the 422 response `detail`, so the exact failing validator remains unconfirmed. The local saved Oni chart had three balloon starts and three matching hit counts; a read-only reproduction added another manual balloon with Oni fill-roll density at 0% and passed validation. The Auto Builder density is not a cap on manual highway edits.
- In `src/taikolab/ui/static/app.js`, `setRollSpan` now rejects spans whose snapped start/end keys are identical. Its previous 30 ms duration threshold could still allow both endpoints to snap to one slot, causing the end marker to overwrite the start. New balloon hit counts are also rounded/clamped to the schema's 1–1000 range before sending.
- Focused UI tests passed (9 total), including three manually edited balloons at 0% auto density and rejection of an unclosed balloon. The Dec 4 deployment ZIP predates this latest guard; rebuild it if deploying this fix.

### Launcher cleanup and taskbar shortcut

- `run_app.bat`, root `launch.ps1`, and deployment setup route through `scripts/run_desktop.ps1` to `python -m taikolab.ui.desktop`. `desktop.py` creates the native TkWebview container and loads `/`, which serves the current web Auto Builder (`wizard.html`); this is distinct from the legacy Tkinter `taikolab.ui.wizard` screen and does not open an external browser.
- The taskbar icon was not successfully resolved. The release shortcut intentionally does not set a custom `IconLocation`; do not claim that Windows taskbar branding works. `desktop.py` still contains its pre-existing Tk window-icon behavior. The user explicitly asked to stop icon work.
- The unused `launch_desktop.ps1` and four obsolete root deployment/repair scripts were moved into ignored `staging-for-delete/`; ZIP creation and deployment updates exclude that folder.

## Final handover: v0.1.0 release and current repository state (2026-12-06)

This section is the current source of truth where older sections above describe earlier branch states or say work is uncommitted. Do not treat those historical statuses as current.

### Published Git state

- Release commit: `e336350` (`Prepare TaikoLab v0.1.0 release`).
- `origin/main` points to `e336350`; annotated tag `v0.1.0` points to that same commit.
- GitHub's default branch was still `master` (`origin/HEAD -> origin/master`) at last verification. Publishing `main` did not change the default branch and did not create a GitHub Release.
- The local/current working branch is `feat/gaming-pc-deployment` at `4644eeb` (`fixed gitignore for release`), pushed to its matching remote. It contains two later commits: `80e557f` (`icon problems`) and `4644eeb`; those are not on `main`/`v0.1.0`. `80e557f` only changed `icon.ico`; `4644eeb` added `githubcopilotmem.md` to `.gitignore`.
- The release README and app version in `pyproject.toml` say `0.1.0`. `CHANGELOG.md` already has later `0.2.0`/`0.2.1` entries and duplicate version sections; this mismatch was noted, not reconciled for release.
- At last status check the tracked worktree was clean. Two untracked user files, `README2.md` and `releasedraft1.txt`, exist at repository root; preserve them and do not stage or overwrite them without instruction.

### What is in the published release

- The custom editor includes the Select All button and `Ctrl+A` selection handling for notes/rolls in the active course; Ctrl+A no longer falls through to selecting the page text when the editor handles it. Existing edit shortcuts include undo/redo, copy/paste, delete, flip Don/Ka, lane zoom, and grid tools.
- Both web pages have WebView zoom controls. The desktop bridge applies `ICoreWebView2Controller.ZoomFactor` via `src/taikolab/ui/webview_zoom.py`; the setter is controller vtable slot 8 (`put_ZoomFactor`), with validation from 0.25 to 5.0. Browser fallback uses CSS zoom. Zoom preference is shared/persisted through `ui_webview_zoom`.
- Friendly scene captions are provided by `src/taikolab/ui/static/scene-presets.js`, retaining original scene tag values in generated/exported charts. The dropdowns were widened.
- Manual balloon drawing rejects spans whose endpoints snap to the same chart slot, preventing the end marker from replacing the start marker. Balloon hit counts are rounded and clamped to 1–1000. The Automatic fill-roll density does not cap manual edits; server-side validation checks marker pairing and `BALLOON:` counts.
- Imported TJA exports use the configured Songs folder and preserve the original using `.bak`/timestamped backups. Attached audio is copied beside the output and the TJA `WAVE` reference is updated. Existing project drafts and source files are preserved as described in the implementation tests.
- Auto Builder sliders and last-selected audio/MIDI/GP paths persist. Editor slider/viewport state persists per song/import. First-barline movement to the left, live build-monitor output, and clearer audio decode failure messaging are also included.
- Section Inspector wrapping/layout, larger section headers, clearer “Max Notes/Second” wording, pipeline scene selection, and other UI refinements from earlier handovers are part of the release.

### Launch and deployment routes

- Main desktop route: `run_app.bat` -> `scripts/run_desktop.ps1` -> `.venv\Scripts\python.exe -m taikolab.ui.desktop`. `launch.ps1` also delegates to `scripts/run_desktop.ps1`. The embedded server serves `/` as the web Auto Builder; `/console` is the Customization Console.
- `scripts/run_wizard.ps1` and `scripts/run_ui.ps1` remain in the repository as fallback launchers. `.gitignore` now lists them, but they are already tracked, so the rules alone do not untrack/delete them.
- `START_TAIKOLAB.bat` invokes `scripts/setup_deployment.ps1`, which installs local `uv`, Python 3.12 and a managed `.venv`, installs `requirements.txt`, checks WebView2 and runs environment diagnostics. It launches the embedded desktop app. The setup also creates/refreshes a per-user `TaikoLab.lnk` targeting `pythonw.exe -m taikolab.ui.desktop`; a prior legacy `TaikoLab Wizard.lnk` is removed if it matches the legacy target.
- The custom icon did not display as expected and was explicitly deferred. The release shortcut does not set a custom shortcut icon. Do not spend further time on branding unless the user reopens the request.
- `UPDATE_TAIKOLAB.bat` invokes `scripts/update_deployment.ps1`. It downloads the `main` branch archive, copies updated files while preserving local workspace/settings/environment data, and updates requirements. It does not delete obsolete files from an existing install.
- The only deployment ZIP builder is `scripts/create_deployment_zip.ps1`. It packages the current working tree (not a Git fetch/pull), excludes `.git`, `.venv`, workspace/media, caches, backups, logs, `staging-for-delete/`, and local handovers, then validates required paths and excluded archive entries. Therefore update/checkout the desired commit before packaging; any non-excluded uncommitted edits are included. `v0.1.0` is the known release commit to package.
- The release ZIP was not built by this handover task. The user intends to create and upload it independently.

### Verification

- Before publishing `v0.1.0`, the full test suite passed: **211 passed**, with three pre-existing `audioread` deprecation warnings.
- Changed Python lint checks passed when excluding known pre-existing Ruff findings (`S110`, `BLE001`, `SIM102`, `RUF015`). PowerShell scripts parsed successfully, and `git diff --check` passed.
- Release checks confirmed `origin/main` and `v0.1.0` resolve to `e336350`. No app launch on the other PC or visual taskbar-icon validation is claimed.

### Suggested next steps for Gemini

1. Treat `origin/main` at `v0.1.0` as the published release; the local feature branch is later and is not the release ZIP source unless explicitly promoted.
2. Keep `README2.md` and `releasedraft1.txt` untouched unless the user requests adopting them as public-facing copy.
3. If preparing a release ZIP, check out/fetch `main` at the intended commit and run `.\scripts\create_deployment_zip.ps1`; inspect the generated archive before uploading.
4. Do not delete the ignored fallback launchers or staged files as part of routine cleanup. The user asked to ignore fallbacks, not delete them.
