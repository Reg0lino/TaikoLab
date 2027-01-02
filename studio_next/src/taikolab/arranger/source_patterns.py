"""Opt-in source-locked Taiko pattern composition.

Revoice already accepted hits, never add, remove, move, or resize them.
This is deliberately separate from legacy synthetic pocket/phrase injection.
Only known flexible source colors can change; score identity and accents win.
"""
from collections import defaultdict
from fractions import Fraction

STYLE = "source_patterns"
MAX_BURST_GAP = Fraction(1, 3)  # sixteenths and eighth triplets, not steady eighths
FLEXIBLE_SOURCES = frozenset({"drum:hihat", "drum:ride", "guitar", "vocal", "vocal:hook"})

# (repeating color cell, minimum complexity); color mirrors are always available.
CELLS = (
    ("D", 0.0),
    ("DDKK", 0.30),
    ("DDK", 0.45),
    ("DKK", 0.45),
    ("DK", 0.68),
    ("DKDKKK", 0.85),
)
HIT_CODES = frozenset({1, 2, 3, 4})
SPECIAL_CODES = frozenset({5, 6, 7, 8, 9})
COURSE_BURST_MAX = {"easy":2,"normal":3,"hard":5,"oni":6,"ura":7}


def _mirror(pattern):
    return pattern.translate(str.maketrans("DK", "KD"))


def pattern_pool(length, complexity):
    """Structured original families, mirrored, with deterministic ordering."""
    if length < 2 or length > 64:
        return ()
    patterns = set()
    for cell, minimum in CELLS:
        if complexity < minimum or len(cell) > length:
            continue
        # Rotate motifs so all eligible anchor colors have a chance to match.
        for offset in range(len(cell)):
            rotated = cell[offset:] + cell[:offset]
            pattern = (rotated * ((length + len(rotated) - 1) // len(rotated)))[:length]
            patterns.add(pattern)
            patterns.add(_mirror(pattern))
    return tuple(sorted(p for p in patterns if complexity >= 0.68 or not (length == 3 and _switches(p) == 2)))


def _switches(pattern):
    return sum(a != b for a,b in zip(pattern, pattern[1:]))


def _controlled_pattern(original, fixed, balance, intervals, variation, complexity, course, key):
    """Choose colors only: preserve anchors, never add fast color switches.

    Hard's maximum mixed-burst share is 15%, with one color change at most.
    Other courses have a wider vocabulary. Color variation controls frequency;
    complexity limits which mixed-color motifs are available.
    """
    variation=max(0.,min(1.,float(variation)))
    n=len(original)
    fast=tuple(i for i,v in enumerate(intervals) if v<.09)
    fast_baseline=sum(original[i]!=original[i+1] for i in fast)
    def valid(pattern):
        return (all(not f or a==b for f,a,b in zip(fixed,original,pattern))
                and sum(pattern[i]!=pattern[i+1] for i in fast)<=fast_baseline)
    def score(pattern):
        return (1.6*abs(pattern.count("K")/n-balance)
                +.45*sum(a!=b for a,b in zip(original,pattern))/n,
                _switches(pattern),pattern!=original,pattern)
    mono=[p for p in ("D"*n,"K"*n) if valid(p)]
    # At conflicting true anchors there may be no monochrome answer. Prefer
    # the fewest possible switches while preserving both source identities.
    anchors=[i for i,f in enumerate(fixed) if f]
    first=original[anchors[0]] if anchors else original[0]
    inherited=[]
    current=first
    for i in range(n):
        if fixed[i]:current=original[i]
        inherited.append(current)
    anchored="".join(inherited)
    fallback=min(mono,key=score) if mono else min(
        [p for p in (anchored,original) if valid(p)],key=lambda p:(_switches(p),score(p)))
    # Deterministic per-pocket selection, not random per rebuild. No mixed
    # templates are admitted by the original seed at zero slider.
    chance=variation*(.15 if course=="hard" else 1.)
    draw=0. if key is None else ((int(key)*2654435761+1013904223)&0xffffffff)/2**32
    if chance<=draw:return fallback
    if course=="hard":
        pool=tuple(p for k in range(1,n) for p in ("D"*k+"K"*(n-k),"K"*k+"D"*(n-k)))
        if complexity<.45:pool=()
    else:
        pool=pattern_pool(n,complexity)
    mixed=[p for p in pool if _switches(p)>0 and valid(p)
           and (course!="hard" or _switches(p)<=1)]
    return min(mixed,key=score) if mixed else fallback


def choose_pattern(original, fixed, complexity, balance, intervals, *, variation_key=None,
                   color_variation=None, course=None):
    """Score fitting templates, preserving hard anchors and fast-switch limits.

    Balance is a soft preference, not a target ratio. No synthetic colors on
    fixed positions. Do not increase the count of fast (<90ms) color switches.
    """
    if len(original) < 2 or all(fixed):
        return original
    if color_variation is not None or complexity<=0:
        return _controlled_pattern(original,fixed,balance,intervals,
            complexity if color_variation is None else color_variation,complexity,course,variation_key)
    n = len(original)
    fast = tuple(i for i, v in enumerate(intervals) if v < 0.09)
    fast_baseline = sum(original[i] != original[i+1] for i in fast)
    target_switch = min(0.8, complexity * 0.85)

    def score(pattern):
        color_error = abs(pattern.count("K") / n - balance)
        switch_error = abs(_switches(pattern) / (n-1) - target_switch)
        changes = sum(a != b for a,b in zip(original, pattern)) / n
        return 1.6 * color_error + 0.6 * switch_error + 0.45 * changes

    candidates = [original]
    for pattern in pattern_pool(n, complexity):
        if any(flag and a != b for flag,a,b in zip(fixed, original, pattern)):
            continue
        if sum(pattern[i] != pattern[i+1] for i in fast) > fast_baseline:
            continue
        candidates.append(pattern)
    # Prefer fidelity on exact ties. Same inputs -> same voicing.
    ranked=sorted(set(candidates),key=lambda p:(round(score(p),10),p!=original,p))
    if variation_key is not None and complexity>=.35:
        # The best-fitting patterns stay eligible; deterministic nearby choices
        # avoid identical fills while all original fast-switch guards hold.
        margin=.12*complexity
        tied=[p for p in ranked if score(p)<=score(ranked[0])+margin+1e-9]
        return tied[int(variation_key)%len(tied)]
    return ranked[0]


def _family(length):
    if length == 2:
        return "double"
    if length == 3:
        return "triple"
    if length == 4:
        return "quad"
    return "stream"


def _density(plan, family, bpm):
    if family == "double":
        return plan.groove_double_density
    if family == "triple":
        return plan.groove_triple_density or 0.0
    if family == "quad":
        if plan.difficulty == "easy" or (plan.difficulty == "normal" and bpm > 165):
            return 0.0
        if plan.difficulty == "hard" and bpm > 215:
            return 0.0
        return plan.groove_quad_density
    if plan.difficulty in ("easy", "normal"):
        return 0.0
    if plan.difficulty == "hard" and (bpm > 190 or plan.groove_triple_complexity < 0.55):
        return 0.0
    if plan.difficulty in ("oni", "ura") and plan.groove_triple_complexity < 0.35:
        return 0.0
    return plan.groove_stream_density


def eligible_shapes(plan, course, bpm):
    cap=min(COURSE_BURST_MAX[course],int(getattr(plan,"groove_triple_max_hits",8) or 8))
    complexity=max(0.,min(1.,float(getattr(plan,"groove_triple_complexity",0.) or 0.)))
    stream_cap=min(cap,5+round((cap-5)*complexity)) if cap>=5 else cap
    controls=((2,"double"),(3,"triple"),(4,"quad"),
              *((n,"stream") for n in range(stream_cap,4,-1)))
    return [(length,float(_density(plan,family,bpm) or 0.)) for length,family in controls
            if 2<=length<=cap and float(_density(plan,family,bpm) or 0.)>0]


def _groups(notes, span):
    """Maximal rapid groups within one bar; do not manufacture groups by slicing streams."""
    run = []
    for i, code in enumerate(notes):
        if code in SPECIAL_CODES:
            if len(run) >= 2:
                yield run
            run = []
            continue
        if code not in HIT_CODES:
            continue
        if run and span * Fraction(i-run[-1], len(notes)) > MAX_BURST_GAP:
            if len(run) >= 2:
                yield run
            run = []
        run.append(i)
    if len(run) >= 2:
        yield run


def normalize_source_patterns(measures,plans,course,baseline,enabled_bars,protected_bars=(),
                              *, boundary_times=(), locked_colors=None):
    """Apply the selected family and color rules to final developed source groups.

    Existing attack positions are only retained or removed; this pass never
    inserts hits, resamples a grid, or changes measure geometry.
    """
    if not (len(measures)==len(plans)==len(baseline)):
        raise ValueError("Source pattern normalization requires matching measures, plans, and baseline.")
    enabled=set(enabled_bars)
    protected=set(protected_bars)
    grid_before=[(m.start_sec,m.end_sec,m.numerator,m.denominator,len(m.notes)) for m in measures]
    source_positions=[]
    for original in baseline:
        notes=original.notes if hasattr(original,"notes") else original
        source_positions.append({Fraction(j,len(notes)) for j,n in enumerate(notes) if n in HIT_CODES})
    report={"status":"active","bars":0,"groups_seen":0,"groups_adjusted":0,
            "source_hits_removed":0,"generated_hits_removed":0,
            "source_hits_recolored":0,"generated_hits_recolored":0,
            "removed_groups_by_family":{},"grid_changes":0}
    report["boundary_anchors_preserved"]=0
    report["anchor_limit_exceptions"]=0
    report["roll_bars_processed"]=0
    report["locked_color_bars_processed"]=0
    active_roll=False
    locked_colors=locked_colors or {}
    for bar,(measure,plan) in enumerate(zip(measures,plans)):
        # Track even skipped bars so a roll crossing a barline remains intact.
        group_notes=list(measure.notes)
        roll_bar=active_roll
        for index,code in enumerate(group_notes):
            if code in (5,6,7,9):
                active_roll=True
                roll_bar=True
            elif code==8:
                active_roll=False
                roll_bar=True
            elif active_roll:
                group_notes[index]=5
        if (bar not in enabled or bar in protected or not measure.notes
                or measure.free_timing or plan.free_timing or plan.is_blast_zone
                or plan.low_energy_guitar):
            continue
        groups=list(_groups(group_notes,Fraction(4*measure.numerator,measure.denominator)))
        if not groups:
            continue
        report["bars"]+=1
        duration=measure.end_sec-measure.start_sec
        if roll_bar:
            report["roll_bars_processed"]+=1
        fixed_colors={j for j in range(len(group_notes))
                      if Fraction(j,len(group_notes)) in locked_colors.get(bar,())}
        if fixed_colors:
            report["locked_color_bars_processed"]+=1
        boundary_anchors=set()
        attacks=[j for j,n in enumerate(group_notes) if n in HIT_CODES]
        if attacks and duration>0:
            for t in boundary_times:
                if measure.start_sec<t<measure.end_sec:
                    boundary_anchors.add(min(attacks,key=lambda j:abs(
                        measure.start_sec+j*duration/len(group_notes)-t)))
                    if 0 in attacks:
                        boundary_anchors.add(0)
        bpm=max(measure.bpm,float(Fraction(4*measure.numerator,measure.denominator))*60/duration) if duration>0 else measure.bpm
        allowed={length for length,_ in eligible_shapes(plan,course,bpm)}
        for indices in groups:
            report["groups_seen"]+=1
            family=_family(len(indices))
            selected=indices
            required=boundary_anchors.intersection(indices)
            report["boundary_anchors_preserved"]+=len(required)
            if len(indices) not in allowed:
                target=max((length for length in allowed if length<len(indices)),default=0)
                if required:
                    # Retain exact section anchors even if all burst types are off.
                    # More mandatory anchors than allowed is an explicit exception.
                    if len(required)>max(1,target):
                        report["anchor_limit_exceptions"]+=1
                    target=max(target,len(required))
                if target:
                    span=Fraction(4*measure.numerator,measure.denominator)
                    def score(start):
                        window=indices[start:start+target]
                        return (
                            len(required.intersection(window)),
                            sum(Fraction(j,len(measure.notes)) in source_positions[bar] for j in window),
                            sum(measure.notes[j] in (3,4) for j in window),
                            sum((span*Fraction(j,len(measure.notes))).denominator==1 for j in window),
                            int(indices[0] in window),
                            -window[0],
                        )
                    start=max(range(len(indices)-target+1),key=score)
                    selected=indices[start:start+target]
                    if not required.issubset(selected):
                        # A section anchor may lie outside the best contiguous
                        # pocket. Keep it without exceeding the requested length.
                        selected=sorted(required | set(
                            [j for j in selected if j not in required][:target-len(required)]))
                else:
                    selected=[]
                removed=set(indices)-set(selected)
                for index in removed:
                    if Fraction(index,len(measure.notes)) in source_positions[bar]:
                        report["source_hits_removed"]+=1
                    else:
                        report["generated_hits_removed"]+=1
                    measure.notes[index]=0
                report["groups_adjusted"]+=1
                removed_groups=report["removed_groups_by_family"]
                removed_groups[family]=removed_groups.get(family,0)+1
            if not selected:
                continue
            original="".join("D" if measure.notes[j] in (1,3) else "K" for j in selected)
            complexity=float(getattr(plan,"groove_triple_complexity",0.) or 0.)
            balance=float(getattr(plan,"groove_don_kat_balance",.35))
            intervals=[(b-a)*duration/len(measure.notes) for a,b in zip(selected,selected[1:])]
            pattern=choose_pattern(original,[j==selected[0] or j in fixed_colors for j in selected],complexity,balance,intervals,
                variation_key=bar*257+selected[0],color_variation=float(getattr(plan,"color_variation",0.) or 0.),
                course=course)
            for index,color in zip(selected,pattern):
                old=measure.notes[index]
                new=(3 if color=="D" else 4) if old in (3,4) else (1 if color=="D" else 2)
                if old!=new:
                    if Fraction(index,len(measure.notes)) in source_positions[bar]:
                        report["source_hits_recolored"]+=1
                    else:
                        report["generated_hits_recolored"]+=1
                    measure.notes[index]=new
    report["grid_changes"]=sum(
        before!=(measure.start_sec,measure.end_sec,measure.numerator,
                 measure.denominator,len(measure.notes))
        for before,measure in zip(grid_before,measures))
    return report


def apply_source_patterns(measures, plans, candidates, protected_bars=(), *, unified=False):
    """Apply selected pattern families only to matching, unprotected source bars.

    Densities select a fraction of eligible *groups*, not hit counts. This
    revoice pass only changes colors; source-Develop family enforcement runs
    separately after automatic arrangement passes. Section stream settings
    inherit the course-level value in this first implementation.
    """
    protected = set(protected_bars)
    proposals = defaultdict(list)
    special_active = False
    for i, (measure, plan) in enumerate(zip(measures, plans)):
        notes = measure.notes
        special_bar = special_active or any(code in SPECIAL_CODES for code in notes)
        for code in notes:
            if code in (5,6,7,9):
                special_active = True
            elif code == 8:
                special_active = False
        if (
            plan.groove_triple_style != STYLE or i in protected or special_bar
            or plan.free_timing or measure.free_timing or plan.is_blast_zone or plan.low_energy_guitar
            or not notes or measure.end_sec <= measure.start_sec
        ):
            continue
        span = Fraction(4 * measure.numerator, measure.denominator)
        duration = measure.end_sec - measure.start_sec
        bpm = max(measure.bpm, float(span) * 60 / duration)
        if bpm > plan.groove_triple_max_bpm:
            continue
        for indices in _groups(notes, span):
            family = _family(len(indices))
            density = _density(plan, family, bpm)
            if density <= 0:
                continue
            original = "".join("D" if notes[j] in (1,3) else "K" for j in indices)
            fixed = []
            for j in indices:
                candidate = candidates.get((i,j))
                # Preserve downbeats/beat accents, actual kick/snare/tom/crash,
                # big notes, and any nonmatching or missing source identity.
                fixed.append(
                    j == indices[0] or notes[j] in (3,4)
                    or (span * Fraction(j,len(notes))).denominator == 1
                    or candidate is None or candidate.source not in FLEXIBLE_SOURCES
                    or int(candidate.note_type) != notes[j]
                )
            intervals = [(b-a)*duration/len(notes) for a,b in zip(indices,indices[1:])]
            pattern = choose_pattern(original, fixed, plan.groove_triple_complexity,
                                     plan.groove_don_kat_balance, intervals,
                                     color_variation=plan.color_variation if unified else None,
                                     course=plan.difficulty if unified else None,
                                     variation_key=i*257+indices[0] if unified else None)
            if pattern == original:
                continue
            # Prefer fills toward the end of measures; rank deterministically,
            # while preserving course/section-specific slider intensities.
            changes = sum(a != b for a,b in zip(original,pattern))
            rank = (indices[-1]/len(notes), changes, -i, -indices[0])
            proposals[(family, density)].append((rank, i, indices, pattern))
    if not proposals:
        return measures
    out = [m.model_copy(deep=True) for m in measures]
    for (_, density), items in proposals.items():
        count = min(len(items), int(len(items)*density + 0.5))
        for _, i, indices, pattern in sorted(items, reverse=True)[:count]:
            for j, color in zip(indices, pattern):
                # Big codes are fixed and must not be demoted, even at 100%.
                if out[i].notes[j] in (1,2):
                    out[i].notes[j] = 1 if color == "D" else 2
    return out
