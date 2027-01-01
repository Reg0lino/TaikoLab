"""Taiko Phrasing Engine: Hori-playtested Doubles, Triples, Quads, 5-Note Resolutions, and Extended Multi-Bar Phrases."""

from __future__ import annotations

from taikolab.arranger.mapper_drums import PlacedCandidate
from taikolab.arranger.section_builder import MeasurePlan
from taikolab.schemas import ChartMeasure, DifficultyLevel, PhraseCadence, TaikoNote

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


def _parse(spec: str, expected_len: int, primary: int = _DON, secondary: int = _KAT) -> list[int]:
    if len(spec) != expected_len:
        raise ValueError(f"Pattern {spec!r} has length {len(spec)}, expected {expected_len}")
    mapping = {
        "d": _DON,
        "k": _KAT,
        "a": primary,
        "b": secondary,
        "_": 0,
        "0": 0,
    }
    return [mapping[ch] for ch in spec]


def _voice_pair(don_kat_balance: float, seq: int = 0) -> tuple[int, int]:
    """Return (primary_voice, secondary_voice) driven by don_kat_balance (0=Don, 1=Kat)."""
    bal = max(0.0, min(1.0, don_kat_balance))
    if bal <= 0.12:
        return _DON, _DON
    if bal <= 0.42:
        return _DON, _KAT
    if bal <= 0.62:
        return (_DON, _KAT) if (seq % 2 == 0) else (_KAT, _DON)
    if bal <= 0.88:
        return _KAT, _DON
    return _KAT, _KAT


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


def _bar_allows_doubles(plan: MeasurePlan) -> bool:
    return not plan.free_timing and plan.groove_double_density > 0.0


def _bar_allows_quads(plan: MeasurePlan, bpm: float | None = None) -> bool:
    if plan.free_timing or plan.groove_quad_density <= 0.0:
        return False
    if plan.difficulty == "easy":
        return False
    if plan.difficulty == "normal":
        return (bpm is None or bpm <= 165.0)
    if plan.difficulty == "hard" and bpm is not None:
        return bpm <= min(215.0, _max_bpm_for("hard", plan.groove_triple_max_bpm))
    return True


def _bar_allows_streams(plan: MeasurePlan, bpm: float | None = None) -> bool:
    if not _bar_allows_quads(plan, bpm):
        return False
    if plan.difficulty in ("easy", "normal"):
        return False
    if plan.difficulty == "hard":
        return plan.groove_triple_complexity >= 0.55 and (bpm is None or bpm <= 190.0)
    return plan.groove_triple_complexity >= 0.35


def _snare_upbeat_allowed(plan: MeasurePlan, m_idx: int, seed: int) -> bool:
    chance = max(0.0, min(1.0, plan.snare_upbeat_triple_chance))
    if chance <= 0.0:
        return False
    if chance >= 0.999:
        return True
    bucket = ((m_idx * 37) + (seed * 17) + 11) % 100
    return bucket < round(chance * 100)


def _find_pockets(
    notes: list[int],
    next_bar_notes: list[int] | None,
    step_unit: int,
    *,
    allow_snare_upbeat: bool = True,
) -> list[tuple[str, int]]:
    """Find downbeat/8th-snapped 16-step pockets with explicit gating on snare-upbeat launches."""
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
    for s in range(0, 13, 4):
        # A) Paired 8th pocket from downbeat s: hit(s), _, hit(s+2), _, hit(s+4)
        if (
            is_empty(s - 1)
            and is_hit(s)
            and is_empty(s + 1)
            and is_hit(s + 2)
            and not is_big(s + 2)
            and is_empty(s + 3)
            and (s + 4 >= 16 or is_hit(s + 4))
        ):
            pockets.append(("paired_fwd", s))

        # B) Open forward downbeat pocket from anchor s (0, 4, 8, 12)
        if (
            is_empty(s - 1)
            and is_hit(s)
            and is_empty(s + 1)
            and is_empty(s + 2)
            and is_empty(s + 3)
            and ((s + 4 < 16 and is_hit(s + 4) and is_empty(s + 5)) or (is_empty(s + 4) and is_empty(s + 5)))
        ):
            pockets.append(("open_fwd", s))

        # C) Snare-upbeat launch pocket T2 (Beat 2 Kat -> triple at 6..8)
        if allow_snare_upbeat and s in (4, 12):
            if (
                s == 4
                and is_empty(s - 1)
                and is_kat(s)
                and is_empty(s + 1)
                and (is_empty(s + 2) or (is_don(s + 2) and not is_big(s + 2)))
                and is_empty(s + 3)
                and (is_empty(s + 4) or (is_don(s + 4) and not is_big(s + 4)))
                and is_empty(s + 5)
            ):
                pockets.append(("surf_mid_don", s))

            # D) Reverse triple from Kat anchor on Beat 2 -> triple starting at s+2 (s+4 < 16)
            if (
                s < 12
                and is_empty(s - 1)
                and is_kat(s)
                and is_empty(s + 1)
                and is_empty(s + 2)
                and is_empty(s + 3)
                and not is_big(s + 4)
                and is_empty(s + 5)
            ):
                pockets.append(("open_rev", s))

    # Pickup-shifted pockets (e.g. 2, 4, 6, 14) ONLY when the preceding downbeat is empty
    for s in (2, 10):
        if is_empty(s - 2) and is_empty(s - 1) and is_hit(s) and is_empty(s + 1) and is_hit(s + 2) and not is_big(s + 2) and is_empty(s + 3) and is_hit(s + 4):
            pockets.append(("paired_fwd", s))
        elif is_empty(s - 2) and is_empty(s - 1) and is_hit(s) and is_empty(s + 1) and is_empty(s + 2) and is_empty(s + 3) and is_empty(s + 4) and is_empty(s + 5):
            pockets.append(("open_fwd", s))

    # Extra Beat-2& snare upbeat pocket (s=6) only when explicitly allowed
    if allow_snare_upbeat and is_empty(5) and is_kat(6) and is_empty(7) and (is_empty(8) or is_don(8)) and is_empty(9) and (is_empty(10) or is_don(10)) and is_empty(11):
        pockets.append(("surf_mid_don", 6))

    return pockets


def _find_quad_pockets(
    notes: list[int],
    next_bar_notes: list[int] | None,
    step_unit: int,
) -> list[tuple[str, int]]:
    """Find Hori-safe quad pockets: Q1 (Beat 4 -> next bar Beat 1) or S1/S2/S3 (5-note resolving ON existing downbeat)."""
    def idx(slot16: int) -> int:
        return slot16 * step_unit

    def is_hit(slot16: int) -> bool:
        return 0 <= slot16 < 16 and notes[idx(slot16)] in _HIT_CODES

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

    out: list[tuple[str, int]] = []
    # Q1: Beat 4 (12..15) rolling into next bar Beat 1 (0)
    if is_empty(11) and is_hit(12) and is_empty(13) and is_empty(14) and is_empty(15):
        out.append(("q1_pickup", 12))

    # S1 / S2 / S3: 4 hits at s..s+3 ONLY when s+4 already has a downbeat resolution hit!
    for s in (8, 4, 0):
        if (
            is_empty(s - 1)
            and is_hit(s)
            and is_empty(s + 1)
            and is_empty(s + 2)
            and is_empty(s + 3)
            and is_hit(s + 4)
        ):
            out.append(("s_resolve", s))

    return out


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
        allow_upbeat = plan.snare_upbeat_triple_chance > 0.0
        return bool(
            _find_pockets(measure.notes[:16], measure.notes[16:], 1, allow_snare_upbeat=allow_upbeat)
            or _find_pockets(measure.notes[16:], next_measure.notes[:16] if next_measure else None, 1, allow_snare_upbeat=allow_upbeat)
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
    allow_upbeat = plan.snare_upbeat_triple_chance > 0.0
    return bool(
        _find_pockets(measure.notes, next_notes, step_unit, allow_snare_upbeat=allow_upbeat)
        or (_bar_allows_quads(plan, measure.bpm) and _find_quad_pockets(measure.notes, next_notes, step_unit))
    )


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


def _pattern_pools(
    complexity: float,
    don_kat_balance: float = 0.35,
) -> tuple[list[tuple[int, int, int, int | None]], list[tuple[int, int, int]]]:
    """Pocket pattern pools shaped by complexity and don_kat_balance."""
    p, s = _voice_pair(don_kat_balance, 0)
    p2, s2 = _voice_pair(don_kat_balance, 1)

    low_fwd = [
        (p, p, p, None),
        (p, p, p, None),
        (_DON, _DON, _DON, None) if don_kat_balance <= 0.65 else (_KAT, _KAT, _KAT, None),
        (s, s, s, None) if don_kat_balance >= 0.30 else (p, p, p, None),
    ]
    med_fwd = low_fwd + [
        (p, p, s, p),
        (p, p, p, s),
        (p, s, p, None),
        (p2, p2, s2, p2),
        (s, s, s, p),
    ]
    high_fwd = med_fwd + [
        (p, s, p, s),
        (p, p, s, s),
        (s, p, s, p),
    ]

    low_rev = [(p, p, p), (p, p, p), (s, s, s) if don_kat_balance >= 0.30 else (p, p, p)]
    med_rev = low_rev + [
        (p, p, s),
        (p, s, p),
        (s, s, p),
    ]
    high_rev = med_rev + [(p, s, s), (s, p, s)]

    if complexity <= 0.30:
        return low_fwd, low_rev
    if complexity <= 0.68:
        return med_fwd, med_rev
    return high_fwd, high_rev


def _pure_triple_cells(complexity: float = 0.5) -> tuple[list[list[int]], list[list[int]]]:
    """Legacy-compatible 8-slot triple building blocks."""
    kat_lead = [
        [_KAT, _KAT, _KAT, 0, _KAT, 0, _KAT, 0],
        [_KAT, _KAT, _KAT, 0, _DON, 0, _KAT, 0],
        [_KAT, 0, _DON, _DON, _DON, 0, _DON, 0],
        [_KAT, 0, _DON, _DON, _DON, 0, _KAT, 0],
        [_KAT, 0, _KAT, _KAT, _KAT, 0, _KAT, 0],
        [_KAT, _KAT, _KAT, 0, _KAT, 0, _DON, 0],
    ]
    don_lead = [
        [_DON, _DON, _DON, 0, _DON, 0, _DON, 0],
        [_DON, _DON, _DON, 0, _KAT, 0, _DON, 0],
        [_DON, _DON, _DON, 0, _DON, 0, _KAT, 0],
        [_DON, 0, _DON, _DON, _DON, 0, _DON, 0],
        [_DON, 0, _DON, _DON, _DON, 0, _KAT, 0],
        [_DON, 0, _KAT, _KAT, _KAT, 0, _DON, 0],
    ]
    if complexity >= 0.55:
        kat_lead.extend([
            [_KAT, _DON, _KAT, 0, _DON, 0, _KAT, 0],
            [_KAT, 0, _DON, _KAT, _DON, 0, _KAT, 0],
            [_KAT, _DON, _DON, 0, _KAT, _DON, _KAT, 0],
        ])
        don_lead.extend([
            [_DON, _KAT, _DON, 0, _KAT, 0, _DON, 0],
            [_DON, 0, _KAT, _DON, _KAT, 0, _DON, 0],
            [_DON, _KAT, _KAT, 0, _DON, _KAT, _DON, 0],
        ])
    return kat_lead, don_lead


def _hard_phrase_patterns(complexity: float = 0.35) -> list[tuple[list[int], list[int]]]:
    k_cells, d_cells = _pure_triple_cells(complexity)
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
        pairs.append((dc1 + dc2, dc2 + kc1))
        pairs.append((dc1 + kc1, kc2 + dc2))
        if complexity >= 0.45:
            pairs.append((kc1 + dc2, dc1 + kc2))
            pairs.append((kc1 + kc2, dc1 + dc2))
    return pairs


def _oni_pure_triple_patterns(complexity: float = 0.75) -> list[tuple[list[int], list[int]]]:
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


def _short_triple_turnarounds(
    complexity: float = 0.5,
    don_kat_balance: float = 0.35,
    allow_upbeat: bool = True,
) -> list[list[int]]:
    """Half-bar (8-slot, Beat 3..4) pure triple turnarounds, downbeat-anchored by default."""
    p, s = _voice_pair(don_kat_balance, 0)
    specs = ["aaa_a_a_", "aaa_b_a_", "aaa_a_b_"]
    if complexity >= 0.45:
        specs.extend(["aba_b_a_", "aab_a_b_"])
    if allow_upbeat:
        specs.extend(["b_aaa_a_", "b_aaa_b_"])
    return [_parse(sp, 8, p, s) for sp in specs]


def _short_double_turnarounds(
    complexity: float,
    don_kat_balance: float = 0.35,
) -> list[list[int]]:
    """A5 Beat 3..4 turnaround double tags; complexity controls sticking (dd_dd_d_ -> dd_dk_d_ -> kd_dk_d_)."""
    p, s = _voice_pair(don_kat_balance, 0)
    specs = [
        "bb_bb_b_",
        "aa_aa_a_",
        "aa_bb_a_",
        "bb_aa_b_",
    ]
    if complexity >= 0.30:
        specs.extend([
            "aa_ab_a_",  # dd_dk_d_
            "bb_ba_b_",  # kk_kd_k_
            "aa_ba_a_",  # dd_kd_d_
            "bb_ab_b_",  # kk_dk_k_
        ])
    if complexity >= 0.65:
        specs.extend([
            "ba_ab_a_",  # kd_dk_d_
            "ab_ba_b_",  # dk_kd_k_
            "ab_ab_a_",  # dk_dk_d_
            "ba_ba_b_",  # kd_kd_k_
        ])
    return [_parse(sp, 8, p, s) for sp in specs]


def _short_quad_turnarounds(
    complexity: float,
    don_kat_balance: float,
    allow_streams: bool = False,
) -> list[list[int]]:
    """Half-bar (8-slot, Beat 3..4) Hori-safe Q1 bar-end pickups and Beat-3->4 S3/E7 resolutions."""
    p, s = _voice_pair(don_kat_balance, 0)
    # Q1: Beat 4 pickups (12..15 -> next bar Beat 1) + S3/E7: 8..12 resolving ON Beat 4
    specs = [
        "a_a_baaa",  # d_d_kddd |(D) (Q1)
        "a_a_aabb",  # d_d_ddkk |(D) (Q1)
        "a_a_bbaa",  # d_d_kkdd |(D) (Q1)
        "aaaab___",  # ddddk___ (S3)
    ]
    if complexity >= 0.35:
        specs.extend([
            "a_a_abba",  # d_d_dkkd |(D) (Q1 mid)
            "a_a_baab",  # d_d_kddk |(D) (Q1 mid)
            "aaaab_bb",  # ddddk_kk (E7)
            "aabba_a_",  # ddkkd_d_ (E7 split)
        ])
    if complexity >= 0.68:
        specs.extend([
            "a_a_abab",  # d_d_dkdk |(D) (Q1 high)
            "abbaa_a_",  # dkkdd_d_ (E7 mid/high)
        ])
    if allow_streams:
        specs.extend([
            "a_aabbaa",  # d_ddkkdd |(D) (E5 6-note bar-end fill)
            "a_abbaab",  # d_dkkddk |(D) (E5 mid/high)
        ])
    return [_parse(sp, 8, p, s) for sp in specs]


def _build_bar_motif_pair(
    plan: MeasurePlan,
    bpm: float,
    seq: int,
    *,
    allow_triples: bool,
    allow_doubles: bool,
    allow_quads: bool,
    allow_streams: bool,
) -> tuple[list[int], list[int]]:
    """Build contrasting (Bar A, Bar B) 16-slot Hori-playtested motifs."""
    comp = max(0.0, min(1.0, plan.groove_triple_complexity))
    sync = max(0.0, min(1.0, plan.groove_syncopation_variety))
    bal = max(0.0, min(1.0, plan.groove_don_kat_balance))
    p, s = _voice_pair(bal, seq)
    p2, s2 = _voice_pair(bal, seq + 1)

    # Pure quad mode (triples=0, quads>0): strictly Q1, S1-S3, E1(tail), E5, E6, E7 (ZERO 3-hit runs, ZERO dangling downbeat quads)
    if not allow_triples and allow_quads:
        specs: list[tuple[str, str]] = [
            ("a_a_b_a_a_a_baaa", "a_a_b___aaaab___"),  # Q1 -> S3
            ("a_a_b_a_a_a_aabb", "aaaab___a_a_b___"),  # Q1(ddkk) -> S1
            ("a_a_b_a_a_a_bbaa", "a_a_baaaab__b___"),  # Q1(kkdd) -> S2
        ]
        if comp >= 0.35:
            specs.extend([
                ("a_a_b_a_a_a_abba", "a_a_b___aaaab_bb"),  # Q1(dkkd) -> E7
                ("a_a_b_a_a_a_baab", "a_a_b___aabba_a_"),  # Q1(kddk) -> E7 split
                ("aabbaabba___b___", "a_a_b_aabbaab_a_"),  # E6 (9-note) -> E1 Bar 2 (7-note)
            ])
        if allow_streams:
            specs.extend([
                ("a_a_b_a_a_aabbaa", "a_a_b_aabbaab_a_"),  # E5 -> E1 Bar 2
                ("abbabaaab___b___", "a_a_b_a_a_abbaab"),  # E6(mid) -> E5(mid)
            ])
        sp_a, sp_b = specs[seq % len(specs)]
        return _parse(sp_a, 16, p, s), _parse(sp_b, 16, p2, s2)

    # Classic 4-bar + default balanced settings preserves familiar call-response feel
    if (
        plan.groove_phrase_cadence == "classic_4bar"
        and not allow_quads
        and not allow_doubles
        and 0.25 <= bal <= 0.45
        and sync <= 0.30
    ):
        pool = _oni_pure_triple_patterns(comp) if plan.difficulty in ("oni", "ura") else _hard_phrase_patterns(comp)
        return pool[seq % len(pool)]

    pair_specs: list[tuple[str, str]] = []

    # Low complexity (0-32%): clean downbeat triples, E2(low), Q1, S1/S3, E6(low), A5 doubles
    if comp <= 0.32:
        if allow_quads:
            pair_specs.extend([
                ("a_b_aabba_b_aaa_", "a_a_b_a_a_a_baaa"),  # E2(low) -> Q1
                ("aaaab___a_a_b___", "a_a_b___aaaab___"),  # S1 -> S3
                ("aabbaabba___b___", "a_a_b_a_a_a_aabb"),  # E6(low) -> Q1(ddkk)
            ])
        pair_specs.extend([
            ("aaa_a_a_aaa_a_b_", "aaa_b_a_aaa_a_a_"),
            ("aaa_a_b_aaa_a_a_", "bbb_b_a_aaa_a_b_"),
        ])
        if allow_doubles:
            pair_specs.append(("aaa_a_a_bb_bb_b_", "aaa_a_b_aa_bb_a_"))

    # Mid complexity (33-67%): E1, E2(mid), E4, E5, E7, T2 surf-punk, clean Beat 2&4-safe gallops
    elif comp <= 0.67:
        if allow_quads:
            pair_specs.extend([
                ("a_a_b_aaa_a_b_a_", "a_a_b_aabbaab_a_"),  # E1 (2-bar Triple -> 7-note Climax!)
                ("a_b_abbaa_b_aab_", "a_a_b___aaaab_bb"),  # E2(mid) -> E7
                ("aabba_a_a_b_bb__", "a_a_b_a_a_a_baab"),  # E4 -> Q1(kddk)
                ("a_a_b_a_a_aabbaa", "a_a_b_a_a_a_abba"),  # E5 -> Q1(dkkd)
            ])
        if allow_doubles:
            pair_specs.extend([
                ("aaa_b_a_aa_ab_a_", "a_a_b_a_aa_ba_a_"),
                ("a_a_b_aaa_a_b_a_", "aaa_a_b_bb_ba_b_"),
            ])
        else:
            pair_specs.extend([
                ("a_a_b_aaa_a_b___", "aaa_a_b_aaa_b_a_"),  # T2 -> full triple
                ("aaa_a_b_aaa_b_a_", "bbb_a_b_aaa_a_b_"),
            ])
        if sync >= 0.30:
            # Strictly keep Beat 2 (4) & Beat 4 (12) intact!
            pair_specs.extend([
                ("a_a_b_aab_a_b___", "a_aab_a_a_aab___"),  # T5a -> T5b
                ("a_a_b_aaa_a_b_aa", "a_aab_a_aaa_b___"),  # T2+4& -> T5b+triple
            ])

    # High complexity (68-100%): 2-bar 3-over-4 + E3 Double-Shuffle, E1, E6(mid/high), E5, kd_dk_d_ doubles
    else:
        pair_specs.extend([
            ("aaa_aaa_aaa_a_a_", "aaa_aaa_a___b___"),  # 11-hit -> 8-hit 3-over-4 resolution
            ("aaa_aaa_aaa_b_a_", "aaa_a_b_ba_ab_a_"),  # 2-bar Triple -> Beat 3..4 cross-sticking tail
            ("aaa_b_a_aaa_aaa_", "bbb_a_b_aaa_a_b_"),
            ("a___b___aaa_aaa_", "aaa_a_b_aaa_b_a_"),
        ])
        if sync >= 0.30:
            pair_specs.extend([
                ("a_a_b_aab_a_b_aa", "a_aab_a_aaa_aaa_"),
                ("a_a_b_aaa_a_b_aa", "aaa_b_a_aa_bb_a_"),
            ])
        if allow_quads:
            pair_specs.extend([
                ("a_a_b_aaa_a_b_a_", "a_a_b_aabbaab_a_"),  # E1 (2-bar Triple -> 7-note Climax!)
                ("abbabaaab___b___", "a_a_b_a_a_abbaab"),  # E6(mid/high) -> E5(mid/high)
                ("abbaa_a_a_b_aa__", "a_a_b___aabba_a_"),  # E4(mid) -> E7(split)
            ])
        if allow_streams:
            pair_specs.extend([
                ("a_a_b_aabbaab_a_", "a_a_b_a_a_aabbaa"),  # E1 Bar 2 -> E5
                ("a_b_abbaa_b_aab_", "abbabaaab___b___"),  # E2(mid) -> E6(mid)
            ])
        if allow_doubles:
            pair_specs.append(("aaa_b_a_ba_ab_a_", "a_a_b_a_ab_ba_b_"))

    sp_a, sp_b = pair_specs[seq % len(pair_specs)]
    return _parse(sp_a, 16, p, s), _parse(sp_b, 16, p2, s2)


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
    start_slot16: int = 8,
) -> None:
    grid = len(measure_notes)
    for offset8, code in enumerate(pattern8):
        target_s = (start_slot16 + offset8) * step_unit
        if target_s < grid:
            measure_notes[target_s] = code
            for k in range(1, step_unit):
                measure_notes[target_s + k] = 0


def _apply_beat4_double_pickup(measure_notes: list[int], step_unit: int, don_kat_balance: float, seed: int) -> bool:
    """A1 / A2: Add a clean Beat 4 double pickup (4 e or 4& a) on an existing Beat 4 hit."""
    if len(measure_notes) < 16 * step_unit:
        return False
    def idx(s16: int) -> int:
        return s16 * step_unit
    if measure_notes[idx(12)] not in _HIT_CODES:
        return False
    if any(measure_notes[idx(s)] != 0 for s in (13, 14, 15)):
        return False
    p, s = _voice_pair(don_kat_balance, seed)
    if seed % 2 == 0:
        # A1: Beat 4 '4 e' double
        measure_notes[idx(12)] = s if don_kat_balance <= 0.65 else p
        measure_notes[idx(13)] = s if don_kat_balance <= 0.65 else p
    else:
        # A2: Beat 4 -> '4& a' pickup into next bar Beat 1
        measure_notes[idx(14)] = p
        measure_notes[idx(15)] = p
    return True


def _is_phrase_groove_bar(measure: ChartMeasure, plan: MeasurePlan) -> bool:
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
    return len(active_slots) >= 6 and measure.bpm >= 145.0


def _select_weighted_pocket(
    pockets: list[tuple[str, int]],
    notes: list[int],
    step_unit: int,
    variant_seed: int,
    complexity: float,
    don_kat_balance: float = 0.35,
) -> tuple[str, int]:
    weighted: list[tuple[str, int]] = []
    kat_prefer = don_kat_balance >= 0.65
    for kind, s in pockets:
        anchor = notes[s * step_unit] if 0 <= s * step_unit < len(notes) else 0
        is_don_anchor = anchor in (_DON, _BIG_DON)
        is_kat_anchor = anchor in (_KAT, _BIG_KAT)

        if kind == "surf_mid_don":
            # T2: Heavy surf/punk weight on Beat 2 snare-upbeat triple
            w = 7 if not kat_prefer else 3
        elif kind in ("open_fwd", "paired_fwd"):
            if is_don_anchor:
                w = (5 if s in (0, 8) else 3) if not kat_prefer else 2
            else:
                w = (4 if s in (0, 8) else 3) if kat_prefer else (1 if (s != 4 or complexity >= 0.45) else 0)
        elif kind == "open_rev":
            w = 3 if is_kat_anchor else 1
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
    *,
    allow_snare_upbeat: bool = True,
    don_kat_balance: float = 0.35,
    fallback_snare_upbeat: bool = False,
) -> bool:
    pockets = _find_pockets(
        notes, next_bar_notes, step_unit, allow_snare_upbeat=allow_snare_upbeat
    )
    if not pockets and fallback_snare_upbeat and not allow_snare_upbeat:
        pockets = _find_pockets(
            notes, next_bar_notes, step_unit, allow_snare_upbeat=True
        )
    if not pockets:
        return False

    fwd_pool, rev_pool = _pattern_pools(complexity, don_kat_balance)

    def idx(slot16: int) -> int:
        return slot16 * step_unit

    def is_big(slot16: int) -> bool:
        return slot16 < 16 and notes[idx(slot16)] in (_BIG_DON, _BIG_KAT)

    clean_pockets = [p for p in pockets if not is_big(p[1]) and not is_big(p[1] + 4)]
    active_pockets = clean_pockets or pockets
    kind, s = _select_weighted_pocket(
        active_pockets, notes, step_unit, variant_seed, complexity, don_kat_balance
    )

    def _demote_big(slot16: int) -> None:
        if slot16 >= 16:
            return
        val = notes[idx(slot16)]
        if val == _BIG_DON:
            notes[idx(slot16)] = _DON
        elif val == _BIG_KAT:
            notes[idx(slot16)] = _KAT

    def apply_pocket(p_kind: str, p_start: int, seed: int) -> bool:
        anchor_note = notes[idx(p_start)]
        base_color = _KAT if anchor_note in (_KAT, _BIG_KAT) else _DON

        if p_kind == "surf_mid_don":
            _demote_big(p_start)
            notes[idx(p_start)] = _KAT
            notes[idx(p_start + 1)] = 0
            p_v, s_v = _voice_pair(don_kat_balance, seed)
            surf_variants = [
                (_DON, _DON, _DON),
                (_DON, _DON, _DON),
                (p_v, p_v, p_v),
            ]
            if complexity >= 0.35:
                surf_variants.append((_DON, _DON, s_v))
            if complexity >= 0.60:
                surf_variants.append((_DON, _KAT, _DON))
            t0, t1, t2 = surf_variants[seed % len(surf_variants)]
            notes[idx(p_start + 2)] = t0
            notes[idx(p_start + 3)] = t1
            notes[idx(p_start + 4)] = t2
            if p_start + 5 < 16:
                notes[idx(p_start + 5)] = 0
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
            if p_start + 4 < 16:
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
            if p_start + 4 < 16:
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


def _try_apply_quad_pocket(
    notes: list[int],
    next_bar_notes: list[int] | None,
    step_unit: int,
    complexity: float,
    don_kat_balance: float,
    seed: int,
) -> bool:
    """Inject ONLY Q1 (Beat 4 -> Beat 1 pickup) or S1/S2/S3 (5-note resolving ON existing downbeat)."""
    q_pockets = _find_quad_pockets(notes, next_bar_notes, step_unit)
    if not q_pockets:
        return False

    # Strongly weigh Q1 bar-end pickups over mid-bar S1/S2/S3
    weighted: list[tuple[str, int]] = []
    for kind, s_pos in q_pockets:
        w = 4 if kind == "q1_pickup" else 1
        for _ in range(w):
            weighted.append((kind, s_pos))
    kind, s = weighted[seed % len(weighted)]
    p, sec = _voice_pair(don_kat_balance, seed)

    def idx(slot16: int) -> int:
        return slot16 * step_unit

    if notes[idx(s)] == _BIG_DON:
        notes[idx(s)] = _DON
    elif notes[idx(s)] == _BIG_KAT:
        notes[idx(s)] = _KAT

    quad_pool: list[tuple[int, int, int, int]] = [(p, p, sec, sec), (p, p, p, p)]
    if kind == "q1_pickup":
        quad_pool = [(sec, p, p, p), (p, p, sec, sec), (sec, sec, p, p)]
    if complexity >= 0.35:
        quad_pool.extend([(p, sec, sec, p), (sec, p, p, sec)])
    if complexity >= 0.70:
        quad_pool.extend([(p, sec, p, sec), (sec, p, p, p)])

    q0, q1, q2, q3 = quad_pool[seed % len(quad_pool)]
    if kind == "q1_pickup":
        # Keep existing Beat 4 anchor color if present when low complexity
        notes[idx(s)] = q0 if complexity >= 0.35 else (notes[idx(s)] if notes[idx(s)] in (_DON, _KAT) else q0)
    else:
        notes[idx(s)] = q0
    notes[idx(s + 1)] = q1
    notes[idx(s + 2)] = q2
    notes[idx(s + 3)] = q3
    return True


def _apply_pocket_to_measure(
    m: ChartMeasure,
    next_m: ChartMeasure | None,
    complexity: float,
    seed: int,
    difficulty: DifficultyLevel,
    prefer_second: bool = False,
    *,
    allow_snare_upbeat: bool = True,
    don_kat_balance: float = 0.35,
    fallback_snare_upbeat: bool = False,
) -> bool:
    is_ht = (len(m.notes) == 32 and m.bpm < 135.0)
    if is_ht:
        first_half = list(m.notes[:16])
        second_half = list(m.notes[16:])
        nxt = next_m.notes[:16] if next_m else None
        if prefer_second:
            applied = _try_apply_pocket(
                second_half, nxt, 1, complexity, seed + 1, difficulty,
                allow_snare_upbeat=allow_snare_upbeat, don_kat_balance=don_kat_balance,
                fallback_snare_upbeat=fallback_snare_upbeat,
            )
            if not applied or (difficulty in ("oni", "ura") and complexity >= 0.65):
                applied = _try_apply_pocket(
                    first_half, second_half, 1, complexity, seed, difficulty,
                    allow_snare_upbeat=allow_snare_upbeat, don_kat_balance=don_kat_balance,
                    fallback_snare_upbeat=fallback_snare_upbeat,
                ) or applied
        else:
            applied = _try_apply_pocket(
                first_half, second_half, 1, complexity, seed, difficulty,
                allow_snare_upbeat=allow_snare_upbeat, don_kat_balance=don_kat_balance,
                fallback_snare_upbeat=fallback_snare_upbeat,
            )
            if not applied or (difficulty in ("oni", "ura") and complexity >= 0.65):
                applied = _try_apply_pocket(
                    second_half, nxt, 1, complexity, seed + 1, difficulty,
                    allow_snare_upbeat=allow_snare_upbeat, don_kat_balance=don_kat_balance,
                    fallback_snare_upbeat=fallback_snare_upbeat,
                ) or applied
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
        allow_snare_upbeat=allow_snare_upbeat,
        don_kat_balance=don_kat_balance,
        fallback_snare_upbeat=fallback_snare_upbeat,
    )


def _compound_12_patterns(
    numerator: int,
    denominator: int,
    include_doubles: bool,
    complexity: float,
    *,
    include_triples: bool = True,
    include_quads: bool = False,
    syncopation: float = 0.25,
    don_kat_balance: float = 0.35,
) -> list[list[int]]:
    """Downbeat-anchored 12-slot patterns for 6/8 (beats 0, 6) and 3/4 (beats 0, 4, 8)."""
    p, s = _voice_pair(don_kat_balance, 0)
    specs: list[str] = []
    # Temporary musical policy: no synthetic isolated pairs in compound/waltz
    # templates, even if a section explicitly requests double density.
    if (numerator, denominator) != (4, 4):
        include_doubles = False

    if not include_triples:
        if include_quads:
            if numerator == 6 and denominator == 8:
                specs.extend(["a_b_b_aaaab_", "a_b_b_aabba_"])
            else:
                specs.extend(["a_b_a_b_aaaa", "a_b_a_b_aabb"])
        if include_doubles:
            if numerator == 6 and denominator == 8:
                specs.extend(["aa__aa_bb__b", "a_aa_b_bb_a_"])
            else:
                specs.extend(["aa__bb__a_b_", "bb__aa__b_a_"])
        return [_parse(sp, 12, p, s) for sp in specs]

    if numerator == 6 and denominator == 8:
        specs.extend([
            "aaa_a_bbb_b_",
            "a_aaa_b_bbb_",
            "aaa_b_aaa_b_",
            "bbb_a_bbb_a_",
        ])
        if include_doubles and (syncopation >= 0.30 or complexity >= 0.40):
            specs.extend(["a_aa_b_aa_b_", "aaa_b_a_bb_a"])
        if include_quads:
            specs.extend(["a_b_b_aaaab_", "a_b_b_aabba_"])
        if include_doubles:
            specs.extend(["aa__aa_bb__b", "aaa_a_bb__bb"])
    else:
        specs.extend([
            "aaa_b_a_bbb_",
            "aaa_b_a_aaa_",
            "bbb_a_b_aaa_",
        ])
        if include_doubles and (syncopation >= 0.30 or complexity >= 0.40):
            specs.extend(["a_aa_b_a_aa_", "aaa_a_b_aa_b"])
        if include_quads:
            specs.extend(["a_b_a_b_aaaa", "a_b_a_b_aabb"])
        if include_doubles and complexity >= 0.25:
            specs.append("aa_a_bb_aa_a")

    return [_parse(sp, 12, p, s) for sp in specs]


def _triplet_24_patterns(
    include_doubles: bool,
    complexity: float,
    *,
    include_triples: bool = True,
    include_quads: bool = False,
    syncopation: float = 0.25,
    don_kat_balance: float = 0.35,
) -> list[list[int]]:
    """Downbeat-anchored 24-slot 4/4-triplet / 12-8 patterns (beats at 0, 6, 12, 18)."""
    p, s = _voice_pair(don_kat_balance, 0)
    specs: list[str] = []

    if not include_triples:
        if include_quads:
            specs.extend([
                "a_a_a_b_a_a_a_a_b_aaaab_",
                "a_a_a_b_a_a_a_a_b_aabba_",
            ])
        if include_doubles:
            specs.extend([
                "a_a___b_b___aa_aa_b_b_a_",
                "aa__b_bb__a_aa__b_bb__a_",
            ])
        return [_parse(sp, 24, p, s) for sp in specs]

    specs.extend([
        "a_a_a_b_a_a_a_a_a_b_a_b_",
        "aaa___a_b_a_bbb___b_a_b_",
        "a_a_a_b_a_a_b_b_b_a_b_a_",
        "b_b_b_a_b_a_a_a_a_a_b_a_",
    ])
    if syncopation >= 0.30 or complexity >= 0.40:
        specs.extend([
            "a_aa_b__a_aa_b__a_aa_b__",
            "aaa_b_a_aa_b_aaa_b_a_b__",
        ])
    if include_quads:
        specs.extend([
            "a_a_a_b_a_a_a_a_b_aaaab_",
            "a_a_a_b_a_a_a_a_b_aabba_",
        ])
    if include_doubles:
        specs.extend([
            "a_a_a_b_b_a_bb_bb_a_a_b_",
            "a_a___b_b___aa_aa_b_b_a_",
        ])
    return [_parse(sp, 24, p, s) for sp in specs]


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
    """Apply triplet / 6-8 / 3-4 phrases with call-and-response pairing and strict 0% guards."""
    eligible_idx = [
        i for i in range(len(out))
        if i not in touched
        and _is_compound_or_triplet_eligible(out[i], plans[i])
        and (_bar_allows_triples(plans[i]) or _bar_allows_doubles(plans[i]) or _bar_allows_quads(plans[i], out[i].bpm))
    ]
    if len(eligible_idx) < 2:
        return

    runs: list[list[int]] = []
    cur: list[int] = [eligible_idx[0]]
    for idx in eligible_idx[1:]:
        if idx == cur[-1] + 1 and (
            out[idx].numerator,
            out[idx].denominator,
            len(out[idx].notes),
            plans[idx].groove_phrase_cadence,
        ) == (
            out[cur[-1]].numerator,
            out[cur[-1]].denominator,
            len(out[cur[-1]].notes),
            plans[cur[-1]].groove_phrase_cadence,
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
            allow_doubles = _bar_allows_doubles(p)
            allow_quads = _bar_allows_quads(p, m.bpm)
            t_den = (p.groove_triple_density if p.groove_triple_density is not None else (0.5 if (p.max_groove_triples or 0) > 0 else 0.0)) if allow_triples else 0.0
            eff_den = max(t_den, p.groove_double_density, p.groove_quad_density if allow_quads else 0.0)
            if eff_den <= 0.0:
                continue
            if eff_den < 0.65 and ((pos // 2) % 2 == 1):
                continue

            comp = max(0.0, min(1.0, p.groove_triple_complexity))
            grid = len(m.notes)
            pair_shift = (pos // 2) % 2
            if (m.numerator, m.denominator) in ((6, 8), (3, 4)):
                pool = _compound_12_patterns(
                    m.numerator,
                    m.denominator,
                    allow_doubles,
                    comp,
                    include_triples=allow_triples,
                    include_quads=allow_quads,
                    syncopation=p.groove_syncopation_variety,
                    don_kat_balance=p.groove_don_kat_balance,
                )
                if not pool:
                    continue
                pat = pool[(seq + pair_shift) % len(pool)]
                step = max(1, grid // 12)
                for k12, code in enumerate(pat):
                    if k12 * step < grid:
                        m.notes[k12 * step] = code
                        for sub in range(1, step):
                            m.notes[k12 * step + sub] = 0
            else:
                pool24 = _triplet_24_patterns(
                    allow_doubles,
                    comp,
                    include_triples=allow_triples,
                    include_quads=allow_quads,
                    syncopation=p.groove_syncopation_variety,
                    don_kat_balance=p.groove_don_kat_balance,
                )
                if not pool24:
                    continue
                pat24 = pool24[(seq + pair_shift) % len(pool24)]
                step = max(1, grid // 24)
                for k24, code in enumerate(pat24):
                    if k24 * step < grid:
                        m.notes[k24 * step] = code
                        for sub in range(1, step):
                            m.notes[k24 * step + sub] = 0
            seq += 1


def _partition_runs_by_plan(
    indices: list[int],
    plans: list[MeasurePlan],
    min_len: int,
    break_before: set[int] | None = None,
) -> list[list[int]]:
    if not indices:
        return []
    runs: list[list[int]] = []
    cur: list[int] = [indices[0]]
    for idx in indices[1:]:
        prev = cur[-1]
        if (
            idx == prev + 1
            and idx not in (break_before or ())
            and plans[idx].groove_triple_style == plans[prev].groove_triple_style
            and plans[idx].groove_phrase_cadence == plans[prev].groove_phrase_cadence
        ):
            cur.append(idx)
        else:
            if len(cur) >= min_len:
                runs.append(cur)
            cur = [idx]
    if len(cur) >= min_len:
        runs.append(cur)
    return runs


def _place_phrase_in_run(
    out: list[ChartMeasure],
    plans: list[MeasurePlan],
    run: list[int],
    phrase_touched: set[int],
    pattern_seq: list[int],
    section_motifs=None,
) -> None:
    """Schedule multi-bar phrases within one style/cadence-consistent run."""
    cadence: PhraseCadence = plans[run[0]].groove_phrase_cadence
    seq_val = pattern_seq[0]

    def _apply_turnaround_bar(m_idx: int, slot_start: int = 8) -> None:
        p = plans[m_idx]
        m = out[m_idx]
        comp = max(0.0, min(1.0, p.groove_triple_complexity))
        bal = p.groove_don_kat_balance
        allow_t = _bar_allows_triples(p)
        allow_q = _bar_allows_quads(p, m.bpm)
        allow_s = _bar_allows_streams(p, m.bpm)
        allow_d = _bar_allows_doubles(p)
        step_u = max(1, len(m.notes) // 16)
        motif_seq,motif_bar = section_motifs.seed("turnaround",m_idx,(seq_val,m_idx)) if section_motifs else (seq_val,m_idx)

        if allow_q and (not allow_t or (motif_seq % 3 == 1 and p.groove_quad_density >= 0.35)):
            tags = _short_quad_turnarounds(comp, bal, allow_streams=allow_s)
        elif allow_t:
            allow_upbeat = _snare_upbeat_allowed(p, motif_bar, motif_seq)
            tags = _short_triple_turnarounds(comp, bal, allow_upbeat=allow_upbeat)
        elif allow_d:
            tags = _short_double_turnarounds(comp, bal)
        else:
            return
        tag = tags[motif_seq % len(tags)]
        _apply_half_measure_turnaround(m.notes, tag, step_u, start_slot16=slot_start)
        phrase_touched.add(m_idx)
        pattern_seq[0] += 1

    def _apply_full_or_pair(m1_idx: int, m2_idx: int | None, allow_two_bar: bool = True) -> None:
        p1 = plans[m1_idx]
        m1 = out[m1_idx]
        allow_t = _bar_allows_triples(p1)
        allow_d = _bar_allows_doubles(p1)
        allow_q = _bar_allows_quads(p1, m1.bpm)
        allow_s = _bar_allows_streams(p1, m1.bpm)
        if not (allow_t or allow_d or allow_q):
            return

        # Doubles NEVER replace a full bar on their own ? only Beat 3..4 turnarounds at end of phrase
        if not allow_t and not allow_q:
            if allow_d:
                target_m = m2_idx if m2_idx is not None else m1_idx
                _apply_turnaround_bar(target_m, slot_start=8)
            return

        motif_seq = section_motifs.seed(("full_phrase",m2_idx is not None and allow_two_bar),m1_idx,pattern_seq[0],partner=m2_idx if allow_two_bar else None) if section_motifs else pattern_seq[0]
        pat1, pat2 = _build_bar_motif_pair(
            p1, m1.bpm, motif_seq,
            allow_triples=allow_t, allow_doubles=allow_d,
            allow_quads=allow_q, allow_streams=allow_s,
        )
        pattern_seq[0] += 1
        t_den = p1.groove_triple_density if p1.groove_triple_density is not None else 0.0
        max_den = max(t_den, p1.groove_double_density, p1.groove_quad_density if allow_q else 0.0)

        if 0.0 < max_den < 0.45 and (p1.max_groove_triples or 0) == 0:
            target_m = m2_idx if m2_idx is not None else m1_idx
            _apply_turnaround_bar(target_m, slot_start=8)
            return

        _apply_full_measure_phrase(m1.notes, pat1, max(1, len(m1.notes) // 16))
        phrase_touched.add(m1_idx)

        if allow_two_bar and m2_idx is not None:
            p2 = plans[m2_idx]
            if (
                _bar_allows_triples(p2) == allow_t
                and (_bar_allows_quads(p2, out[m2_idx].bpm) or not allow_q)
            ):
                _apply_full_measure_phrase(out[m2_idx].notes, pat2, max(1, len(out[m2_idx].notes) // 16))
                phrase_touched.add(m2_idx)

    if cadence == "turnaround":
        for pos in range(0, len(run), 4):
            block_end = min(len(run), pos + 4)
            if block_end - pos < 2:
                continue
            end_m = run[block_end - 1]
            p_end = plans[end_m]
            eff_den = max(
                p_end.groove_triple_density or 0.0,
                p_end.groove_double_density,
                p_end.groove_quad_density if _bar_allows_quads(p_end, out[end_m].bpm) else 0.0,
            )
            if eff_den < 0.40 and ((pos // 4) % 2 == 0):
                continue
            _apply_turnaround_bar(end_m, slot_start=8)
        return

    if cadence == "escalate_4bar":
        for pos in range(0, len(run), 4):
            block_end = min(len(run), pos + 4)
            blen = block_end - pos
            if blen < 2:
                continue
            if blen >= 3:
                _apply_turnaround_bar(run[pos + 1], slot_start=8)
            climax_m = run[block_end - 1]
            _apply_full_or_pair(climax_m, None, allow_two_bar=False)
        return

    if cadence == "call_resp_8bar":
        for pos in range(0, len(run), 8):
            block_end = min(len(run), pos + 8)
            blen = block_end - pos
            if blen < 2:
                continue
            if blen >= 4:
                _apply_full_or_pair(run[pos + 2], run[pos + 3], allow_two_bar=(blen >= 4))
            elif blen >= 2:
                _apply_turnaround_bar(run[pos + 1], slot_start=8)
            if blen >= 7:
                _apply_full_or_pair(run[pos + 6], run[pos + 7] if blen >= 8 else None, allow_two_bar=(blen >= 8))
        return

    if cadence == "asymmetric":
        pos = 0
        step_mode = 0
        while pos < len(run):
            rem = len(run) - pos
            if rem < 2:
                break
            mode = step_mode % 4
            if mode == 0 and rem >= 3:
                _apply_turnaround_bar(run[pos + 1], slot_start=8)
                pos += 3
            elif mode == 1 and rem >= 4:
                _apply_turnaround_bar(run[pos + 1], slot_start=8)
                _apply_full_or_pair(run[pos + 2], None, allow_two_bar=False)
                pos += 4
            elif mode == 2 and rem >= 4:
                _apply_full_or_pair(run[pos + 2], run[pos + 3], allow_two_bar=True)
                pos += 4
            else:
                chunk = min(3, rem)
                _apply_full_or_pair(run[pos + chunk - 1], None, allow_two_bar=False)
                pos += chunk
            step_mode += 1
        return

    # classic_4bar
    for pos in range(0, len(run), 4):
        block_end = min(len(run), pos + 4)
        block_len = block_end - pos
        if block_len < 2:
            continue
        phrase_start = pos + 2 if block_len >= 3 else pos + 1
        if section_motifs:
            # One phrase per existing block as before. When a fill removed
            # an earlier bar, prefer the previously selected GP-relative
            # launch rather than counting from the shifted eligible run.
            pair_default=phrase_start+1<block_end
            choices=[]
            for k in range(pos,block_end):
                if (k+1<block_end)!=pair_default:continue
                i=run[k]; partner=run[k+1] if pair_default else None
                if not _bar_allows_triples(plans[i]) and not _bar_allows_quads(plans[i],out[i].bpm):
                    continue
                if section_motifs.has_choice(("full_phrase",pair_default),i,partner):
                    choices.append(k)
            if choices:
                remembered=min(choices,key=lambda k:(abs(k-phrase_start),k))
                if remembered!=phrase_start:
                    section_motifs.stats["shifted_phrases"]+=1
                    phrase_start=remembered
        m1_idx = run[phrase_start]
        p1 = plans[m1_idx]
        if not _bar_allows_triples(p1) and not _bar_allows_quads(p1, out[m1_idx].bpm):
            if p1.groove_double_density > 0.0:
                end_m = run[block_end - 1]
                if p1.groove_double_density >= 0.45 or ((end_m // 4) % 2 == 1):
                    _apply_turnaround_bar(end_m, slot_start=8)
            continue
        m2_idx = run[phrase_start + 1] if phrase_start + 1 < block_end else None
        _apply_full_or_pair(m1_idx, m2_idx, allow_two_bar=True)


def apply_groove_triples(
    measures: list[ChartMeasure],
    drum_candidates: dict[tuple[int, int], PlacedCandidate],
    plans: list[MeasurePlan],
    difficulty: DifficultyLevel,
    *,
    protected_bars: set[int] | None = None,
    break_before: set[int] | None = None,
    section_motifs=None,
) -> list[ChartMeasure]:
    """Inject Hori-playtested Doubles, Triples, Quads, 5-note resolutions & multi-bar phrases."""
    if not measures or not plans or len(plans) != len(measures):
        return measures

    has_any_triple = any(_bar_allows_triples(p) for p in plans)
    has_any_double = any(_bar_allows_doubles(p) for p in plans)
    has_any_quad = any(_bar_allows_quads(p, measures[i].bpm) for i, p in enumerate(plans))
    if not has_any_triple and not has_any_double and not has_any_quad:
        return measures

    if section_motifs and not section_motifs.reference:
        section_motifs=None
    if section_motifs:
        break_before=set(break_before or ())|section_motifs.breaks
    def phase(i):
        return section_motifs.phase_index(i) if section_motifs else i
    def select(candidates,total,cap,ramp):
        result=_select_weighted_bars(candidates,total,cap,ramp)
        return section_motifs.choose(candidates,result) if section_motifs else result

    out = [m.model_copy(deep=True) for m in measures]
    # Authored MIDI fills are not synthetic groove-pattern targets.
    phrase_touched: set[int] = set(protected_bars or ())

    # 1. Multi-bar & Full-Measure Phrases (full_phrases, hybrid, universal)
    phrase_indices = [
        i for i in range(len(out))
        if i not in phrase_touched
        and (plans[i].groove_triple_style in ("full_phrases", "hybrid", "universal"))
        and _is_phrase_groove_bar(out[i], plans[i])
        and (_bar_allows_triples(plans[i]) or _bar_allows_doubles(plans[i]) or _bar_allows_quads(plans[i], out[i].bpm))
    ]
    min_phrase_run = 2 if any(p.groove_triple_style == "universal" for p in plans) else 3
    phrase_runs = _partition_runs_by_plan(phrase_indices, plans, min_len=min_phrase_run, break_before=break_before)
    if phrase_indices and not phrase_runs:
        phrase_runs = _partition_runs_by_plan(
            [i for i in phrase_indices if plans[i].groove_triple_style == "universal"],
            plans,
            min_len=2, break_before=break_before,
        )

    pattern_seq = [0]
    for run in phrase_runs:
        _place_phrase_in_run(out, plans, run, phrase_touched, pattern_seq, section_motifs)

    # 2. Pocket Triples, Hori-Safe Quads & End-of-Phrase Doubles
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
        by_group: dict[tuple[float | None, int | None, float], list[tuple[int, bool]]] = {}
        for m_idx, is_p in triple_cands:
            p = plans[m_idx]
            key = (p.groove_triple_density, p.max_groove_triples, p.groove_triple_ramp)
            by_group.setdefault(key, []).append((m_idx, is_p))

        selected_triple_bars: list[int] = []
        for (g_den, g_cap, g_ramp), grp_cands in by_group.items():
            if g_cap is not None:
                if g_cap > 0:
                    selected_triple_bars.extend(select(grp_cands, len(out), g_cap, g_ramp))
            elif g_den is not None and g_den > 0.0:
                t_cap = len(grp_cands) if g_den >= 0.999 else max(1, round(len(grp_cands) * g_den))
                selected_triple_bars.extend(select(grp_cands, len(out), t_cap, g_ramp))

        for seq_idx, m_idx in enumerate(sorted(set(selected_triple_bars))):
            plan = plans[m_idx]
            if not _bar_allows_triples(plan):
                continue
            comp = max(0.0, min(1.0, plan.groove_triple_complexity))
            nxt_m = out[m_idx + 1] if m_idx + 1 < len(out) else None
            motif_seq,motif_bar=section_motifs.seed("pocket_triple",m_idx,(seq_idx,m_idx)) if section_motifs else (seq_idx,m_idx)
            allow_upbeat = _snare_upbeat_allowed(plan, motif_bar, motif_seq)
            if plan.groove_triple_style == "universal" and not _is_eligible_bar(out[m_idx], nxt_m, plan, difficulty, universal_mode=False):
                tags = _short_triple_turnarounds(comp, plan.groove_don_kat_balance, allow_upbeat=allow_upbeat)
                tag = tags[(motif_seq + motif_bar) % len(tags)]
                _apply_half_measure_turnaround(out[m_idx].notes, tag, max(1, len(out[m_idx].notes) // 16))
                triple_touched.add(m_idx)
            elif _apply_pocket_to_measure(
                out[m_idx], nxt_m, comp, motif_seq + motif_bar, difficulty,
                prefer_second=(motif_seq % 2 == 1),
                allow_snare_upbeat=allow_upbeat,
                don_kat_balance=plan.groove_don_kat_balance,
                fallback_snare_upbeat=(plan.snare_upbeat_triple_chance > 0.0),
            ):
                triple_touched.add(m_idx)

    # 2b. Pocket Quads (strictly Q1 Beat-4 pickups or S1-S3 5-note downbeat resolutions)
    quad_cands = [
        (m_idx, (phase(m_idx) % 4 == 3) or is_p)
        for m_idx, is_p in cands
        if _bar_allows_quads(plans[m_idx], out[m_idx].bpm)
        and m_idx not in triple_touched
        and len(out[m_idx].notes) in (16, 32)
        and not (len(out[m_idx].notes) == 32 and out[m_idx].bpm < 135.0)
    ]
    if quad_cands:
        by_qgroup: dict[tuple[float, float], list[tuple[int, bool]]] = {}
        for m_idx, is_p in quad_cands:
            p = plans[m_idx]
            by_qgroup.setdefault((p.groove_quad_density, p.groove_triple_ramp), []).append((m_idx, is_p))
        for (q_den, q_ramp), grp in by_qgroup.items():
            q_cap = len(grp) if q_den >= 0.999 else max(1, round(len(grp) * q_den * 0.65))
            for seq_idx, m_idx in enumerate(select(grp, len(out), q_cap, q_ramp)):
                plan = plans[m_idx]
                nxt_m = out[m_idx + 1] if m_idx + 1 < len(out) else None
                step_u = max(1, len(out[m_idx].notes) // 16)
                motif_seq,motif_bar=section_motifs.seed("pocket_quad",m_idx,(seq_idx,m_idx)) if section_motifs else (seq_idx,m_idx)
                if _try_apply_quad_pocket(
                    out[m_idx].notes,
                    nxt_m.notes if nxt_m else None,
                    step_u,
                    plan.groove_triple_complexity,
                    plan.groove_don_kat_balance,
                    motif_seq + motif_bar,
                ):
                    triple_touched.add(m_idx)

    # 3. Decoupled Doubles ? heavily weighted toward end-of-phrase A5 turnarounds & Beat 4 A1/A2 pickups
    dbl_cands = [
        (m_idx, (phase(m_idx) % 4 == 3))
        for m_idx, is_p in cands
        if _bar_allows_doubles(plans[m_idx])
        and len(out[m_idx].notes) in (16, 32)
        and not (len(out[m_idx].notes) == 32 and out[m_idx].bpm < 135.0)
        and (m_idx not in triple_touched or (phase(m_idx) % 4 == 3))
    ]
    if dbl_cands:
        by_dgroup: dict[tuple[float, float], list[tuple[int, bool]]] = {}
        for m_idx, is_p in dbl_cands:
            p = plans[m_idx]
            by_dgroup.setdefault((p.groove_double_density, p.groove_triple_ramp), []).append((m_idx, is_p))
        for (d_den, d_ramp), grp in by_dgroup.items():
            # Restrict standalone decoupled doubles to phrase-ending bars (phase(m_idx) % 4 == 3) when available
            end_grp = [(m, is_p) for m, is_p in grp if (phase(m) % 4 == 3)]
            active_grp = end_grp if end_grp else grp
            d_cap = len(active_grp) if d_den >= 0.999 else max(1, round(len(active_grp) * d_den * 0.55))
            for seq_idx, m_idx in enumerate(select(active_grp, len(out), d_cap, d_ramp)):
                plan = plans[m_idx]
                if not _bar_allows_doubles(plan):
                    continue
                comp = max(0.0, min(1.0, plan.groove_triple_complexity))
                step_u = max(1, len(out[m_idx].notes) // 16)
                motif_seq,motif_bar=section_motifs.seed("pocket_double",m_idx,(seq_idx,m_idx)) if section_motifs else (seq_idx,m_idx)
                # Prefer A5 Beat 3..4 turnaround at phrase ends; occasional A1/A2 Beat 4 pickup on non-phrase-end bars
                if (phase(m_idx) % 4 == 3) or (motif_seq % 3 != 2):
                    dbl_tags = _short_double_turnarounds(comp, plan.groove_don_kat_balance)
                    tag = dbl_tags[(motif_seq + motif_bar) % len(dbl_tags)]
                    _apply_half_measure_turnaround(out[m_idx].notes, tag, step_u, start_slot16=8)
                else:
                    if not _apply_beat4_double_pickup(out[m_idx].notes, step_u, plan.groove_don_kat_balance, motif_seq + motif_bar):
                        dbl_tags = _short_double_turnarounds(comp, plan.groove_don_kat_balance)
                        tag = dbl_tags[(motif_seq + motif_bar) % len(dbl_tags)]
                        _apply_half_measure_turnaround(out[m_idx].notes, tag, step_u, start_slot16=8)

    _apply_compound_triplet_grooves(out, plans, phrase_touched | triple_touched)
    return out
