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


def choose_pattern(original, fixed, complexity, balance, intervals, *, variation_key=None):
    """Score fitting templates, preserving hard anchors and fast-switch limits.

    Balance is a soft preference, not a target ratio. No synthetic colors on
    fixed positions. Do not increase the count of fast (<90ms) color switches.
    """
    if len(original) < 2 or all(fixed):
        return original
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


def _groups(notes, span):
    """Maximal rapid groups within one bar; do not manufacture groups by slicing streams."""
    run = []
    for i, code in enumerate(notes):
        if code not in HIT_CODES:
            continue
        if run and span * Fraction(i-run[-1], len(notes)) > MAX_BURST_GAP:
            if len(run) >= 2:
                yield run
            run = []
        run.append(i)
    if len(run) >= 2:
        yield run


def apply_source_patterns(measures, plans, candidates, protected_bars=()):
    """Apply selected pattern families only to matching, unprotected source bars.

    Densities select a fraction of eligible *groups*, not hit counts. Newly
    added stream density is independent of quad density. Existing dense hits
    are never removed when the slider is zero. Section stream settings inherit
    the course-level value in this first implementation.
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
                                     plan.groove_don_kat_balance, intervals)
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
