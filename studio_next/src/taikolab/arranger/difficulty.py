"""Star-rating estimation, per-section shift, manual note edits & multi-difficulty build."""

from __future__ import annotations

from dataclasses import replace
from math import gcd, lcm
from fractions import Fraction

from taikolab.arranger.groove_triples import apply_groove_triples
from taikolab.arranger.paced_patterns import find_runs as find_paced_runs, apply_runs as apply_paced_runs
from taikolab.arranger.groove_aware import STYLES as GROOVE_AWARE_STYLES, strict_source_at, wants_groove, recognized_bars
from taikolab.arranger.groove_fallback import apply_groove_with_fallback
from taikolab.arranger.collision_subdivisions import refine_collision_slots
from taikolab.arranger.source_patterns import STYLE as SOURCE_PATTERN_STYLE, apply_source_patterns
from taikolab.arranger.phrase_placement import EVIDENCE_STYLES
from taikolab.arranger.musical_hybrid import STYLE as MUSICAL_STYLE, apply_musical_hybrid
from taikolab.arranger.hori_filter import build_ergonomic_measures_with_balloons
from taikolab.arranger.mapper_drums import PlacedCandidate, map_drum_hits
from taikolab.arranger.mapper_fusion import apply_guitar_fusion
from taikolab.arranger.mapper_vocals import map_vocal_cadence, weave_hybrid_vocal_hooks
from taikolab.arranger.quantizer import MeasureSlot, time_to_measure_slot
from taikolab.arranger.roll_integrity import balloon_positions, prune_invalid_rolls
from taikolab.arranger.section_builder import _find_section_override, build_measure_plans, source_allowed_at_time, resolve_section_thresholds_at_time, resolve_section_context_at_time
from taikolab.arranger.hihat_policy import allowed_hat_indices
from taikolab.arranger.rhythm_sources import candidate_source
from taikolab.config import AppConfig
from taikolab.source_intent import SourceIntentV1
from .source_scope import CourseSourceScopes, resolve_course_zones, validate_build_intent
from taikolab.schemas import (
    ChartDifficulty,
    ChartMeasure,
    DifficultyLevel,
    DrumHit,
    OnsetEvent,
    SongAnalysis,
    SongOverrides,
    TaikoNote,
)


def _hit_positions(notes):
    """Compare rhythmic positions independently of note-grid resolution."""
    return {Fraction(i,len(notes)):n for i,n in enumerate(notes) if n in (1,2,3,4)}


def estimate_star_rating(difficulty: DifficultyLevel, measures: list[ChartMeasure]) -> int:
    if not measures:
        return 1
    total_notes = sum(
        1 for m in measures for n in m.notes if n in (TaikoNote.DON, TaikoNote.KAT, TaikoNote.BIG_DON, TaikoNote.BIG_KAT)
    )
    dur = max(1.0, measures[-1].end_sec - measures[0].start_sec)
    avg_nps = total_notes / dur

    raw = int(round(avg_nps * 1.1))
    if difficulty == "easy":
        return max(1, min(4, raw))
    if difficulty == "normal":
        return max(3, min(6, raw + 1))
    if difficulty == "hard":
        return max(5, min(8, raw + 1))
    return max(7, min(10, raw + 1))


def _warp_time_between_slots(
    time_sec: float,
    base_slots: list[MeasureSlot],
    warped_slots: list[MeasureSlot],
) -> float:
    if not base_slots or len(base_slots) != len(warped_slots):
        return time_sec
    if time_sec <= base_slots[0].start_sec:
        return max(0.0, time_sec + (warped_slots[0].start_sec - base_slots[0].start_sec))
    for base, warped in zip(base_slots, warped_slots):
        if base.start_sec <= time_sec < base.end_sec:
            base_dur = max(1e-6, base.end_sec - base.start_sec)
            rel = (time_sec - base.start_sec) / base_dur
            return warped.start_sec + rel * (warped.end_sec - warped.start_sec)
    return max(0.0, time_sec + (warped_slots[-1].end_sec - base_slots[-1].end_sec))


def _slots_differ(base_slots: list[MeasureSlot], warped_slots: list[MeasureSlot]) -> bool:
    if len(base_slots) != len(warped_slots):
        return False
    return any(
        abs(a.start_sec - b.start_sec) > 1e-6 or abs(a.end_sec - b.end_sec) > 1e-6
        for a, b in zip(base_slots, warped_slots)
    )


def _measure_drum_signatures(
    candidates: dict[tuple[int, int], PlacedCandidate],
    measure_count: int,
) -> list[tuple[tuple[int, int, str], ...]]:
    signatures = []
    for measure_idx in range(measure_count):
        signatures.append(
            tuple(
                sorted(
                    (slot_idx, candidate.note_type, candidate.source)
                    for (candidate_measure, slot_idx), candidate in candidates.items()
                    if candidate_measure == measure_idx and candidate.source.startswith("drum:")
                )
            )
        )
    return signatures


def _repeated_drum_runs(
    candidates: dict[tuple[int, int], PlacedCandidate],
    measure_count: int,
    minimum_length: int = 4,
) -> list[list[int]]:
    signatures = _measure_drum_signatures(candidates, measure_count)
    runs: list[list[int]] = []
    start = 0
    while start < len(signatures):
        end = start + 1
        while end < len(signatures) and signatures[end] and signatures[end] == signatures[start]:
            end += 1
        if signatures[start] and end - start >= minimum_length:
            runs.append(list(range(start, end)))
        start = end
    return runs


def _repeated_phrase_occurrences(
    candidates: dict[tuple[int, int], PlacedCandidate],
    measure_count: int,
) -> tuple[list[list[int]], list[list[int]]]:
    """Return (one_bar_runs, multi_bar_repeat_phrases) without overlapping baselines."""
    signatures = _measure_drum_signatures(candidates, measure_count)
    one_bar_runs = _repeated_drum_runs(candidates, measure_count, minimum_length=4)
    covered_by_runs = {m for run in one_bar_runs for m in run}

    multi_repeats: list[list[int]] = []
    seen_phrases: dict[tuple[tuple[tuple[int, int, str], ...], ...], int] = {}

    for phrase_len in (4, 2):
        idx = 0
        while idx + phrase_len <= measure_count:
            if any(m in covered_by_runs for m in range(idx, idx + phrase_len)):
                idx += 1
                continue
            block = tuple(signatures[idx : idx + phrase_len])
            if not all(block):
                idx += 1
                continue
            if block in seen_phrases:
                first_idx = seen_phrases[block]
                if idx >= first_idx + phrase_len:
                    phrase_bars = list(range(idx, idx + phrase_len))
                    multi_repeats.append(phrase_bars)
                    covered_by_runs.update(phrase_bars)
                    idx += phrase_len
                    continue
            else:
                seen_phrases[block] = idx
            idx += 1

    return one_bar_runs, multi_repeats


def _apply_repeated_phrase_color_variation(
    candidates: dict[tuple[int, int], PlacedCandidate],
    drum_candidates: dict[tuple[int, int], PlacedCandidate],
    measure_count: int,
    intensity: float,
) -> dict[tuple[int, int], PlacedCandidate]:
    if intensity <= 0.0:
        return candidates

    color_swaps = {
        TaikoNote.DON.value: TaikoNote.KAT.value,
        TaikoNote.KAT.value: TaikoNote.DON.value,
        TaikoNote.BIG_DON.value: TaikoNote.BIG_KAT.value,
        TaikoNote.BIG_KAT.value: TaikoNote.BIG_DON.value,
    }
    one_bar_runs, multi_repeats = _repeated_phrase_occurrences(drum_candidates, measure_count)
    repeat_bars: list[tuple[int, bool]] = []
    for run in one_bar_runs:
        for m_idx in run[1:]:
            repeat_bars.append((m_idx, m_idx == run[-1]))
    for phrase in multi_repeats:
        for m_idx in phrase:
            repeat_bars.append((m_idx, m_idx == phrase[-1]))

    # Prefer offbeat hits & phrase-turnaround embellishments; protect Beat 2/4 backbeat snares first.
    tier1: list[tuple[int, int]] = []
    tier2: list[tuple[int, int]] = []
    for measure_idx, is_turnaround in repeat_bars:
        for key, original in sorted(drum_candidates.items()):
            if (
                key[0] != measure_idx
                or key[1] == 0
                or original.tom_color_locked
                or not original.source.startswith("drum:")
            ):
                continue
            current = candidates.get(key)
            if (
                current is None
                or not current.source.startswith("drum:")
                or current.note_type not in color_swaps
            ):
                continue
            grid_len = len(drum_candidates)  # fallback unused; derive from slot index modulo
            step_q = 6 if (key[1] in (6, 18) and original.source == "drum:snare") else 4
            is_offbeat = (key[1] % step_q) != 0
            is_backbeat_snare = original.source == "drum:snare" and key[1] in (4, 6, 12, 18)
            if is_offbeat or (is_turnaround and not is_backbeat_snare):
                tier1.append(key)
            else:
                tier2.append(key)

    eligible = tier1 + tier2
    if not eligible:
        return candidates

    selected_count = min(len(eligible), round(len(eligible) * min(1.0, intensity)))
    selected_count = max(1, selected_count)
    if selected_count <= len(tier1):
        pool = tier1
        count = selected_count
    else:
        pool = eligible
        count = selected_count

    if count == len(pool):
        selected = pool
    elif count == 1:
        selected = [pool[len(pool) // 2]]
    else:
        selected = [
            pool[round(index * (len(pool) - 1) / (count - 1))]
            for index in range(count)
        ]

    varied = dict(candidates)
    for key in selected:
        candidate = varied[key]
        varied[key] = replace(candidate, note_type=color_swaps[candidate.note_type])
    return varied


def _add_repeated_phrase_ride_accents(
    candidates: dict[tuple[int, int], PlacedCandidate],
    drum_candidates: dict[tuple[int, int], PlacedCandidate],
    drum_hits: list[DrumHit],
    slots: list[MeasureSlot],
    difficulty: DifficultyLevel,
) -> dict[tuple[int, int], PlacedCandidate]:
    if difficulty not in ("hard", "oni", "ura"):
        return candidates

    one_bar_runs, multi_repeats = _repeated_phrase_occurrences(drum_candidates, len(slots))
    if difficulty == "hard":
        late_runs = [run for run in one_bar_runs if run[-1] + 1 >= 0.75 * len(slots)]
        selected_runs = late_runs[-1:] if late_runs else []
        # For Hard multi-bar repeats, embellish turnaround bars in repeated phrases
        for phrase in multi_repeats:
            selected_runs.append([phrase[-1]])
    else:
        selected_runs = list(one_bar_runs) + list(multi_repeats)

    if not selected_runs:
        return candidates

    ride_hits_by_slot: dict[tuple[int, int], DrumHit] = {}
    for hit in drum_hits:
        if hit.drum_class not in ("ride", "hihat"):
            continue
        location = time_to_measure_slot(hit.time_sec, slots)
        if location is None:
            continue
        key = location
        current = ride_hits_by_slot.get(key)
        # Strongly prefer actual ride hits over hi-hat chatter
        score = hit.velocity + (0.25 if hit.drum_class == "ride" else 0.0)
        cur_score = (current.velocity + (0.25 if current.drum_class == "ride" else 0.0)) if current else -1.0
        if current is None or score > cur_score:
            ride_hits_by_slot[key] = hit

    varied = dict(candidates)
    hard_patterns = ((2, 10), (6, 14))
    oni_patterns = ((2, 10), (2, 6, 10, 14), (6, 14), (2, 6, 10, 14))
    patterns = hard_patterns if difficulty == "hard" else oni_patterns

    for run in selected_runs:
        for repeat_idx, measure_idx in enumerate(run):
            slot = slots[measure_idx]
            if slot.numerator != 4 or slot.denominator != 4 or slot.grid_size != 16:
                continue
            selected_slots = patterns[repeat_idx % len(patterns)]
            for slot_idx in selected_slots:
                key = (measure_idx, slot_idx)
                hit = ride_hits_by_slot.get(key)
                if key in varied or hit is None:
                    continue
                if hit.drum_class == "hihat" and hit.velocity < 0.72:
                    continue
                varied[key] = PlacedCandidate(
                    measure_idx=measure_idx,
                    slot_idx=slot_idx,
                    time_sec=hit.time_sec,
                    note_type=TaikoNote.KAT,
                    priority=0.55,
                    source=f"drum:{hit.drum_class}",
                )

    return varied


def _build_course_core(
    analysis: SongAnalysis,
    slots: list[MeasureSlot],
    difficulty: DifficultyLevel,
    cfg: AppConfig,
    overrides: SongOverrides | None = None,
    base_slots: list[MeasureSlot] | None = None,
    rule_difficulty: DifficultyLevel | None = None,
    *,
    repair_manual_rolls: bool = False,
    audit=None,
    routing_mask=None,
    source_intent: SourceIntentV1 | None = None,
    development_strength: int = 0,
    intent_zones=None,
) -> ChartDifficulty:
    if overrides and (overrides.meter_pair_starts or overrides.meter_pair_singletons):
        from taikolab.arranger.meter_pairing import paired_analysis
        analysis = paired_analysis(analysis, overrides, base_slots or slots)
    effective_rule_diff = rule_difficulty or difficulty
    if overrides is not None and overrides.include_ura and effective_rule_diff == "ura":
        # Inherit source selection (strict/preferred and course follow mode)
        # for a newly generated Ura course; explicit Ura rules always win.
        if "ura" not in overrides.difficulty_overrides and "oni" in overrides.difficulty_overrides:
            overrides = overrides.model_copy(deep=True)
            oni_rule = overrides.difficulty_overrides["oni"]
            overrides.difficulty_overrides["ura"] = oni_rule.model_copy(update={"star_rating": None})
        if any("oni" in sec.difficulty_rules and "ura" not in sec.difficulty_rules for sec in overrides.sections):
            overrides = overrides.model_copy(deep=True)
            for sec in overrides.sections:
                if "oni" in sec.difficulty_rules and "ura" not in sec.difficulty_rules:
                    sec.difficulty_rules["ura"] = sec.difficulty_rules["oni"].model_copy(deep=True)
    source_slots = base_slots if base_slots is not None else slots
    midi_route = None
    if source_intent is not None or (overrides is not None and getattr(overrides, "midi_routing", None) is not None):
        from .midi_routing import RouteContext, routing_overrides
        midi_route = RouteContext(analysis, source_slots, cfg, overrides, effective_rule_diff, slots, routing_mask=routing_mask, course=difficulty,
                                  source_intent=source_intent, development_strength=development_strength, intent_zones=intent_zones)
        analysis = midi_route.analysis
        overrides = routing_overrides(overrides)
    warped = _slots_differ(source_slots, slots)

    if warped:
        drum_hits = [
            DrumHit(
                time_sec=_warp_time_between_slots(h.time_sec, source_slots, slots),
                drum_class=h.drum_class,
                velocity=h.velocity,
                source=h.source,
                pitch=h.pitch,
            )
            for h in analysis.drum_hits
        ]
        vocal_events = [
            OnsetEvent(
                time_sec=_warp_time_between_slots(v.time_sec, source_slots, slots),
                strength=v.strength,
                duration_sec=max(0.0, _warp_time_between_slots(v.time_sec + v.duration_sec, source_slots, slots) - _warp_time_between_slots(v.time_sec, source_slots, slots)),
                pitch_hz=v.pitch_hz,
            )
            for v in analysis.vocal_events
        ]
        guitar_events = [
            OnsetEvent(
                time_sec=_warp_time_between_slots(g.time_sec, source_slots, slots),
                strength=g.strength,
                duration_sec=max(0.0, _warp_time_between_slots(g.time_sec + g.duration_sec, source_slots, slots) - _warp_time_between_slots(g.time_sec, source_slots, slots)),
            )
            for g in analysis.guitar_events
        ]
        energy_curve = [
            e.model_copy(update={"time_sec": _warp_time_between_slots(e.time_sec, source_slots, slots)})
            for e in analysis.energy_curve
        ]
        effective_analysis = analysis.model_copy(
            update={
                "drum_hits": drum_hits,
                "vocal_events": vocal_events,
                "guitar_events": guitar_events,
                "energy_curve": energy_curve,
            }
        )
    else:
        drum_hits = analysis.drum_hits
        vocal_events = analysis.vocal_events
        guitar_events = analysis.guitar_events
        effective_analysis = analysis

    plans = build_measure_plans(slots, effective_analysis, effective_rule_diff, cfg, overrides)
    if midi_route is not None:
        plans = [replace(p, low_energy_guitar=False, quiet_guitar_behavior="empty") for p in plans]
    source_roll_plans=plans
    if source_intent is not None:
        fidelity_by_bar=([midi_route.intent_by_bar[i].intent.fidelity for i in range(len(plans))]
                         if intent_zones is not None else [source_intent.fidelity]*len(plans))
        plans = [replace(p, follow_mode="all_balanced" if p.follow_mode=="chaos_roll" else p.follow_mode,
                         groove_triple_style=SOURCE_PATTERN_STYLE if fidelity=="revoice" else p.groove_triple_style)
                 for p,fidelity in zip(plans,fidelity_by_bar)]
    # Apply after the planner as well so late section overrides cannot re-enable
    # synthetic double pockets. The actual source hit mapper is untouched.
    non44 = sum((s.numerator, s.denominator) != (4, 4) for s in slots)
    if non44:
        plans = [replace(p, groove_double_density=0.0)
                 if (s.numerator, s.denominator) != (4, 4) and p.groove_double_density
                 else p for s,p in zip(slots, plans)]
        print(f"[TaikoLab Meter Policy] {effective_rule_diff}: generated double families disabled on {non44} non-4/4 bars; source hits retained.")
    if any(p.free_timing for p in plans):
        slots = [
            MeasureSlot(
                measure_idx=s.measure_idx,
                start_sec=s.start_sec,
                end_sec=s.end_sec,
                bpm=s.bpm,
                numerator=s.numerator,
                denominator=s.denominator,
                grid_size=240 if plans[i].free_timing else s.grid_size,
            )
            for i, s in enumerate(slots)
        ]

    slots, grid_refinements = refine_collision_slots(slots, plans, drum_hits, overrides, difficulty)
    refined_bars = {change["bar"]-1 for change in grid_refinements}
    if audit is not None:
        audit.grid_refinements = grid_refinements
        audit.begin(drum_hits, slots, plans, time_to_measure_slot, analysis.drum_hits)
    drum_cands = map_drum_hits(drum_hits, slots, plans, cfg, overrides=overrides,
                              **({"audit": audit} if audit is not None else {}))
    if audit is not None:
        audit.candidates("mapper", drum_cands)
    locked_tom_colors = {key: cand.note_type for key, cand in drum_cands.items() if cand.tom_color_locked}
    locked_tom_bars = {key[0] for key in locked_tom_colors}
    if midi_route is None:
        vocal_cands = map_vocal_cadence(vocal_events, drum_hits, slots, plans, cfg, overrides=overrides)

        combined = dict(drum_cands)
        combined.update(vocal_cands)

        combined = weave_hybrid_vocal_hooks(combined, vocal_events, slots, plans, cfg, overrides=overrides)
        fused = apply_guitar_fusion(combined, guitar_events, slots, plans, cfg, overrides=overrides)
    else:
        fused = dict(drum_cands)
    variation_intensity = 0.0
    if overrides and effective_rule_diff in overrides.difficulty_overrides:
        variation_intensity = overrides.difficulty_overrides[effective_rule_diff].phrase_variation or 0.0
    # In source-guided mode the variation slider is consumed by the explicit
    # pattern pass. Do not recolor accepted source anchors in this legacy pass.
    if source_intent is None:
        fused = _apply_repeated_phrase_color_variation(
            fused,
            drum_cands,
            len(slots),
            variation_intensity,
        )
    # Secondary phrase accents must honor the same cymbal controls as mapping.
    hats = allowed_hat_indices(drum_hits, slots, time_to_measure_slot,
                               overrides.hihat_mode if overrides else "legacy")
    confirmed_groove_bars = recognized_bars(analysis, slots, plans, warped=warped)
    eligible_cymbals = []
    for i, hit in enumerate(drum_hits):
        if hit.drum_class not in ("ride", "hihat"):
            continue
        if hit.drum_class == "hihat" and hats is not None and i not in hats:
            continue
        loc = time_to_measure_slot(hit.time_sec, slots)
        if loc is None:
            continue
        threshold = resolve_section_thresholds_at_time(hit.time_sec, plans[loc[0]], overrides)
        scale = float(threshold["cymbal_sensitivity"])
        if scale <= 0.01 or (hit.drum_class == "ride" and threshold["ride_cymbal_mode"] == "ignore"):
            continue
        plan = plans[loc[0]]
        if not source_allowed_at_time("drums", hit.time_sec, plan, overrides):
            continue
        mid = (slots[loc[0]].start_sec + slots[loc[0]].end_sec) / 2
        mode, drum_sens, _, _ = resolve_section_context_at_time(hit.time_sec, plan, overrides, measure_mid_sec=mid)
        if mode in ("vocals", "guitar", "vocals_guitar"):
            continue
        strength = min(1.0, hit.velocity * scale * drum_sens)
        if strength < 0.25:
            continue
        # The opt-in groove pass uses core timing; don't add secondary
        # hat/ride accents merely because a phrase repeats. Explicit full
        # modes and strict-source arrangements retain their original behavior.
        if (loc[0] in confirmed_groove_bars and wants_groove(plan)
                and not strict_source_at(hit.time_sec, plan, overrides)
                and not plan.free_timing and not plan.is_blast_zone
                and not slots[loc[0]].midi_triplet_evidence):
            full = ((hit.drum_class == "hihat" and overrides is not None and overrides.hihat_mode == "full")
                    or (hit.drum_class == "ride" and threshold["ride_cymbal_mode"] == "full_kat"))
            if not full:
                continue
        eligible_cymbals.append(hit.model_copy(update={"velocity": strength}))
    fused = _add_repeated_phrase_ride_accents(fused, drum_cands, eligible_cymbals, slots, effective_rule_diff)
    # Final source audit, including secondary anchors and synthetic cymbal accents.
    fused = {key: cand for key, cand in fused.items()
             if source_allowed_at_time(candidate_source(cand.source), cand.time_sec,
                                       plans[key[0]], overrides)
             and source_allowed_at_time(candidate_source(cand.source),
                 slots[key[0]].start_sec + (key[1] / slots[key[0]].grid_size)
                 * (slots[key[0]].end_sec - slots[key[0]].start_sec),
                 plans[key[0]], overrides)}
    if midi_route is not None:
        fused = midi_route.candidates(drum_cands, slots,
            (lambda t: _warp_time_between_slots(t, source_slots, slots)) if warped else (lambda t: t),
            time_to_measure_slot,plans=plans)
    for key, color in locked_tom_colors.items():
        cand = fused.get(key)
        if cand is not None and cand.source == "drum:tom":
            big = cand.note_type in (TaikoNote.BIG_DON, TaikoNote.BIG_KAT)
            ka = color in (TaikoNote.KAT, TaikoNote.BIG_KAT)
            cand.note_type = (TaikoNote.BIG_KAT if big else TaikoNote.KAT) if ka else (TaikoNote.BIG_DON if big else TaikoNote.DON)
    if audit is not None:
        audit.candidates("source_fusion", fused)
    evidence_bars = {i for i, plan in enumerate(plans) if plan.groove_triple_style in EVIDENCE_STYLES}
    phrase_guard = {}
    if evidence_bars:
        boundaries = {t for sec in overrides.sections for t in (sec.start_sec, sec.end_sec)} if overrides else set()
        phrase_guard["protected_phrase_bars"] = {
            i for i, slot in enumerate(source_slots) if slot.midi_triplet_evidence
        } | {i for i, slot in enumerate(slots) if any(slot.start_sec < t < slot.end_sec for t in boundaries)} | locked_tom_bars | refined_bars
    # Sprint 14E3: source roll evidence
    roll_evidence_report = {}
    ergonomic_plans = plans
    if source_intent is not None:
        # The initial ergonomic roll pass must honor the same manual-bar
        # protection as the later MIDI fill/sustain passes. Keep the real
        # plans intact for reporting and all other arrangement operations.
        from .instrument_development import _manual_bars
        manual_roll_bars = _manual_bars(overrides,difficulty)
        ergonomic_plans = [
            replace(plan, fill_roll_density=0.0, max_fill_rolls=0)
            if i in manual_roll_bars else plan
            for i,plan in enumerate(plans)
        ]
    measures, auto_balloons = build_ergonomic_measures_with_balloons(
        fused, slots, ergonomic_plans, cfg, effective_rule_diff, analysis=effective_analysis,
        roll_evidence_report=roll_evidence_report,
        **({"overrides": overrides} if any(p.rhythm_sources is not None for p in plans) else {}),
        **phrase_guard,
        **({"audit": audit} if audit is not None else {}),
    )
    if audit is not None:
        audit.measures("ergonomic", measures)
    generated_balloon_counts = dict(zip(balloon_positions(measures), auto_balloons))
    protected_fills = {i for i, slot in enumerate(source_slots) if slot.midi_triplet_evidence} | locked_tom_bars | refined_bars
    source_development_bars=set()
    pattern_constraint_stats={"status":"disabled","grid_changes":0}
    if source_intent is not None:
        default_development_strength=(source_intent.development_strength
                                      if source_intent.development_strength is not None
                                      else development_strength)
        protected_fills.update(i for i,fidelity in enumerate(fidelity_by_bar) if fidelity=="preserve")
        source_development_bars={
            i for i,fidelity in enumerate(fidelity_by_bar)
            if fidelity=="develop" and int(midi_route.expression_by_bar.get(i,{}).get(
                "development_strength",default_development_strength) or 0)>0
        }
        protected_fills.update(
            i for i,fidelity in enumerate(fidelity_by_bar)
            if fidelity=="develop" and i not in source_development_bars
        )
    # Silence blocks synthetic attacks, not the end of an existing MIDI hold.
    sustain_protected = set(protected_fills)
    if source_intent is not None:
        sustain_protected.difference_update(
            i for i,fidelity in enumerate(fidelity_by_bar)
            if fidelity=="develop" and i not in source_development_bars
        )
    active_bars = {key[0] for key in fused}
    inactive_source_bars = {i for i, plan in enumerate(plans)
                            if plan.rhythm_sources is not None and i not in active_bars}
    protected_fills.update(inactive_source_bars)
    boundary_bars = set()
    call_claims = set()
    if overrides and any(p.rhythm_sources is not None for p in plans):
        boundaries = {t for sec in overrides.sections for t in (sec.start_sec, sec.end_sec)}
        boundary_bars={i for i, slot in enumerate(slots)
                       if any(slot.start_sec < t < slot.end_sec for t in boundaries)}
        protected_fills.update(boundary_bars)
        sustain_protected.update(boundary_bars)
    if source_intent is None or any(fidelity=="develop" for fidelity in fidelity_by_bar):
        pace_runs = []
        paced_originals = None
        if source_intent is None:
            pace_runs = find_paced_runs(
                analysis, measures, plans, overrides,
                protected_fills | phrase_guard.get("protected_phrase_bars", set()),
                warped=warped,
            )
            paced_originals = list(measures) if pace_runs else None
            if pace_runs:
                paced_originals = [m.model_copy(deep=True) for m in measures]
                protected_fills.update(j for run in pace_runs for i in run for j in (i, i+1))
        source_pattern_bars = {i for i, plan in enumerate(plans)
                               if plan.groove_triple_style == SOURCE_PATTERN_STYLE}
        groove_aware_bars = {i for i, plan in enumerate(plans) if plan.groove_triple_style in GROOVE_AWARE_STYLES}
        report_baseline = [tuple(m.notes) for m in measures]
        report_trace = {}
        groove_stats = {}
        pace_stats = {}
        from .odd_meter_pockets import compound_claims
        compound_reserved = compound_claims(measures, plans, effective_rule_diff)
        legacy_protected = protected_fills | source_pattern_bars | evidence_bars | groove_aware_bars | compound_reserved
        from .section_motifs import SectionMotifs
        classic_motif_stats = {}
        if any(p.groove_triple_style=="hybrid" for p in plans):
            motif_protected = set(legacy_protected) | phrase_guard.get("protected_phrase_bars", set())
            if overrides:
                for key in getattr(overrides,"note_edits",{}):
                    parts=key.split(":",2)
                    if len(parts)==3 and parts[0]==difficulty:
                        try:motif_protected.add(int(parts[1]))
                        except ValueError:pass
                bounds={t for sec in overrides.sections for t in (sec.start_sec,sec.end_sec)}
                motif_protected.update(i for i,m in enumerate(measures)
                                       if any(m.start_sec<t<m.end_sec for t in bounds))
            motif_protected.update(i for (i,_),c in drum_cands.items() if c.source=="drum:tom")
            memory = SectionMotifs(analysis, measures, plans, motif_protected, warped=warped,
                                  strict_at=lambda i: strict_source_at(
                                      (measures[i].start_sec+measures[i].end_sec)/2,plans[i],overrides))
            before_classic = measures
            measures = apply_groove_triples(measures, drum_cands, plans, effective_rule_diff,
                                           protected_bars=legacy_protected, section_motifs=memory)
            from .rolling_triples import apply_rolling_triples
            rolling_protected=motif_protected | {i for i,m in enumerate(before_classic)
                if strict_source_at((m.start_sec+m.end_sec)/2,plans[i],overrides)}
            measures,rolling_stats=apply_rolling_triples(before_classic,measures,plans,drum_cands,
                                                          rolling_protected,memory)
            classic_motif_stats = memory.finish(before_classic,measures,report_trace)
            classic_motif_stats["rolling_triples"]=rolling_stats
            for bar in rolling_stats["bars"]:
                report_trace.setdefault(bar-1,{})["rolling_triple"]=True
            print(f"[TaikoLab Section Motifs] {effective_rule_diff}: {classic_motif_stats}")
        elif legacy_protected:
            measures = apply_groove_triples(measures, drum_cands, plans, effective_rule_diff,
                                            protected_bars=legacy_protected)
        else:
            measures = apply_groove_triples(measures, drum_cands, plans, effective_rule_diff)
        if source_pattern_bars:
            measures = apply_source_patterns(measures, plans, fused, protected_bars=protected_fills,unified=True)
        if any(p.groove_triple_style == MUSICAL_STYLE for p in plans):
            measures = apply_musical_hybrid(
                measures, plans, fused,
                protected_bars=protected_fills | phrase_guard.get("protected_phrase_bars", set()),
            )

        if pace_runs:
            measures, pace_stats = apply_paced_runs(
                measures, paced_originals, plans, drum_cands, fused,
                pace_runs, effective_rule_diff,
            )
            print(f"[TaikoLab Phrasing] {effective_rule_diff}: logical half-pace "
                  f"{pace_stats['pairs']} pairs; {pace_stats['changed']} changed; "
                  f"{pace_stats['rejected']} safety rejections. Original grid retained.")
        paced_bars = {j for run in pace_runs for k in run for j in (k,k+1)} if pace_runs else set()
        for i,m in enumerate(measures):
            if tuple(m.notes)!=report_baseline[i]:
                report_trace.setdefault(i,{})["engine"]="logical_pace" if i in paced_bars else plans[i].groove_triple_style
        from .fast_groove_calls import apply as apply_local_calls
        local_snapshot = [list(m.notes) for m in measures]
        local_trace = {i:dict(v) for i,v in report_trace.items()}
        try:
            call_claims, call_stats = apply_local_calls(
                measures, slots, source_slots, plans, drum_hits, fused, overrides,
                effective_rule_diff, difficulty,
                protected_fills | phrase_guard.get("protected_phrase_bars", set()) | paced_bars | compound_reserved,
                report_trace, strict_at=strict_source_at, allowed_at=source_allowed_at_time,
            )
        except Exception as exc:
            for m,notes in zip(measures,local_snapshot):m.notes=notes
            report_trace=local_trace
            call_claims=set()
            call_stats={"status":"error_rolled_back","error":str(exc)}
        if groove_aware_bars:
            measures, groove_stats = apply_groove_with_fallback(
                analysis, measures, plans, fused, overrides,
                protected_bars=protected_fills | phrase_guard.get("protected_phrase_bars", set()) | compound_reserved | call_claims |
                    {i for i,p in enumerate(plans) if p.groove_triple_style=="groove_blocks"},
                warped=warped, drum_candidates=drum_cands, difficulty=difficulty, trace=report_trace,
            )
            print(f"[TaikoLab Groove] {effective_rule_diff}: {groove_stats}")
        groove_stats["local_groove_calls"] = call_stats
        print(f"[TaikoLab Local Groove Calls] {difficulty}: {call_stats}",flush=True)
        # Keep call and response bars intact through other generated pattern/recovery passes.
        protected_fills.update(call_claims)
        from .odd_meter_pockets import apply_meter_pockets
        from .dense_enrichment import requested as dense_requested, apply as apply_dense_enrichment
        dense_claims = {i for i,(m,p) in enumerate(zip(measures,plans))
            if dense_requested(p,effective_rule_diff,overrides,(m.numerator,m.denominator))}
        meter_stats = apply_meter_pockets(
            measures, slots, plans, fused, overrides, effective_rule_diff,
            (protected_fills | phrase_guard.get("protected_phrase_bars", set())) | dense_claims,
            report_baseline, report_trace, analysis=analysis, warped=warped,
        )
        if meter_stats["eligible"] or meter_stats.get("compound_claimed"):
            groove_stats["meter_pockets"] = meter_stats
            print(f"[TaikoLab Meter Pockets] {effective_rule_diff}: {meter_stats}")
        if effective_rule_diff == "ura":
            from .ura_development import apply_ura_development
            from .odd_meter_pockets import _compound_sections
            ura_stats = apply_ura_development(
                measures, slots, plans, fused, overrides,
                (protected_fills | phrase_guard.get("protected_phrase_bars", set()) |
                source_pattern_bars | evidence_bars | paced_bars) | dense_claims,
                report_trace, strict_at=strict_source_at, allowed_at=source_allowed_at_time,
                variation=variation_intensity,
                section_keys=_compound_sections(analysis, measures, warped),
            )
            groove_stats["ura_development"] = ura_stats
            print(f"[TaikoLab Ura Development] {ura_stats}", flush=True)
        # 14H: additive enrichment before recovery and manual editing. Geometry stays fixed.
        dense_protected = (protected_fills | phrase_guard.get("protected_phrase_bars", set()) |
                           source_pattern_bars | evidence_bars | paced_bars)
        # Explicit styles can add to an authored triplet fill without moving its
        # existing hits. Keep collision-refined, locked tom and paced bars blocked.
        dense_authored = {i for i in dense_claims if plans[i].groove_triple_style in ("dense_meter","compound_overlay")
            and source_slots[i].midi_triplet_evidence and i in active_bars
            and i not in locked_tom_bars | refined_bars | paced_bars | source_pattern_bars | evidence_bars}
        dense_protected = dense_protected - dense_authored
        dense_snapshot = [list(m.notes) for m in measures] if dense_claims else None
        dense_trace_snapshot = {i:dict(v) for i,v in report_trace.items()} if dense_claims else None
        try:
            dense_stats = apply_dense_enrichment(
                measures, slots, plans, fused, overrides, effective_rule_diff, difficulty,
                dense_protected,
                report_trace, strict_at=strict_source_at, allowed_at=source_allowed_at_time,
                source_of=candidate_source,
            )
        except Exception as exc:
            if dense_snapshot is not None:
                for m,notes in zip(measures,dense_snapshot):m.notes=notes
                report_trace=dense_trace_snapshot
            dense_stats={"status":"error_rolled_back","error":str(exc)}
        groove_stats["density_enrichment"] = dense_stats
        print(f"[TaikoLab Density Enrichment] {difficulty}: {dense_stats}", flush=True)
        instrument_stats={"status":"disabled"}
        sustain_stats={"status":"disabled"}
        if midi_route is not None and midi_route.instrument_development:
            from .instrument_development import develop as develop_instruments
            snapshot=[list(m.notes) for m in measures]
            trace_snapshot={i:dict(v) for i,v in report_trace.items()}
            try:
                instrument_stats=develop_instruments(measures,slots,plans,midi_route,
                    (lambda t:_warp_time_between_slots(t,source_slots,slots)) if warped else (lambda t:t),
                    overrides,effective_rule_diff,difficulty,
                    protected_fills | phrase_guard.get("protected_phrase_bars",set()) | paced_bars,
                    report_baseline,report_trace,unified=source_intent is not None)
            except Exception as exc:
                for m,notes in zip(measures,snapshot):m.notes=notes
                report_trace=trace_snapshot
                instrument_stats={"status":"error_rolled_back","error":str(exc)}
            print(f"[TaikoLab Instrument Development] {difficulty}: " + str({k:v for k,v in instrument_stats.items() if k!="_positions"}),flush=True)
        if source_intent is not None and source_development_bars:
            from .instrument_development import retain_source_safe_additions
            reconciliation=retain_source_safe_additions(
                measures,report_baseline,plans,difficulty,enabled_bars=source_development_bars,
                known_positions=instrument_stats.get("_positions",()))
            shared_positions=reconciliation.pop("_positions")
            shared_families=reconciliation.pop("_family_positions")
            instrument_stats["shared_arranger"]={
                key:value for key,value in reconciliation.items()
                if key not in ("added_by_family","selected_by_family")
            }
            instrument_stats["shared_arranger"]["_positions"]=shared_positions
            instrument_stats["shared_arranger"]["added_by_family"]=reconciliation["added_by_family"]
            instrument_stats["shared_arranger"]["selected_by_family"]=reconciliation["selected_by_family"]
            if shared_positions:
                instrument_stats["added"]=int(instrument_stats.get("added",0))+len(shared_positions)
                instrument_stats.setdefault("_positions",[]).extend(shared_positions)
                family_stats=instrument_stats.setdefault("families",{})
                family_positions=instrument_stats.setdefault("_family_positions",{})
                for family,positions in shared_families.items():
                    counts=reconciliation["added_by_family"].get(family,0)
                    selected=reconciliation["selected_by_family"].get(family,0)
                    stats=family_stats.setdefault(family,{"eligible_bars":0,"selected":0,"added":0,"retained":0})
                    stats["selected"]+=selected
                    stats["added"]+=counts
                    family_positions.setdefault(family,[]).extend(positions)
                instrument_stats["pockets"]=int(instrument_stats.get("pockets",0))+sum(
                    reconciliation["selected_by_family"].values())
            groove_stats["source_addition_reconciliation"]={
                key:value for key,value in reconciliation.items()
                if not key.startswith("_")
            }
    else:
        # Only the explicitly permitted generation pass can edit the
        # ergonomic baseline. Legacy synthetic passes remain opt-out.
        from .instrument_development import develop as develop_instruments, _manual_bars
        protected_fills.update(_manual_bars(overrides,difficulty))
        paced_bars = set()
        source_pattern_bars = set()
        report_baseline = [tuple(m.notes) for m in measures]
        report_trace = {}
        groove_stats = {"intent_fidelity": "scoped" if intent_zones is not None else source_intent.fidelity}
        pace_stats = {}
        classic_motif_stats = {}
        call_stats = {"status":"disabled_by_source_intent"}
        dense_claims = set()
        dense_stats = {"status":"disabled_by_source_intent"}
        instrument_stats = {"status":"disabled_by_source_intent"}
        sustain_stats = {"status":"disabled_by_source_intent"}
        source_pattern_bars={i for i,f in enumerate(fidelity_by_bar) if f=="revoice"}
        develop_bars={i for i,f in enumerate(fidelity_by_bar) if f=="develop"}
        if develop_bars and midi_route.instrument_development:
            before_development=[tuple(m.notes) for m in measures]
            instrument_stats = develop_instruments(
                measures,slots,plans,midi_route,
                (lambda t:_warp_time_between_slots(t,source_slots,slots)) if warped else (lambda t:t),
                overrides,effective_rule_diff,difficulty,protected_fills | (set(range(len(measures)))-develop_bars),
                before_development,report_trace,unified=True)
            for i,(old,m) in enumerate(zip(before_development,measures)):
                before=_hit_positions(old)
                after=_hit_positions(m.notes)
                if (i not in develop_bars and tuple(m.notes)!=old) or any(after.get(k)!=v for k,v in before.items()) or any(n not in (0,1,2,3,4) for n in m.notes):
                    raise ValueError("Source-intent development changed existing hits or created unsupported markers.")
    if audit is not None:
        audit.measures("patterns", measures)

    from .rhythm_pulse import guard as guard_burst_speed
    burst_guard = guard_burst_speed(measures,plans,report_baseline,report_trace)
    groove_stats["burst_speed_guard"]=burst_guard
    print(f"[TaikoLab Burst Ceiling] {difficulty}: {burst_guard}",flush=True)
    # Last generated-hit pass, after every source and phrase engine, before
    # manual edits. Global OFF is authoritative across every source.
    master_big = (overrides.enable_big_notes if overrides and overrides.enable_big_notes is not None
                  else cfg.preset.enable_big_notes)
    big_codes = (TaikoNote.BIG_DON.value, TaikoNote.BIG_KAT.value)
    from collections import Counter
    big_source_counts = Counter(str(c.source) for c in fused.values()
                                if c.note_type in big_codes)
    generated_big_before = sum(n in big_codes for m in measures for n in m.notes)
    flattened_big = 0
    for m, plan in zip(measures, plans):
        span = m.end_sec-m.start_sec
        mid = (m.start_sec+m.end_sec)/2
        for j,n in enumerate(m.notes):
            if n not in big_codes:
                continue
            t=m.start_sec+j*span/max(1,len(m.notes))
            _,_,_,allowed=resolve_section_context_at_time(t,plan,overrides,measure_mid_sec=mid)
            if not master_big or not allowed:
                m.notes[j]=n-2
                flattened_big+=1
    generated_big_after = generated_big_before-flattened_big
    report_pattern_notes = [tuple(m.notes) for m in measures]
    _color_flip = {
        TaikoNote.DON.value: TaikoNote.KAT.value,
        TaikoNote.KAT.value: TaikoNote.DON.value,
        TaikoNote.BIG_DON.value: TaikoNote.BIG_KAT.value,
        TaikoNote.BIG_KAT.value: TaikoNote.BIG_DON.value,
    }
    for measure, plan in zip(measures, plans):
        if overrides and overrides.sections:
            dur = max(0.05, measure.end_sec - measure.start_sec)
            n_slots = max(1, len(measure.notes))
            flipped = []
            for s_idx, n in enumerate(measure.notes):
                if n not in _color_flip:
                    flipped.append(n)
                    continue
                slot_t = measure.start_sec + (s_idx / n_slots) * dur
                ov_s = _find_section_override(slot_t, overrides)
                if ov_s is not None:
                    r_s = ov_s.difficulty_rules.get(effective_rule_diff) or ov_s
                    do_inv = bool(r_s.invert_colors)
                else:
                    do_inv = bool(plan.invert_colors)
                flipped.append(_color_flip[n] if do_inv else n)
            measure.notes = flipped
        elif plan.invert_colors:
            measure.notes = [_color_flip.get(n, n) for n in measure.notes]

    # First clean generated markers, before any intentional manual placements.
    prune_invalid_rolls(measures)
    if source_intent is None:
        # Sprint 14E: extended percussion before phrase-tail recovery.
        from .extended_rolls import apply_extended_rolls
        extended_snapshot = [list(m.notes) for m in measures]
        try:
            extended_rolls = apply_extended_rolls(measures, plans, effective_analysis, overrides, difficulty,
                strict_at=strict_source_at, allowed_at=source_allowed_at_time,
                section_at=_find_section_override,min_roll=cfg.hori.min_roll_duration_sec)
        except Exception as exc:
            for m, notes in zip(measures, extended_snapshot):m.notes=notes
            extended_rolls={"status":"error_rolled_back","error":str(exc)}
        print(f"[TaikoLab Extended Rolls] {difficulty}: {extended_rolls}",flush=True)
        # Sprint 14C: opt-in recovery before any manual edits.
        from .active_recovery import apply_recovery
        recovery_snapshot = [list(m.notes) for m in measures]
        try:
            active_recovery = apply_recovery(
                measures, plans, effective_analysis, overrides, difficulty,
                protected_fills | phrase_guard.get("protected_phrase_bars", set()) | paced_bars,
                strict_at=strict_source_at, allowed_at=source_allowed_at_time,
                section_at=_find_section_override, min_roll=cfg.hori.min_roll_duration_sec,
                tail_protected=((protected_fills | phrase_guard.get("protected_phrase_bars", set())) - refined_bars)
                    | {i for i, slot in enumerate(source_slots) if slot.midi_triplet_evidence}
                    | locked_tom_bars | paced_bars,
            )
        except Exception as exc:
            for m, notes in zip(measures, recovery_snapshot):
                m.notes = notes
            active_recovery = {"status": "error_rolled_back", "error": str(exc)}
        print(f"[TaikoLab Breathing Room] {difficulty}: {active_recovery}", flush=True)
    else:
        extended_rolls = {"status":"disabled_by_source_intent"}
        active_recovery = {"status":"disabled_by_source_intent"}
    # Sprint 14D: final generated roll spacing. Before manual edits.
    from .roll_spacing import enforce as enforce_roll_spacing, assess as audit_roll_spacing, required_gap
    if source_intent is not None:
        from .source_drum_rolls import apply_source_drum_rolls, source_gap
        extended_rolls=apply_source_drum_rolls(measures,slots,source_roll_plans,effective_analysis,midi_route,overrides,
            fidelity_by_bar,effective_rule_diff,difficulty,
            (lambda t:_warp_time_between_slots(t,source_slots,slots)) if warped else (lambda t:t),
            cfg.hori.min_roll_duration_sec)
        generated_balloon_counts.update(extended_rolls.pop("_balloon_targets",{}))
    audio_fill_stats={"status":"disabled"}
    if source_intent is not None:
        from .audio_fill_rolls import apply_audio_fill_rolls
        audio_fill_stats=apply_audio_fill_rolls(measures,source_roll_plans,midi_route,analysis,overrides,
            effective_rule_diff,difficulty,
            (lambda t:_warp_time_between_slots(t,source_slots,slots)) if warped else (lambda t:t),
            cfg.hori.min_roll_duration_sec)
        generated_balloon_counts.update(audio_fill_stats.pop("_balloon_targets",{}))
    if midi_route is not None and midi_route.sustain_rolls:
        from .instrument_development import sustain_rolls as develop_sustains
        snapshot=[list(m.notes) for m in measures]
        try:
            sustain_stats=develop_sustains(measures,slots,midi_route,
                (lambda t:_warp_time_between_slots(t,source_slots,slots)) if warped else (lambda t:t),
                overrides,effective_rule_diff,difficulty,min_roll=cfg.hori.min_roll_duration_sec,
                gap_for=(lambda m,c:source_gap(m,difficulty,overrides)) if source_intent is not None else required_gap,
                unified=source_intent is not None,plans=source_roll_plans,
                protected=sustain_protected if source_intent is not None else ())
        except Exception as exc:
            for m,notes in zip(measures,snapshot):m.notes=notes
            sustain_stats={"status":"error_rolled_back","error":str(exc)}
        generated_balloon_counts.update(sustain_stats.pop("_balloon_targets",{}))
        print(f"[TaikoLab MIDI Sustain Rolls] {difficulty}: " + str({k:v for k,v in sustain_stats.items() if k!="_positions"}),flush=True)
    roll_spacing = enforce_roll_spacing(measures, difficulty, overrides,
                                        min_roll=cfg.hori.min_roll_duration_sec)
    late_generated_big_flattened = 0
    for m, plan in zip(measures, plans):
        span = m.end_sec-m.start_sec
        mid = (m.start_sec+m.end_sec)/2
        for j,n in enumerate(m.notes):
            if n not in big_codes:
                continue
            t=m.start_sec+j*span/max(1,len(m.notes))
            _,_,_,allowed=resolve_section_context_at_time(t,plan,overrides,measure_mid_sec=mid)
            if not master_big or not allowed:
                m.notes[j]=n-2
                late_generated_big_flattened+=1
    if midi_route is not None:
        midi_route.guard_source_silence(measures, sustain_stats.get("_positions",()) if source_intent is not None else ())
        prune_invalid_rolls(measures)
    generated_big_after=sum(n in big_codes for m in measures for n in m.notes)
    midi_routing_report = None
    source_bar_trace={}
    if midi_route is not None:
        midi_routing_report = midi_route.diagnostics(measures, slots)
        if source_intent is not None:
            from .source_trace import generated_source_trace
            source_bar_trace=generated_source_trace(measures,slots,midi_route,audio_fill_stats)
            midi_routing_report["audio_fill_rolls"]=audio_fill_stats
        if source_intent is not None:
            midi_routing_report["mode"]="scoped_source_intent_v1" if intent_zones is not None else "source_intent_v1"
            activity_by_bar={a["bar"]:a for a in midi_route.intent_activity}
            midi_routing_report["source_intent"]={
                "effective":source_intent.model_dump(mode="json"),
                "activity":[{"bar":i+1, **{k:v for k,v in activity_by_bar.get(i,{"status":"no_eligible_evidence"}).items() if k!="bar"}}
                            for i in range(len(measures))],
                "boundary_quantization_rejections":midi_route.intent_boundary_rejections,
                "development_strength":development_strength,
                "expression_by_bar":[{"bar":i+1,**v} for i,v in midi_route.expression_by_bar.items()],
                "development_roles":["drums","bass","guitar","keys","vocals","percussion","other"],
                "development_courses":["easy","normal","hard","oni","ura"],
                "legacy_creative_passes":("shared_arranger" if any(f=="develop" for f in fidelity_by_bar)
                                          else "disabled_by_fidelity"),
            }
            if intent_zones is not None:
                midi_routing_report["scope"]["kind"]="scoped_course"
                midi_routing_report["source_intent"]["zones"]=midi_route.intent_zone_reports
                midi_routing_report["source_intent"]["fidelity_by_bar"]=fidelity_by_bar
                midi_routing_report["source_intent"]["effective"]=None
    manual_big_requested=sum(code in big_codes for key,code in
        ((overrides.note_edits or {}).items() if overrides else ())
        if key.startswith(f"{difficulty}:"))
    manual_roll_codes = {
        TaikoNote.DRUMROLL.value, TaikoNote.BIG_DRUMROLL.value,
        TaikoNote.BALLOON.value, TaikoNote.KUSUDAMA.value, TaikoNote.END.value,
    }
    applied_manual_roll_marker = False
    if overrides and overrides.note_edits:
        prefix = f"{difficulty}:"
        valid_codes = {n.value for n in TaikoNote}
        base_lengths = [len(measure.notes) for measure in measures]
        base_edits: list[tuple[int, int, int]] = []
        positioned_edits: list[tuple[int, int, int, int]] = []
        off_grid_deletions: list[tuple[int, int, int]] = []
        for key, code in overrides.note_edits.items():
            if not key.startswith(prefix) or code not in valid_codes:
                continue
            parts = key.split(":")
            if len(parts) != 3:
                continue
            try:
                m_idx = int(parts[1])
            except ValueError:
                continue
            if not 0 <= m_idx < len(measures):
                continue
            position = parts[2]
            if position.startswith("p"):
                try:
                    numerator, denominator = map(int, position[1:].split("/", 1))
                except ValueError:
                    continue
                # Active manual placements retain the 256-denominator limit.
                # Deletion keys can come from the editor's rendered bounded grid,
                # which can have up to 4096 slots.
                max_denominator = 4096

                if denominator < 1 or denominator > max_denominator or not 0 <= numerator < denominator:
                    continue

                # Canonicalize fractions before making grid decisions. Equivalent
                # positions such as 2/4 and 1/2 must not create different grids.
                divisor = gcd(numerator, denominator)
                numerator //= divisor
                denominator //= divisor

                base_length = base_lengths[m_idx]
                if base_length < 1:
                    raise ValueError(f"Cannot apply manual edits to empty measure {m_idx}")
                scaled_numerator = numerator * base_length
                if scaled_numerator % denominator == 0:
                    # Positions already on the original chart grid can be applied
                    # directly. This includes exact deletions and avoids expanding
                    # the measure just to represent an existing slot.
                    base_edits.append((m_idx, scaled_numerator // denominator, code))
                elif code == TaikoNote.REST.value:
                    # The editor may emit a deletion at a rounded display position
                    # that differs from the original manual placement's exact fraction.
                    # Keep the marker for matching after quantization, but never use
                    # its denominator to expand the measure grid.
                    off_grid_deletions.append((m_idx, numerator, denominator))
                else:
                    positioned_edits.append((m_idx, numerator, denominator, code))
            else:
                try:
                    s_idx = int(position)
                except ValueError:
                    continue
                if 0 <= s_idx < base_lengths[m_idx]:
                    base_edits.append((m_idx, s_idx, code))

        denominators_by_measure: dict[int, list[int]] = {}
        for m_idx, _, denominator, _ in positioned_edits:
            denominators_by_measure.setdefault(m_idx, []).append(denominator)

        for m_idx, denominators in denominators_by_measure.items():
            measure = measures[m_idx]
            base_length = base_lengths[m_idx]
            exact_length = lcm(base_length, *denominators)
            if exact_length <= 4096:
                expanded_length = exact_length
            else:
                # Keep every original slot exactly representable. Use the finest
                # grid, aligned to the original measure grid, that fits the cap.
                expanded_length = (4096 // base_length) * base_length
                if expanded_length < base_length:
                    raise ValueError(
                        f"Original measure grid for measure {m_idx} exceeds 4096 slots; "
                        "cannot preserve its structure within the manual-edit limit"
                    )

            if expanded_length != base_length:
                expanded = [TaikoNote.REST.value] * expanded_length
                scale = expanded_length // base_length
                for slot_idx, note in enumerate(measure.notes):
                    if note != TaikoNote.REST.value:
                        expanded[slot_idx * scale] = note
                measure.notes = expanded

        # Apply edits that already map exactly to original chart slots.
        for m_idx, s_idx, code in base_edits:
            cur_len = len(measures[m_idx].notes)
            base_len = base_lengths[m_idx]
            target_slot = s_idx * (cur_len // base_len)
            measures[m_idx].notes[target_slot] = code
            applied_manual_roll_marker |= code in manual_roll_codes

        # Map off-grid deletion markers onto the final rendered grid. These markers
        # only cancel matching manual placements below; they never erase original
        # chart notes on their own.
        off_grid_deletion_slots: set[tuple[int, int]] = set()
        for m_idx, numerator, denominator in off_grid_deletions:
            resolution = len(measures[m_idx].notes)
            target_slot = max(
                0,
                min(resolution - 1, round((numerator / denominator) * resolution)),
            )
            off_grid_deletion_slots.add((m_idx, target_slot))

        # Apply off-grid placements. If a bounded grid is needed, round all
        # positions onto that one shared grid and reject any accidental overwrite.
        occupied_edit_slots: dict[tuple[int, int], tuple[int, int]] = {}
        for m_idx, numerator, denominator, code in positioned_edits:
            measure = measures[m_idx]
            resolution = len(measure.notes)
            target_slot = max(
                0,
                min(resolution - 1, round((numerator / denominator) * resolution)),
            )
            destination = (m_idx, target_slot)
            if destination in occupied_edit_slots:
                raise ValueError(
                    f"Manual note edits collide in measure {m_idx} at slot {target_slot} "
                    "after grid quantization"
                )
            occupied_edit_slots[destination] = (numerator, denominator)

            # A moved manual note can retain its original exact placement while the
            # editor records a deletion at the rounded display coordinate. If both
            # resolve to this slot, suppress the stale placement. Do not touch a base
            # chart note here; deletion markers alone must not erase original notes.
            if destination in off_grid_deletion_slots:
                continue

            if measure.notes[target_slot] != TaikoNote.REST.value:
                raise ValueError(
                    f"Manual note edit in measure {m_idx} quantizes onto an existing chart note "
                    f"at slot {target_slot}"
                )
            measure.notes[target_slot] = code
            applied_manual_roll_marker |= code in manual_roll_codes

    # Ordinary edits can leave a generated roll incomplete. Repair that damage.
    # Locked rebuilds also tolerate old manual placements that no longer fit.
    # Direct manual roll authoring, however, must retain its markers so the
    # existing API validator can reject invalid input instead of discarding it.
    if repair_manual_rolls or not applied_manual_roll_marker:
        prune_invalid_rolls(measures)
    if source_intent is not None:
        from .instrument_development import _manual_bars, _roll_bars
        source_evidence_bars={i for i,slot in enumerate(source_slots) if slot.midi_triplet_evidence}
        protected_pattern_bars=((protected_fills-source_evidence_bars)
                                |_manual_bars(overrides,difficulty)|_roll_bars(measures))
        if source_development_bars:
            from .source_patterns import normalize_source_patterns
            # Boundary and tom protections prevent synthetic insertion, not
            # final Develop shape enforcement. Keep independent whole-bar locks.
            development_protected = ((protected_fills - source_evidence_bars
                                      - boundary_bars - locked_tom_bars)
                                     | refined_bars | inactive_source_bars | call_claims
                                     | _manual_bars(overrides,difficulty))
            boundary_times = {t for sec in overrides.sections
                              for t in (sec.start_sec,sec.end_sec)} if overrides else set()
            tom_positions = {}
            for (bar,index) in locked_tom_colors:
                candidate = fused.get((bar,index))
                if candidate is not None and candidate.source == "drum:tom":
                    tom_positions.setdefault(bar,set()).add(Fraction(index,slots[bar].grid_size))
            pattern_constraint_stats=normalize_source_patterns(
                measures,plans,effective_rule_diff,report_baseline,
                source_development_bars,development_protected,
                boundary_times=boundary_times,locked_colors=tom_positions)
            for bar in source_development_bars:
                if bar not in development_protected:
                    report_trace.setdefault(bar,{})["engine"]="unified_source_patterns"
        if source_pattern_bars:
            before_revoice=[tuple(m.notes) for m in measures]
            measures=apply_source_patterns(
                measures,plans,fused,protected_bars=protected_pattern_bars,unified=True)
            for bar,(before,measure) in enumerate(zip(before_revoice,measures)):
                if (bar not in source_pattern_bars and tuple(measure.notes)!=before) or len(measure.notes)!=len(before) or any(
                    old!=new and not (old in (1,2) and new in (1,2))
                    for old,new in zip(before,measure.notes)
                ):
                    raise ValueError("Source-intent revoice changed rhythm or protected note type.")
                if tuple(measure.notes)!=before:
                    report_trace[bar]={"engine":"source_patterns"}
            if pattern_constraint_stats["status"]=="disabled":
                pattern_constraint_stats={"status":"revoice_only","grid_changes":0}
        if source_development_bars or source_pattern_bars:
            report_pattern_notes=[tuple(m.notes) for m in measures]
    if midi_routing_report is not None:
        from .instrument_development import finalize_report
        midi_routing_report["instrument_development"]=finalize_report(
            instrument_stats,measures,source_baseline=report_baseline)
        midi_routing_report["pattern_constraints"]=pattern_constraint_stats
        midi_routing_report["sustain_rolls"]=finalize_report(sustain_stats,measures,rolls=True)
        import json
        print(f"[TaikoLab MIDI Routing] {difficulty}: "
              +json.dumps(midi_routing_report,separators=(",",":")),flush=True)
    # Do not alter intentional edits; flag remaining gaps after manual insertion.
    roll_spacing["final_after_manual"] = audit_roll_spacing(measures, difficulty)
    print(f"[TaikoLab Roll Spacing] {difficulty}: {roll_spacing}", flush=True)
    final_big = sum(n in big_codes for m in measures for n in m.notes)
    print(f"[TaikoLab Big Notes] {difficulty}: global={'ON' if master_big else 'OFF'}; "
          f"candidate_sources={dict(big_source_counts)}; generated={generated_big_before}; "
          f"flattened={flattened_big}; late_generated_flattened={late_generated_big_flattened}; generated_retained={generated_big_after}; manual_big_requested={manual_big_requested}; "
          f"final={final_big}; manual_net_change={final_big-generated_big_after}.")
    if not master_big and final_big:
        print(f"[TaikoLab Big Notes] {difficulty}: remaining big hits are after manual edits; "
              "intentional editor placements retained.")
    stars = estimate_star_rating(effective_rule_diff, measures)
    if overrides and difficulty in overrides.difficulty_overrides:
        ov_star = overrides.difficulty_overrides[difficulty].star_rating
        if ov_star is not None:
            stars = ov_star

    auto_balloons = [
        generated_balloon_counts.get(position, 10)
        for position in balloon_positions(measures)
    ]

    if audit is not None:
        audit.measures("final", measures)

    from .build_report import make_build_report
    build_report = make_build_report(measures, plans, report_baseline,
                                     report_pattern_notes, report_trace,
                                     groove_stats, pace_stats, protected_fills, classic_motif_stats)
    if source_intent is not None:
        # Legacy reports compare array indices; development may refine the
        # grid. Report actual rational positions for the opt-in path.
        for row,old,new in zip(build_report["bars"],report_baseline,report_pattern_notes):
            before,after=_hit_positions(old),_hit_positions(new)
            row["added"]=len(after.keys()-before.keys())
            row["removed"]=len(before.keys()-after.keys())
            row["recolored"]=sum(before[k]!=after[k] for k in before.keys() & after.keys())
    # Sprint 14B: diagnostic only. Run after the final notes/rolls are settled.
    try:
        from .phrase_recovery import analyze_recovery
        recovery_report = analyze_recovery(
            measures, plans, effective_analysis, overrides, difficulty,
            protected_fills | phrase_guard.get("protected_phrase_bars", set()) |
            source_pattern_bars | paced_bars,
            warped=warped, strict_at=strict_source_at,
        )
        build_report["phrase_recovery"] = recovery_report
        pacing = recovery_report.get("pacing", {})
        print(f"[TaikoLab Phrase Recovery] {difficulty}: status={recovery_report['status']}; "
              f"gaps={pacing.get('interior_recovery_gaps', 0)}; "
              f"longest_chain={pacing.get('longest_continuous_passage_sec', 0)}s; "
              f"recovery={pacing.get('interior_recovery_pct', 0)}%; "
              f"roll_then_rest={pacing.get('rolls_followed_by_recovery', 0)}; "
              f"candidates={recovery_report.get('candidate_counts', {})}; "
              f"reasons={recovery_report.get('reason_counts', {})}. No edits.", flush=True)
        examples = sorted(
            (c for c in recovery_report.get("candidates", [])
             if c["status"] in ("strong_candidate", "review_candidate")),
            key=lambda c: (-c["score"], c["bar"]),
        )[:6]
        if examples:
            print(f"[TaikoLab Phrase Recovery] {difficulty} review: " + "; ".join(
                f"bar {c['bar']} {c['start_sec']:.2f}-{c['end_sec']:.2f}s "
                f"({c['meter']}, {c['status']}, hits={c['ordinary_hits_in_window']}: "
                f"{', '.join(c['reasons'])})" for c in examples), flush=True)
    except Exception as recovery_error:
        # Experimental reporting must never prevent a chart from being built.
        build_report["phrase_recovery"] = {"status": "unavailable", "error": str(recovery_error)}
        print(f"[TaikoLab Phrase Recovery] {difficulty}: unavailable: {recovery_error}", flush=True)
    # Report actual per-measure targets after course and section settings.
    # These are arrangement targets, not hard guarantees of peak hit rate.
    def bounds(field):
        values = [getattr(plan, field) for plan in plans]
        return [round(min(values), 3), round(max(values), 3)] if values else []
    if dense_claims:
        dense_stats["final_hits_claimed"] = sum(n in (1,2,3,4) for i in dense_claims for n in measures[i].notes)
        print(f"[TaikoLab Density Enrichment] {difficulty}: final claimed hits after recovery/manual={dense_stats['final_hits_claimed']}", flush=True)
    build_report["density_enrichment"] = dense_stats
    build_report["active_recovery"] = active_recovery
    build_report["roll_spacing"] = roll_spacing
    build_report["extended_rolls"] = extended_rolls
    roll_evidence_report["requested_density"] = (getattr(overrides,"fill_roll_density_by_course",{}) or {}).get(difficulty)
    build_report["roll_evidence"] = roll_evidence_report
    from .effective_controls import effective_controls
    try:
        build_report["effective_controls"] = effective_controls(
            overrides,plans,difficulty,effective_rule_diff,active_recovery,roll_evidence_report,measures,
            midi_patterns=midi_routing_report.get("instrument_development") if midi_routing_report else None)
    except Exception as exc:
        build_report["effective_controls"]={"status":"unavailable","error":str(exc)}
    build_report["effective_controls"]["local_groove_calls"]=call_stats
    build_report["effective_controls"]["burst_speed_guard"]=burst_guard
    build_report["effective_controls"]["big_note_audit"]={
        "global_enabled":bool(master_big),
        "initial_generated":generated_big_before,
        "initial_flattened":flattened_big,
        "late_generated_flattened":late_generated_big_flattened,
        "generated_retained":generated_big_after,
        "manual_big_requested":manual_big_requested,
        "final":final_big,
        "final_bars":[m.measure_idx+1 for m in measures if any(n in big_codes for n in m.notes)][:20],
    }
    print(f"[TaikoLab Effective Controls] {difficulty}: {build_report['effective_controls']}",flush=True)
    if midi_routing_report is not None:
        build_report["midi_routing"] = midi_routing_report
    build_report["effective_limits"] = {
        "rule_course": effective_rule_diff,
        "hori_base_nps": cfg.hori.max_nps_for(effective_rule_diff),
        "hori_base_gap_ms": cfg.hori.min_gap_ms_for(effective_rule_diff),
        "blast_bpm_threshold": cfg.hori.blast_bpm_threshold,
        "min_roll_duration_sec": cfg.hori.min_roll_duration_sec,
        "planned_nps_range": bounds("max_nps"),
        "planned_gap_ms_range": bounds("min_gap_ms"),
        "phrase_color_variation": variation_intensity,
    }
    return ChartDifficulty(
        source_bar_trace=source_bar_trace,
        build_report=build_report,
        difficulty=difficulty,
        level_stars=stars,
        measures=measures,
        balloon_counts=auto_balloons,
    )

def build_course(
    analysis: SongAnalysis, slots: list[MeasureSlot], difficulty: DifficultyLevel,
    cfg: AppConfig, overrides: SongOverrides | None = None,
    base_slots: list[MeasureSlot] | None = None,
    rule_difficulty: DifficultyLevel | None = None, *,
    repair_manual_rolls: bool = False, audit=None,
    source_intent: SourceIntentV1 | None = None,
    development_strength: int = 0,
    source_scopes: CourseSourceScopes | None = None,
) -> ChartDifficulty:
    """Build normally, or opt in to resolved song/course/section source intent."""
    saved_source_arrangement=False
    if overrides is not None and overrides.source_arrangement is not None:
        if source_intent is not None or source_scopes is not None or development_strength:
            raise ValueError("Do not combine saved source arrangement with explicit builder intent arguments.")
        from taikolab.source_arrangement import saved_build_inputs
        overrides,source_intent,source_scopes,development_strength=saved_build_inputs(overrides,difficulty,rule_difficulty)
        saved_source_arrangement=True
    if source_scopes is not None and source_intent is None:
        raise ValueError("Scoped source intent requires an explicit song intent.")
    if source_intent is not None:
        source_intent=SourceIntentV1.model_validate(source_intent)
        if source_scopes is None:
            validate_build_intent(source_intent)
        if type(development_strength) is not int or not 0<=development_strength<=100:
            raise ValueError("Development strength must be a whole number from 0 to 100.")
        if source_scopes is None and development_strength and source_intent.fidelity!="develop":
            raise ValueError("Development strength requires develop fidelity.")
        if overrides is not None and any(
            sec.midi_routing_mode!="inherit" or any(r.midi_routing_mode!="inherit" for r in sec.difficulty_rules.values())
            for sec in overrides.sections
        ):
            raise ValueError("Source intent cannot replace explicit section MIDI routing without migration.")
        if overrides is None:
            overrides=SongOverrides(song_id=analysis.song_id,preset=cfg.preset.name)
        zones=None
        if source_scopes is not None:
            if not slots or (base_slots is not None and len(base_slots)!=len(slots)):
                raise ValueError("Scoped source intent requires matching nonempty source and output bar grids.")
            zones=resolve_course_zones(source_intent,source_scopes,overrides.sections,slots)
            if development_strength and not any(z.intent.fidelity=="develop" for z in zones):
                if saved_source_arrangement:development_strength=0
                else:raise ValueError("Development strength requires at least one develop scope.")
        return _build_course_core(analysis,slots,difficulty,cfg,overrides,base_slots,rule_difficulty,
                                  repair_manual_rolls=repair_manual_rolls,audit=audit,
                                  source_intent=source_intent,development_strength=development_strength,intent_zones=zones)
    if development_strength:
        raise ValueError("Development strength requires an explicit source intent.")

    from .section_routing import routing_zones, splice_variant
    if overrides is None or not any(
        sec.midi_routing_mode != "inherit" or any(r.midi_routing_mode != "inherit" for r in sec.difficulty_rules.values())
        for sec in overrides.sections):
        return _build_course_core(analysis,slots,difficulty,cfg,overrides,base_slots,rule_difficulty,
                                  repair_manual_rolls=repair_manual_rolls,audit=audit)
    zones=routing_zones(overrides,slots,difficulty,rule_difficulty)
    def generate(spec, local_audit, mask=None):
        ov=overrides.model_copy(update={"midi_routing":spec}) if overrides is not None else None
        try:
            return _build_course_core(analysis,slots,difficulty,cfg,ov,base_slots,rule_difficulty,
                                      repair_manual_rolls=repair_manual_rolls,audit=local_audit,routing_mask=mask)
        except ValueError as exc:
            if mask is None:raise
            bar_list=sorted(mask)
            raise ValueError(f"{difficulty.upper()} routing zone ({len(bar_list)} bars, first bar {bar_list[0]+1}): {exc}") from exc
    if not zones:
        return generate(overrides.midi_routing if overrides is not None else None,audit)
    if len(zones)==1:
        spec,mask=zones[0]
        # Exact inherited routing remains on the previous unscoped path.
        return generate(spec,audit,mask if spec is not None and spec!=overrides.midi_routing else None)
    # Build each distinct routing spec on the unchanged complete grid; use
    # existing safe roll/balloon splicing. Other bars retain their own variant.
    result=None
    summaries=[]
    for spec,mask in zones:
        candidate=generate(spec,audit if result is None else None,mask if spec is not None else None)
        report=candidate.build_report or {}
        summaries.append({"mode":"tracks" if spec is not None else "legacy",
                          "bars":[i+1 for i in sorted(mask)],
                          "routing":report.get("midi_routing")})
        if result is None:result=candidate
        else:result=splice_variant(result,candidate,mask)
    result.level_stars=estimate_star_rating(rule_difficulty or difficulty,result.measures)
    explicit=overrides.difficulty_overrides.get(difficulty) if overrides else None
    if explicit is not None and explicit.star_rating is not None:result.level_stars=explicit.star_rating
    result.build_report={"midi_routing":{"mode":"section_variants","zones":summaries,
        "note":"MIDI routing is evaluated inside the listed bars only; inventory counts cover the source MIDI. Legacy candidates use the full grid."}}
    return result

