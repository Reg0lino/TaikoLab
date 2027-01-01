# Studio restoration — stable Customizer foundation

This is an independent application snapshot inside `studio_next/`. Launch `START_STUDIO.ps1` from that folder (or from the repository root with its relative path). The original application, launchers, Python source, configurations, workspaces and exports are not changed.

The fork intentionally uses the tested WebView2 host, exact original JavaScript renderer, Web Audio click scheduler, stylesheet and editor modules. No QPainter highway or second playback/editing geometry is involved. The original cursor, note and roll placement, Ctrl-drag selection, Ctrl-right-click erase, right-click actions, keyboard shortcuts, MIDI ghost lane, waveform/seeking, lane scroll/zoom/Fit, undo/redo, note conversion, quantize, timing tools, section tools, comparison, Chart DNA and Quick Rebuilder remain as implemented in the reference snapshot. Click volume is 200% at first launch; music 30%. The redundant transport Mixer button is hidden; advanced reference/metronome and click-offset controls remain available in its side panel.

## Workspace isolation

- Click **Copy existing workspace…** and search for an already published song. Copy one song at a time; this may take time for large WAV files. If copied already, open the existing Studio copy; no overwrite occurs.
- Copy includes source data, published chart, overrides, analysis and alignment sidecar. Local audio/stem references are relocated when necessary, with verified analysis-digest binding updated only for path changes. Original media and timing data are not modified.
- Studio saves and game-format exports are restricted by default to its own workspace and `exports/Songs`. The copied old builder uses these separate paths as well. Direct imported TJAs are copied before editing. Source files may be read from external paths, but never intentionally overwritten. Existing saved project drafts from the reference app are not migrated in this sprint.
- The original virtual environment is reused to avoid a second download; the Python import path and working directory are explicitly pinned to this fork. Do not install this fork over the shared editable package. It has its own preferences, API key namespace and native Qt settings.
- The previously developed Source Inspector is retained in the fork. `START_SOURCE_INSPECTOR.ps1` launches it separately for isolated workspaces. It is not yet wired to this editor's session state; the next sprint integrates the new routing and arrangement pipeline. The old builder and sectioner remain present in the fork as reference interfaces until redesigned.

## Acceptance test

1. Launch original and Studio separately. Confirm both render and play the same published song. Studio starts with no chart selected; copy a workspace.
2. Verify play/pause leaves the lane zoom and hit target unchanged, seek by waveform and chart scroll, and compare 100% lane zoom and Fit against the original.
3. Verify D/K, Shift+D/K, E, R/B, 1/2, Ctrl+drag, Ctrl+right-click erase, right-click actions, undo/redo, copy/paste, waveform zoom and existing section tools. Inspect shortcut dialog.
4. Verify hits/music volume, F8 frame diagnostics and saved global offset. Smoothing is on at launch; its old F9 diagnostic is retained. Only real Windows playback can confirm parity.
5. Save a draft and export in Studio. Confirm the reference workspace and reference game folders are unchanged. Launch the original application again.
