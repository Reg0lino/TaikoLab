# B3A — grid-locked source-guided Studio handoff

Open an existing Studio workspace, select Rebuild existing — keep grid, scan
its staged MIDI, choose Source-guided or load a Studio Test profile (B2G).
Stage the rebuild and use the existing Customizer confirmation. Source
arrangement is passed atomically with the other staged controls. Accepted chart
settings are not changed by staging. All existing course grids and manual-edit
options are retained; no new alignment or audio processing is invoked.

The MIDI inventory is read from the workspace, not the external source path.
Locked source-guided mode requires matching analysis/alignment IDs, MIDI
fingerprint and PPQ; the arranger revalidates the actual captured timing.
Existing explicit section MIDI routes/advanced source scopes require migration
before editing them in Studio. Switching off a saved source-guided arrangement
requires confirmation. No new section or Quick Rebuilder source UI yet.

Only the isolated Studio Customizer handoff has changed in app.js; the renderer,
playback and editing functions remain identical. Original app files untouched.
