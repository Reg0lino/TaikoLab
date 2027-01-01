# TaikoLab - Development Roadmap

## Current baseline

- Branch: feat/ui-redesign
- Stable baseline: master / ef9842e
- Sprint 15 complete and merged.
- Baseline tests: 742 passed, 1 skipped, 52 subtests passed.
- No new release or version change planned.

## Phase A - Backend architecture

- [ ] A1: Complete control inventory and capability contract.
- [ ] A2: Unified MIDI and rhythm source model.
- [ ] A3: Separate source policy from rhythmic fidelity.
- [ ] A4: Common pattern evidence and note provenance.
- [ ] A5: Universal doubles, triples, quads and streams.
- [ ] A6: Consistent song, course and section inheritance.
- [ ] A7: Unified diagnostics and arrangement reporting.
- [ ] A8: Backend regression and synthetic fixture validation.

## Phase B - Professional interface

- [ ] B1: PySide6 migration and rendering benchmarks.
- [ ] B2: Desktop shell and shared design system.
- [ ] B3: Reusable controls, tooltips and inspectors.
- [ ] B4: Analyze workspace and MIDI source inspector.
- [ ] B5: Arrange workspace and visual rhythm feedback.
- [ ] B6: Modular production profiles.
- [ ] B7: Shared Quick Rebuilder and section controls.
- [ ] B8: Preview, comparison and chart analysis.

## Phase C - Advanced authoring

- [ ] C1: Source-aware rhythm printer.
- [ ] C2: Rhythm transformations and selection tools.
- [ ] C3: Motif and phrase editing.
- [ ] C4: Arrangement A/B comparison.
- [ ] C5: Chart DNA integration.
- [ ] C6: Localized alignment and timing refinement.
- [ ] C7: Production profile validation.

## Phase D - Product refinement

- [ ] Representative song validation.
- [ ] Section Matrix redesign.
- [ ] Performance and memory optimization.
- [ ] Deployment and migration tests.
- [ ] Documentation and release preparation.

## Development rules

Complete the backend capability audit before changing the UI.
Preserve accepted grids, existing projects and manual edits.
Validate each architectural change before expanding its scope.
Do not make ML dependencies mandatory.
Do not redesign the Section Matrix until the core workflow is stable.
