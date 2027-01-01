# TaikoLab - Current Engineering Handover

Checkpoint: January 1, 2027
Repository: https://github.com/Reg0lino/TaikoLab
Development branch: feat/ui-redesign
Stable baseline: ef9842e

## Product direction

TaikoLab is evolving into a professional rhythm chart
authoring workstation, rather than a collection of
independent automatic charting algorithms.

The primary workflow is:

1. Analyze: inspect audio, MIDI tracks and timing.
2. Arrange: choose sources, rhythm vocabulary and difficulty.
3. Customize: refine the generated chart and individual sections.
4. Validate and export.

## Backend requirements

- MIDI is essential to the primary automated workflow.
- Imported and manual charts remain supported.
- MusicXML remains optional; further development is deferred.
- Unify legacy source-following methods and MIDI track routing.
- Separate source selection, fidelity, pattern development
  and difficulty constraints.
- Support pattern vocabulary across all eligible rhythm sources.
- Preserve source provenance and explain blocked generation.
- Share effective control behavior between initial builds,
  grid-locked rebuilds and section-level tools.
- Preserve accepted timing separately from arrangement.
- Keep old profiles and workspaces compatible.

## Interface requirements

- PySide6 application framework.
- Remove Tkinter and TkWebview dependencies after migration.
- Benchmark rendering choices before replacing the highway.
- Black theme, sharp corners and purposeful Taiko colors.
- Consistent tooltips, numerical controls and responsive layouts.
- Visual source activity, density and rhythm feedback.
- Resizable workspaces and persistent UI preferences.
- Preview, apply, discard and undo must remain reliable.
- Long processing operations run outside the UI thread.
- Lock conflicting operations during critical processing.

## Performance requirements

- CPU-first analysis; optional ML only.
- Preserve existing alignment caches.
- Avoid decoding or realigning audio for arrangement changes.
- Protect the existing high-refresh-rate highway performance.
- Test on the owner's GTX 1080 system at 1440p.
- Keep application and deployment dependencies reasonable.

## Development workflow

The owner works locally on Windows using VS Code and PowerShell.
GitHub source is authoritative for production code.
Changes must have focused tests and regression coverage.

Previous development notes are preserved under dev_notes/.
Historical installers and backup copies are preserved externally
under C:\!CODE\TaikoLab_DevArchive.

Historical engineering documentation remains available at
Git commit ef9842e.

## Immediate next task

Phase A1: Audit every arrangement-related control against its
stored field, default, backend consumer, actual effect,
eligibility restrictions, scope, inheritance and test coverage.

Use that inventory to define the backend architecture.
Do not begin a cosmetic UI redesign before establishing
a verified capability contract.
