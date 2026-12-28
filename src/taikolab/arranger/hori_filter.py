"""Hori ergonomics filter with multi-drum fill rolls, climax balloons, and Easy rests."""

from __future__ import annotations

import statistics
from bisect import bisect_left

from taikolab.arranger.mapper_drums import PlacedCandidate
from taikolab.arranger.drum_fidelity import authored_candidate_cells, MIN_AUTHORED_GAP
from taikolab.arranger.phrase_placement import EVIDENCE_STYLES, prioritize_phrases
from taikolab.arranger.quantizer import MeasureSlot
from taikolab.arranger.section_builder import MeasurePlan, source_allowed_at_time
from taikolab.config import AppConfig
from taikolab.schemas import ChartMeasure, DifficultyLevel, SongAnalysis, SongOverrides, TaikoNote

_MIN_ROLL_SPACING_MEASURES = 4


def _slot_time(slot: MeasureSlot, s_idx: int) -> float:
    dur = slot.end_sec - slot.start_sec
    return slot.start_sec + (s_idx / float(slot.grid_size)) * dur


def _is_on_strong_subdivision(s_idx: int, grid_size: int, numerator: int = 4, denominator: int = 4) -> bool:
    if numerator == 6 and denominator == 8:
        step = max(1, grid_size // 2)
    elif numerator == 12 and denominator == 8:
        step = max(1, grid_size // 4)
    else:
        step = max(1, grid_size // max(1, numerator))
    return (s_idx % step) == 0


def _rhythm_priority(slot, plan, difficulty, s_idx):
    if plan.free_timing:
        return 0.0
    if difficulty not in ("easy", "normal"):
        return 0.50 if _is_on_strong_subdivision(s_idx, slot.grid_size, slot.numerator, slot.denominator) else 0.0
    if s_idx == 0:
        return 2.5 if difficulty == "easy" else 1.5
    # Exact pulse positions. 6/8, 9/8, 12/8 use dotted-quarter
    # pulses; irregular meters retain quarter/eighth pulse geometry.
    n,d=slot.numerator,slot.denominator
    pulses=n//3 if d==8 and n>=6 and n%3==0 else n
    if (s_idx*pulses)%max(1,slot.grid_size)==0:
        return 0.95 if difficulty=="easy" else 0.70
    return 0.0


def _find_fill_roll_span(
    bar_dict: dict[int, PlacedCandidate],
    slot: MeasureSlot,
    min_duration_sec: float,
) -> tuple[int, int, int, float, float] | None:
    """Return (start_slot, end_slot, hit_count, span_sec, avg_priority) for late-bar drum fills."""
    min_hits = 5
    max_span_sec = slot.end_sec - slot.start_sec
    drum_events = sorted(
        (
            (s_idx, candidate)
            for s_idx, candidate in bar_dict.items()
            if candidate.source.startswith("drum:")
        ),
        key=lambda item: item[1].time_sec,
    )
    best: tuple[int, int, int, int, float, float] | None = None

    for start_idx in range(len(drum_events)):
        previous_source = ""
        source_run = 0
        longest_source_run = 0
        fill_voice_hits = 0
        prio_sum = 0.0
        for end_idx in range(start_idx, len(drum_events)):
            start_time = drum_events[start_idx][1].time_sec
            end_time = drum_events[end_idx][1].time_sec
            if end_time - start_time > max_span_sec:
                break
            if end_idx > start_idx and end_time - drum_events[end_idx - 1][1].time_sec > 0.18:
                break

            source = drum_events[end_idx][1].source.partition(":")[2]
            if source in ("snare", "tom"):
                fill_voice_hits += 1
            prio_sum += drum_events[end_idx][1].priority
            source_run = source_run + 1 if source == previous_source else 1
            previous_source = source
            longest_source_run = max(longest_source_run, source_run)

            hit_count = end_idx - start_idx + 1
            span = end_time - start_time
            # Must contain active snare/tom fill hits (never plain kick gallops)
            is_fill = fill_voice_hits >= 3 and (longest_source_run >= 3 or fill_voice_hits >= 4)
            if (
                hit_count < min_hits
                or span < min_duration_sec
                or not is_fill
                or drum_events[end_idx][0] < int(slot.grid_size * 0.60)
            ):
                continue

            avg_prio = prio_sum / hit_count
            proposal = (
                hit_count,
                end_idx - start_idx,
                drum_events[start_idx][0],
                drum_events[end_idx][0],
                span,
                avg_prio,
            )
            if best is None or proposal[:2] > best[:2]:
                best = proposal

    if best is None:
        return None
    return best[2], best[3], best[0], best[4], best[5]


def _measure_mean_energy(analysis: SongAnalysis | None, slot: MeasureSlot) -> float | None:
    if analysis is None or not analysis.energy_curve:
        return None
    pts = [
        max(p.drums_rms, p.guitar_rms, p.vocals_rms)
        for p in analysis.energy_curve
        if slot.start_sec <= p.time_sec < slot.end_sec
    ]
    if not pts:
        return None
    return sum(pts) / len(pts)


def _compute_song_drum_stats(
    analysis: SongAnalysis | None,
    slots: list[MeasureSlot],
) -> tuple[float, dict[int, tuple[int, int, float, float]]]:
    """Compute (median_active_bar_hits, {m_idx: (total_hits, hand_hits, hand_ratio, rel_density)})."""
    if analysis is None or not analysis.drum_hits or not slots:
        return 6.0, {}

    stats: dict[int, tuple[int, int, float, float]] = {}
    bar_counts: list[int] = []

    for m_idx, slot in enumerate(slots):
        bar_hits = [
            h
            for h in analysis.drum_hits
            if slot.start_sec <= h.time_sec < slot.end_sec and h.drum_class not in ("hihat", "ride")
        ]
        tot = len(bar_hits)
        hands = sum(1 for h in bar_hits if h.drum_class in ("snare", "tom"))
        if tot >= 3:
            bar_counts.append(tot)
        stats[m_idx] = (tot, hands, (hands / float(max(1, tot))), 1.0)

    med_hits = float(statistics.median(bar_counts)) if bar_counts else 6.0
    med_hits = max(4.0, med_hits)

    for m_idx in stats:
        tot, hands, h_ratio, _ = stats[m_idx]
        stats[m_idx] = (tot, hands, h_ratio, (tot / med_hits))

    return med_hits, stats


def _is_section_transition_bar(
    m_idx: int,
    slots: list[MeasureSlot],
    plans: list[MeasurePlan],
    analysis: SongAnalysis | None,
) -> tuple[bool, bool]:
    """Return (precedes_boundary_or_4bar_turnaround, precedes_chorus_or_solo_drop)."""
    is_4bar = ((m_idx + 1) % 4 == 0)
    if m_idx + 1 >= len(slots):
        return is_4bar, False
    cur_mode = plans[m_idx].follow_mode
    nxt_mode = plans[m_idx + 1].follow_mode
    mode_switch = cur_mode != nxt_mode
    drop_into_chorus = False
    if analysis and analysis.gp_hints and analysis.gp_hints.sections:
        nxt_t = slots[m_idx + 1].start_sec
        for sec in analysis.gp_hints.sections:
            if sec.time_sec is not None and abs(sec.time_sec - nxt_t) <= 0.35:
                mode_switch = True
                if sec.role in ("chorus", "solo"):
                    drop_into_chorus = True
                break
    return (is_4bar or mode_switch), drop_into_chorus


def _find_sustained_break_roll(
    m_idx: int,
    bar_dict: dict[int, PlacedCandidate],
    slot: MeasureSlot,
    plan: MeasurePlan,
    analysis: SongAnalysis | None,
    min_duration_sec: float,
    overrides: SongOverrides | None = None,
) -> tuple[int, int, int, float, float] | None:
    """Offer a longer roll ONLY on true drum-free vocal holds (>=0.75s) right at a break/transition."""
    if plan.rhythm_sources is not None and plan.follow_mode not in ("vocals", "drums_vocals", "vocals_guitar", "all_balanced"):
        return None
    if analysis is None or plan.low_energy_guitar or len(bar_dict) > 2:
        return None
    real_bar_drums = sum(
        1 for h in analysis.drum_hits
        if slot.start_sec <= h.time_sec < slot.end_sec and h.drum_class not in ("hihat", "ride")
    )
    if real_bar_drums > 1:
        return None
    sustained = [
        ev for ev in analysis.vocal_events
        if slot.start_sec <= ev.time_sec < slot.end_sec and ev.duration_sec >= max(0.75, min_duration_sec)
        and source_allowed_at_time("vocals", ev.time_sec, plan, overrides)
    ]
    if not sustained:
        return None
    ev = max(sustained, key=lambda e: e.duration_sec)
    dur = max(0.1, slot.end_sec - slot.start_sec)
    start_slot = max(0, min(slot.grid_size - 6, int(round(((ev.time_sec - slot.start_sec) / dur) * slot.grid_size))))
    end_slot = min(slot.grid_size - 2, start_slot + max(5, int(round((min(ev.duration_sec, dur * 0.75) / dur) * slot.grid_size))))
    if end_slot <= start_slot + 4:
        return None
    span = _slot_time(slot, end_slot) - _slot_time(slot, start_slot)
    if span < max(0.55, min_duration_sec):
        return None
    return start_slot, end_slot, 5, span, 0.78


def build_ergonomic_measures_with_balloons(
    candidates: dict[tuple[int, int], PlacedCandidate],
    slots: list[MeasureSlot],
    plans: list[MeasurePlan],
    cfg: AppConfig,
    difficulty: DifficultyLevel,
    analysis: SongAnalysis | None = None,
    overrides: SongOverrides | None = None,
    *, protected_phrase_bars: set[int] | None = None,
    audit=None,
    roll_evidence_report=None,
) -> tuple[list[ChartMeasure], list[int]]:
    """Apply Hori limits, phrasing, multi-drum fill rolls, and climax balloons."""
    from .roll_evidence import RollEvidence
    from collections import Counter
    evidence = RollEvidence(slots, analysis)
    rejected_rolls = Counter()
    accepted_rolls = Counter()
    med_bar_hits, bar_drum_stats = _compute_song_drum_stats(analysis, slots)
    by_measure: list[dict[int, PlacedCandidate]] = [{} for _ in slots]
    for (m_idx, s_idx), cand in candidates.items():
        if 0 <= m_idx < len(slots):
            by_measure[m_idx][s_idx] = cand

    roll_measures: set[int] = set()
    for m_idx, (slot, plan) in enumerate(zip(slots, plans)):
        # Explicit chaos-roll source mode remains available. Dense blast
        # detection no longer automatically converts a bar into a roll.
        if plan.is_blast_zone and plan.follow_mode != "chaos_roll":
            rejected_rolls["auto_blast_simplified"] += 1
        if plan.follow_mode == "chaos_roll":
            bar_dur = slot.end_sec - slot.start_sec
            if bar_dur >= cfg.hori.min_roll_duration_sec * 0.8 and len(by_measure[m_idx]) >= 4:
                roll_measures.add(m_idx)

    lower_downbeat_candidates={i for i,(slot,plan) in enumerate(zip(slots,plans))
                              if not plan.free_timing and i not in roll_measures and 0 in by_measure[i]}
    recovery_downbeats=0
    if difficulty == "easy":
        active_streak = 0
        for m_idx in range(len(slots)):
            if plans[m_idx].low_energy_guitar:
                active_streak = 0
                continue
            if len(by_measure[m_idx]) > 0:
                active_streak += 1
                if active_streak > 2:
                    # Keep the real downbeat if the selected source already
                    # supplied one, but leave the rest of this recovery bar empty.
                    hit=by_measure[m_idx].get(0)
                    if (hit is not None and not plans[m_idx].free_timing
                            and m_idx not in roll_measures):
                        by_measure[m_idx]={0:hit}
                        recovery_downbeats+=1
                    else:
                        by_measure[m_idx] = {}
                    active_streak = 0
            else:
                active_streak = 0

    roll_candidates: list[tuple[int, int, int, int, float, float]] = []
    has_roll_density = any(plan.fill_roll_density is not None and plan.fill_roll_density > 0.0 for plan in plans)
    roll_cap = max((plan.max_fill_rolls for plan in plans), default=0)
    if roll_cap > 0 or has_roll_density:
        for m_idx, (slot, bar_dict) in enumerate(zip(slots, by_measure)):
            if m_idx in roll_measures or not bar_dict:
                continue
            plan = plans[m_idx]
            if plan.fill_roll_density is not None and plan.fill_roll_density <= 0.0:
                continue
            if plan.fill_roll_density is None and plan.max_fill_rolls <= 0:
                continue

            # Relative drum fill filter: steady groove bars are strictly excluded!
            tot_h, hand_h, hand_ratio, rel_d = bar_drum_stats.get(m_idx, (len(bar_dict), 0, 0.0, 1.0))
            is_fill_outlier = (
                hand_h >= 4
                and hand_ratio >= 0.58
                and (rel_d >= 1.25 or hand_h >= 6)
            )

            found = None
            if evidence.kinds[m_idx] in ("repeating_groove", "mixed_blast"):
                rejected_rolls[evidence.kinds[m_idx]] += 1
                continue
            if hand_h >= 4 or plan.gp_tremolo:
                found = _find_fill_roll_span(
                    bar_dict,
                    slot,
                    cfg.hori.min_roll_duration_sec,
                )
            if found is None and plan.gp_tremolo and len(bar_dict) >= 3:
                keys = sorted(bar_dict)
                s0, s1 = keys[0], min(slot.grid_size - 2, keys[-1])
                if s1 > s0 + 1:
                    sp = _slot_time(slot, s1) - _slot_time(slot, s0)
                    if sp >= cfg.hori.min_roll_duration_sec:
                        found = (s0, s1, len(keys), sp, 0.86)
            if found is not None:
                valid, reason = evidence.window(m_idx, _slot_time(slot, found[0]), _slot_time(slot, found[1]))
                if not valid:
                    rejected_rolls[reason] += 1
                    found = None
                else:
                    accepted_rolls["hand_fill_candidates"] += 1
            if found is None:
                found = _find_sustained_break_roll(
                    m_idx, bar_dict, slot, plan, analysis, cfg.hori.min_roll_duration_sec, overrides
                )
            if found is not None:
                start_slot, end_slot, hit_count, span_sec, avg_prio = found
                bar_dur = slot.end_sec - slot.start_sec
                eighth_sec = bar_dur / max(1.0, slot.numerator * (8.0 / slot.denominator))
                required_pause = max(0.220, 1.5 * eighth_sec)

                next_bar_time = next(
                    (
                        _slot_time(slots[other_m], other_s)
                        for other_m in range(m_idx + 1, len(slots))
                        for other_s in sorted(by_measure[other_m])
                    ),
                    None,
                )
                if next_bar_time is not None:
                    while (
                        end_slot > start_slot + 1
                        and (next_bar_time - _slot_time(slot, end_slot)) < required_pause - 1e-6
                    ):
                        end_slot -= 1
                    span_sec = _slot_time(slot, end_slot) - _slot_time(slot, start_slot)
                    if span_sec < cfg.hori.min_roll_duration_sec - 1e-6:
                        continue
                    if (next_bar_time - _slot_time(slot, end_slot)) < required_pause - 1e-6:
                        continue

                roll_candidates.append((m_idx, start_slot, end_slot, hit_count, span_sec, avg_prio))

    spaced_rolls: list[tuple[int, int, int, int, float, float]] = []
    for candidate in roll_candidates:
        if not spaced_rolls or candidate[0] - spaced_rolls[-1][0] >= _MIN_ROLL_SPACING_MEASURES:
            spaced_rolls.append(candidate)

    # Resolve target roll count from density % when fill_roll_density is set (unless legacy cap > 0 is explicitly set)
    density_cands = [c for c in spaced_rolls if plans[c[0]].fill_roll_density is not None and plans[c[0]].max_fill_rolls <= 0]
    if density_cands and roll_cap <= 0:
        avg_den = sum(plans[c[0]].fill_roll_density or 0.0 for c in density_cands) / len(density_cands)
        effective_cap = 0 if avg_den <= 0.0 else (len(spaced_rolls) if avg_den >= 0.999 else max(1, round(len(spaced_rolls) * avg_den)))
        roll_cap = effective_cap
    else:
        effective_cap = roll_cap

    if len(spaced_rolls) > effective_cap:
        last_idx = len(spaced_rolls) - 1
        if roll_cap <= 0:
            spaced_rolls = []
            base_indices = []
        elif roll_cap == 1:
            base_indices = [round(last_idx / 2)]
        else:
            base_indices = [round(i * last_idx / (roll_cap - 1)) for i in range(roll_cap)]

        def _cand_score(cand: tuple[int, int, int, int, float, float]) -> float:
            cm_idx, _, _, _, _, c_prio = cand
            is_turn, is_drop = _is_section_transition_bar(cm_idx, slots, plans, analysis)
            span_s = cand[4]
            _, hand_h, hand_r, rel_d = bar_drum_stats.get(cm_idx, (0, 0, 0.0, 1.0))
            return (
                c_prio
                + 1.6 * min(2.5, rel_d)
                + 1.2 * hand_r
                + 0.35 * min(1.0, span_s / 0.70)
                + (0.35 if is_drop else (0.15 if is_turn else 0.0))
                + (0.20 if plans[cm_idx].gp_tremolo else 0.0)
            )

        used: set[int] = set()
        selected_indices: list[int] = []
        for pos_idx, anchor in enumerate(base_indices):
            prev_bound = (selected_indices[-1] + 1) if selected_indices else 0
            next_bound = (base_indices[pos_idx + 1] - 1) if pos_idx + 1 < len(base_indices) else last_idx
            best_i = anchor
            best_s = _cand_score(spaced_rolls[anchor])
            for cand_i in range(max(prev_bound, anchor - 1), min(next_bound, anchor + 1) + 1):
                if cand_i in used:
                    continue
                s = _cand_score(spaced_rolls[cand_i])
                if s > best_s + 0.05:
                    best_s = s
                    best_i = cand_i
            used.add(best_i)
            selected_indices.append(best_i)
        spaced_rolls = [spaced_rolls[i] for i in sorted(selected_indices)]

    fill_roll_types: dict[int, tuple[int, int, int]] = {}
    balloon_counts: list[int] = []
    max_balloons = 0 if difficulty == "easy" else (max(2, (roll_cap + 1) // 2) if difficulty in ("oni", "ura") else max(1, roll_cap // 2))
    balloons_used = 0

    for m_idx, start_slot, end_slot, hit_count, span_sec, avg_prio in spaced_rolls:
        next_bar_crash = (
            m_idx + 1 < len(slots)
            and any(
                cand.source in ("drum:crash", "drum:slam")
                for s_i, cand in by_measure[m_idx + 1].items()
                if s_i <= 2
            )
        )
        energy_jump = False
        if m_idx + 1 < len(slots):
            e_cur = _measure_mean_energy(analysis, slots[m_idx])
            e_next = _measure_mean_energy(analysis, slots[m_idx + 1])
            if e_cur is not None and e_next is not None and (e_next - e_cur) >= 0.15:
                energy_jump = True

        _, drops_to_chorus = _is_section_transition_bar(m_idx, slots, plans, analysis)
        is_climax_balloon = (
            balloons_used < max_balloons
            and span_sec >= 0.45
            and (hit_count >= 6 or plans[m_idx].gp_tremolo)
            and avg_prio >= 0.70
            and (next_bar_crash or energy_jump or drops_to_chorus or plans[m_idx].gp_tremolo)
        )
        if is_climax_balloon:
            kusu_den = plans[m_idx].kusudama_density
            finale_threshold = int(len(slots) * max(0.0, 1.0 - kusu_den))
            use_kusudama = (
                kusu_den > 0.0
                and len(slots) >= 6
                and (kusu_den >= 0.99 or m_idx >= finale_threshold)
            )
            if use_kusudama:
                roll_code = TaikoNote.KUSUDAMA.value
                balloon_counts.append(max(8, min(30, int(round(span_sec * 13.0)))))
            else:
                roll_code = TaikoNote.BALLOON.value
                balloon_counts.append(max(5, min(22, int(round(span_sec * 11.0)))))
            balloons_used += 1
        elif difficulty in ("hard", "oni", "ura") and avg_prio >= 0.90 and span_sec >= 0.65 and hit_count >= 7:
            roll_code = TaikoNote.BIG_DRUMROLL.value
        else:
            roll_code = TaikoNote.DRUMROLL.value

        fill_roll_types[m_idx] = (start_slot, end_slot, roll_code)
        for s_idx in range(start_slot, end_slot + 1):
            by_measure[m_idx].pop(s_idx, None)

    if roll_evidence_report is not None:
        densities = [p.fill_roll_density for p in plans if p.fill_roll_density is not None]
        roll_evidence_report.update({
            "source_bar_types": dict(Counter(evidence.kinds)),
            "requested_density": (getattr(overrides,"fill_roll_density_by_course",{}) or {}).get(difficulty),
            "planned_density_range": [min(densities),max(densities)] if densities else None,
            "legacy_roll_caps": sorted({p.max_fill_rolls for p in plans}),
            "legacy_candidates": len(roll_candidates),
            "legacy_selected": len(fill_roll_types),
            "explicit_chaos_bars": len(roll_measures),
            "accepted": dict(accepted_rolls),
            "rejections": dict(rejected_rolls),
            "selected_bars": [i+1 for i in sorted(fill_roll_types)],
        })
        print(f"[TaikoLab Roll Evidence] {difficulty}: {roll_evidence_report}",flush=True)
    if audit is not None:
        audit.pool("roll_pool", by_measure, roll_measures)
    items: list[tuple[float, float, int, int, PlacedCandidate]] = []
    for m_idx, bar_dict in enumerate(by_measure):
        if m_idx in roll_measures:
            continue
        grid_sz = slots[m_idx].grid_size
        num_m, den_m = slots[m_idx].numerator, slots[m_idx].denominator
        for s_idx, cand in bar_dict.items():
            t = _slot_time(slots[m_idx], s_idx)
            beat_bonus = _rhythm_priority(slots[m_idx], plans[m_idx], difficulty, s_idx)
            items.append((cand.priority + beat_bonus, t, m_idx, s_idx, cand))

    items.sort(key=lambda x: (-x[0], x[1]))

    accepted_times: list[float] = []
    accepted_authored_times: set[float] = set()
    protected_attacks = authored_candidate_cells(candidates, slots, plans, overrides, analysis)
    kept: list[tuple[float, int, int, PlacedCandidate]] = []
    for _, t, m_idx, s_idx, cand in items:
        min_gap_sec = plans[m_idx].min_gap_ms / 1000.0
        pos = bisect_left(accepted_times, t)
        too_close = False
        authored = (m_idx, s_idx) in protected_attacks
        # Relax the generic course gap only for two distinct, grid-supported
        # authored core attacks. Do not relax it against cymbals/inferred notes.
        def conflicts(neighbor):
            gap = abs(t-neighbor)
            if authored and neighbor in accepted_authored_times:
                return gap < min(min_gap_sec, MIN_AUTHORED_GAP)-1e-8
            return gap < min_gap_sec

        if pos > 0 and conflicts(accepted_times[pos - 1]):
            too_close = True
        if pos < len(accepted_times) and conflicts(accepted_times[pos]):
            too_close = True
        if not too_close:
            accepted_times.insert(pos, t)
            if authored:
                accepted_authored_times.add(t)
            kept.append((t, m_idx, s_idx, cand))

    kept.sort(key=lambda x: x[0])

    last_big_time = -10.0
    for t, _, _, cand in kept:
        if cand.note_type in (TaikoNote.BIG_DON, TaikoNote.BIG_KAT):
            if (t - last_big_time) < 0.45:
                cand.note_type = TaikoNote.DON if cand.note_type == TaikoNote.BIG_DON else TaikoNote.KAT
            else:
                last_big_time = t

    filtered_by_measure: list[dict[int, PlacedCandidate]] = [{} for _ in slots]
    for _, m_idx, s_idx, cand in kept:
        filtered_by_measure[m_idx][s_idx] = cand

    if audit is not None:
        audit.pool("spacing", filtered_by_measure, roll_measures)
    evidence_enabled = any(p.groove_triple_style in EVIDENCE_STYLES for p in plans)
    # Snapshot the globally spacing-filtered pool, not the raw input.
    phrase_pool = [dict(bar) for bar in filtered_by_measure] if evidence_enabled else []
    for m_idx, (slot, plan) in enumerate(zip(slots, plans)):
        if m_idx in roll_measures:
            continue
        bar_dict = filtered_by_measure[m_idx]
        bar_dur = max(0.05, slot.end_sec - slot.start_sec)
        max_notes = max(1, int(round(plan.max_nps * bar_dur)))
        if plan.density_scale < 0.999 and len(bar_dict) > 1:
            scaled_target = max(1, int(round(len(bar_dict) * plan.density_scale)))
            max_notes = min(max_notes, scaled_target)

        while len(bar_dict) > max_notes:
            worst_key = min(
                bar_dict.keys(),
                key=lambda s: bar_dict[s].priority + _rhythm_priority(slot, plan, difficulty, s),
            )
            del bar_dict[worst_key]

    if audit is not None:
        audit.pool("density", filtered_by_measure, roll_measures)
    if evidence_enabled:
        filtered_by_measure = prioritize_phrases(
            filtered_by_measure, phrase_pool, slots, plans,
            protected_bars=set(protected_phrase_bars or ()) | roll_measures | set(fill_roll_types),
        )

    if audit is not None:
        audit.pool("phrase_priority", filtered_by_measure, roll_measures)
    if difficulty in ("easy","normal"):
        available=lower_downbeat_candidates-roll_measures-set(fill_roll_types)
        kept_downbeats=sum(0 in filtered_by_measure[i] for i in available)
        print(f"[TaikoLab Pulse Priority] {difficulty}: retained {kept_downbeats}/{len(available)} "
              f"eligible source downbeats; Easy recovery downbeats={recovery_downbeats}; no synthetic hits")
    measures: list[ChartMeasure] = []
    for m_idx, slot in enumerate(slots):
        grid = [TaikoNote.REST.value] * slot.grid_size
        if m_idx in roll_measures:
            bar_dur = max(0.1, slot.end_sec - slot.start_sec)
            pause_slots = max(2, min(slot.grid_size - 2, int(round(0.22 * slot.grid_size / bar_dur))))
            grid[0] = TaikoNote.DRUMROLL.value
            end_slot = max(1, slot.grid_size - pause_slots)
            grid[end_slot] = TaikoNote.END.value
        else:
            for s_idx, cand in filtered_by_measure[m_idx].items():
                grid[s_idx] = int(cand.note_type)
            if m_idx in fill_roll_types:
                start_slot, end_slot, roll_code = fill_roll_types[m_idx]
                grid[start_slot] = roll_code
                grid[end_slot] = TaikoNote.END.value

        measures.append(
            ChartMeasure(
                measure_idx=m_idx,
                start_sec=slot.start_sec,
                end_sec=slot.end_sec,
                bpm=slot.bpm,
                numerator=slot.numerator,
                denominator=slot.denominator,
                scroll=round(max(0.10, min(5.0, plans[m_idx].scroll_multiplier)), 4),
                gogo=plans[m_idx].gogo_time,
                barline_off=plans[m_idx].barline_off,
                free_timing=plans[m_idx].free_timing,
                notes=grid,
            )
        )

    return measures, balloon_counts


def apply_hori_ergonomics(
    candidates: dict[tuple[int, int], PlacedCandidate],
    slots: list[MeasureSlot],
    plans: list[MeasurePlan],
    cfg: AppConfig,
    difficulty: DifficultyLevel,
) -> list[ChartMeasure]:
    """Apply Hori limits and phrasing while preserving quiet-guitar downbeats."""
    measures, _ = build_ergonomic_measures_with_balloons(
        candidates, slots, plans, cfg, difficulty
    )
    return measures
