# U7 — animated audition highway

Open Chart Preview, then Animated highway below the navigation controls.
The Timeline editor remains available for note editing. The highway shares
the existing music transport. Choose Current chart or Candidate (available
after generating/printing a preview). Note motion uses the saved course
highway target and measure scroll multipliers; Zoom is display-only.
Red/blue notes and yellow roll spans move toward the fixed target.

The animation requests a precise 7 ms timer while visible and playing,
with cached note/roll/bar distances and bounded audio-position interpolation.
It is not a guarantee of 144 FPS on every machine. Paused and hidden views
do not animate. Optional original synthesized Don/Ka clicks use the already
installed Qt Multimedia backend. Hitsounds are off by default and sound
only in the visible highway. Adjust independent volume and click offset
to compensate for device latency. Roll spans do not generate repeated hits.
Seeking, switching chart source and pausing reset scheduling; a short
post-seek mute avoids stale click bursts.

No new dependency, project writes or changes to the legacy builder.
