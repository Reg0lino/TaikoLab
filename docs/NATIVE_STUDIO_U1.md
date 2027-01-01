# U1 — native Source Inspector development shell

Install only the optional native-ui dependencies (PySide6 Essentials and mido).
Legacy launchers, deployments and the WebView editor are unchanged. Native
launcher: scripts/run_native_studio.ps1. The shell is an independently runnable
tool; it does not start a FastAPI server, Tkinter or WebView.

Open MIDI scans a local file, showing track/channel identities, canonical
families, raw attack counts and fixed-size score-position activity histograms.
Open workspace scans staged input.mid/input.midi; if the aligned reference
inventory is independently verified, the plot switches to actual aligned
audio time. No ML or new audio analysis is performed. Scan is off the GUI
thread; controls and close are locked during that short operation. No live
redraw loop, per-note Qt items or per-track slider widgets.

The track and family tables share one draft state. Authorize individual tracks
or whole families; set independent inclusion weights; optionally define primary
families and fallback; choose supported blend and fidelity and development
strength. Table search only filters the display. The plot shows selected evidence
versus all attacks; it does not claim to preview final weighted chart density.

Save source draft creates a validated standalone *.source-intent.json with
the exact MIDI fingerprint. It never writes overrides.json, an existing chart,
or a generated workspace. Load draft verifies matching source identity.
Existing saved source arrangements can be opened; other course and section
settings are preserved and validated but not editable on U1. Section-bound
drafts require the matching workspace. Explicit conversion of saved MIDI
routing creates a draft only; unsupported adaptive handoff requires a deliberate
blend choice. Existing legacy behavior is retained.

Black sharp-corner Fusion style, Taiko red/blue accents, color-coded source
families, tooltips, native resizable split panes, local UI text scale and
window geometry. Default text scale is 125%, independently saved in QSettings.
The existing app remains accessible until native workflow parity is proven.

U1 limitations: no playback, waveforms, chart generation, saved profile editor,
per-course arrangement controls, section editor, or export yet. Draft loading
is song-level; raw score activity is not aligned audio seconds. U1 needs local
Windows visual QA because Qt is optional and unavailable in the development
environment. Run the native source inspector tests after installing the extra.
