"""Conservative Ura phrase-development pass. No changes to source geometry."""
from collections import Counter, defaultdict
from math import lcm

HITS = {1, 2, 3, 4}
CORE = {"drum:kick", "drum:snare"}


def _color(code):
    return 1 if code in (1, 3) else 2


def _strength(plan):
    return max(float(plan.groove_stream_density or 0), float(plan.groove_quad_density or 0),
               float(plan.groove_triple_density or 0))


def _shape_options(plan):
    stream = float(plan.groove_stream_density or 0)
    quad = float(plan.groove_quad_density or 0)
    triple = float(plan.groove_triple_density or 0)
    cap = int(plan.groove_triple_max_hits)
    options = []
    if stream >= .15:
        maximum = 8 if stream >= .75 else 6
        options += [(length, stream) for length in range(5, maximum + 1)]
    if quad >= .15:
        options.append((4, quad))
    if triple >= .15 and cap >= 3:
        options.append((3, triple))
    return options


def _neighbor_times(measures, index):
    adjacent = []
    for j in (index-1, index+1):
        if 0 <= j < len(measures):
            m = measures[j]
            hits = [k for k, code in enumerate(m.notes) if code in HITS]
            if hits:
                k = hits[-1] if j < index else hits[0]
                adjacent.append(m.start_sec + k * (m.end_sec-m.start_sec)/len(m.notes))
    return adjacent


def apply_ura_development(measures, slots, plans, candidates, overrides, protected, trace,
                          *, strict_at, allowed_at, variation=0.0, section_keys=None):
    """One coherent response ornament per selected call bar. Retain every hit.

    Only existing straight 4/4 pockets with kick/snare anchors qualify. Higher
    stream controls allow longer runs; no synthetic downbeat, no forced delta.
    """
    stats = {"eligible": 0, "changed": 0, "added": 0, "stream_bars": 0,
             "quad_bars": 0, "triple_bars": 0, "color_bars": 0, "bars": [], "rejections": {}}
    rejected = Counter()
    grouped = defaultdict(list)
    for (i, j), candidate in candidates.items():
        grouped[i].append((j, candidate))
    blocked = set(protected)
    boundaries = {t for sec in getattr(overrides, "sections", ()) for t in (sec.start_sec, sec.end_sec)}
    for key in getattr(overrides, "note_edits", {}) or {}:
        parts = key.split(":", 2)
        if len(parts) == 3 and parts[0] == "ura":
            try:
                blocked.add(int(parts[1]))
            except ValueError:
                pass
    section_keys = section_keys or {}
    previous, phase = None, -1
    for i, (m, slot, p) in enumerate(zip(measures, slots, plans)):
        strength = _strength(p)
        section = (id(p.source_section), section_keys.get(i), p.groove_phrase_cadence,
                   m.numerator, m.denominator, p.follow_mode, round(strength, 3),
                   round(float(p.groove_triple_complexity), 3))
        phase = phase + 1 if section == previous else 0
        previous = section
        shapes = _shape_options(p)
        if not shapes:
            continue
        stats["eligible"] += 1
        # Keep calls coherent and leave the source-led response half alone.
        cycle = 8 if p.groove_phrase_cadence == "call_resp_8bar" else 4
        call = ((1, 2) if cycle == 8 else (1,)) if strength >= .45 else (1,)
        if phase % cycle not in call or (strength < .30 and phase // cycle % 2):
            rejected["recovery_or_density"] += 1
            continue
        duration = m.end_sec-m.start_sec
        midpoint = (m.start_sec+m.end_sec)/2
        if (i in blocked or any(m.start_sec<t<m.end_sec for t in boundaries)
            or (m.numerator, m.denominator) != (4, 4) or m.free_timing or p.free_timing
            or p.is_blast_zone or p.gp_tremolo or p.low_energy_guitar
            or p.follow_mode not in ("drums", "hybrid") or strict_at(midpoint,p,overrides)
            or p.groove_triple_style == "source_patterns"
            or p.density_scale < .999 or not allowed_at("drums",midpoint,p,overrides)):
            rejected["protected_or_source_policy"] += 1
            continue
        if duration <= 0 or not m.notes or not slot.grid_size or m.bpm > p.groove_triple_max_bpm:
            rejected["tempo_or_grid"] += 1
            continue
        if any(code not in (0,1,2) for code in m.notes):
            rejected["big_or_roll"] += 1
            continue
        length = lcm(len(m.notes), 16)
        if length > 4096 or duration / 16 * 1000 < max(55, p.min_gap_ms):
            rejected["spacing_or_grid"] += 1
            continue
        stride = length // 16
        notes = [0]*length
        for j, n in enumerate(m.notes):
            notes[j*length//len(m.notes)] = n
        active = {j for j,n in enumerate(notes) if n in HITS}
        if len(active) < 4:
            rejected["sparse"] += 1
            continue
        core, nearby_source = {}, set()
        for pos, cand in grouped.get(i, ()):
            k_num = pos*length
            nearby_source.update((k_num//slot.grid_size, -(-k_num//slot.grid_size)))
            if k_num % slot.grid_size:
                continue
            k = k_num // slot.grid_size
            if not 0 <= k < length:
                continue
            if cand.source in CORE and cand.note_type in HITS:
                core[k] = _color(cand.note_type)
        if len(core) < 4 or len(active & core.keys()) < 3:
            rejected["source_evidence"] += 1
            continue
        budget = min(3 if strength >= .75 else 2, int(p.max_nps*duration)-len(active))
        proposals = []
        gap = max(55,p.min_gap_ms)/1000
        adjacent = _neighbor_times(measures, i)
        for count, density in shapes:
            # No opening-of-bar spam; select one late/mid-bar pocket with rests.
            for start in range(4, 16-count):
                indices = [j*stride for j in range(start,start+count)]
                window = set(indices)
                occupied = active & window
                missing = window-active
                anchors = occupied & core.keys()
                if not missing or len(missing)>budget or len(anchors)<2 or len(occupied)<count-2:
                    continue
                if len(missing)>1 and not (missing & core.keys()):
                    continue
                # No synthetic pulse downbeats and no overriding different instrument evidence.
                if any((k%(4*stride)==0 or k in nearby_source) and k not in core for k in missing):
                    continue
                if any(k in active and k not in window for k in range(indices[0]-stride, indices[-1]+stride+1)):
                    continue
                positions = [m.start_sec+k*duration/length for k in sorted(active | missing)]
                if any(any(abs(m.start_sec+k*duration/length-t)<gap-1e-8 for t in adjacent)
                       for k in missing):
                    continue
                if any(b-a<gap-1e-8 and (round((a-m.start_sec)*length/duration) in missing or
                       round((b-m.start_sec)*length/duration) in missing) for a,b in zip(positions,positions[1:])):
                    continue
                if any(strict_at(m.start_sec+k*duration/length,p,overrides) or
                       not allowed_at("drums",m.start_sec+k*duration/length,p,overrides) for k in missing):
                    continue
                # Longer shapes win only when their own controls request them.
                score = count*density + len(missing & core.keys())*2 + len(anchors)*.2 - len(missing)*.1
                proposals.append((score, start, count, indices, missing))
        if not proposals:
            # A requested color variant can differentiate a completed generated
            # burst even when no additional hit fits. Never recolor a source hit.
            alternate = []
            if variation >= .5 and p.groove_triple_complexity >= .65:
                for count, density in shapes:
                    for start in range(4,16-count):
                        ix = [j*stride for j in range(start,start+count)]
                        if not all(k in active for k in ix) or len(set(ix)&core.keys())<2:
                            continue
                        if ix[-1] in nearby_source or ix[-1]%(4*stride)==0:
                            continue
                        if any(k in active and k not in ix for k in range(ix[0]-stride,ix[-1]+stride+1)):
                            continue
                        if notes[ix[-1]] != notes[ix[-2]]:
                            continue
                        t = m.start_sec + ix[-1]*duration/length
                        if strict_at(t,p,overrides) or not allowed_at("drums",t,p,overrides):
                            continue
                        alternate.append((count*density,start,ix[-1]))
            if alternate:
                _, start, k = max(alternate)
                notes[k] = 3-notes[k]
                m.notes = notes
                stats["changed"] += 1
                stats["color_bars"] += 1
                stats["bars"].append(i+1)
                trace.setdefault(i,{})["ura_development"]={"recolored":1,"start_16th":start}
                continue
            rejected["nps_budget" if budget<=0 else "no_safe_pocket"] += 1
            continue
        _, start, count, indices, missing = max(proposals,key=lambda x:(x[0],x[2],x[1]))
        base = _color(notes[next(k for k in indices if notes[k])])
        for k in sorted(missing):
            # Prefer real class. Synthetic colors are stable across a whole pocket.
            previous_color = next((_color(notes[j]) for j in reversed(indices) if j<k and notes[j]),base)
            generated = previous_color
            if variation >= .5 and p.groove_triple_complexity >= .65 and k == indices[-1]:
                generated = 3-generated
            notes[k] = core.get(k, generated)
        m.notes = notes
        stats["changed"] += 1
        stats["added"] += len(missing)
        stats["bars"].append(i+1)
        stats["stream_bars" if count>=5 else "quad_bars" if count==4 else "triple_bars"] += 1
        item=trace.setdefault(i,{})
        item["ura_development"]={"length":count,"added":len(missing),"start_16th":start}
    stats["rejections"] = dict(rejected)
    return stats
