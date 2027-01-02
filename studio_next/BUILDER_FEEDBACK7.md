# Feedback 7 — Rolls and source priorities
- Unified Develop: sustained non-drum MIDI note durations can produce rolls on all courses. Other printed hits, source attacks, zone boundaries and manual edits remain protected. A shared Rolls → balloons slider selects a share of eligible new rolls; target hits scale with duration/course.
- Drum roll density enables conservative late-measure or full-measure source-evidenced hand fills. Dense repeating kick/snare material and blast zones are protected on Hard/Oni/Ura; Easy/Normal may compress fast grooves when roll density is nonzero. Mixed-source bars remain protected. Initial drum roll implementation is bar-local; cross-bar percussion rolls are future work.
- Breathing room raises release clearance on these new rolls. Existing cadence-based recovery remains inactive in unified mode.
- H tests vocal sustains; Q tests drum fills/balloons; K now uses bass-only Oni instead of collision preference. Preserve and Revoice do not generate rolls.
- No alignment/grid changes; no original-app edits.
- Next: section editor compact two-column layout, source/phrasing control parity; section-local roll options. Later: relative MIDI pitch Don/Ka mapping, calibrated per track/range with adjustable split, tonal direction and sensitivity; avoid changing rhythm, timing, or drum mapping. No GPU.
