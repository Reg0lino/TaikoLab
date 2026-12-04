# TaikoLab 0.1.0

TaikoLab builds and edits Taiko `.tja` charts for OpenTaiko and YataiDON. It runs locally on Windows. The Auto Builder accepts an audio file and can use MIDI or Guitar Pro files as additional timing and music information. The Customization Console lets you review and edit the chart before exporting it.

## Install on Windows

1. Download the TaikoLab deployment ZIP and extract it to a permanent folder. Do not run it from inside the ZIP.
2. Double-click `START_TAIKOLAB.bat`.
3. On first start, TaikoLab downloads its local Python 3.12 environment and installs the required packages. Internet access is required. If the Microsoft Edge WebView2 Runtime is missing, the installer asks whether to download it.
4. When installation finishes, TaikoLab opens in its desktop window. Future starts can use the TaikoLab desktop shortcut or `run_app.bat`.

To update an installed copy, close TaikoLab and run `UPDATE_TAIKOLAB.bat`. The updater downloads the latest code from the `main` branch and updates dependencies. It keeps the local workspace, settings, and Python environment. Back up your workspace regularly.

## Build a chart

1. In the Auto Builder, choose an audio file (`.mp3`, `.ogg`, `.wav`, or `.flac`). Audio is required.
2. Optionally add a MIDI file (`.mid` or `.midi`) and/or a Guitar Pro file (`.gp`, `.gpx`, or `.gp5`).
3. Enter the song title and artist. Use **Lookup** if you want to search for track details.
4. Choose the OpenTaiko/YataiDON Songs folder, or select the game's `.exe` to locate the Songs folder. Choose a scene if desired.
5. Adjust the chart controls and pipeline options. Use the profile controls to save or load chart-control profiles.
6. Click **Build & Export Chart**. Follow the build monitor for progress and errors. When the build finishes, the chart opens in the Customization Console.

## Edit and export

- Choose a song and course (Easy, Normal, Hard, or Oni) in the Customization Console.
- Use the playback controls to listen and move through the song. Choose a note tool, then click or drag on the highway to add notes, rolls, or balloons. Use **Erase** to remove items.
- Choose **Grid** mode to adjust barlines. Use **Select All** or `Ctrl+A` to select the notes and rolls in the active course.
- Use `Ctrl+Z` to undo, `Ctrl+Y` to redo, and `Ctrl+S` to save and export. The editor also has copy/paste, lane zoom, and section-editing controls.
- Select **Export to OpenTaiko / YataiDON** when you are ready to write the chart to the configured Songs folder.

Use **Save Project** to keep an editable draft in TaikoLab's workspace. Use **Open Project** to reopen a saved project. To open an existing `.tja`, use the editor's chart-opening control; attach its audio if prompted, then edit and export it.

## Create a deployment ZIP

From the repository folder, run this in PowerShell:

```powershell
.\scripts\create_deployment_zip.ps1
```

The script creates a timestamped ZIP beside the repository from the files currently in the working tree. It excludes Git data, virtual environments, caches, workspaces, and local backups, then checks the archive contents. Update the repository to the desired version before creating the ZIP. Uncommitted changes are included.

## Developer commands

- Start the embedded desktop app: `.\scripts\run_desktop.ps1`
- Start the browser-based local UI: `.\scripts\run_ui.ps1`
- Run tests: `.\scripts\run_tests.ps1`
