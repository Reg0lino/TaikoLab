# A5 — scoped SourceIntent execution

Scope precedence is song → course → shared section → section-course. The
caller provides a complete song intent and optional immutable CourseSourceScopes
for the current course. Section indices are bound to their exact start/end
snapshot; stale or ambiguous scopes fail rather than silently applying elsewhere.
As before, whole-bar midpoint ownership uses the output timeline, while selected
attacks use the aligned source timeline. Partial-bar section boundaries remain
protected from creative development. Course aliases are supplied by callers,
not guessed by this API.

```python
from taikolab.arranger.source_scope import CourseSourceScopes, SectionSourceScope
from taikolab.source_intent_resolver import SourceScopeRule
scopes = CourseSourceScopes(sections=(
    SectionSourceScope(section_index=0, start_sec=0, end_sec=8,
        shared=SourceScopeRule(mode="replace", intent=section_intent)),
))
chart = build_course(analysis, slots, "oni", cfg, overrides,
                     source_intent=song_intent, source_scopes=scopes,
                     development_strength=60)
```

All zones share one candidate mapper, ergonomic filter, pattern development
pass and final safety/spacing process. No independently generated chart splicing.
MIDI inventory is scanned once into zone buckets, with identity verified in
each zone. Track quotas, fallback, automatic phrase-focus and creative family
budgets are scoped; fractional budget does not carry into a different section.
Sustains are clipped at zone boundaries; manual edits remain last.
Each bar receives its own preserve/revoice/develop permission. Global development
strength applies only to develop scopes. Existing per-course and section rhythm
sliders remain in the measure planner.

The report includes effective intent, scope resolution trace, per-zone eligible
and weighted tracks, per-bar fidelity, and whole-inventory totals without duplicate
counts. Source weight/authorization can vary by scope. All generated diagnostics
are pre-manual.

Limitations: exact whole-bar source selection (no partial-bar switching), explicit
legacy shadows or existing saved section MIDI routes cannot be mixed into the
new opt-in course; a future compatibility migration must handle them. No new
persisted fields, server wiring, UI, grid correction, or ML change. If section
sources are disabled, the supplied section rules are ignored. A3/A4 unscoped
calls and old regular builds remain available.
