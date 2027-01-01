# A4 — unified source-anchored pattern development

The opt-in resolved SourceIntent course path now uses the existing development
engine with a shared pattern policy. All seven authorized source roles can seed
the same pattern families, including drum and vocal-led arrangements. No second
competing note insertion engine is introduced. Existing default builds retain
their Sprint 15 behavior. Preserve and Revoice retain their A3 semantics.

Develop is additive and requires explicit strength. The per-course pattern sliders
independently control doubles (2), triples (3), quads (4), and streams (5 or more).
A pattern includes its already printed source anchor. A stream never counts as a
quad. Density selects a fraction of eligible bars, not the amount of MIDI material
included. Fractional family quotas carry through phrases. The overall strength,
one burst per bar and four-bar course cap bound the number of insertions; families
compete for eligible bars without exceeding their own quotas.

| Course | Max optional burst | Max burst bars per four bars |
|---|---:|---:|
| Easy | 2 | 1 |
| Normal | 3 | 2 |
| Hard | 5 | 2 |
| Oni | 6 | 3 |
| Ura | 7 | 4 |

User max-hits settings may reduce these ceilings. Existing authored runs are not
trimmed by development. All generated hits require a retained authorized MIDI
anchor and a nearby next attack from the same track. Do not fill long gaps,
protected bars, source silence or sustained vocal phrases. Use native metric
grids, selected pulse/speed, Don/Ka balance and complexity, maximum pattern BPM,
spacing and NPS guards. Existing non-4/4 double restrictions remain.
No promise of a burst on every enabled bar: if physical spacing, source evidence,
grid, meter or controls do not permit it, the chart remains unchanged.

The historical instrument_development diagnostics key is retained for compatibility;
the opt-in report identifies unified_source_patterns and records eligible bars,
selected patterns, added hits and final retained hits per family before manual edits.

Still pending: scope-aware course execution, native odd-meter double policy review,
more expressive source-specific phrasing/rolls, direct rhythm printing, saved
controls and UI integration. No timing or alignment changes in A4.
