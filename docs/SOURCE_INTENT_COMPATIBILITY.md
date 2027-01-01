# A2.2 - Read-only source compatibility projections

The compatibility module does not change existing project settings, profile
serialization, UI, chart generation, timing or source analysis. Every
projection explicitly requires the legacy execution path. A projected intent
is for inspection and future integration only; preserve fidelity is a
conservative draft, not a claim that the old engine preserves attacks.

## Legacy source rules

An already-resolved strict ordinary follow mode maps to the corresponding
subset of the old three aggregate evidence families. Preferred maps to the
same primary pool, with authorization across the old three families and
fallback only if primary evidence is absent. With all three primary families,
no additional fallback is possible. Legacy guitar evidence is not equivalent
to every individual pitched MIDI instrument. The adapter marks this evidence
domain as legacy_aggregate; never consume it as verified MIDI tracks.

Automatic, unmarked/implicit rules, unresolved auto follow modes and the
special chaos_roll mode deliberately have no new intent projection. Their
behavior depends on the old planner. Legacy blend, lead and fidelity must
remain on that path until independently validated. A2.3 will resolve scope
and activity windows; no complete chart equivalence is claimed here.

## Explicit MIDI routing

The caller supplies the actual verified inventory SHA and classified track
rows. SHA mismatch, duplicate/inconsistent rows and missing selected tracks
fail. Only the selected track IDs and their detected families are authorized;
zero weights remain zero. Inactive weights on unselected tracks/families
are not copied into active intent, but remain in the original route JSON.
The original snapshot also preserves all four development, phrase, sustain
and handoff controls. Do not invent a fidelity mapping from these numbers.

The inventory need not fit inside the 512-selected-track cap; this cap applies
to the selection, not the full inventory. Inventory parsing and MIDI format
validation remain the responsibility of the existing source loader.

## Portable profile recipes

An explicit recipe resolves positive family weights against the detected
inventory, as in the current frontend recipe application. Required families
and minimum family count must be present. It produces concrete IDs for the
current source only; the portable profile itself remains SHA/ID independent.
Absent or explicit null recipes are not converted by this function.

## Verification

Tests compare legacy preferred source-pool selection against the actual
legacy select_mode for every ordinary follow mode and all eight activity
subsets. They cover strict, unresolved/special rules, legacy aggregate lead,
exact MIDI SHA and track identity, inactive weights, unchanged original
controls, portable recipes and large inventories. This verifies source-pool
projection, not final chart output. Existing production paths are untouched.
