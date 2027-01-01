# A6 — direct MIDI rhythm print transaction

This is a separate manual editing operation, not an arrangement profile.
It reads aligned attacks from the staged MIDI reference inventory (no new
audio analysis). The selected track/channel IDs are tied to the MIDI SHA-256.
References already consolidate simultaneous pitches in non-drum MIDI tracks.

```python
from taikolab.arranger.rhythm_print import (
    RhythmPrintRequest, preview_midi_rhythm_print, apply_midi_rhythm_print,
)
from taikolab.source_intent import MidiSelection

request = RhythmPrintRequest(
    difficulty="oni", midi=MidiSelection(sha256=midi_sha,track_ids=selected_ids),
    start_sec=10.0, end_sec=12.0, mode="merge", color="source",
    cells_per_quarter=None,
)
preview = preview_midi_rhythm_print(analysis,cfg,overrides,chart,request)
# Display preview.report and changed bars; user explicitly accepts.
updated_chart,updated_overrides,report = apply_midi_rhythm_print(
    analysis,cfg,overrides,chart,request,preview.token)
```

Selection is half-open on the current chart clock, can be partial-bar, and is
mapped from the verified aligned source bar clock onto the current output clock.
Default grid is the existing subdivision. Optional cells per quarter note
respect each meter; positions outside selection and bar-crossing snaps are
reported and not printed. Refine the grid only if required, preserving existing
positions exactly (maximum 4096 cells). No invented notes, weighting, density
reduction, or automatic pattern pass. Distinct attacks at one quantized cell
cannot all be represented; the report distinguishes simultaneous and distinct
onset collisions, snap errors, rejected boundary attacks, and existing hit
collisions. Source color is a simple pitch/family mapping; explicit Don, Ka
or alternating colors are also available. No automatic big notes or rolls.

Merge conservatively retains existing notes. Replace explicitly clears ordinary
hits within the selected range before printing, but empty replacement is
refused. Intersecting rolls/balloons or invalid roll data block the operation;
unselected courses, chart clock, visual settings, levels and balloon counts
are unchanged. New spacing/NPS issues are reported rather than silently thinning
a direct print. An exact 1:1 claim is only valid when all eligible distinct reference
attacks fit without collision or rejection.

Preview is read-only. Apply recomputes from current evidence, chart and
overrides and verifies the preview token. It returns new snapshots and updates
canonical fractional note-edit entries. Ambiguous legacy slot edits in changed
bars must be migrated first. A subsequent automatic rebuild can still generate
different material inside a printed range; the note-edit ledger is not a
persistent range lock. Prior automatic build reports for the edited course are
invalidated. No filesystem writes, API/UI wiring, or changes to normal builders.
