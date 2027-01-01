# TaikoLab

**AYOOO TAIKO PLAYERS!!**

TaikoLab turns music from your library into editable `.tja` charts for OpenTaiko and YataiDON. It started as a personal tool because I wanted more Western punk, hardcore, metal, rock, and alternative music to play on Taiko. The idea is simple: generate a strong starting chart, then give you the tools to shape it into something that actually feels good to play.

The Auto Builder creates Easy, Normal, Hard, and Oni charts. The Customization Console lets you adjust the grid, arrange sections, edit hits and rolls, rebuild courses using new slider settings, and listen back against the recording. You can save editable drafts independently of your game exports and send finished charts directly to the simulator's Songs folder.

**Development status:** The current working release is 0.2.2. The newer editor improvements described here are in the development source and are recorded under Unreleased in the changelog. The next development focus is much better MIDI-to-recording synchronization for live-band music. It is not yet a solved problem.

<img width="1469" height="1015" alt="TaikoLab Auto Builder" src="https://github.com/user-attachments/assets/4ba26227-94a8-42d4-933b-e1ee88e7a38b" />
<img width="2555" height="1417" alt="TaikoLab Customization Console" src="https://github.com/user-attachments/assets/766ecb9c-aa49-42ca-bddc-4c7763a0e0d5" />

## Choose your edition

TaikoLab now has two installation profiles. **Standard is the recommended release for most users.**

| Edition | What it includes | Who should use it |
|---|---|---|
| **Standard (recommended)** | CPU-only PyTorch, Beat This, ADTOF, librosa HPSS, MIDI alignment, and the full chart editor. No NVIDIA GPU or CUDA installation required. | Normal chart creation and editing. |
| **ML (optional)** | CUDA-enabled PyTorch and Demucs stem separation, in addition to the Standard pipeline. | Users with a compatible NVIDIA GPU who want to experiment with GPU-powered stem analysis. |

The Standard edition does not install Demucs or the CUDA/NVIDIA Python package stack. This keeps the normal installation substantially smaller and avoids downloading GPU dependencies that most users do not need. The ML edition is an optional, larger install.

The installer remembers the selected edition during updates. The package manager also clears its downloaded dependency cache after a successful setup to reclaim disk space.

## Getting started (Windows)

1. Download **TaikoLab Standard** unless you specifically want the optional ML stem-separation features.
2. Extract the ZIP to a permanent folder. Do not run TaikoLab from inside the ZIP.
3. Double-click `START_TAIKOLAB.bat`.
4. On first launch, TaikoLab downloads its local Python 3.12 environment and installs the selected edition's dependencies. An internet connection is required during setup.
5. If Microsoft Edge WebView2 Runtime is missing, the setup process will offer to install it.
6. When setup finishes, TaikoLab opens in its desktop window. Future sessions can use the desktop shortcut or `run_app.bat`.

**Updating:** Close TaikoLab completely and run `UPDATE_TAIKOLAB.bat`. The updater retrieves the latest application files from the repository's `master` branch and updates dependencies while preserving the installed Standard or ML profile, workspace, and settings. Back up your workspace regularly.

To switch an existing deployment manually, run one of these from its folder:

```powershell
.\scripts\setup_deployment.ps1 -Edition Standard -Update
.\scripts\setup_deployment.ps1 -Edition ML -Update
```

## Build a chart

1. Choose an audio file (`.mp3`, `.ogg`, `.wav`, or `.flac`). Audio is required.
2. Add a MIDI file (`.mid` or `.midi`) when you have one that matches the recording.
3. Add a Guitar Pro file (`.gp`, `.gpx`, `.gp5`, and supported earlier formats) when available.
4. Enter the song title and artist. Use Lookup if you want to search for track details. Optionally enter an append tag (such as v2 or an experimental label); turn it off for an untagged title.
5. Choose the OpenTaiko/YataiDON Songs folder, or select the game's executable to locate its Songs folder. Choose a scene if desired.
6. Adjust the chart controls and click **Build & Export Chart**. The live build monitor shows pipeline output, and the generated chart opens in the Customization Console.

### Getting the best results: MIDI and Guitar Pro

Audio-only chart generation is supported, but the most reliable results come from giving TaikoLab accurate tab information for the same recording.

- **MIDI is strongly recommended for timing and note placement.** TaikoLab reads MIDI events and aligns them against the audio, using the recorded performance to help correct timing drift and place events against the actual track. A reasonably accurate MIDI that matches the recording can make a substantial difference.
- **Guitar Pro is recommended for musical structure.** Its measures, section markers, meter information, and musical cues can help TaikoLab identify sections and organize the chart. This is especially useful for sectioning.
- Use files that match the exact version or arrangement of the audio as closely as possible. A MIDI or GP file from a different edit, live performance, or arrangement can introduce mismatches rather than improve alignment.
- Songsterr is one source I personally use for MIDI and Guitar Pro material. It is a paid service, but TaikoLab is not tied to Songsterr; compatible files from other sources can be used. Psst. Take a look here. https://github.com/Metaphysics0/songsterr-downloader

### What the pipeline does

In the Standard edition, TaikoLab uses CPU audio analysis and HPSS-based percussion analysis, with MIDI-to-audio alignment when a MIDI file is supplied. The optional ML edition adds Demucs stem separation and GPU-oriented analysis modes. HPSS is harmonic/percussive filtering, not full instrument stem separation. Standard is CPU-only, but it still uses existing neural analysis components (Beat This and ADTOF); a separate DSP-only alignment experiment is planned.

When a chart is exported to OpenTaiko or YataiDON, the full-mix audio is exported as `Artist_Title.wav`, based on the artist and title entered in the Auto Builder. The exported TJA's `WAVE:` field is updated to point to that exact filename. Internal processing files such as `audio_clean.wav` remain internal to the TaikoLab workspace.

## Edit a chart

Open the Customization Console, then choose the song and difficulty. Oni is the normal starting course for new editor sessions when available; saved drafts can retain their own course selection.

### Get the timing right first

1. Play the recording and compare chart clicks against the music. The MIDI reference click track has its own toggle and volume, separate from chart clicks and music.
2. Use **Grid mode** to drag barlines into place, pin trusted barlines, or use **Auto-Sync Between Pins** to suggest adjustments within a region. **Straighten Range** uses a steady tempo for the selected range; Reset Grid restores the generated grid when compatible.
3. Use the global offset to shift the chart against the recording without rearranging the notes. A separate click offset is available for playback calibration.
4. Timing-only grid changes preserve existing note and roll placement within measures. Invalid grid changes are rejected instead of silently regenerating the chart. Different recording versions, pickups, unusual meters and very expressive live performances may still require manual corrections.

### Shape the arrangement

- Use the note tools to add or edit Don, Ka, big notes, rolls, balloons and Kusudama. Off-Grid (Free) allows finer manual placement.
- Use the **Section Builder** and Section Matrix to shape individual parts or compare section/difficulty settings. Rebuild a section when you want to regenerate its arrangement.
- Open **Chart Builder** to change overall density, grooves, instrument emphasis, phrasing, roll frequency and highway speed. Controls are grouped into collapsible categories.
- Slider settings and saved profiles are staged. Selecting a profile does not change the accepted chart and turns Live Preview off. **Preview** explicitly displays a temporary candidate; **Discard** restores the accepted settings. **Apply rebuild** asks which difficulties to regenerate and whether to keep compatible manual edits. The rebuild uses cached analysis and locks the existing bar geometry; it does not restem or rerun the pipeline.
- Applying a rebuild creates an undo checkpoint and recovery snapshot. If the existing chart and source grid cannot be matched safely, the rebuild is rejected rather than changing your timing.

### End the chart without cutting the music

Use **Chart Tail** to choose a common barline shared by the active difficulties.

- Leave **Shorten audio and fade to silence** unchecked to keep the full recording in the export.
- Add optional empty outro bars when you want the game to continue playing music before displaying results. The game controls when playback ends; a full-length WAV alone does not force it to play past the chart.
- Enable the fade only when you want a shortened, faded audio copy. TaikoLab does not modify the original recording.

### Save, export and manage files

- **Save Draft** keeps an editable project separate from the exported game chart. **Open Draft** restores the project and its saved chart snapshot.
- The Customizer's title, artist and append-tag controls let you name alternate versions without displaying storage filenames as titles. Storage IDs and displayed song titles are separate.
- **Export / Save Chart** (Ctrl+S) exports the current chart; it is not the same as saving a draft. Use Save As for another song version. Review overwrite confirmations carefully.
- Exports preserve compatible background video/image headers already in the target TJA, independently of scene selection. Save As can inherit and rebase background paths when the source and destination folders differ. Background media is not copied or deleted by this operation.
- **Delete / Archive** lets you review and move game exports, workspace songs and linked drafts into recoverable backups. Imported TJA archive operations do not remove unrelated media. Review the listed paths before proceeding.
- Use **Open Existing TJA** to work on a community chart; attach its audio if prompted.

### Useful shortcuts

| Shortcut | Action |
|---|---|
| Space | Play or pause |
| Ctrl+A | Select all notes and rolls in the active course |
| Ctrl+Z / Ctrl+Y | Undo / redo |
| Ctrl+C / Ctrl+V | Copy / paste |
| F | Flip Don and Ka on the selection |
| Delete | Delete selected items |
| I / O | Mark section start / end |
| S | Toggle free/off-grid placement |
| Ctrl+S | Export / save chart |

The editor's Keyboard Shortcuts menu lists additional controls. Volume, theme, UI scale and undo-history preferences can be adjusted independently.

## What's included

**Automatic Chart Builder**
- Four generated difficulties, reusable chart-control profiles, title/artist tags and scene selection.
- Audio-only chart generation and MIDI-informed generation; matching MIDI is the recommended route for timing-critical punk, hardcore, metal and alternative recordings.
- Optional GP structure and meter hints, persistent build log and Standard/ML edition-specific controls.

**Visual Chart Editor**
- Note and roll editing, timing-only grid operations, reference-hit playback, free placement and section tools.
- Explicit chart rebuilds with scope selection, isolated previews, undo and recovery checkpoints.
- Imported TJA editing, editable drafts, separate export and archive workflows, shared tail trims.

**OpenTaiko / YataiDON integration**
- Dedicated `00 _TaikoLab AutoCharts` export box.
- Normalized artist/title audio filenames and matching `WAVE:` headers, independent from internal audio filenames.
- Background metadata preservation, overwrite checks and recoverable file management.

### Developer-only legacy migration and timing baseline

The development repository includes two standalone utilities. They are not required for normal chart making.

```powershell
.\.venv\Scripts\python.exe .\Migrate_TaikoLab_Legacy_Audio_Names.py
.\.venv\Scripts\python.exe .\Audit_TaikoLab_Alignment_Baseline.py
```

The migration starts in dry-run mode. Only after reviewing the list and closing TaikoLab and the simulator, add `--apply` to migrate eligible older exports with backups. The timing audit reads cached analyses and drafts and writes local reports. It does not rescan audio or calculate independently verified accuracy unless you supply checked audio anchors.

Keep generated `alignment_benchmarks/` reports, personal media, workspaces and backup files local.

## Create deployment packages

From the repository folder, run these commands in PowerShell:

```powershell
.\scripts\create_deployment_zip.ps1 -Edition Standard
.\scripts\create_deployment_zip.ps1 -Edition ML
```

Each command creates and verifies a separate, self-selecting ZIP beside the repository. The Standard package is the default if `-Edition` is omitted. The archive excludes Git data, virtual environments, caches, workspaces, and local backups. The package contains the edition marker that tells the first-run installer which dependency profile to install.

## Developer commands

- Start the embedded desktop app: `.\scripts\run_desktop.ps1`
- Start the browser-based local UI: `.\scripts\run_ui.ps1`
- Run tests: `.\scripts\run_tests.ps1`

## Development roadmap

See [CHANGELOG.md](CHANGELOG.md) for release and unreleased changes, [TODO.md](TODO.md) for the prioritized roadmap, and [HANDOVER.md](HANDOVER.md) for technical architecture and continuation instructions. Near-term work will benchmark and improve MIDI drift correction without making new machine-learning or GPU dependencies mandatory. Further goals include better recovery tooling, timing diagnostics, a streamlined editing interface and synchronized lyrics.

## Feedback and support

TaikoLab is free to use. If it helps you turn some of your favorite music into Taiko charts, you're welcome to support continued development on Ko-fi: [ko-fi.com/xregs](https://ko-fi.com/xregs).

Found a bug, encountered an issue, or have an idea for a feature? Please open an issue in the [TaikoLab GitHub repository](https://github.com/Reg0lino/TaikoLab/issues).

This is still an evolving project. I use it myself, keep testing it against different music, and intend to keep improving chart quality and the editing workflow. Feedback is welcome.

Thanks for giving it a try. Have fun making charts!
