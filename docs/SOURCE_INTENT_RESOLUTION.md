# A2.3 - Effective source scope and activity

Opt-in pure resolver. It is not connected to SongOverrides, UI, alignment,
profile saving or the existing arrangement engine in this stage.

## Scope
The caller chooses the current course/section and supplies already-selected
scope rules. The order is song -> course -> shared section -> section course.
There is no automatic Ura alias or sub-bar ownership decision in this module.

- inherit: keep the lower scope;
- replace: complete independent intent including its authorization;
- adjust: sparse preference changes; authorization cannot be changed;
- legacy: explicit exit from the new intent path.

A more specific replacement/legacy reset shadows all lower scopes. A stale
lower adjustment is not applied if it is shadowed. Section sources can be
explicitly disabled for a course, in which case both section scopes are
ignored. No intent at the end is a legacy-path signal, not permission to
broaden source authorization.

Adjustment None means inherit. Empty primary/lead tuples clear them.
Nonempty weight records merge by key (zero is meaningful); an empty weight
tuple clears the corresponding map and restores its default weight behavior.
The final complete intent is revalidated as a whole. Changing a primary
pool may also require changing the fallback value in the same adjustment.
Every adjustment to an exact MIDI intent must supply its parent's SHA;
family-only adjustments have no SHA.

## Window activity
The caller supplies distinct source-presence records (duplicates are
deduplicated) with threshold-qualified evidence in the desired window.
The resolver checks the current source inventory for MIDI identities and
classification. Stale/missing identity in a specific MIDI event is an error;
aggregate evidence cannot enter an exact MIDI selection. Unselected
but known tracks and zero-weight activity are excluded.

The primary pool is the explicit primary roles, or all authorized roles
when none is specified. If eligible primary evidence remains, no alternative
pool is admitted. If primary evidence is absent and fallback is explicitly
enabled, only eligible authorized alternatives are admitted. Otherwise the
window is silent. Presence is before quota/collision/playability filtering;
a later quota that yields zero retained hits does not trigger fallback.

Result contains active source identities, active roles, eligible configured
leads and reasons for rejected distinct identities. It is not a count of
hits, does not rank/select a lead, does not perform blending or decide a
pattern, and is independent of fidelity. Do not apply this function
per raw MIDI attack; use window-level presence, and cache validated
inventory at integration if profiling identifies repeated validation costs.

## Invariants and limits
- Authorization cannot be broadened by adjustment, lead, fallback or fidelity.
- Every MIDI evidence role must match the supplied validated inventory.
- Legacy aggregate evidence and actual MIDI evidence remain distinct.
- Explicit new scope replacement may intentionally select a different source;
  this is not silent fallback.
- No result mutates parent intent or project state.
- This is a new-contract resolver, not an equivalence claim for existing
  legacy source planners. A2.2 projections remain informational until the
  compatibility and opt-in integration boundary is deliberately implemented.

## Verification
Tests exercise all four scopes, missing/stale parent identity, zero and
empty values, replacement barriers, legacy reset, ignored sections,
authorization rejection, source-inventory validation, primary/fallback,
silence, duplicate presence, and independence from fidelity.
