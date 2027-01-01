# A7 — persisted opt-in source arrangement and editor transactions

SongOverrides now has optional source_arrangement (SourceArrangementSettings).
Absent/null retains legacy execution. A supplied setting is authoritative for
the new course builder and uses the A2–A5 contracts. Normal CLI/initial arranger,
locked course rebuild and saved project round trips use it via build_course.
Course rules and strengths take the explicit difficulty first, then an explicitly
linked course alias, then the song default. Section bindings are validated against
their saved start/end snapshots. Global development strength applies only to
effective Develop regions. Portable ChartControlSettings/profile recipes remain
unchanged: exact MIDI fingerprints and project section spans are not portable.

The new-song wizard accepts source_arrangement as a top-level payload field,
validates the source inventory and supported course rules before replacing a
workspace, and persists the setting in overrides.json. Initial builds cannot
accept existing section bindings before their grid is established. No new UI
elements are exposed yet, and no legacy settings are converted automatically.

## Explicit migration draft

POST /api/songs/{song_id}/source-arrangement/migration-draft
Body: overrides, optional blend_override (simultaneous or phrase_focus),
optional development_strength (integer 0–100).
Uses verified staged MIDI inventory; returns a proposed source_arrangement.
Legacy MIDI weights/track selection are projected. Section adjustments become
complete snapshots, not sparse rules. Legacy-only aggregate source selections
and unsupported adaptive handoff (without explicit replacement choice) are
rejected. Old creative controls (phrasing, sustain, handoff, old development)
are not copied or assumed equivalent. A draft with section routes explicitly
supersedes saved legacy section source rules for builds only; original settings
remain untouched. Remove source_arrangement to restore legacy execution.
A migration draft is not a chart parity guarantee. The client must explicitly
adopt it and preview the resulting chart.

## Direct rhythm print routes

POST /api/songs/{song_id}/rhythm-print/preview
Body: overrides, chart_snapshot, request (RhythmPrintRequest).
Returns preview_token, changes (zero-based bar, before/after notes), report.

POST /api/songs/{song_id}/rhythm-print/apply
Same body plus preview_token. Returns new chart and overrides snapshots and
report, without saving/exporting or changing the active editor session.
The client owns approval, undo/recovery snapshot, and normal persistence.
Invalid/stale requests are rejected, and all normal roll validation is applied.
Saved source arrangement is retained, including after direct editing.

Scoped locked rebuilds with source_arrangement also reject newly introduced
too-close ordinary hits across an unchanged/changed selection boundary rather
than silently editing outside the scope.

Still pending: UI binding, actual user-song listening checks, unsupported blend
and legacy-only scope mixing, and persistent range locking for direct prints.
