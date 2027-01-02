# Feedback 9 — section profiles and transport

Studio only. Original app, alignment, chart timing, rendering, and mouse/hotkey behavior are unchanged.

- Experimental source-guided profiles are available in Section Builder. Load Settings stages course-specific source focus, weights, blend, fidelity, development, phrase awareness, sustain and handoff accents. Rebuild Section commits the values and remembers the loaded profile name for that section/course. Local adjustments display Modified. Profiles cannot add unauthorized MIDI tracks; authorize needed families in Quick Rebuilder first.
- Existing non-Studio profiles remain available. On a unified chart, they adjust supported chart rules without replacing unified routing.
- Playback controls: MIDI clicks and volume, stepped transport speed, reset, metronome and click calibration. Mixer sidebar removed. Course edits alongside difficulty buttons, grid snap/division beside Shift All, Clear Selection label and waveform split button next to Section Matrix.
- No changes to highway barline pin behavior or waveform tapped downbeat deletion in this patch. Next sprint: hotkeys/mouse navigation, explicit barline context menu, pin preservation. Later: note/ghost sizing, diagnostics, manual, chart tail, cross-bar sustains and source fallback/visibility.

Validation: run studio unittest discovery. Verify the actual Windows playback, layout and staged section rebuild manually.
