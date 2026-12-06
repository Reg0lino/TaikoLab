"""Post-ergonomics downbeat-anchored groove triples & decoupled double phrases."""

from __future__ import annotations

from taikolab.arranger.mapper_drums import PlacedCandidate
from taikolab.arranger.section_builder import MeasurePlan
from taikolab.schemas import ChartMeasure, DifficultyLevel, TaikoNote

_DON = TaikoNote.DON.value
_KAT = TaikoNote.KAT.value
_BIG_DON = TaikoNote.BIG_DON.value
_BIG_KAT = TaikoNote.BIG_KAT.value
_HIT_CODES = frozenset({_DON, _KAT, _BIG_DON, _BIG_KAT})
_ROLL_CODES = frozenset({
    TaikoNote.DRUMROLL.value,
    TaikoNote.BIG_DRUMROLL.value,
    TaikoNote.BALLOON.value,
    TaikoNote.END.value,
    TaikoNote.KUSUDAMA.value,
})


def _max_bpm_for(difficulty: DifficultyLevel, configured_max_bpm: float) -> float:
    if difficulty == "normal":
        return max(120.0, configured_max_bpm - 15.0)
    return configured_max_bpm


def _bar_allows_triples(plan: MeasurePlan) -> bool:
    if plan.free_timing:
        return False
    if plan.groove_triple_density is not None:
        return plan.groove_triple_density > 0.0
    return (plan.max_groove_triples or 0) > 0


def _find_pockets(
    notes: list[int],
    next_bar_notes: list[int] | None,
    step_unit: int,
) -> list[tuple[str, int]]:
    """Find downbeat/8th-snapped 16-step pockets, including mid-bar Beat-2 Kat -> Don surf pockets."""
    def idx(slot16: int) -> int:
        return slot16 * step_unit

    def is_hit(slot16: int) -> bool:
        return 0 <= slot16 < 16 and notes[idx(slot16)] in _HIT_CODES

    def is_kat(slot16: int) -> bool:
        return 0 <= slot16 < 16 and notes[idx(slot16)] in (_KAT, _BIG_KAT)

    def is_don(slot16: int) -> bool:
        return 0 <= slot16 < 16 and notes[idx(slot16)] in (_DON, _BIG_DON)

    def is_big(slot16: int) -> bool:
        return 0 <= slot16 < 16 and notes[idx(slot16)] in (_BIG_DON, _BIG_KAT)

    def is_empty(slot16: int) -> bool:
        if slot16 < 0:
            return True
        if slot16 >= 16:
            if next_bar_notes is None:
                return True
            nxt_idx = (slot16 - 16) * step_unit
            return nxt_idx >= len(next_bar_notes) or next_bar_notes[nxt_idx] == 0
        s0 = idx(slot16)
        return all(notes[s0 + k] == 0 for k in range(step_unit))

    pockets: list[tuple[str, int]] = []
    # Restrict start slots strictly to main 8th/quarter/half/whole subdivisions (0, 2, 4, 6, 8, 10)
    for s in range(0, 12, 2):
        # A) Paired 8th pocket: hit(s), empty(s+1), hit(s+2), empty(s+3), hit(s+4) -> ddd_k
        if (
            is_empty(s - 1)
            and is_hit(s)
            and is_empty(s + 1)
            and is_hit(s + 2)
            and not is_big(s + 2)
            and is_empty(s + 3)
            and is_hit(s + 4)
        ):
            pockets.append(("paired_fwd", s))

        # B) Open forward triple from downbeat/8th anchor s (ddd__k...)
        if (
            is_empty(s - 1)
            and is_hit(s)
            and is_empty(s + 1)
            and is_empty(s + 2)
            and is_empty(s + 3)
            and ((is_hit(s + 4) and is_empty(s + 5)) or (is_empty(s + 4) and is_empty(s + 5)))
        ):
            pockets.append(("open_fwd", s))

        # C) Mid-tempo punk / surf pocket: Beat 2/upbeat Kat(s) -> _(s+1) -> ddd(s+2, s+3, s+4) -> _(s+5)
        #    Allows s+2 to be empty OR an existing non-big Don (e.g. d___k_d_d_d_k -> d__k_ddd_d_d_k__)
        if (
            s in (4, 6)
            and is_empty(s - 1)
            and is_kat(s)
            and is_empty(s + 1)
            and (is_empty(s + 2) or (is_don(s + 2) and not is_big(s + 2)))
            and is_empty(s + 3)
            and (is_empty(s + 4) or (is_don(s + 4) and not is_big(s + 4)))
            and is_empty(s + 5)
        ):
            pockets.append(("surf_mid_don", s))

        # D) Open reverse triple: anchor at even s, triple starts on even s+2 -> d_kkk / k_ddd
        if (
            is_empty(s - 1)
            and is_hit(s)
            and is_empty(s + 1)
            and is_empty(s + 2)
            and is_empty(s + 3)
            and not is_big(s + 4)
            and is_empty(s + 5)
            and (is_hit(s + 4) or is_empty(s + 6))
        ):
            pockets.append(("open_rev", s))

    return pockets


def _is_eligible_bar(
    measure: ChartMeasure,
    next_measure: ChartMeasure | None,
    plan: MeasurePlan,
    difficulty: DifficultyLevel,
    *,
    universal_mode: bool = False,
) -> bool:
    if measure.numerator != 4 or measure.denominator != 4:
        return False
    grid = len(measure.notes)
    if grid not in (16, 32):
        return False
    if plan.free_timing or plan.low_energy_guitar or plan.is_blast_zone:
        return False
    if any(n in _ROLL_CODES for n in measure.notes):
        return False
    if measure.bpm > _max_bpm_for(difficulty, plan.groove_triple_max_bpm):
        return False

    is_halftime_32 = (grid == 32 and measure.bpm < 135.0)
    step_unit = 1 if is_halftime_32 else (grid // 16)
    max_hits = max(4, min(10, plan.groove_triple_max_hits))

    if universal_mode:
        active_slots = [idx for idx, n in enumerate(measure.notes) if n in _HIT_CODES]
        return len(active_slots) >= 2

    if is_halftime_32:
        h1 = [n for n in measure.notes[:16] if n in _HIT_CODES]
        h2 = [n for n in measure.notes[16:] if n in _HIT_CODES]
        if not ((3 <= len(h1) <= max_hits) or (3 <= len(h2) <= max_hits)):
            return False
        dur = max(0.1, measure.end_sec - measure.start_sec)
        total_hits = len(h1) + len(h2)
        nps_cap = 7.5 if max_hits <= 6 else (7.5 + (max_hits - 6) * 1.1)
        if (total_hits / dur) >= nps_cap:
            return False
        return bool(
            _find_pockets(measure.notes[:16], measure.notes[16:], 1)
            or _find_pockets(measure.notes[16:], next_measure.notes[:16] if next_measure else None, 1)
        )

    active_slots = [idx for idx, n in enumerate(measure.notes) if n in _HIT_CODES]
    if not (3 <= len(active_slots) <= max_hits):
        return False
    dur = max(0.1, measure.end_sec - measure.start_sec)
    nps_cap = 6.5 if max_hits <= 6 else (6.5 + (max_hits - 6) * 1.1)
    if (len(active_slots) / dur) >= nps_cap:
        return False

    if max_hits <= 6:
        for i in range(len(active_slots) - 1):
            if (active_slots[i + 1] - active_slots[i]) <= step_unit:
                return False

    next_notes = next_measure.notes if next_measure else None
    return bool(_find_pockets(measure.notes, next_notes, step_unit))


def _drum_rhythm_signature(
    drum_candidates: dict[tuple[int, int], PlacedCandidate],
    measure_idx: int,
    grid_size: int,
) -> tuple[tuple[int, int], ...]:
    step_unit = max(1, grid_size // 16)
    norm_color = {_DON: _DON, _BIG_DON: _DON, _KAT: _KAT, _BIG_KAT: _KAT}
    return tuple(
        sorted(
            (s_idx // step_unit, norm_color[cand.note_type])
            for (m_i, s_idx), cand in drum_candidates.items()
            if m_i == measure_idx and cand.source.startswith("drum:") and cand.note_type in _HIT_CODES
        )
    )


def _measure_note_signature(measure: ChartMeasure) -> tuple[tuple[int, int], ...]:
    step_unit = max(1, len(measure.notes) // 16)
    norm_color = {_DON: _DON, _BIG_DON: _DON, _KAT: _KAT, _BIG_KAT: _KAT}
    return tuple(
        (idx // step_unit, norm_color[val])
        for idx, val in enumerate(measure.notes)
        if val in _HIT_CODES
    )


def _sigs_match_groove(
    sig_a: tuple[tuple[int, int], ...],
    sig_b: tuple[tuple[int, int], ...],
    is_halftime: bool,
) -> bool:
    if sig_a == sig_b:
        return True
    if not is_halftime or not sig_a or not sig_b:
        return False
    a1 = tuple((s, c) for s, c in sig_a if s < 8)
    a2 = tuple((s - 8, c) for s, c in sig_a if s >= 8)
    b1 = tuple((s, c) for s, c in sig_b if s < 8)
    b2 = tuple((s - 8, c) for s, c in sig_b if s >= 8)
    return (len(a1) >= 3 and a1 in (b1, b2)) or (len(a2) >= 3 and a2 in (b1, b2))


def _select_weighted_bars(
    candidates: list[tuple[int, bool]],
    total_bars: int,
    cap: int,
    ramp: float,
) -> list[int]:
    if cap <= 0 or not candidates:
        return []
    if len(candidates) <= cap:
        return [m for m, _ in candidates]
    if cap == 1:
        prim = [m for m, is_p in candidates if is_p] or [m for m, _ in candidates]
        frac = 0.5 + 0.38 * ramp
        return [prim[min(len(prim) - 1, round((len(prim) - 1) * frac))]]

    denom = max(1, total_bars - 1)
    weights = [
        ((1.0 - ramp) + ramp * (0.12 + 1.88 * ((m_idx / denom) ** 1.6))) * (2.2 if is_p else 1.0)
        for m_idx, is_p in candidates
    ]
    total_w = sum(weights)
    if total_w <= 0.0:
        return [m for m, _ in candidates[:cap]]

    cum_w: list[float] = []
    acc = 0.0
    for w in weights:
        acc += w
        cum_w.append(acc)

    selected_indices: list[int] = []
    used: set[int] = set()
    for k in range(cap):
        target_w = ((k + 0.5) / cap) * total_w
        best_i = min(
            (i for i in range(len(candidates)) if i not in used),
            key=lambda i: abs(cum_w[i] - target_w),
        )
        used.add(best_i)
        selected_indices.append(best_i)

    selected_indices.sort()
    return [candidates[i][0] for i in selected_indices]


def _collect_repeat_candidates(
    eligible: list[bool],
    sigs: list[tuple[tuple[int, int], ...]],
    halftime_flags: list[bool] | None = None,
    min_run_len: int = 3,
) -> list[tuple[int, bool]]:
    """Return sorted (measure_idx, is_primary_alternating_bar) across repeating runs."""
    n = len(eligible)
    in_repeat = [False] * n
    for i in range(n):
        if not eligible[i] or not sigs[i]:
            continue
        is_ht = bool(halftime_flags and halftime_flags[i])
        for j in range(max(0, i - 4), min(n, i + 5)):
            if j != i and _sigs_match_groove(sigs[i], sigs[j], is_ht):
                in_repeat[i] = True
                break

    runs: list[list[int]] = []
    cur: list[int] = []
    for i in range(n):
        if in_repeat[i]:
            cur.append(i)
        else:
            if len(cur) >= min_run_len:
                runs.append(cur)
            cur = []
    if len(cur) >= min_run_len:
        runs.append(cur)

    candidates: list[tuple[int, bool]] = []
    for run_idx, run in enumerate(runs):
        prefer_odd = (run_idx % 2 == 0)
        for pos, m_idx in enumerate(run):
            if m_idx == 0:
                continue
            is_primary = ((pos % 2 == 1) == prefer_odd)
            candidates.append((m_idx, is_primary))
    return candidates


def _select_target_bars(
    eligible: list[bool],
    sigs: list[tuple[tuple[int, int], ...]],
    cap: int | None = None,
    ramp: float = 0.50,
    density: float | None = None,
) -> list[int]:
    """Pick repeating groove bars using density (0..1) or explicit cap, weighted by ending ramp."""
    candidates = _collect_repeat_candidates(eligible, sigs)
    if not candidates:
        return []
    if density is not None:
        if density <= 0.0:
            return []
        target_cap = len(candidates) if density >= 0.999 else max(1, round(len(candidates) * density))
    else:
        target_cap = cap or 0
    if target_cap <= 0:
        return []
    return _select_weighted_bars(candidates, len(eligible), target_cap, ramp)


def _pattern_pools(complexity: float) -> tuple[list[tuple[int, int, int, int | None]], list[tuple[int, int, int]]]:
    """Don-heavy pocket pattern pools with controlled Kat contrast."""
    low_fwd = [
        (_DON, _DON, _DON, None),
        (_DON, _DON, _DON, None),
        (_DON, _DON, _DON, None),
        (_KAT, _KAT, _KAT, None),
    ]
    med_fwd = low_fwd + [
        (_DON, _DON, _KAT, _DON),
        (_DON, _DON, _DON, _KAT),
        (_DON, _KAT, _DON, None),
        (_KAT, _KAT, _DON, _KAT),
        (_KAT, _KAT, _KAT, _DON),
    ]
    high_fwd = med_fwd + [
        (_DON, _KAT, _DON, _KAT),
        (_DON, _DON, _KAT, _KAT),
        (_KAT, _DON, _KAT, _DON),
    ]

    low_rev = [(_DON, _DON, _DON), (_DON, _DON, _DON), (_KAT, _KAT, _KAT)]
    med_rev = low_rev + [
        (_DON, _DON, _KAT),
        (_DON, _KAT, _DON),
        (_KAT, _KAT, _DON),
    ]
    high_rev = med_rev + [(_DON, _KAT, _KAT), (_KAT, _DON, _KAT)]

    if complexity <= 0.30:
        return low_fwd, low_rev
    if complexity <= 0.68:
        return med_fwd, med_rev
    return high_fwd, high_rev


def _pure_triple_cells(complexity: float = 0.5) -> tuple[list[list[int]], list[list[int]]]:
    """8-slot Beat-1/Beat-3 pure triple building blocks (0 doubles, starts on hit, ends on 0, max 1 rest)."""
    kat_lead = [
        [_KAT, _KAT, _KAT, 0, _KAT, 0, _KAT, 0],  # kkk_k_k_
        [_KAT, _KAT, _KAT, 0, _DON, 0, _KAT, 0],  # kkk_d_k_
        [_KAT, 0, _DON, _DON, _DON, 0, _DON, 0],  # k_ddd_d_ (surf/punk Don pickup off Kat!)
        [_KAT, 0, _DON, _DON, _DON, 0, _KAT, 0],  # k_ddd_k_
        [_KAT, 0, _KAT, _KAT, _KAT, 0, _KAT, 0],  # k_kkk_k_
        [_KAT, _KAT, _KAT, 0, _KAT, 0, _DON, 0],  # kkk_k_d_
    ]
    don_lead = [
        [_DON, _DON, _DON, 0, _DON, 0, _DON, 0],  # ddd_d_d_
        [_DON, _DON, _DON, 0, _KAT, 0, _DON, 0],  # ddd_k_d_
        [_DON, _DON, _DON, 0, _DON, 0, _KAT, 0],  # ddd_d_k_
        [_DON, 0, _DON, _DON, _DON, 0, _DON, 0],  # d_ddd_d_
        [_DON, 0, _DON, _DON, _DON, 0, _KAT, 0],  # d_ddd_k_
        [_DON, 0, _KAT, _KAT, _KAT, 0, _DON, 0],  # d_kkk_d_
    ]
    if complexity >= 0.55:
        kat_lead.extend([
            [_KAT, _DON, _KAT, 0, _DON, 0, _KAT, 0],  # kdk_d_k_
            [_KAT, 0, _DON, _KAT, _DON, 0, _KAT, 0],  # k_dkd_k_
            [_KAT, _DON, _DON, 0, _KAT, _DON, _KAT, 0],  # kdd_kdk_
        ])
        don_lead.extend([
            [_DON, _KAT, _DON, 0, _KAT, 0, _DON, 0],  # dkd_k_d_
            [_DON, 0, _KAT, _DON, _KAT, 0, _DON, 0],  # d_kdk_d_
            [_DON, _KAT, _KAT, 0, _DON, _KAT, _DON, 0],  # dkk_dkd_
        ])
    return kat_lead, don_lead


def _hard_phrase_patterns(complexity: float = 0.35) -> list[tuple[list[int], list[int]]]:
    """Pure triple + single full-measure patterns: 0 doubles, Beat 1 & Beat 3 anchored, favoring Don triples."""
    k_cells, d_cells = _pure_triple_cells(complexity)
    # Keep first pattern starting with [_KAT, _KAT, _KAT] for consistent call-response entry
    pairs: list[tuple[list[int], list[int]]] = [
        (
            [_KAT, _KAT, _KAT, 0, _KAT, 0, _KAT, _KAT, _KAT, 0, _KAT, 0, _KAT, _KAT, _KAT, 0],
            [_DON, _DON, _DON, 0, _DON, 0, _DON, _DON, _DON, 0, _DON, 0, _DON, _DON, _DON, 0],
        ),
        (
            [_DON, _DON, _DON, 0, _KAT, 0, _DON, 0, _DON, 0, _DON, 0, _KAT, 0, _DON, 0],
            [_DON, 0, _KAT, 0, _DON, _DON, _DON, 0, _DON, 0, _DON, 0, _KAT, 0, _DON, 0],
        ),
        (
            [_DON, _DON, _DON, 0, _DON, 0, _DON, _DON, _DON, 0, _DON, 0, _DON, _DON, _DON, 0],
            [_KAT, _KAT, _KAT, 0, _DON, 0, _KAT, _KAT, _KAT, 0, _DON, 0, _KAT, _KAT, _KAT, 0],
        ),
    ]
    for idx in range(len(d_cells)):
        dc1 = d_cells[idx]
        dc2 = d_cells[(idx + 1) % len(d_cells)]
        kc1 = k_cells[idx % len(k_cells)]
        kc2 = k_cells[(idx + 2) % len(k_cells)]
        # Lead heavily with Don-anchored blocks
        pairs.append((dc1 + dc2, dc2 + kc1))
        pairs.append((dc1 + kc1, kc2 + dc2))
        if complexity >= 0.45:
            pairs.append((kc1 + dc2, dc1 + kc2))
            pairs.append((kc1 + kc2, dc1 + dc2))
    return pairs


def _oni_pure_triple_patterns(complexity: float = 0.75) -> list[tuple[list[int], list[int]]]:
    """Oni pure triple patterns (0 doubles, Beat 1 & Beat 3 anchored, Don-forward combinatorial sticking)."""
    k_cells, d_cells = _pure_triple_cells(max(0.55, complexity))
    pairs: list[tuple[list[int], list[int]]] = [
        (
            [_DON, _DON, _DON, 0, _KAT, 0, _DON, _DON, _DON, 0, _KAT, 0, _DON, _KAT, _DON, 0],
            [_KAT, _KAT, _KAT, 0, _DON, 0, _KAT, _KAT, _KAT, 0, _DON, 0, _KAT, _DON, _KAT, 0],
        ),
        (
            [_DON, 0, _KAT, 0, _DON, _DON, _DON, 0, _DON, 0, _KAT, 0, _DON, _DON, _DON, 0],
            [_DON, _DON, _DON, 0, _KAT, 0, _DON, 0, _KAT, 0, _DON, _DON, _DON, 0, _KAT, 0],
        ),
    ]
    for idx in range(len(d_cells)):
        dc1 = d_cells[idx]
        dc2 = d_cells[(idx + 2) % len(d_cells)]
        kc1 = k_cells[idx % len(k_cells)]
        kc2 = k_cells[(idx + 3) % len(k_cells)]
        pairs.append((dc1 + kc2, dc2 + kc1))
        pairs.append((kc1 + dc1, dc2 + kc2))
    return pairs


def _oni_phrase_patterns(complexity: float = 0.75) -> list[tuple[list[int], list[int]]]:
    """Oni triple + double full-measure patterns: Beat 1 & Beat 3 anchored, max 1 rest."""
    k_cells, d_cells = _pure_triple_cells(complexity)
    dbl_tags = _short_double_turnarounds(max(0.5, complexity))
    pairs: list[tuple[list[int], list[int]]] = [
        (
            [_DON, _DON, _DON, 0, _DON, 0, _DON, _DON, _DON, 0, _DON, 0, _DON, _DON, _DON, 0],
            [_KAT, _KAT, _KAT, 0, _DON, _DON, _DON, 0, _DON, _DON, 0, _KAT, _KAT, 0, _DON, 0],
        ),
        (
            [_DON, _DON, _DON, 0, _KAT, 0, _DON, _DON, _DON, 0, _KAT, 0, _DON, _DON, _DON, 0],
            [_DON, 0, _KAT, 0, _DON, _DON, _DON, 0, _DON, _DON, 0, _KAT, _KAT, 0, _DON, 0],
        ),
    ]
    for idx in range(len(dbl_tags)):
        dt1 = dbl_tags[idx]
        dt2 = dbl_tags[(idx + 2) % len(dbl_tags)]
        kc = k_cells[idx % len(k_cells)]
        dc = d_cells[(idx + 1) % len(d_cells)]
        pairs.append((dc + kc, dc + dt1))
        pairs.append((dc + dt1, kc + dt2))
        pairs.append((kc + dc, dt1 + dt2))
    return pairs


def _short_triple_turnarounds(complexity: float = 0.5) -> list[list[int]]:
    """Half-bar (8-slot, Beat 3..4) pure triple turnarounds starting on Beat 3, Don-weighted."""
    k_cells, d_cells = _pure_triple_cells(complexity)
    out: list[list[int]] = []
    for idx, d in enumerate(d_cells):
        out.append(d)
        if idx % 2 == 0:
            out.append(k_cells[idx % len(k_cells)])
    return out


def _short_double_turnarounds(complexity: float) -> list[list[int]]:
    """Half-bar (8-slot, Beat 3..4) double tags starting strictly on Beat 3 (zero triples)."""
    base = [
        [_KAT, _KAT, 0, _KAT, _KAT, 0, _KAT, 0],  # kk_kk_k_
        [_DON, _DON, 0, _DON, _DON, 0, _DON, 0],  # dd_dd_d_
    ]
    if complexity >= 0.25:
        base.extend([
            [_DON, _DON, 0, _KAT, _KAT, 0, _DON, 0],  # dd_kk_d_
            [_KAT, _KAT, 0, _DON, _DON, 0, _KAT, 0],  # kk_dd_k_
        ])
    if complexity >= 0.55:
        base.extend([
            [_DON, 0, _KAT, _KAT, 0, _DON, _DON, 0],  # d_kk_dd_
            [_KAT, 0, _DON, _DON, 0, _KAT, _KAT, 0],  # k_dd_kk_
            [_DON, _DON, 0, _DON, 0, _KAT, _KAT, 0],  # dd_d_kk_
            [_KAT, _KAT, 0, _KAT, 0, _DON, _DON, 0],  # kk_k_dd_
        ])
    return base


def _apply_full_measure_phrase(
    measure_notes: list[int],
    pattern16: list[int],
    step_unit: int,
) -> None:
    grid = len(measure_notes)
    for idx16, code in enumerate(pattern16):
        target_s = idx16 * step_unit
        if target_s < grid:
            measure_notes[target_s] = code
            for k in range(1, step_unit):
                measure_notes[target_s + k] = 0


def _apply_half_measure_turnaround(
    measure_notes: list[int],
    pattern8: list[int],
    step_unit: int,
) -> None:
    """Replace Beat 3..4 (slots 8..15) with an 8-slot Beat-3-anchored turnaround."""
    grid = len(measure_notes)
    for offset8, code in enumerate(pattern8):
        target_s = (8 + offset8) * step_unit
        if target_s < grid:
            measure_notes[target_s] = code
            for k in range(1, step_unit):
                measure_notes[target_s + k] = 0


def _is_phrase_groove_bar(measure: ChartMeasure, plan: MeasurePlan) -> bool:
    """Identify eligible bars for phrase replacement according to plan.groove_triple_style."""
    if measure.numerator != 4 or measure.denominator != 4:
        return False
    grid = len(measure.notes)
    if grid not in (16, 32):
        return False
    if plan.free_timing or plan.low_energy_guitar or plan.is_blast_zone:
        return False
    if any(n in _ROLL_CODES for n in measure.notes):
        return False
    if measure.bpm > _max_bpm_for(plan.difficulty, plan.groove_triple_max_bpm):
        return False

    active_slots = [idx for idx, n in enumerate(measure.notes) if n in _HIT_CODES]
    style = plan.groove_triple_style
    if style == "universal":
        return len(active_slots) >= 2
    if style == "hybrid":
        return (len(active_slots) >= 6 and measure.bpm >= 145.0) or (len(active_slots) >= 4 and measure.bpm >= 110.0)
    # full_phrases strict gate
    return len(active_slots) >= 6 and measure.bpm >= 145.0


def _select_weighted_pocket(
    pockets: list[tuple[str, int]],
    notes: list[int],
    step_unit: int,
    variant_seed: int,
    complexity: float,
) -> tuple[str, int]:
    """Weight pockets to strongly favor triple Dons (ddd__k__ and d__k_ddd_d_d_k__) over upbeat kkk."""
    weighted: list[tuple[str, int]] = []
    for kind, s in pockets:
        anchor = notes[s * step_unit] if 0 <= s * step_unit < len(notes) else 0
        is_don_anchor = anchor in (_DON, _BIG_DON)
        is_kat_anchor = anchor in (_KAT, _BIG_KAT)

        if kind == "surf_mid_don":
            # Mid-bar punk/surf pocket: d__k_ddd_d_d_k__
            w = 5
        elif kind in ("open_fwd", "paired_fwd"):
            if is_don_anchor:
                # Beat 1 / Beat 3 Don triple: ddd__k__d_d__k__
                w = 5 if s in (0, 8) else 3
            else:
                # Forward Kat triple (kkk): keep rare unless complexity is high
                w = 1 if (s != 4 or complexity >= 0.45) else 0
        elif kind == "open_rev":
            if is_kat_anchor:
                # Reverse from Kat -> triple Don (k_ddd)
                w = 3
            else:
                # Reverse from Don (e.g. s=0 -> d__kkk__d_d__k__): occasional contrast only
                w = 1
        else:
            w = 1

        for _ in range(w):
            weighted.append((kind, s))

    pool = weighted or pockets
    return pool[variant_seed % len(pool)]


def _try_apply_pocket(
    notes: list[int],
    next_bar_notes: list[int] | None,
    step_unit: int,
    complexity: float,
    variant_seed: int,
    difficulty: DifficultyLevel,
) -> bool:
    pockets = _find_pockets(notes, next_bar_notes, step_unit)
    if not pockets:
        return False

    fwd_pool, rev_pool = _pattern_pools(complexity)

    def idx(slot16: int) -> int:
        return slot16 * step_unit

    def is_big(slot16: int) -> bool:
        return notes[idx(slot16)] in (_BIG_DON, _BIG_KAT)

    clean_pockets = [p for p in pockets if not is_big(p[1]) and not is_big(p[1] + 4)]
    active_pockets = clean_pockets or pockets
    kind, s = _select_weighted_pocket(active_pockets, notes, step_unit, variant_seed, complexity)

    def _demote_big(slot16: int) -> None:
        val = notes[idx(slot16)]
        if val == _BIG_DON:
            notes[idx(slot16)] = _DON
        elif val == _BIG_KAT:
            notes[idx(slot16)] = _KAT

    def apply_pocket(p_kind: str, p_start: int, seed: int) -> bool:
        anchor_note = notes[idx(p_start)]
        base_color = _KAT if anchor_note in (_KAT, _BIG_KAT) else _DON

        if p_kind == "surf_mid_don":
            # Keep Beat 2/mid anchor as Kat, place triple Don (with slight punk/surf variations) at s+2..s+4
            _demote_big(p_start)
            notes[idx(p_start)] = _KAT
            notes[idx(p_start + 1)] = 0
            surf_variants = [
                (_DON, _DON, _DON),
                (_DON, _DON, _DON),
                (_DON, _DON, _DON),
            ]
            if complexity >= 0.35:
                surf_variants.append((_DON, _DON, _KAT))
            if complexity >= 0.60:
                surf_variants.append((_DON, _KAT, _DON))
            t0, t1, t2 = surf_variants[seed % len(surf_variants)]
            notes[idx(p_start + 2)] = t0
            notes[idx(p_start + 3)] = t1
            notes[idx(p_start + 4)] = t2
            if p_start + 5 < 16:
                notes[idx(p_start + 5)] = 0
            # Optional Beat-4 trailing Don pickup on sparse tails for mid-tempo surf drive
            if complexity >= 0.30 and p_start == 4 and (seed % 3 == 1):
                if (
                    notes[idx(12)] in (_KAT, _BIG_KAT)
                    and notes[idx(13)] == 0
                    and notes[idx(14)] == 0
                    and notes[idx(15)] == 0
                ):
                    notes[idx(14)] = _DON
            return True

        if p_kind in ("paired_fwd", "open_fwd"):
            if complexity <= 0.30 or p_start == 0:
                pool = [p for p in fwd_pool if p[0] == base_color] or fwd_pool
            else:
                pool = fwd_pool
            t0, t1, t2, end_c = pool[seed % len(pool)]
            notes[idx(p_start)] = base_color if p_start == 0 else t0
            notes[idx(p_start + 1)] = t1
            notes[idx(p_start + 2)] = t2
            if notes[idx(p_start + 4)] == 0:
                notes[idx(p_start + 4)] = end_c if end_c is not None else (_KAT if notes[idx(p_start)] == _DON else _DON)
            elif end_c is not None:
                notes[idx(p_start + 4)] = end_c
            else:
                _demote_big(p_start + 4)
            _demote_big(p_start)
            return True

        if p_kind == "open_rev":
            if complexity <= 0.30 or p_start == 0:
                other = _DON if base_color == _KAT else _KAT
                pool = [p for p in rev_pool if p[0] == other] or rev_pool
            else:
                pool = rev_pool
            t0, t1, t2 = pool[seed % len(pool)]
            if p_start != 0:
                notes[idx(p_start)] = _KAT if t0 == _DON else _DON
            else:
                _demote_big(p_start)
            notes[idx(p_start + 2)] = t0
            notes[idx(p_start + 3)] = t1
            notes[idx(p_start + 4)] = t2
            return True

        return False

    placed = apply_pocket(kind, s, variant_seed)

    if placed and difficulty in ("oni", "ura") and complexity >= 0.80:
        second = next(((k, s2) for k, s2 in pockets if abs(s2 - s) >= 6), None)
        if second is not None:
            apply_pocket(second[0], second[1], variant_seed + 1)

    return placed


def _apply_pocket_to_measure(
    m: ChartMeasure,
    next_m: ChartMeasure | None,
    complexity: float,
    seed: int,
    difficulty: DifficultyLevel,
    prefer_second: bool = False,
) -> bool:
    is_ht = (len(m.notes) == 32 and m.bpm < 135.0)
    if is_ht:
        first_half = list(m.notes[:16])
        second_half = list(m.notes[16:])
        nxt = next_m.notes[:16] if next_m else None
        if prefer_second:
            applied = _try_apply_pocket(second_half, nxt, 1, complexity, seed + 1, difficulty)
            if not applied or (difficulty in ("oni", "ura") and complexity >= 0.65):
                applied = _try_apply_pocket(first_half, second_half, 1, complexity, seed, difficulty) or applied
        else:
            applied = _try_apply_pocket(first_half, second_half, 1, complexity, seed, difficulty)
            if not applied or (difficulty in ("oni", "ura") and complexity >= 0.65):
                applied = _try_apply_pocket(second_half, nxt, 1, complexity, seed + 1, difficulty) or applied
        if applied:
            m.notes = first_half + second_half
        return applied

    step_unit = max(1, len(m.notes) // 16)
    next_notes = next_m.notes if next_m else None
    return _try_apply_pocket(
        m.notes,
        next_notes,
        step_unit=step_unit,
        complexity=complexity,
        variant_seed=seed,
        difficulty=difficulty,
    )


def _compound_12_patterns(
    numerator: int,
    denominator: int,
    include_doubles: bool,
    complexity: float,
    *,
    include_triples: bool = True,
) -> list[list[int]]:
    """Downbeat-anchored 12-slot patterns for 6/8 (beats 0, 6) and 3/4 (beats 0, 4, 8)."""
    if not include_triples:
        if not include_doubles:
            return []
        if numerator == 6 and denominator == 8:
            return [
                [_DON, _DON, 0, _DON, _DON, 0, _KAT, _KAT, 0, _KAT, _KAT, 0],
                [_DON, 0, _DON, _DON, 0, _DON, _KAT, 0, _KAT, _KAT, 0, _KAT],
            ]
        # 3/4 doubles-only (strictly 2-note pairs separated by rests, zero 3-in-a-row triples)
        return [
            [_DON, _DON, 0, 0, _KAT, _KAT, 0, 0, _DON, 0, _KAT, 0],
            [_KAT, _KAT, 0, 0, _DON, _DON, 0, 0, _KAT, 0, _DON, 0],
        ]

    if numerator == 6 and denominator == 8:
        pure = [
            [_DON, _DON, _DON, 0, _DON, 0, _KAT, _KAT, _KAT, 0, _KAT, 0],  # ddd_d_kkk_k_
            [_DON, 0, _DON, _DON, _DON, 0, _KAT, 0, _KAT, _KAT, _KAT, 0],  # d_ddd_k_kkk_
            [_DON, _DON, _DON, 0, _KAT, 0, _DON, _DON, _DON, 0, _KAT, 0],  # ddd_k_ddd_k_
            [_KAT, _KAT, _KAT, 0, _DON, 0, _KAT, _KAT, _KAT, 0, _DON, 0],  # kkk_d_kkk_d_
        ]
        if include_doubles:
            pure.extend([
                [_DON, _DON, 0, _DON, _DON, 0, _KAT, _KAT, 0, _KAT, _KAT, 0],
                [_DON, _DON, _DON, 0, _DON, 0, _KAT, _KAT, 0, _KAT, _KAT, 0],
            ])
        return pure

    # 3/4 (beats at 0, 4, 8): favor Don-led triples first
    pure3 = [
        [_DON, _DON, _DON, 0, _KAT, 0, _DON, 0, _KAT, _KAT, _KAT, 0],
        [_DON, _DON, _DON, 0, _KAT, 0, _DON, 0, _DON, _DON, _DON, 0],
        [_KAT, _KAT, _KAT, 0, _DON, 0, _KAT, 0, _DON, _DON, _DON, 0],
    ]
    if include_doubles and complexity >= 0.25:
        pure3.append([_DON, _DON, 0, _DON, _KAT, _KAT, 0, _KAT, _DON, _DON, 0, _DON])
    return pure3


def _triplet_24_patterns(
    include_doubles: bool,
    complexity: float,
    *,
    include_triples: bool = True,
) -> list[list[int]]:
    """Downbeat-anchored 24-slot 4/4-triplet / 12-8 patterns (beats at 0, 6, 12, 18)."""
    if not include_triples:
        if not include_doubles:
            return []
        return [
            [_DON, 0, _DON, 0, 0, 0, _KAT, 0, _KAT, 0, 0, 0, _DON, _DON, 0, _DON, _DON, 0, _KAT, 0, _KAT, 0, _DON, 0],
            [_DON, _DON, 0, 0, _KAT, 0, _KAT, _KAT, 0, 0, _DON, 0, _DON, _DON, 0, 0, _KAT, 0, _KAT, _KAT, 0, 0, _DON, 0],
        ]

    pure = [
        [_DON, 0, _DON, 0, _DON, 0, _KAT, 0, _DON, 0, _DON, 0, _DON, 0, _DON, 0, _DON, 0, _KAT, 0, _DON, 0, _KAT, 0],
        [_DON, _DON, _DON, 0, 0, 0, _DON, 0, _KAT, 0, _DON, 0, _KAT, _KAT, _KAT, 0, 0, 0, _KAT, 0, _DON, 0, _KAT, 0],
        [_DON, 0, _DON, 0, _DON, 0, _KAT, 0, _DON, 0, _DON, 0, _KAT, 0, _KAT, 0, _KAT, 0, _DON, 0, _KAT, 0, _DON, 0],
        [_KAT, 0, _KAT, 0, _KAT, 0, _DON, 0, _KAT, 0, _DON, 0, _DON, 0, _DON, 0, _DON, 0, _KAT, 0, _DON, 0, _KAT, 0],
    ]
    if include_doubles:
        pure.extend([
            [_DON, 0, _DON, 0, _DON, 0, _KAT, 0, _KAT, 0, _DON, 0, _KAT, _KAT, 0, _KAT, _KAT, 0, _DON, 0, _DON, 0, _KAT, 0],
            [_DON, 0, _DON, 0, 0, 0, _KAT, 0, _KAT, 0, 0, 0, _DON, _DON, 0, _DON, _DON, 0, _KAT, 0, _KAT, 0, _DON, 0],
        ])
    return pure


def _is_compound_or_triplet_eligible(measure: ChartMeasure, plan: MeasurePlan) -> bool:
    if plan.free_timing or plan.low_energy_guitar or plan.is_blast_zone:
        return False
    if any(n in _ROLL_CODES for n in measure.notes):
        return False
    if measure.bpm > _max_bpm_for(plan.difficulty, plan.groove_triple_max_bpm):
        return False
    grid = len(measure.notes)
    is_compound_meter = (measure.numerator, measure.denominator) in ((6, 8), (3, 4)) and grid in (12, 24)
    is_44_triplet = measure.numerator == 4 and measure.denominator == 4 and grid in (24, 48)
    if not (is_compound_meter or is_44_triplet):
        return False
    active = sum(1 for n in measure.notes if n in _HIT_CODES)
    return active >= 2


def _apply_compound_triplet_grooves(
    out: list[ChartMeasure],
    plans: list[MeasurePlan],
    touched: set[int],
) -> None:
    """Apply triplet / 6-8 / 3-4 phrases cleanly while respecting 0% triple shutoff."""
    eligible_idx = [
        i for i in range(len(out))
        if i not in touched
        and _is_compound_or_triplet_eligible(out[i], plans[i])
        and (_bar_allows_triples(plans[i]) or plans[i].groove_double_density > 0.0)
    ]
    if len(eligible_idx) < 2:
        return

    runs: list[list[int]] = []
    cur: list[int] = [eligible_idx[0]]
    for idx in eligible_idx[1:]:
        if idx == cur[-1] + 1 and (out[idx].numerator, out[idx].denominator, len(out[idx].notes)) == (
            out[cur[-1]].numerator, out[cur[-1]].denominator, len(out[cur[-1]].notes)
        ):
            cur.append(idx)
        else:
            if len(cur) >= 2:
                runs.append(cur)
            cur = [idx]
    if len(cur) >= 2:
        runs.append(cur)

    seq = 0
    for run in runs:
        for pos in range(1, len(run), 2):
            m_idx = run[pos]
            m = out[m_idx]
            p = plans[m_idx]
            allow_triples = _bar_allows_triples(p)
            t_den = (p.groove_triple_density if p.groove_triple_density is not None else (0.5 if (p.max_groove_triples or 0) > 0 else 0.0)) if allow_triples else 0.0
            d_den = p.groove_double_density
            if not allow_triples and d_den <= 0.0:
                continue
            eff_den = max(t_den, d_den)
            if eff_den <= 0.0:
                continue
            if eff_den < 0.65 and ((pos // 2) % 2 == 1):
                continue

            comp = max(0.0, min(1.0, p.groove_triple_complexity))
            include_dbl = d_den > 0.0
            grid = len(m.notes)
            if (m.numerator, m.denominator) in ((6, 8), (3, 4)):
                pool = _compound_12_patterns(
                    m.numerator,
                    m.denominator,
                    include_dbl,
                    comp,
                    include_triples=allow_triples,
                )
                if not pool:
                    continue
                pat = pool[seq % len(pool)]
                step = max(1, grid // 12)
                for k12, code in enumerate(pat):
                    if k12 * step < grid:
                        m.notes[k12 * step] = code
                        for sub in range(1, step):
                            m.notes[k12 * step + sub] = 0
            else:
                pool24 = _triplet_24_patterns(
                    include_dbl,
                    comp,
                    include_triples=allow_triples,
                )
                if not pool24:
                    continue
                pat24 = pool24[seq % len(pool24)]
                step = max(1, grid // 24)
                for k24, code in enumerate(pat24):
                    if k24 * step < grid:
                        m.notes[k24 * step] = code
                        for sub in range(1, step):
                            m.notes[k24 * step + sub] = 0
            seq += 1


def apply_groove_triples(
    measures: list[ChartMeasure],
    drum_candidates: dict[tuple[int, int], PlacedCandidate],
    plans: list[MeasurePlan],
    difficulty: DifficultyLevel,
) -> list[ChartMeasure]:
    """Inject downbeat-anchored triple/double phrases & turnaround tags per course/section."""
    if not measures or not plans or len(plans) != len(measures):
        return measures

    has_any_triple = any(_bar_allows_triples(p) for p in plans)
    has_any_double = any(p.groove_double_density > 0.0 for p in plans)
    if not has_any_triple and not has_any_double:
        return measures

    out = [m.model_copy(deep=True) for m in measures]
    phrase_touched: set[int] = set()

    # 1. Full/Short Phrase Grooves (full_phrases, hybrid, universal)
    phrase_eligible = [
        (plans[i].groove_triple_style in ("full_phrases", "hybrid", "universal"))
        and _is_phrase_groove_bar(out[i], plans[i])
        and (_bar_allows_triples(plans[i]) or plans[i].groove_double_density > 0.0)
        for i in range(len(out))
    ]

    phrase_runs: list[list[int]] = []
    cur_run: list[int] = []
    for i, flag in enumerate(phrase_eligible):
        if flag:
            cur_run.append(i)
        else:
            if cur_run and len(cur_run) >= (2 if plans[cur_run[0]].groove_triple_style == "universal" else 3):
                phrase_runs.append(cur_run)
            cur_run = []
    min_phrase_run = 2 if any(p.groove_triple_style == "universal" for p in plans) else 3
    if len(cur_run) >= min_phrase_run:
        phrase_runs.append(cur_run)

    mean_comp = sum(p.groove_triple_complexity for p in plans) / max(1, len(plans))
    pure_pool = _oni_pure_triple_patterns(mean_comp) if difficulty in ("oni", "ura") else _hard_phrase_patterns(mean_comp)
    mixed_pool = _oni_phrase_patterns(mean_comp)
    short_triples = _short_triple_turnarounds(mean_comp)

    pattern_seq = 0
    for run in phrase_runs:
        for pos in range(0, len(run), 4):
            block_end = min(len(run), pos + 4)
            block_len = block_end - pos
            if block_len < 2:
                continue

            phrase_start = pos + 2 if block_len >= 3 else pos + 1
            m1_idx = run[phrase_start]
            p1 = plans[m1_idx]
            allow_triples = _bar_allows_triples(p1)
            t_den = p1.groove_triple_density if p1.groove_triple_density is not None else 0.0
            d_den = p1.groove_double_density
            comp = max(0.0, min(1.0, p1.groove_triple_complexity))

            # Strict 0% triple shutoff -> double-only turnaround tag at bar end
            if not allow_triples:
                if d_den > 0.0:
                    end_m = run[block_end - 1]
                    if d_den >= 0.45 or ((end_m // 4) % 2 == 1):
                        dbl_tags = _short_double_turnarounds(comp)
                        tag = dbl_tags[pattern_seq % len(dbl_tags)]
                        pattern_seq += 1
                        step_u = max(1, len(out[end_m].notes) // 16)
                        _apply_half_measure_turnaround(out[end_m].notes, tag, step_u)
                        phrase_touched.add(end_m)
                continue

            bar_sig_seed = (sum((idx + 1) * val for idx, val in enumerate(out[m1_idx].notes) if val) // 3) if pattern_seq > 0 else 0
            pick_idx = (pattern_seq + (bar_sig_seed if pattern_seq > 0 else 0))
            use_double_tail = d_den > 0.0 and (
                d_den >= 0.65 or (pattern_seq % max(1, round(1.0 / max(0.1, d_den)))) == 0
            )
            if use_double_tail:
                pat1, pat2 = mixed_pool[pick_idx % len(mixed_pool)]
            else:
                pat1, pat2 = pure_pool[pick_idx % len(pure_pool)]
            pattern_seq += 1

            # Low triple density (<0.45): short Beat-3 half-bar turnaround instead of full 2-bar replacement
            if 0.0 < t_den < 0.45 and (p1.max_groove_triples or 0) == 0:
                end_m = run[block_end - 1]
                tag = short_triples[pattern_seq % len(short_triples)]
                step_u = max(1, len(out[end_m].notes) // 16)
                _apply_half_measure_turnaround(out[end_m].notes, tag, step_u)
                phrase_touched.add(end_m)
                if d_den > 0.0 and block_len >= 4:
                    prev_turn = run[pos + 1]
                    if plans[prev_turn].groove_double_density <= 0.0 or plans[prev_turn].free_timing:
                        continue
                    dbl_tags = _short_double_turnarounds(comp)
                    _apply_half_measure_turnaround(
                        out[prev_turn].notes,
                        dbl_tags[pattern_seq % len(dbl_tags)],
                        max(1, len(out[prev_turn].notes) // 16),
                    )
                    phrase_touched.add(prev_turn)
                continue

            step1 = max(1, len(out[m1_idx].notes) // 16)
            _apply_full_measure_phrase(out[m1_idx].notes, pat1, step1)
            phrase_touched.add(m1_idx)

            if phrase_start + 1 < len(run):
                m2_idx = run[phrase_start + 1]
                if _bar_allows_triples(plans[m2_idx]):
                    step2 = max(1, len(out[m2_idx].notes) // 16)
                    _apply_full_measure_phrase(out[m2_idx].notes, pat2, step2)
                    phrase_touched.add(m2_idx)

    # 2. Pocket Triples (strictly filtered to bars where _bar_allows_triples is True)
    pocket_eligible = [
        (i not in phrase_touched)
        and (plans[i].groove_triple_style in ("pockets", "hybrid", "universal"))
        and _is_eligible_bar(
            out[i],
            out[i + 1] if i + 1 < len(out) else None,
            plans[i],
            difficulty,
            universal_mode=(plans[i].groove_triple_style == "universal"),
        )
        for i in range(len(out))
    ]
    sigs = [
        _drum_rhythm_signature(drum_candidates, i, len(m.notes)) or _measure_note_signature(m)
        for i, m in enumerate(out)
    ]
    ht_flags = [(len(m.notes) == 32 and m.bpm < 135.0) for m in out]
    min_pocket_run = 2 if any(p.groove_triple_style == "universal" for p in plans) else 3
    cands = _collect_repeat_candidates(pocket_eligible, sigs, ht_flags, min_run_len=min_pocket_run)

    triple_touched: set[int] = set()
    triple_cands = [(m_idx, is_p) for m_idx, is_p in cands if _bar_allows_triples(plans[m_idx])]
    if triple_cands:
        cands_with_den = [
            (m_idx, is_p)
            for m_idx, is_p in triple_cands
            if plans[m_idx].groove_triple_density is not None and plans[m_idx].max_groove_triples is None
        ]
        cands_with_cap = [
            (m_idx, is_p)
            for m_idx, is_p in triple_cands
            if plans[m_idx].max_groove_triples is not None
        ]

        selected_triple_bars: list[int] = []
        if cands_with_den:
            avg_den = sum(plans[m].groove_triple_density or 0.0 for m, _ in cands_with_den) / len(cands_with_den)
            avg_ramp = sum(plans[m].groove_triple_ramp for m, _ in cands_with_den) / len(cands_with_den)
            if avg_den > 0.0:
                t_cap = len(cands_with_den) if avg_den >= 0.999 else max(1, round(len(cands_with_den) * avg_den))
                selected_triple_bars.extend(_select_weighted_bars(cands_with_den, len(out), t_cap, avg_ramp))
        if cands_with_cap:
            max_cap = max(plans[m].max_groove_triples or 0 for m, _ in cands_with_cap)
            avg_ramp = sum(plans[m].groove_triple_ramp for m, _ in cands_with_cap) / len(cands_with_cap)
            if max_cap > 0:
                selected_triple_bars.extend(_select_weighted_bars(cands_with_cap, len(out), max_cap, avg_ramp))

        for seq_idx, m_idx in enumerate(sorted(set(selected_triple_bars))):
            plan = plans[m_idx]
            if not _bar_allows_triples(plan):
                continue
            comp = max(0.0, min(1.0, plan.groove_triple_complexity))
            nxt_m = out[m_idx + 1] if m_idx + 1 < len(out) else None
            if plan.groove_triple_style == "universal" and not _is_eligible_bar(out[m_idx], nxt_m, plan, difficulty, universal_mode=False):
                tag = short_triples[(seq_idx + m_idx) % len(short_triples)]
                _apply_half_measure_turnaround(out[m_idx].notes, tag, max(1, len(out[m_idx].notes) // 16))
                triple_touched.add(m_idx)
            elif _apply_pocket_to_measure(out[m_idx], nxt_m, comp, seq_idx + m_idx, difficulty, prefer_second=(seq_idx % 2 == 1)):
                triple_touched.add(m_idx)

    # 3. Decoupled Turnaround Double Tags on eligible repeating phrase-end bars
    dbl_cands = [
        (m_idx, (m_idx % 4 == 3) or is_p)
        for m_idx, is_p in cands
        if plans[m_idx].groove_double_density > 0.0
        and len(out[m_idx].notes) in (16, 32)
        and not (len(out[m_idx].notes) == 32 and out[m_idx].bpm < 135.0)
        and (m_idx not in triple_touched or (m_idx % 4 == 3))
    ]
    if dbl_cands:
        avg_dbl_den = sum(plans[m].groove_double_density for m, _ in dbl_cands) / len(dbl_cands)
        avg_ramp = sum(plans[m].groove_triple_ramp for m, _ in dbl_cands) / len(dbl_cands)
        d_cap = len(dbl_cands) if avg_dbl_den >= 0.999 else max(1, round(len(dbl_cands) * avg_dbl_den * 0.55))
        selected_dbl_bars = _select_weighted_bars(dbl_cands, len(out), d_cap, avg_ramp)
        for seq_idx, m_idx in enumerate(selected_dbl_bars):
            plan = plans[m_idx]
            if plan.groove_double_density <= 0.0:
                continue
            comp = max(0.0, min(1.0, plan.groove_triple_complexity))
            dbl_tags = _short_double_turnarounds(comp)
            tag = dbl_tags[(seq_idx + m_idx) % len(dbl_tags)]
            step_u = max(1, len(out[m_idx].notes) // 16)
            _apply_half_measure_turnaround(out[m_idx].notes, tag, step_u)

    _apply_compound_triplet_grooves(out, plans, phrase_touched | triple_touched)
    return out