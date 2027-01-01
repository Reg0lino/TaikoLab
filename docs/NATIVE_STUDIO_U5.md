# U5 — manual note tools and session undo/redo

Use Chart Preview, set Window to one or two bars for close editing, and select
a tool: Seek, Don, Ka, Big Don, Big Ka, Erase. Click the CURRENT lane. The
candidate lane remains read-only. The ghost ring shows the snapped target.
Choose Existing grid or a straight/triplet subdivision. Exact existing note
positions remain unchanged on grid refinement. Incompatible meters and
oversized grids are rejected. Roll/balloon editing is deferred; ordinary
placements inside a roll or onto its endpoints are blocked. Manual tools do
not automatically thin notes or enforce difficulty limits.

Accept or reject any pending preview before editing. Undo/redo restores
the session chart and its override ledger (32 accepted transactions),
including direct MIDI prints and accepted automatic builds. The separate
Source Inspector draft and next-preview controls remain independent.
Discard session chart restores the published baseline and clears history.
Nothing is written to the existing workspaces, and the original builder
is untouched.
