# U2 — Native locked chart preview

Open the native studio with `scripts/run_native_studio.ps1`. Open an existing
song workspace with aligned MIDI references and a published TJA. The Source
Inspector tab defines the source draft; the Chart Preview tab builds one existing
difficulty against the exact saved timing instead of rerunning alignment.

- Set only the course-level controls you want to override. Unchecked sliders
  preserve current values. Preserve/revoice/develop determine which kinds of
  pattern changes are allowed. Section source overrides still take precedence.
- Compare the before/candidate lanes in 4-, 8- or 16-bar windows. Red and blue
  are Don and Ka; large circles are big notes and yellow markers are roll
  events. Note totals and per-measure peak NPS are shown alongside retained
  source anchors and generated pattern additions.
- Accept in session updates the working chart only. Additional previews can
  build on that chart. Discard session chart restores the published baseline
  and retains the source draft. Save source draft saves source arrangement JSON
  (including adopted fidelity and strength rules), not chart notes or the
  density/pattern slider changes. Opening another workspace or closing will
  prompt if a source draft or accepted session chart is unsaved.
- Existing manual edits are kept by default. Turning that option off explicitly
  replaces manual edits for the selected course in the candidate.
- Standalone MIDI and workspaces without verified alignment/published matching
  timing are scan-only. A stale workspace must be reopened.
- No chart publishing, editing of section overrides, audio playback, or new
  alignment is introduced here. Existing launcher and Web UI remain available.

The preview worker runs off the GUI thread. No ML/GPU dependency is introduced.
