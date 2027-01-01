# U4 — larger chart comparison and selective MIDI rhythm printing

The chart comparison now defaults to four bars, uses thicker lanes, larger
contrast-outlined notes, meter beat lines, and a wider resizable left pane.
Use two bars for close inspection and previous/next to navigate. This is still
a paired chart timeline, not the eventual animated gameplay highway.

Select a saved section to jump to its whole-bar extent, or navigate manually.
Print MIDI to bars opens an independent exact track selector; the selected
section or visible bar window supplies the initial inclusive bar range. Verify
that range in the dialog. The source inspector draft is not modified.

Choose merge/replace, source/Don/Ka/alternating colors, and quantization.
The direct print engine reports quantization collisions, timing error and
playability constraints rather than silently deleting attacks. It blocks
intersecting rolls and empty replacement. Review the highlighted range and
accept in session, or discard. Direct-print edits update the in-memory
fractional manual-edit ledger; pending edits will be lost if the session is
discarded or closed. They are not published to disk. Rebuild with Keep manual
edits enabled to retain them where supported. The first builder is unchanged.
