"""Evidence-guided rhythmic group retention within the existing Hori note budget.

All input candidates have already passed source selection and global spacing.
No quantization, synthetic notes, recolors, or extra density are introduced.
"""
from collections import defaultdict
from fractions import Fraction

STYLE = "evidence_phrases"
EVIDENCE_STYLES = frozenset({STYLE, "musical_hybrid"})
HITS = frozenset({1, 2, 3, 4})
CORE = frozenset({"drum:kick", "drum:snare", "drum:tom", "drum:crash", "drum:slam"})
FLEXIBLE = frozenset({"drum:hihat", "drum:ride", "guitar", "vocal", "vocal:hook"})
HAND = frozenset({"drum:snare", "drum:tom"})
MAX_GAP = Fraction(1, 3)


def _groups(candidates, slot):
    span = Fraction(4 * slot.numerator, slot.denominator)
    run = []
    for j in sorted(candidates):
        if int(candidates[j].note_type) not in HITS:
            continue
        if run and span * Fraction(j - run[-1], slot.grid_size) > MAX_GAP:
            if len(run) >= 2:
                yield tuple(run)
            run = []
        run.append(j)
    if len(run) >= 2:
        yield tuple(run)


def _beat(j, slot):
    # Compound meter has dotted-quarter beats (6/8, 9/8, 12/8).
    span = Fraction(4 * slot.numerator, slot.denominator)
    beat = Fraction(3, 2) if slot.denominator == 8 and slot.numerator >= 6 and slot.numerator % 3 == 0 else Fraction(1)
    return (span * Fraction(j, slot.grid_size) / beat).denominator == 1


def _protected(j, candidate, slot):
    return (_beat(j, slot) or int(candidate.note_type) not in (1, 2)
            or candidate.source not in FLEXIBLE)


def _family(length, p, bpm):
    if length == 2:
        return "double", p.groove_double_density
    if length == 3:
        return "triple", p.groove_triple_density or 0.0
    if length == 4:
        if p.difficulty == "hard" and bpm > 215:
            return "quad", 0.0
        return "quad", p.groove_quad_density
    if p.difficulty == "hard" and (p.groove_triple_style == "musical_hybrid" or length > 7 or bpm > 190 or p.groove_triple_complexity < .55):
        return "stream", 0.0
    if p.difficulty in ("oni", "ura") and (length > (24 if p.difficulty == "ura" else 16) or p.groove_triple_complexity < .35):
        return "stream", 0.0
    return "stream", p.groove_stream_density


def _cadence_weights(plans, slots):
    """Phrase preferences, relative to authored section starts rather than song index.

    These are soft ranking bonuses: strong source evidence can win anywhere.
    """
    weights = []
    position = 0
    for i, p in enumerate(plans):
        if i:
            prev = plans[i-1]
            if (p.source_section is not prev.source_section
                or p.groove_phrase_cadence != prev.groove_phrase_cadence
                or p.groove_triple_style != prev.groove_triple_style
                or p.follow_mode != prev.follow_mode
                or (slots[i].numerator, slots[i].denominator) != (slots[i-1].numerator, slots[i-1].denominator)):
                position = 0
        cadence = p.groove_phrase_cadence
        if cadence == "turnaround":
            w = (0.0, 0.0, .1, 1.0)[position % 4]
        elif cadence == "escalate_4bar":
            w = (0.0, .35, .55, 1.0)[position % 4]
        elif cadence == "call_resp_8bar":
            w = (0., .05, .35, .65, 0., .1, .65, 1.)[position % 8]
        elif cadence == "asymmetric":
            w = (0., .3, 1., 0., .25, .5, 1.)[position % 7]
        else:
            w = (0., .1, .55, 1.)[position % 4]
        # An actual section boundary is also a potential phrase ending.
        if i == len(plans)-1 or plans[i+1].source_section is not p.source_section:
            w = max(w, .8)
        weights.append(w)
        position += 1
    return weights


def prioritize_phrases(baseline, pool, slots, plans, protected_bars=()):
    """Reallocate weak subdivisions to complete source-backed bursts.

    Baseline is ordinary Hori output, pool is the globally spacing-filtered
    candidate set BEFORE bar density caps. A selected group must have a
    retained anchor and enough replaceable offbeat notes to finish it.
    Never increase counts or take a candidate outside the same bar/pool.
    """
    protected = set(protected_bars)
    weights = _cadence_weights(plans, slots)
    proposals = defaultdict(list)
    # Do not break an already complete rapid group to create another one.
    locked = {}
    for i, (current, all_hits, slot, p) in enumerate(zip(baseline, pool, slots, plans)):
        if (p.groove_triple_style not in EVIDENCE_STYLES or p.difficulty not in ("hard", "oni", "ura")
                or i in protected or p.free_timing or p.is_blast_zone or p.low_energy_guitar
                or not current or len(all_hits) <= len(current) or slot.grid_size <= 0):
            continue
        duration = slot.end_sec - slot.start_sec
        if duration <= 0:
            continue
        bpm = max(slot.bpm, float(Fraction(4*slot.numerator, slot.denominator))*60/duration)
        if bpm > p.groove_triple_max_bpm:
            continue
        groups = tuple(_groups(all_hits, slot))
        locked[i] = {j for g in groups if all(j in current for j in g) for j in g}
        for g in groups:
            missing = tuple(j for j in g if j not in current)
            if not missing or len(missing) == len(g):
                continue
            family, density = _family(len(g), p, bpm)
            if density <= 0 or len(g) > len(current):
                continue
            sources = [all_hits[j].source for j in g]
            if any(s not in CORE | FLEXIBLE for s in sources):
                continue
            # A run of ordinary hats alone is not necessarily a musical fill.
            if all(s in {"drum:hihat", "drum:ride"} for s in sources):
                continue
            # Require real core or melodic onsets for each promoted group.
            if not any(s in CORE or s in {"guitar", "vocal", "vocal:hook"} for s in sources):
                continue
            # Keep very fast changes in long groups from being preferentially
            # restored. Existing transcribed groups are not modified.
            colors = [int(all_hits[j].note_type) in (1,3) for j in g]
            switches = sum(a != b for a,b in zip(colors, colors[1:]))
            if len(g) >= 5 and switches / (len(g)-1) > .5 + .5*p.groove_triple_complexity:
                continue
            # Prefer hand fills and double-kick phrases, then section/cadence
            # endings. Actual source evidence outweighs a theoretical cadence.
            hand = sum(s in HAND for s in sources)
            kick = sum(s == "drum:kick" for s in sources)
            evidence = (2*hand + kick) / len(g)
            priority = sum(all_hits[j].priority for j in missing) / len(missing)
            rank = (evidence + .3*priority + .25*weights[i] + .1*g[-1]/slot.grid_size,
                    len(g)-len(missing), -i, -g[0])
            proposals[(family, density)].append((rank,i,g,missing))

    if not proposals:
        return baseline
    out = [dict(bar) for bar in baseline]
    # Rank globally by evidence, with separate deterministic family budgets.
    agenda = []
    for (_, density), items in proposals.items():
        count = min(len(items), int(len(items)*density + .5))
        for item in sorted(items, reverse=True)[:count]:
            agenda.append(item)
    for _, i, group, missing in sorted(agenda, reverse=True):
        current, slot, all_hits = out[i], slots[i], pool[i]
        missing = [j for j in missing if j not in current]
        if not missing:
            continue
        # The group itself and complete/newly restored groups are immutable.
        donors = [j for j,c in current.items() if j not in group and j not in locked[i]
                  and not _protected(j,c,slot)]
        donors.sort(key=lambda j:(current[j].priority,j))
        if len(donors) < len(missing):
            continue
        donors = donors[:len(missing)]
        # Do not trade stronger existing notes for weaker ones merely to
        # achieve a requested shape. Small tolerance allows coherent phrasing.
        if sum(current[j].priority for j in donors) > sum(all_hits[j].priority for j in missing) + .10*len(missing):
            continue
        for j in donors:
            del current[j]
        for j in missing:
            current[j] = all_hits[j]
        locked[i].update(group)
    return out
