# A3: opt-in course arrangement boundary

A2 established the versioned source intent, legacy projections, scope resolution and
inventory-aware candidate selection. A3 wires a **single already-resolved intent**
into the real course builder without changing its default execution path.

```python
chart = build_course(analysis, slots, "oni", cfg, overrides,
                     source_intent=resolved_intent,
                     development_strength=0)
```

No new persisted control, automatic profile migration, UI, or server route is added.
Source intent is authoritative for MIDI candidates in this opt-in call only.
The saved legacy route and source/follow controls are not modified. Reference
MIDI is obtained via the existing aligned MIDI reference inventory. All normal
mapping, density, gap/spacing, authored timing, manual edits and final safety
processing remain in effect. This is not 1:1 raw MIDI printing.

| Fidelity | Creative permission in A3 |
|---|---|
| preserve | No optional pattern generation or revoicing; ordinary mapping and ergonomics remain |
| revoice | Existing source-pattern engine may change flexible Don/Ka colors, never positions or big/special note types |
| develop | Explicit 0–100 strength enables existing source-anchored instrument bursts for bass, guitar and keys on Hard/Oni/Ura; no automatic strength inferred from the old routing |

All three can retain existing source patterns on any course. Development is
bounded by selected source anchors, rhythm controls, meter and physical limits;
non-4/4 double restrictions remain. Unsupported roles and lower courses
do not yet synthesize patterns. Automatic legacy rhythmic invention, roll
generation and active recovery are disabled in this opt-in path pending unified
creative-pass validation. Manual placements are still applied last.
Revoice and develop protect authored fills, collision-refined and locked-tom bars,
silent bars and manual-edit bars.

Simultaneous and automatic phrase-focus blends are available; explicit lead
assignments and other blends are rejected, rather than silently ignored.
Explicit legacy section MIDI routing modes are rejected by this whole-course API;
scoped chart execution remains to be integrated. Non-routing section settings
continue through the existing planner. Silence is an allowed output (including
zero inclusion), not a reason to substitute unselected MIDI.

Per-bar activity is evaluated before weighting. Late attacks that would round
across a barline are excluded in this experimental path rather than leaking into
a different fallback region. They are counted for follow-up in a later timing pass.
The current alignment engine, bar boundaries and time signatures are not altered.

The build report includes effective intent, bar activity (one-based bars),
boundary rejection count, development support, pre-manual retained source anchors
and instrument additions, and disabled creative stages. A3 bar-level additions,
removals and recolors use rational positions even when development refines the
note grid. Manual changes are outside source-generated diagnostics.

## Validation

Use synthetic fixtures first:
```powershell
python -m pytest -q --tb=short tests/test_source_intent_course.py tests/test_source_intent_selection.py tests/test_source_intent_resolver.py tests/test_source_intent_compat.py tests/test_source_intent_v1.py tests/test_rhythm_source_policy.py tests/test_sprint15h_section_routing.py tests/test_sprint15e_instrument_development.py
```

Next: bring the remaining pattern engines behind the unified generation contract,
including parity across source families and courses, scoped intent execution,
and a separate source rhythm printing workflow. Do not expose unfinished
combinations in the redesigned UI.
