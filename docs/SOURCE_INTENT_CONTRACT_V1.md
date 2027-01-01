# Source intent contract v1 (A2.1)

Internal, opt-in design contract. No wizard, editor, persistence, arrangement,
profile or alignment behavior changes in A2.1. Do not expose a control for it
until an actual resolver and engine consumer are validated.

## Separate decisions

- **Authorization**: seven canonical roles; optional exact MIDI track/channel
  IDs with a source SHA-256. Both role and track identity must match when an
  exact MIDI selection exists. Family-only intent has no concrete track IDs.
- **Primary and fallback**: an empty primary set means the whole authorized
  role pool; an explicit primary set restricts normal eligibility to those
  roles. Fallback, if enabled, may use only distinct authorized alternatives
  when no eligible primary evidence remains in the current arrangement window.
  This is not a license to use arbitrary unselected MIDI tracks.
- **Blend and lead**: express musical priorities within the active pool.
  Layered, phrase-focused and adaptive handoff remain distinct. The existing
  alternating 2/4-bar and adaptive concepts are represented without claiming
  equivalence to the new handoff mechanism. Lead has no authorization power.
- **Inclusion**: role and track preferences are independent 0–100 values;
  absent weights are 100; zero means ineligible. A nominal 50% × 60% is 30%,
  not a guaranteed final chart fraction. Family union, quota, timing,
  quantization and safety are later stages.
- **Fidelity**: preserve, revoice, develop. Preserve avoids intentional rhythmic
  invention and optional revoicing; revoice permits flexible color changes
  without adding, moving or removing accepted hits; develop permits
  source-anchored additions within available evidence and playability.
  None guarantees every raw MIDI note survives or permits an unauthorized
  source to seed a pattern.

Example: authorized bass only, no fallback, development fidelity; selecting
development never broadens the source boundary. A drums/bass authorization with
bass primary and enabled fallback can allow drums only when eligible primary
evidence is absent. To use both continuously, leave the primary pool empty,
specify both authorized roles, and choose a suitable blend.

## Implementation boundary

`taikolab.source_intent` is a strict frozen value model with versioned JSON
round-trip. It is not added to SongOverrides or any API in this stage.
Role and track weights are immutable collections of records, not mutable maps.
An effective intent is a complete value at one scope; sparse patches and
scope inheritance will be designed separately.

The authorization helper assumes the role and track identity came from
validated source inventory: it cannot independently establish which role a
track represents. Stale SHA and non-selected IDs fail closed. A future
inventory-aware resolver must validate role/track relationships and resolve
eligible primary/fallback evidence before any candidate generation.

Nominal inclusion is a diagnostic/preference calculation only. It must not be
used as a substitute for per-track and family quotas, fallback resolution,
collision handling or final note attribution. The new types must be validated
at ingress; Pydantic's unchecked model_construct/model_copy(update=...) are
not supported as validated construction paths.

## Next stages

A2.2: compatibility adapters. Preserve exact old strict/preferred/automatic
semantics and legacy projection; do not reinterpret old saved settings silently.
If a legacy arrangement cannot be losslessly expressed, keep it on the
existing path. Do not flatten concrete MIDI track identity into generic guitar.
A2.3: resolve S/C/Z/ZC scopes and eligible source evidence with diagnostics.
A2.4/A3: opt-in integration with existing pipeline and independent fidelity
permission; retain legacy strict checks for legacy requests. Subsequent
pattern work will use source-specific evidence with a shared family contract.

## Tests

`tests/test_source_intent_v1.py` covers validation, false authorization,
SHA mismatch, weight boundaries, fallback constraints, all seven source
roles, immutable values, JSON version round-trip and unchanged legacy schema.
It does not claim that the new intent generates charts.
