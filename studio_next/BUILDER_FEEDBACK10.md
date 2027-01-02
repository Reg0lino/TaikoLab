# Feedback 10 — editor input and menu repair

- Repair the malformed View menu from Feedback 9; equal-width File, Edit, View and Settings buttons.
- Middle-button drag pans the existing highway. Stationary middle-click on an ordinary, unambiguous hit erases that hit only; a drag, cancelled gesture, different course or ambiguous hit never deletes. Ctrl+right-click still deletes a single ordinary hit; right-click preserves the context menu.
- Tab alternates Don/Ka, Shift+Tab alternates Big Don/Big Ka when the highway has focus. Click the highway or a tool to focus it; Esc clears selection/pin and releases focus. All other existing shortcuts remain. Text input/dialog/menu navigation retains normal behavior.
- Top ruler barlines can be pinned or dragged regardless of selected placement tool; Grid remains available for full-height grid editing. Repeated clicks/double-click pin rather than toggle. Context menu offers Pin and Unpin. Shift All can be toggled outside Grid. No structural bar deletion introduced. Existing waveform tap behavior unchanged.
- Highway smoothing remains enabled; F9 resets its visual clock (does not change audio timing). F8 or View > Highway FPS monitor toggles diagnostics and click copies report.
- Existing original app, chart engine, alignment and highway rendering algorithm unchanged.

Tests: unittest discovery (64 tests). Windows manual check: click/drag a note with middle button, Ctrl+right-click, Tab/Shift+Tab and Escape, ruler pin/drag/undo, View menu, F8 and F9. Test against an existing song/workspace; no need to rebuild.
