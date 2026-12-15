# TaikoLab

**AYOOO TAIKO PLAYERS!!**

TaikoLab turns music from your library into editable `.tja` charts for OpenTaiko and YataiDON. It started as a personal tool because I wanted more Western punk, hardcore, metal, rock, and alternative music to play on Taiko. The idea is simple: generate a strong starting chart, then give you the tools to shape it into something that actually feels good to play.

The Auto Builder creates Easy, Normal, Hard, and Oni charts. The Customization Console lets you adjust notes, barlines, scroll, sections, rolls, balloons, and timing while listening back to the song. Finished charts can be exported straight into your simulator's Songs folder.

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

**Updating:** Close TaikoLab completely and run `UPDATE_TAIKOLAB.bat`. The updater retrieves the latest main-branch application files and updates dependencies while preserving the installed Standard or ML profile, workspace, and settings. Back up your workspace regularly.

To switch an existing deployment manually, run one of these from its folder:

```powershell
.\scripts\setup_deployment.ps1 -Edition Standard -Update
.\scripts\setup_deployment.ps1 -Edition ML -Update
```

## Build a chart

1. Choose an audio file (`.mp3`, `.ogg`, `.wav`, or `.flac`). Audio is required.
2. Add a MIDI file (`.mid` or `.midi`) when you have one that matches the recording.
3. Add a Guitar Pro file (`.gp`, `.gpx`, `.gp5`, and supported earlier formats) when available.
4. Enter the song title and artist. Use Lookup if you want to search for track details.
5. Choose the OpenTaiko/YataiDON Songs folder, or select the game's executable to locate its Songs folder. Choose a scene if desired.
6. Adjust the chart controls and click **Build & Export Chart**. The live build monitor shows pipeline output, and the generated chart opens in the Customization Console.

### Getting the best results: MIDI and Guitar Pro

Audio-only chart generation is supported, but the most reliable results come from giving TaikoLab accurate tab information for the same recording.

- **MIDI is strongly recommended for timing and note placement.** TaikoLab reads MIDI events and aligns them against the audio, using the recorded performance to help correct timing drift and place events against the actual track. A reasonably accurate MIDI that matches the recording can make a substantial difference.
- **Guitar Pro is recommended for musical structure.** Its measures, section markers, meter information, and musical cues can help TaikoLab identify sections and organize the chart. This is especially useful for sectioning.
- Use files that match the exact version or arrangement of the audio as closely as possible. A MIDI or GP file from a different edit, live performance, or arrangement can introduce mismatches rather than improve alignment.
- Songsterr is one source I personally use for MIDI and Guitar Pro material. It is a paid service, but TaikoLab is not tied to Songsterr; compatible files from other sources can be used. Make sure you have the right to use any files you supply.

Without MIDI or GP files, TaikoLab falls back to audio analysis. Treat that result as a starting point that may need more manual timing and section edits.

### What the pipeline does

In the Standard edition, TaikoLab uses CPU audio analysis and HPSS-based percussion analysis, with MIDI-to-audio alignment when a MIDI file is supplied. The optional ML edition adds Demucs stem separation and GPU-oriented analysis modes.

When a chart is exported to OpenTaiko or YataiDON, the full-mix audio is exported as `Artist_Title.wav`, based on the artist and title entered in the Auto Builder. The exported TJA's `WAVE:` field is updated to point to that exact filename. Internal processing files such as `audio_clean.wav` remain internal to the TaikoLab workspace.

## Edit and export

- Choose a song and course (Easy, Normal, Hard, or Oni) in the Customization Console.
- Use audio playback to move through the song. Choose a note tool, then click or drag on the highway to add notes, rolls, or balloons. Use Erase to remove items.
- Choose Grid mode to adjust barlines. Use Select All or Ctrl+A to select notes and rolls in the active course.
- Use Ctrl+Z to undo, Ctrl+Y to redo, and Ctrl+S to save and export. The editor also has copy/paste, lane zoom, and section-editing controls.
- Use the section tools to refine song structure, then export to your configured OpenTaiko/YataiDON Songs folder.

Use **Save Project** to keep an editable draft in TaikoLab's workspace. Use **Open Project** to reopen a saved project. To edit an existing `.tja`, open it in the editor and attach its audio if prompted.

## What's included

**Automatic Chart Builder**
- Generates four courses: Easy, Normal, Hard, and Oni.
- Supports MP3, OGG, WAV, and FLAC audio.
- Uses MIDI as an alignment and event reference, with optional Guitar Pro structural hints.
- Includes reusable chart-control profiles and scene selection.

**Visual Chart Editor**
- Audio playback, note placement, Don/Ka editing, rolls, balloons, and barline tools.
- Section editing, scroll controls, undo/redo, copy/paste, and keyboard shortcuts.
- Import and edit existing community `.tja` charts.

**OpenTaiko and YataiDON integration**
- Locates the simulator's Songs folder from its executable.
- Exports charts and their matching audio into a dedicated `00 _TaikoLab AutoCharts` box.
- Uses consistent artist/title audio filenames and matching TJA `WAVE:` references.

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

## Feedback and support

TaikoLab is free to use. If it helps you turn some of your favorite music into Taiko charts, you're welcome to support continued development on Ko-fi: [ko-fi.com/xregs](https://ko-fi.com/xregs).

Found a bug, encountered an issue, or have an idea for a feature? Please open an issue in the [TaikoLab GitHub repository](https://github.com/Reg0lino/TaikoLab/issues).

This is still an evolving project. I use it myself, keep testing it against different music, and intend to keep improving chart quality and the editing workflow. Feedback is welcome.

Thanks for giving it a try. Have fun making charts!