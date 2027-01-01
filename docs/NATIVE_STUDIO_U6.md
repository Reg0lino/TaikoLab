# U6 — workspace navigation and native session drafts

Search the Workspace dropdown by folder name, select a workspace and click
Open. Refresh rescans the configured workspace root, without decoding audio
or reading analysis JSON. Open workspace still browses arbitrary folders.

Save session writes one separate native_session_draft.json inside the selected
workspace. It stores accepted chart notes, overrides and a validated Source
Inspector draft; accept or reject pending candidates before saving. It does
not save un-applied course controls, undo history, audio or the original
published TJA. A valid source selection is required. Save updates that one
draft file only, with confirmation when replacing it. The legacy builder
continues to read the original workspace files.

To reopen: select the workspace, Open, then Load session. A baseline content
fingerprint checks the original MIDI, analysis, overrides, alignment, TJA
and snapshot. Stale or incompatible drafts are refused, not overwritten.
Saving a session clears its unsaved status but does not publish it.
Discard session chart restores the original published chart in memory and
leaves the saved session file intact. Undo/redo history starts fresh on load.
