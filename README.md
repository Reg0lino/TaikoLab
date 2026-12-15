
TaikoLab 0.1.0

## Installation profiles

TaikoLab provides two dependency profiles:

- **Standard (default):** CPU-only PyTorch with Beat This, ADTOF, and librosa HPSS. It does not install CUDA libraries or Demucs GPU stem separation. No NVIDIA GPU is required.
- **ML (development):** CUDA-enabled PyTorch and Demucs, with the additional GPU stem-separation modes.

A normal first install and `UPDATE_TAIKOLAB.bat` use the Standard profile. The installer clears its downloaded package cache after a successful setup to reclaim disk space. Pass `-KeepCache` to retain that cache.

To install or switch a source checkout to the ML development profile:

```powershell
.\scripts\setup_deployment.ps1 -Edition ML
```

To switch an existing installation back to Standard:

```powershell
.\scripts\setup_deployment.ps1 -Edition Standard -Update
```

The installer remembers the selected profile during ordinary updates.

<img width="1469" height="1015" alt="image" src="https://github.com/user-attachments/assets/4ba26227-94a8-42d4-933b-e1ee88e7a38b" />
<img width="2555" height="1417" alt="image" src="https://github.com/user-attachments/assets/766ecb9c-aa49-42ca-bddc-4c7763a0e0d5" />


Turn any song in your music library into a playable .tja chart for OpenTaiko and YataiDON.
Most custom Taiko packs stick to J-Pop, anime, and Vocaloid tracks, leaving huge gaps if you want to drum along to Western rock, jazz, metal, or indie music. TaikoLab is a local Windows desktop app built to bridge that gap. Drop in an audio file, optionally feed it a MIDI or Guitar Pro tab for spot-on timing and musical structure, and let the pipeline generate full multi-difficulty charts. From there, you can tweak note placements, adjust barlines, and export straight into your simulator's Songs folder.
It runs locally on your machine using Python so your GPU and audio pipeline run at full speed, and the included launcher handles the environment setup automatically.

What You Can Do With It

• Audio + Tab-Assisted Auto-Charting: Generate charts from .mp3, .ogg, .wav, or .flac files—and pair them with .mid or Guitar Pro (.gp, .gpx, .gp5) files for tight rhythm accuracy.
• Full 4-Course Generation & Editing: Build and refine Easy, Normal, Hard, and Oni charts inside a visual highway editor with audio playback, grid/barline alignment, and custom chart-control profiles.
• One-Click Simulator Export: Point TaikoLab at your OpenTaiko or YataiDON executable once, and export finished charts directly into your playable song list.

Auto Builder	Customization Console
	Configure audio, MIDI/GP inputs, metadata lookup, and generation profiles.	Fine-tune Don/Ka notes, drumrolls, balloons, and barlines on the highway.


Install on Windows

1. Download the TaikoLab deployment ZIP and extract it to a permanent folder. Do not run it from inside the ZIP.
2. Double-click START_TAIKOLAB.bat.
3. On first start, TaikoLab downloads its local Python 3.12 environment and installs the Standard CPU-only packages. Internet access is required. If the Microsoft Edge WebView2 Runtime is missing, the installer asks whether to download it.
4. When installation finishes, TaikoLab opens in its desktop window. Future starts can use the TaikoLab desktop shortcut or run_app.bat.
To update an installed copy, close TaikoLab and run UPDATE_TAIKOLAB.bat. The updater downloads the latest code from the main branch and updates dependencies. It keeps the local workspace, settings, and Python environment. Back up your workspace regularly.

Build a chart

1. In the Auto Builder, choose an audio file (.mp3, .ogg, .wav, or .flac). Audio is required.
2. Optionally add a MIDI file (.mid or .midi) and/or a Guitar Pro file (.gp, .gpx, or .gp5).
3. Enter the song title and artist. Use Lookup if you want to search for track details.
4. Choose the OpenTaiko/YataiDON Songs folder, or select the game's .exe to locate the Songs folder. Choose a scene if desired.
5. Adjust the chart controls. Standard uses CPU analysis; the ML development profile additionally exposes GPU stem-separation modes. Use the profile controls to save or load chart-control profiles.
6. Click Build & Export Chart. Follow the build monitor for progress and errors. When the build finishes, the chart opens in the Customization Console.

Edit and export

• Choose a song and course (Easy, Normal, Hard, or Oni) in the Customization Console.
• Use the playback controls to listen and move through the song. Choose a note tool, then click or drag on the highway to add notes, rolls, or balloons. Use Erase to remove items.
• Choose Grid mode to adjust barlines. Use Select All or Ctrl+A to select the notes and rolls in the active course.
• Use Ctrl+Z to undo, Ctrl+Y to redo, and Ctrl+S to save and export. The editor also has copy/paste, lane zoom, and section-editing controls.
• Select Export to OpenTaiko / YataiDON when you are ready to write the chart to the configured Songs folder.
Use Save Project to keep an editable draft in TaikoLab's workspace. Use Open Project to reopen a saved project. To open an existing .tja, use the editor's chart-opening control; attach its audio if prompted, then edit and export it.

Create a deployment ZIP

From the repository folder, run this in PowerShell:
powershell
.\scripts\create_deployment_zip.ps1
Use code with caution.
The script creates a timestamped ZIP beside the repository from the files currently in the working tree. It excludes Git data, virtual environments, caches, workspaces, and local backups, then checks the archive contents. Update the repository to the desired version before creating the ZIP. Uncommitted changes are included.

Developer commands

• Start the embedded desktop app: .\scripts\run_desktop.ps1
• Start the browser-based local UI: .\scripts\run_ui.ps1
• Run tests: .\scripts\run_tests.ps1

Support & Feedback

TaikoLab is free to use. If it helped you get your favorite tracks into OpenTaiko or YataiDON and you want to support continued development, feel free to leave a tip on Ko-fi. Found a bug or have an idea for the pipeline? Open an issue in the repository.
If you want to tweak anything before pasting it in, let me know:
• Your GitHub username or Ko-fi URL so I can swap out the dummy links
• Any specific hardware notes (like NVIDIA CUDA requirements or CPU fallback) you want mentioned in the install section
