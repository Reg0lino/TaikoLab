# Studio B1 — CPU alignment and Builder organization

Scope: isolated `studio_next/` only. Original app, config, workspaces, exports and Customizer renderer untouched.

- Automatic stem separation removed from the fork's Python code, CLI, Web Builder and optional dependency extras. Old saved GPU preferences are ignored and removed when preferences are saved. Existing supplied stems remain readable; no old workspaces are deleted.
- CPU ADTOF, BeatThis, HPSS, leading-edge and flux detectors, DP/DTW rescue, guarded phase and residual drift repair remain. The process and build subprocess hide CUDA devices, and detector calls request CPU. Graphics acceleration for the existing WebView highway remains available.
- Exact-input alignment cache namespace updated because the transcription wrapper changed; the first build may be cold. The CLI supports `import-tab --alignment-only` for saving analysis before arrangement; the normal Build action still runs both.
- Four Builder tabs preserve existing control IDs, settings and profile handling: MIDI & Sources, Alignment, Courses & Patterns, Expression & Mapping. Source follow/policy/priority controls are shown only while course source rules are active. Explicit MIDI routing uses the existing engine, not a new unvalidated arrangement path. Inline pattern illustrations and optional full vocabulary are available; NPS and spacing moved to Courses & Patterns.
- The old standalone Tk wizard entry now opens the isolated desktop. No changes to the original Tk wizard or launchers.

Next: wire the source-intent model to the existing arrangement pipeline without silently dropping MIDI blend, cadence, rolls, pattern development, per-course scope and recovery. Add true family reassignment and activity visualization, then expose timing review and scoped regeneration. Existing source selection modes are still distinct internally; the tabs do not yet unify the engines.

## Local acceptance
1. Run the isolated tests.
2. Start Studio, choose an existing workspace and verify that a grid-locked rebuild still stages in the same Customizer.
3. In a fresh CPU build, check that the automatic alignment log includes the same timing stages as before, with no stem-separation pass. Test one known song first, preferably Eyeless or Question!, then compare alignment and chart by ear. Do not delete your reference workspace.
4. Load a drums-only profile, then a MIDI-track profile. Confirm the course source controls disappear when individual track routing is on, and return unchanged when switched off. Confirm all four tabs, profile save/load/reset, and patterns/NPS settings.

## B1 compact UI follow-up

Three tabs: Sources & Alignment, Courses & Patterns, Expression & Mapping. The current engine is deliberately unchanged. Moved the live base NPS and minimum-gap controls into the course matrix, shared limits into the matching Advanced disclosure, and reorganized existing source and expression controls into responsive panels. Preserved the original Customizer and its shared playability script; inline pattern examples remain, but the separate vocabulary drawer is removed.

Deferred documentation deliverable: a searchable, standalone HTML User Manual/FAQ, launched alongside Keyboard Shortcuts in the Customizer and from Builder help. Cover the workflow, file requirements, audio/MIDI timing and drift, source families and reassignment, per-course/section scope and inheritance, pattern vocabulary (Don/Ka, doubles/triples/quads/streams/rolls), each effective control and its limitations, profile recipes, timing correction, editor selection and tools/hotkeys, preview/accept/revert, export and troubleshooting. Write it only after the revised engine and UI behavior are stable; don't document unimplemented behavior as available.
