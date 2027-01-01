# B2A — shared source evidence and adaptive blend

Studio-only backend checkpoint. No changes to the original TaikoLab, the
Customizer renderer, saved projects, profiles, audio/MIDI alignment or UI layouts.

- Both weighted MIDI routing and SourceIntent share the thresholded evidence
  scan, track quota and family deduplication/weighting implementation.
- SourceIntent now executes simultaneous, phrase focus, and adaptive handoff
  in song/course/section scopes. Preferred lead roles operate only within
  already-authorized, weighted evidence. Simultaneous prioritizes collisions,
  phrase focus biases the selected phrase lead, adaptive handoff selects a
  phrase lead with bar-local fallback and bounded secondary accents.
- Optional 0–100 handoff support defaults to zero. Scoped changes to another
  blend clear inherited support; explicitly incompatible values are rejected.
- Adaptive handoff budgets reset with each owning scope; reports expose scope
  spans, fallback bars and retained support.
- Existing opt-in Develop uses a shared source-anchored pattern pass for all
  seven roles, with independent double/triple/quad/stream controls, subject
  to difficulty, spacing, meter and tempo limits.

Not yet a UI migration. The existing Builder still uses its existing route
fields. Do not auto-convert profiles or stored source rules: old phrase, roll
and recovery behavior is not proven equivalent to the new fidelity path.
Remaining: bring those behaviors into the intent contract, migrate profile and
Builder controls with clear effective settings, then editor/section integration
without changing playback or alignment. User manual/FAQ HTML is deferred until
the controls stabilize. Alternating and generic adaptive blends remain explicitly
unsupported by SourceIntent.

Run from the original repository root:
`python -c "import sys,unittest;sys.path.insert(0,'studio_next/src');unittest.main(module=None,argv=['unittest','discover','-s','studio_next/tests'])"`
