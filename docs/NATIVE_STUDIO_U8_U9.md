# U8/U9 — Native editor ergonomics and unified highway

The existing web app and its launcher remain unchanged. The native editor is still a draft-only workspace: save session persists native changes, not the published TJA. It uses the existing locked rebuild and direct MIDI print transactions.

- Black palette, square controls, scaled application font and stylesheet. UI scale is saved independently from lane zoom.
- Transport and music/hitsound sliders above the chart. Music defaults to 30%, click gain to 200% (up to 500%, soft-limited). Enable Hitsounds to audition them. Section loop requires an existing section.
- Visible difficulty and tool buttons. Hotkeys documented by the searchable Shortcuts dialog and disabled in text inputs/modal dialogs. A is temporarily Seek; selection, rolls, grid editing and their shortcuts are future work.
- One canvas: paused current chart with snap-aware editing; optional second read-only candidate appears only after preview. Playback animates the selected current/candidate chart using cached scroll-aware distances. Navigation uses bars while paused and visual spacing while playing.
- F8 displays actual paint cadence; F9 toggles visual smoothing. A bounded monotonic visual clock corrects gradual phase differences independently of click scheduling. A stalled frame or seek resets the visual clock. The timer targets ~144 Hz; actual frame cadence and audio device latency require local verification.
- Arrangement controls can be collapsed. Existing source inspector, preview, MIDI print, undo/redo and session storage remain.

## Local acceptance
1. Open an aligned workspace, switch to Chart Preview, change global scale 110% to 125% and 150%; ensure buttons/labels grow.
2. Test D/K, Shift+D/K, E, 1/2, undo/redo, space, seek and +/-. Save a native session, reopen and verify edits.
3. Enable hitsounds; compare 100%, 200%, 400% and music volume. Verify playback/seek/pause and loop; check F8/F9.
4. Build a candidate, compare then reject or accept. Verify current-only view returns when candidate is gone. Original web workflow remains available.
5. Test an odd-meter chart and a chart with variable scroll.

Next: selection, roll editing, timing and grid tools; waveform/sections, MIDI ghost and family reassignment; new project pipeline and export parity.
