# A2.4 - Opt-in MIDI candidate-selection integration

The MIDI routing module now exports select_intent_events. It is an explicit
selection-stage API, not yet a persisted or user-facing full-chart build mode.
Existing select_events callers retain exactly their previous rule path; both
share the same final family union and quota algorithm.

## Behavior
- Validate the current inventory (SHA, unique track IDs, canonical roles)
  before selection; no source decoding or timing changes.
- Select only authorized identities with nonzero weight. Apply the existing
  time-to-bar locator and velocity thresholds once per eligible attack.
- Resolve qualified presence per bar, before track and family quotas.
  This is deliberately distinct from chronological four-bar quota windows;
  primary activity in one bar cannot block fallback in another.
- Excluded activities do not spend track or family budgets. No post-quota
  fallback occurs when eligible primary activity was present.
- Use the existing track quotas, close family attack union, family quotas
  and chronological sorting. Preserve actual source attacks and track IDs.
- Return events, track report, and bar activity report. The activity report
  contains the authorized primary/fallback pool before quotas, not final
  chart note counts. Bars with no qualified authorized activity do not have
  a report row; the caller may display them as silent. Rows that are
  unauthorized or zero-weight are explicitly identified by track report.
- Activity is evaluated once per distinct qualified presence combination,
  not once per note. No change to the on-disk reference or grid.

## Limitations / next
This is real candidate-selection integration; RouteContext and build_course
continue using the existing selector until explicitly wired through the
new path. Blend/lead intent, preserve/revoice/develop permission, actual
pattern generation and scope-to-grid ownership are not implemented by this
selection stage; identical source selection across fidelity settings is
intentional. No production profile/workspace migration or UI change.
Do not connect the new selector to a full chart build without enforcing and
reporting those capabilities. Phase A3 will separate source authorization
from rhythmic development and introduce the next opt-in integration.

## Validation
Synthetic tests cover parity with old selection in the equivalent layered
case, per-bar fallback, disabled/zero/threshold-filtered sources,
no quota spent on excluded activity, no post-quota fallback, exact track
authorization, family dedup, all seven roles, scoped intent, immutability,
stale identities and fidelity independence. Old selector and section
routing regression tests also run. A one-off 32-track, 32768-attack,
128-bar synthetic benchmark returned identical 11264 attacks under both
paths (0.160 s old / 0.172 s new in the inspection environment; not a
Windows or full chart performance claim).
