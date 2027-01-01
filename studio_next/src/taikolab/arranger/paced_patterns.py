"""Apply creative patterns at a verified logical pace without changing chart geometry."""
from dataclasses import replace
from .arrangement_pace import plan as plan_pace, FAST_BPM

HITS = {1, 2, 3, 4}
STYLES = {"pockets", "hybrid", "full_phrases", "universal", "musical_hybrid", "source_patterns"}


def _enabled(p):
    return p.groove_triple_style in STYLES and any(
        getattr(p, name, 0) or 0 for name in (
            "groove_triple_density", "max_groove_triples", "groove_double_density",
            "groove_quad_density", "groove_stream_density")
    )


def _special(measures):
    active = False
    result = set()
    for i, m in enumerate(measures):
        if active or any(n not in {0, 1, 2, 3, 4} for n in m.notes):
            result.add(i)
        for n in m.notes:
            if n in (5, 6, 7, 9):
                active = True
            elif n == 8:
                active = False
    return result


def _to_half(notes):
    """Represent a source measure on 16 virtual cells, losslessly or not at all."""
    if len(notes) == 8:
        return [x for n in notes for x in (n, 0)]
    if len(notes) == 16:
        return list(notes)
    if len(notes) == 32 and not any(notes[1::2]):
        return list(notes[::2])
    return None


def _from_half(notes, original):
    if len(original) == 8:
        return list(notes[::2]) if not any(notes[1::2]) else None
    if len(original) == 16:
        return list(notes)
    if len(original) == 32:
        return [x for n in notes for x in (n, 0)]
    return None


def find_runs(analysis, measures, plans, overrides, protected=(), *, warped=False,
              strict_at=None):
    if warped or not measures or len(measures) != len(plans):
        return []
    if not any(m.bpm >= FAST_BPM and _enabled(p) for m, p in zip(measures, plans)):
        return []
    if not getattr(analysis, "midi_measure_spans", None):
        return []
    data = analysis.model_dump(mode="json", include={"song_id", "midi_measure_spans", "drum_hits", "gp_hints"})
    if not (data.get("gp_hints") or {}).get("sections"):
        return []
    spans = data["midi_measure_spans"]
    if len(spans) != len(measures):
        return []
    if strict_at is None:
        from .drum_fidelity import strict_drums_at as strict_at
    # Never infer a different logical grid on manually changed measure geometry.
    for m, s in zip(measures, spans):
        if ((m.numerator, m.denominator) != (s["numerator"], s["denominator"])
            or abs(m.start_sec - s["start_sec"]) > .001
            or abs(m.end_sec - s["end_sec"]) > .001):
            return []
    proposal = plan_pace(data, gp_present=True)
    protected = set(protected) | _special(measures)
    boundaries = {t for sec in overrides.sections for t in (sec.start_sec, sec.end_sec)} if overrides else set()
    runs = []
    run = []
    region_starts = {r["first_bar"]-1 for r in proposal["regions"]}
    for u in proposal["units"]:
        i = u["first_bar"] - 1
        if i in region_starts and run:
            runs.append(run)
            run = []
        ok = False
        if u["factor"] == .5:
            a, b = measures[i:i+2]
            p, q = plans[i:i+2]
            # GP hints may differ in accents across the two bars; OR them
            # on the virtual measure. Other settings must agree.
            same = replace(p, measure_idx=0, gp_accent=False, gp_tremolo=False) == replace(
                       q, measure_idx=0, gp_accent=False, gp_tremolo=False)
            ok = (
                i not in protected and i+1 not in protected and same and _enabled(p)
                and not any(t > a.start_sec + 1e-6 and t < b.end_sec - 1e-6 for t in boundaries)
                and not (a.free_timing or b.free_timing or p.free_timing or p.is_blast_zone or p.low_energy_guitar)
                and not any(strict_at((m.start_sec+m.end_sec)/2, r, overrides)
                            for m,r in ((a,p),(b,q)))
                and _to_half(a.notes) is not None and _to_half(b.notes) is not None
                # The legacy engine has a special 32-slot half-time branch
                # below 135 BPM, which is not the intended logical lattice.
                and 135 <= 240/(b.end_sec-a.start_sec) <= p.groove_triple_max_bpm
            )
        if ok:
            run.append(i)
        elif run:
            runs.append(run)
            run = []
    if run:
        runs.append(run)
    return runs


def _project_candidates(candidates, mapping, originals):
    output = {}
    for (i, s), c in candidates.items():
        if i not in mapping:
            continue
        k, offset = mapping[i]
        j, rem = divmod(s * 16, len(originals[i].notes))
        if not rem and 0 <= j < 16:
            output[k, offset+j] = replace(c, measure_idx=k, slot_idx=offset+j)
    return output


def _safe_pair(result, original, proposal, i, p):
    # Preserve finer authored subdivisions, existing big accents, and exact
    # source slots. New hits can only appear on logical sixteenth positions.
    for j in range(2):
        old = _to_half(original[i+j].notes)
        new = proposal[j*16:(j+1)*16]
        if any(n not in {0,1,2,3,4} for n in new):
            return None
        if any(old[k] != new[k] for k in range(1,16,2)) or any(
            n in (3,4) and n != new[k] for k,n in enumerate(old)):
            return None
    split = [_from_half(proposal[j*16:(j+1)*16], original[i+j].notes) for j in range(2)]
    if any(n is None for n in split):
        return None
    old_count = sum(n in HITS for k in (i,i+1) for n in original[k].notes)
    new_count = sum(n in HITS for notes in split for n in notes)
    if new_count > old_count and new_count > p.max_nps*(original[i+1].end_sec-original[i].start_sec)+1e-6:
        return None
    times = []
    for k in range(max(0,i-1), min(len(result),i+3)):
        m = result[k]
        inside = i <= k <= i+1
        notes = split[k-i] if inside else m.notes
        old = original[k].notes if inside else m.notes
        times.extend((m.start_sec+(m.end_sec-m.start_sec)*s/len(notes),
                      inside and old[s] not in HITS)
                     for s,n in enumerate(notes) if n in HITS)
    times.sort()
    if any(b-a < p.min_gap_ms/1000 - 1e-6 and (new_a or new_b)
           for (a,new_a),(b,new_b) in zip(times,times[1:])):
        return None
    return split


def apply_runs(result, originals, plans, drum_candidates, fused, runs, difficulty, *, engines=None):
    """Run existing engines on virtual measures, then split notes back exactly."""
    if not runs:
        return result, {"pairs": 0, "changed": 0, "rejected": 0}
    if engines is None:
        from .groove_triples import apply_groove_triples
        from .source_patterns import STYLE as source_style, apply_source_patterns
        from .musical_hybrid import STYLE as musical_style, apply_musical_hybrid
        engines = (apply_groove_triples, source_style, apply_source_patterns, musical_style, apply_musical_hybrid)
    legacy, source_style, source, musical_style, musical = engines
    result = list(result)
    stats = {"pairs": 0, "changed": 0, "rejected": 0}
    for run in runs:
        for i in run:
            result[i:i+2] = [originals[i], originals[i+1]]
    for run in runs:
        virtual, vplans = [], []
        mapping = {}
        for k,i in enumerate(run):
            a,b = originals[i], originals[i+1]
            p,q = plans[i], plans[i+1]
            virtual.append(a.model_copy(update={"measure_idx":k, "end_sec":b.end_sec,
                "bpm":240/(b.end_sec-a.start_sec), "notes":_to_half(a.notes)+_to_half(b.notes)}))
            vplans.append(replace(p, measure_idx=k, gp_accent=p.gp_accent or q.gp_accent,
                                  gp_tremolo=p.gp_tremolo or q.gp_tremolo))
            mapping[i] = (k,0)
            mapping[i+1] = (k,16)
        drums = _project_candidates(drum_candidates,mapping,originals)
        all_candidates = _project_candidates(fused,mapping,originals)
        blocked = {k for k,p in enumerate(vplans) if p.groove_triple_style in (source_style,musical_style)}
        virtual = legacy(virtual,drums,vplans,difficulty,protected_bars=blocked)
        if any(p.groove_triple_style == source_style for p in vplans):
            virtual = source(virtual,vplans,all_candidates)
        if any(p.groove_triple_style == musical_style for p in vplans):
            virtual = musical(virtual,vplans,all_candidates)
        for k,i in enumerate(run):
            stats["pairs"] += 1
            proposed = virtual[k].notes
            split = _safe_pair(result, originals, proposed, i, plans[i]) if len(proposed)==32 else None
            if split is None:
                stats["rejected"] += 1
                split = [originals[i].notes,originals[i+1].notes]
            if any(list(n)!=list(originals[i+j].notes) for j,n in enumerate(split)):
                stats["changed"] += 1
            for j,notes in enumerate(split):
                result[i+j] = originals[i+j].model_copy(update={"notes":list(notes)})
    return result,stats
