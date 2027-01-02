# B2E — MIDI instrument assignment

In MIDI & Sources, enable individual MIDI routing and choose Source-guided
arrangement for a full build. Each track has an editable family selector;
Auto restores detection and Reset assignments restores all detected families.
The detected family remains visible on manually assigned rows.

Assignments apply to the exact scanned MIDI fingerprint and track/channel IDs
across the song. The existing destination-family weight and individual track
weight apply; reassigning a track does not enable it or alter these weights.
Saved source-guided arrangements retain assignments. Portable profiles do not
carry song-specific assignments. Rescanning a different MIDI requires review
and resetting stale assignments before building.

Classification happens before aligned MIDI note decoding, so tonal sources
retain note durations and grouped attacks; percussion retains separate hits.
The alignment pipeline, tempo map, grid, staged MIDI and original application
are not modified by this operation. Accepted saved assignments also feed the
MIDI reference and direct rhythm print readers. Unaccepted Builder drafts do
not alter the Customizer's persisted reference. Editing assignments from a
grid-locked rebuild is deferred.

Run from studio_next: python -m unittest discover -s tests -q
