# B2B — scoped arrangement expression

This isolated backend checkpoint extends B2A. The original application,
alignment, Customizer and existing route/profile execution are unchanged.

SourceIntentV1 adds three backwards-compatible fields:
- development_strength (None inherits the existing song/course budget;
  explicit zero disables optional pattern additions in the scope)
- phrase_awareness (0–100; biases available rhythmic pockets and colors
  during development, using only selected MIDI evidence)
- sustain_rolls (0–100; optional replacement of a retained single attack
  with a real MIDI note-duration roll, available on Easy, Normal and Hard)

These settings apply only in Develop fidelity, after authorization and blend.
Changing an inherited Develop scope to Preserve/Revoice clears its inherited
expression settings. Explicitly incompatible positive values are rejected.
Phrase classification works for all seven instrument families; per-course
density/spacing, pattern families and meter safety remain in force. Sustain
rolls never cross a source-intent zone, consume another printed note, or
modify manual/free timing bars. Reports include resolved expression by bar.

The migration-draft endpoint accepts opt-in carry_expression=true to transfer
active saved route expression, adaptive handoff and section settings. The
old default migration behavior remains available. A draft is reversible
and keeps the original routing object; no claim of identical charts is made.
Do not combine carry_expression with a nonzero explicit development override.
Existing profiles are not rewritten or auto-converted.

Remaining before switching Builder defaults: one visible source-intent
contract in the Builder, effective settings (including fidelity), source
classification overrides, profile migration/preview, and integration with
locked rebuilds/section tools. Some original synthetic phrasing, recovery and
roll behavior is not yet reproduced by the opt-in engine. No GPU or model
dependencies introduced. User Manual HTML remains deferred.
