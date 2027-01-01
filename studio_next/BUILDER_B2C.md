# B2C — Source-guided Builder preview

Install after B2B. The existing Builder layout, original application,
Customizer, alignment and project data are not modified outside Studio.

- Sources & Alignment: choose Arrangement engine = Source-guided (preview).
  Select MIDI tracks/family weights as usual. Rhythm fidelity controls whether
  optional additions/recoloring are allowed. Lead family is distinct from
  Other sources (blend, priority only, or bar-local fallback).
- Courses & Patterns: Pattern development is now directly visible. Set it
  above zero with Develop fidelity and choose per-course double/triple/quad/
  stream preferences. Preserve disables optional pattern controls; Revoice
  uses them only for eligible existing clusters. Older fill-roll/recovery/
  synthetic phrase controls are inactive in this route, not silently applied.
- Expression & Mapping: existing mapping/sustain controls remain. Sustain
  remains Easy–Hard only. Active source summary reports fidelity and budget.
- Exact MIDI digest/IDs and authorized roles are validated before building.
  Existing profiles still load and save their existing portable settings.
  Preview-specific lead/fidelity preferences are saved per Builder draft,
  not yet in portable profiles. No automatic conversion of old profiles.
- Full builds only for the preview. Existing locked builds continue on their
  current route. Source-guided locked rebuilds are guarded until connected;
  no changes to the Customizer's transaction, playback or editing renderer.
- Existing advanced scoped source arrangements cannot silently flatten into
  the current single-song Builder model. Explicitly selecting Current engine
  for a new build is allowed with confirmation; preserve the previous chart
  as a separate revision. Existing simple exact-MIDI arrangements restore.

Next: role reassignment (including reference event decoding and inventory
identity validation), portable source-guided profiles, per-course source
settings, locked preview integration and section-level tool parity.
The User Manual HTML is deferred until UI controls stabilize.

Tests: 28 Studio tests, including JS payload validation against Python models
and the real synthetic arranger. Windows visual/audio and actual songs were
not tested in this environment.
