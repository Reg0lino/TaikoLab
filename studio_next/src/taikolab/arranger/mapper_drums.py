"""Drum-driven Taiko mapping with hands-over-feet streams, tom-pitch shaping and solo/quiet cymbal rescue."""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from .color_quota import ColorQuota
from dataclasses import dataclass

from taikolab.arranger.quantizer import MeasureSlot, time_to_measure_slot
from taikolab.arranger.drum_fidelity import preserve_authored_pair
from taikolab.arranger.hihat_policy import allowed_hat_indices
from taikolab.arranger.section_builder import source_allowed_at_time
from taikolab.arranger.section_builder import MeasurePlan, resolve_follow_mode_at_time, resolve_section_context_at_time, resolve_section_thresholds_at_time
from taikolab.arranger.section_builder import _find_section_override
from taikolab.arranger.tom_voicing import tom_settings, pitched_tom_target, alternate_tom_runs
from taikolab.config import AppConfig
from taikolab.schemas import DrumHit, SongOverrides, TaikoNote, TaikoTarget

_HIGH_TOM_PITCHES = frozenset({47, 48, 50})
_LOW_TOM_PITCHES = frozenset({41, 43, 45})
_SOLO_CYMBAL_CLEARANCE_SEC = 0.250
_QUIET_CYMBAL_CLEARANCE_SEC = 0.065


@dataclass
class PlacedCandidate:
    measure_idx: int
    slot_idx: int
    time_sec: float
    note_type: int
    priority: float
    source: str
    pitch: int | None = None
    tom_color_locked: bool = False
    tom_alternate: bool = False


def _target_to_note(
    target: TaikoTarget,
    velocity: float,
    cfg: AppConfig,
    enable_big: bool,
    big_threshold: float | None = None,
) -> int:
    thresh = big_threshold if big_threshold is not None else cfg.preset.big_note_threshold
    if target == "ignore":
        return TaikoNote.REST
    if target == "big_don":
        return TaikoNote.BIG_DON if enable_big else TaikoNote.DON
    if target == "big_kat":
        return TaikoNote.BIG_KAT if enable_big else TaikoNote.KAT
    if target == "don":
        if enable_big and velocity >= min(0.98, thresh + 0.08):
            return TaikoNote.BIG_DON
        return TaikoNote.DON
    if target == "kat":
        if enable_big and velocity >= min(0.98, thresh + 0.08):
            return TaikoNote.BIG_KAT
        return TaikoNote.KAT
    return TaikoNote.REST


def _effective_drum_target(hit: DrumHit, cfg: AppConfig, tom_mode="legacy", tom_bias=0.5) -> TaikoTarget:
    target = cfg.preset.drum_mapping.get(hit.drum_class, "don")
    if hit.drum_class == "tom" and target != "ignore":
        if tom_mode != "legacy":
            return pitched_tom_target(hit.pitch, tom_bias, target)
        if hit.pitch in _HIGH_TOM_PITCHES:
            return "kat"
        if hit.pitch in _LOW_TOM_PITCHES:
            return "don"
    return target


def _strong_beat_step(slot: MeasureSlot) -> int:
    if slot.numerator == 6 and slot.denominator == 8:
        return max(1, slot.grid_size // 2)
    if slot.numerator == 12 and slot.denominator == 8:
        return max(1, slot.grid_size // 4)
    return max(1, slot.grid_size // max(1, slot.numerator))


def _drum_priority(hit: DrumHit) -> float:
    base = {
        "snare": 1.0,
        "kick": 0.95,
        "crash": 0.92,
        "tom": 0.88,
        "ride": 0.25,
        "hihat": 0.20,
        "unknown": 0.50,
    }.get(hit.drum_class, 0.50)
    return base * (0.5 + 0.5 * hit.velocity)


def _merge_flam_drum_hits(drum_hits: list[DrumHit], flam_threshold_sec: float = 0.065, *, audit=None, preserve_pair=None) -> list[DrumHit]:
    """Merge micro-displaced kick+snare/tom flams (<=65ms) so they do not produce colliding notes."""
    if len(drum_hits) < 2:
        return drum_hits
    sorted_hits = sorted(drum_hits, key=lambda h: h.time_sec)
    merged: list[DrumHit] = []
    i = 0
    while i < len(sorted_hits):
        cur = sorted_hits[i]
        if i + 1 < len(sorted_hits):
            nxt = sorted_hits[i + 1]
            classes = {cur.drum_class, nxt.drum_class}
            dt = abs(nxt.time_sec - cur.time_sec)
            if 0.005 <= dt <= flam_threshold_sec and "kick" in classes and ("snare" in classes or "tom" in classes):
                if preserve_pair is not None and preserve_pair(cur, nxt):
                    if audit is not None:
                        audit.decision(cur, "authored_pair_preserved")
                        audit.decision(nxt, "authored_pair_preserved")
                    merged.append(cur)
                    i += 1
                    continue
                hand_hit = nxt if nxt.drum_class in ("snare", "tom") else cur
                foot_hit = cur if cur.drum_class == "kick" else nxt
                merged.append(
                    DrumHit(
                        time_sec=hand_hit.time_sec,
                        drum_class=hand_hit.drum_class,
                        velocity=min(1.0, max(hand_hit.velocity, foot_hit.velocity * 0.95)),
                        source=hand_hit.source,
                        pitch=hand_hit.pitch,
                    )
                )
                if audit is not None:
                    audit.flam(hand_hit, foot_hit, merged[-1])
                i += 2
                continue
        merged.append(cur)
        i += 1
    return merged


def _nearest_time_distance(sorted_times: list[float], t: float) -> float:
    if not sorted_times:
        return float("inf")
    pos = bisect_left(sorted_times, t)
    best = float("inf")
    if pos < len(sorted_times):
        best = min(best, abs(sorted_times[pos] - t))
    if pos > 0:
        best = min(best, abs(t - sorted_times[pos - 1]))
    return best


def _demote_stream_big_notes(
    placed: dict[tuple[int, int], PlacedCandidate],
) -> None:
    """Hands Over Feet: in rapid 16th streams (Delta t <= 0.19s), demote Big Notes and let hands (snare/tom) win."""
    by_measure: dict[int, list[tuple[int, PlacedCandidate]]] = {}
    for (m_idx, s_idx), cand in placed.items():
        by_measure.setdefault(m_idx, []).append((s_idx, cand))

    for items in by_measure.values():
        if len(items) < 3:
            continue
        items.sort(key=lambda pair: pair[0])
        for idx, (s_idx, cand) in enumerate(items):
            prev_close = (idx > 0) and (cand.time_sec - items[idx - 1][1].time_sec <= 0.19)
            next_close = (idx + 1 < len(items)) and (items[idx + 1][1].time_sec - cand.time_sec <= 0.19)
            if prev_close or next_close:
                # Inside any rapid stream or fill: big notes are strictly forbidden
                if cand.note_type == TaikoNote.BIG_DON:
                    cand.note_type = TaikoNote.DON
                elif cand.note_type == TaikoNote.BIG_KAT:
                    cand.note_type = TaikoNote.KAT
                # If this slot had snare or tom hands alongside a kick pedal, hands win!
                if "snare" in cand.source or cand.pitch in (37, 38, 39, 40):
                    cand.note_type = TaikoNote.KAT


def _shape_drum_fills(
    placed: dict[tuple[int, int], PlacedCandidate],
    slots: list[MeasureSlot],
) -> None:
    """Break up Don-heavy drum fills into natural Ka/Don Taiko sticking, strictly favoring hands."""
    by_measure: dict[int, list[tuple[int, PlacedCandidate]]] = {}
    for (m_idx, s_idx), cand in placed.items():
        by_measure.setdefault(m_idx, []).append((s_idx, cand))

    for m_idx, items in by_measure.items():
        if len(items) < 4 or m_idx >= len(slots):
            continue
        items.sort(key=lambda pair: pair[0])
        grid_size = max(1, slots[m_idx].grid_size)

        clusters: list[list[tuple[int, PlacedCandidate]]] = []
        cur: list[tuple[int, PlacedCandidate]] = [items[0]]
        for pair in items[1:]:
            if pair[1].time_sec - cur[-1][1].time_sec <= 0.19:
                cur.append(pair)
            else:
                if len(cur) >= 4:
                    clusters.append(cur)
                cur = [pair]
        if len(cur) >= 4:
            clusters.append(cur)

        for cluster in clusters:
            has_fill_voice = any(c.source in ("drum:snare", "drum:tom") for _, c in cluster)
            late_or_dense = cluster[-1][0] >= int(grid_size * 0.5) or len(cluster) >= 6
            if not (has_fill_voice and late_or_dense):
                continue

            # Strip any big notes inside the fill cluster
            for _, cand in cluster:
                if cand.note_type == TaikoNote.BIG_DON:
                    cand.note_type = TaikoNote.DON
                elif cand.note_type == TaikoNote.BIG_KAT:
                    cand.note_type = TaikoNote.KAT

            # Hands Over Feet: In any dense 16th stream (>=4 hits), hands (snare/tom) strictly override foot kicks!
            for s_idx, cand in cluster:
                if cand.source in ("drum:snare", "drum:slam"):
                    cand.note_type = TaikoNote.KAT
                    cand.source = "drum:snare"
                elif cand.note_type in (TaikoNote.BIG_DON, TaikoNote.BIG_KAT):
                    cand.note_type = TaikoNote.DON if cand.note_type == TaikoNote.BIG_DON else TaikoNote.KAT

            don_streak = 0
            for idx_in_cluster, (s_idx, cand) in enumerate(cluster):
                is_don = cand.note_type in (TaikoNote.DON, TaikoNote.BIG_DON)
                is_kat = cand.note_type in (TaikoNote.KAT, TaikoNote.BIG_KAT)
                if is_don:
                    don_streak += 1
                    if not cand.tom_color_locked and s_idx > 0 and (
                        (cand.source == "drum:tom" and cand.pitch is None and idx_in_cluster % 2 == 0)
                        or don_streak >= 3
                    ):
                        cand.note_type = TaikoNote.KAT
                        don_streak = 0
                elif is_kat:
                    don_streak = 0


def _balance_don_heavy_tom_grooves(
    placed: dict[tuple[int, int], PlacedCandidate],
) -> None:
    """Prevent monotonous Don walls in dense tom-heavy grooves (e.g. LinnDrum/surf beats)."""
    by_measure: dict[int, list[tuple[int, PlacedCandidate]]] = {}
    for (m_idx, s_idx), cand in placed.items():
        by_measure.setdefault(m_idx, []).append((s_idx, cand))

    for items in by_measure.values():
        if len(items) < 6:
            continue
        items.sort(key=lambda pair: pair[0])
        dons = sum(1 for _, c in items if c.note_type in (TaikoNote.DON, TaikoNote.BIG_DON))
        if dons / len(items) < 0.85:
            continue
        toms = [(s_idx, c) for s_idx, c in items if s_idx > 0 and c.source == "drum:tom" and not c.tom_color_locked]
        for idx, (_, cand) in enumerate(toms):
            if idx % 2 == 1:
                cand.note_type = TaikoNote.KAT


def _rescue_solo_and_quiet_cymbals(
    placed: dict[tuple[int, int], PlacedCandidate],
    ignored_cymbals: list[DrumHit],
    core_times: list[float],
    slots: list[MeasureSlot],
    plans: list[MeasurePlan],
    cfg: AppConfig,
    overrides: SongOverrides | None = None,
) -> None:
    """Place eligible quiet time-keeping hi-hats/rides clear of kick/snare/tom."""
    if not ignored_cymbals:
        return

    core_count_by_bar: dict[int, int] = {}
    for m_idx, _ in placed:
        core_count_by_bar[m_idx] = core_count_by_bar.get(m_idx, 0) + 1

    for hit in ignored_cymbals:
        loc = time_to_measure_slot(hit.time_sec, slots)
        if loc is None:
            continue
        m_idx, s_idx = loc
        plan = plans[m_idx]
        if plan.follow_mode in ("vocals", "guitar", "vocals_guitar") or plan.difficulty == "easy" or plan.low_energy_guitar:
            continue
        thresholds = resolve_section_thresholds_at_time(hit.time_sec, plan, overrides)
        if hit.drum_class == "ride" and thresholds["ride_cymbal_mode"] == "ignore":
            continue

        cymbal_scale = float(thresholds["cymbal_sensitivity"])
        if cymbal_scale <= 0.01:
            continue
        mid_t = (slots[m_idx].start_sec + slots[m_idx].end_sec) / 2
        _, drum_sens, _, _ = resolve_section_context_at_time(hit.time_sec, plan, overrides, measure_mid_sec=mid_t)
        eff_vel = min(1.0, hit.velocity * drum_sens * cymbal_scale)
        key = (m_idx, s_idx)
        if key in placed:
            continue

        bar_cores = core_count_by_bar.get(m_idx, 0)
        dist = _nearest_time_distance(core_times, hit.time_sec)
        beat_step = _strong_beat_step(slots[m_idx])

        if bar_cores <= 2:
            if eff_vel < 0.42 or dist < _QUIET_CYMBAL_CLEARANCE_SEC:
                continue
            if plan.difficulty == "normal" and (s_idx % beat_step) != 0:
                continue
            placed[key] = PlacedCandidate(
                measure_idx=m_idx,
                slot_idx=s_idx,
                time_sec=hit.time_sec,
                note_type=TaikoNote.KAT,
                priority=0.58 * eff_vel,
                source=f"drum:{hit.drum_class}",
                pitch=hit.pitch,
            )
            continue

        if dist < _SOLO_CYMBAL_CLEARANCE_SEC:
            continue
        is_open_hat_or_ride = hit.drum_class == "ride" or hit.pitch == 46
        if plan.difficulty == "normal":
            min_vel = 0.72 if is_open_hat_or_ride else 1.1
        else:
            min_vel = 0.55 if is_open_hat_or_ride else max(0.82, cfg.preset.hihat_min_velocity * 0.90)
        if eff_vel < min_vel:
            continue

        placed[key] = PlacedCandidate(
            measure_idx=m_idx,
            slot_idx=s_idx,
            time_sec=hit.time_sec,
            note_type=TaikoNote.KAT,
            priority=0.60 * eff_vel,
            source=f"drum:{hit.drum_class}",
            pitch=hit.pitch,
        )



def _find_fill_breakthrough_indices(clean_hits: list[DrumHit]) -> set[int]:
    """Detect rapid snare/tom drum fills (>=4 hits in <=1.0s) so vocal/guitar breaks don't mute solo fills."""
    core_idx = [i for i, h in enumerate(clean_hits) if h.drum_class in ("kick", "snare", "tom", "crash")]
    breakthrough: set[int] = set()
    for pos, start_i in enumerate(core_idx):
        t0 = clean_hits[start_i].time_sec
        cluster = [start_i]
        for next_i in core_idx[pos + 1:]:
            if clean_hits[next_i].time_sec - t0 > 1.0:
                break
            cluster.append(next_i)
        if len(cluster) >= 4:
            fill_voices = sum(1 for idx in cluster if clean_hits[idx].drum_class in ("snare", "tom"))
            if fill_voices >= 2:
                breakthrough.update(cluster)
    return breakthrough


def map_drum_hits(
    drum_hits: list[DrumHit],
    slots: list[MeasureSlot],
    plans: list[MeasurePlan],
    cfg: AppConfig,
    overrides: SongOverrides | None = None,
    *, audit=None,
) -> dict[tuple[int, int], PlacedCandidate]:
    """Map DrumHits onto cells with Hands-Over-Feet fills, tom-pitch, and solo cymbal intelligence."""
    clean_hits = _merge_flam_drum_hits(
        drum_hits, **({"audit": audit} if audit is not None else {}),
        preserve_pair=lambda a, b: preserve_authored_pair(a, b, slots, plans, overrides),
    )
    hat_mode = overrides.hihat_mode if overrides else "legacy"
    allowed_hats = allowed_hat_indices(clean_hits, slots, time_to_measure_slot, hat_mode)
    placed: dict[tuple[int, int], PlacedCandidate] = {}
    ignored_cymbals: list[DrumHit] = []
    core_times: list[float] = []

    fill_breakthrough = _find_fill_breakthrough_indices(clean_hits)

    for hit_idx, hit in enumerate(clean_hits):
        if hit.drum_class == "hihat" and allowed_hats is not None and hit_idx not in allowed_hats:
            if audit is not None:
                audit.decision(hit, "hihat_policy")
            continue  # Deliberately suppressed hats must not enter the rescue pool.
        loc = time_to_measure_slot(hit.time_sec, slots)
        if loc is None:
            if audit is not None:
                audit.decision(hit, "outside_grid")
            continue
        m_idx, s_idx = loc
        plan = plans[m_idx]
        mid_t = 0.5 * (slots[m_idx].start_sec + slots[m_idx].end_sec)
        eff_mode, drum_sens, _, enable_big = resolve_section_context_at_time(
            hit.time_sec, plan, overrides, measure_mid_sec=mid_t
        )
        sec_thresh = resolve_section_thresholds_at_time(hit.time_sec, plan, overrides)
        cym_sens = float(sec_thresh["cymbal_sensitivity"])
        ride_mode = str(sec_thresh["ride_cymbal_mode"])
        big_thresh = sec_thresh["big_note_threshold"]
        eff_big_thresh = float(big_thresh) if big_thresh is not None else cfg.preset.big_note_threshold

        if not source_allowed_at_time("drums", hit.time_sec, plan, overrides):
            if audit is not None:
                audit.decision(hit, "source_excluded")
            continue
        is_solo_fill = (hit_idx in fill_breakthrough and plan.difficulty != "easy" and plan.blend_style == "simultaneous")
        if eff_mode in ("vocals", "guitar", "vocals_guitar") and not is_solo_fill:
            if audit is not None:
                audit.decision(hit, "follow_mode_excluded")
            continue

        cymbal_scale = cym_sens if hit.drum_class in ("hihat", "ride", "crash") else 1.0
        if cymbal_scale <= 0.01:
            if audit is not None:
                audit.decision(hit, "cymbal_sensitivity_gate")
            continue
        eff_vel = min(1.0, hit.velocity * drum_sens * cymbal_scale)
        if hit.drum_class == "ride":
            if ride_mode == "ignore":
                if audit is not None:
                    audit.decision(hit, "ride_policy_excluded")
                continue
            if ride_mode == "accents_and_solo" and cfg.preset.drum_mapping.get("ride") == "ignore":
                ignored_cymbals.append(hit)
                if audit is not None:
                    audit.decision(hit, "ride_policy_rescue_pool")
                continue
        elif hit.drum_class == "hihat" and hat_mode == "legacy" and cfg.preset.drum_mapping.get("hihat") == "ignore":
            ignored_cymbals.append(hit)
            if audit is not None:
                audit.decision(hit, "hihat_mapping_rescue_pool")
            continue
        if eff_vel < 0.25:
            if audit is not None:
                audit.decision(hit, "effective_velocity_below_025")
            continue

        tom_mode, tom_bias, alternate = ("legacy", .5, False)
        if hit.drum_class == "tom":
            tom_mode, tom_bias, alternate = tom_settings(
                overrides, _find_section_override(hit.time_sec, overrides), plan.difficulty)
        tom_alt = hit.drum_class == "tom" and tom_mode != "legacy" and alternate
        tom_lock = hit.drum_class == "tom" and (tom_mode == "faithful" or tom_alt)
        target = "kat" if ((hit.drum_class == "ride" and ride_mode == "full_kat") or (hit.drum_class == "hihat" and hat_mode != "legacy")) else _effective_drum_target(hit, cfg, tom_mode, tom_bias)
        beat_step = _strong_beat_step(slots[m_idx])
        eff_vel_big = eff_vel + (0.12 if (plan.gp_accent and (s_idx % beat_step) == 0) else 0.0)
        note = _target_to_note(target, min(1.0, eff_vel_big), cfg, enable_big, big_threshold=eff_big_thresh)
        if note == TaikoNote.REST:
            if audit is not None:
                audit.decision(hit, "mapping_ignore")
            continue

        core_times.append(hit.time_sec)
        prio = _drum_priority(hit) * drum_sens
        key = (m_idx, s_idx)
        existing = placed.get(key)

        if existing is None:
            placed[key] = PlacedCandidate(
                measure_idx=m_idx,
                slot_idx=s_idx,
                time_sec=hit.time_sec,
                note_type=note,
                priority=prio,
                source=f"drum:{hit.drum_class}",
                pitch=hit.pitch, tom_color_locked=tom_lock, tom_alternate=tom_alt,
            )
        else:
            if audit is not None:
                audit.decision(hit, "slot_collision_encountered")
            pair = {existing.source, f"drum:{hit.drum_class}"}
            # Measure downbeat (s_idx == 0): Kick + Crash / Snare favors Big Don
            if s_idx == 0 and enable_big and "drum:kick" in pair and ("drum:crash" in pair or "drum:snare" in pair):
                if hit.velocity >= eff_big_thresh or existing.priority >= 0.85:
                    existing.note_type = TaikoNote.BIG_DON
                    existing.priority = max(existing.priority, prio) + 0.15
                    existing.source = "drum:slam"
                    continue

            # Measure backbeat slams on strong quarter beats
            if not plan.free_timing and s_idx > 0 and enable_big and "drum:kick" in pair and "drum:snare" in pair:
                is_strong_beat = (s_idx % beat_step) == 0
                if is_strong_beat and (hit.velocity >= eff_big_thresh or existing.priority >= 0.85):
                    existing.note_type = TaikoNote.BIG_DON
                    existing.priority = max(existing.priority, prio) + 0.15
                    existing.source = "drum:slam"
                    continue

            if s_idx > 0 and "drum:kick" in pair and "drum:tom" in pair:
                if hit.drum_class == "tom":
                    existing.note_type = TaikoNote.KAT if target in ("kat", "big_kat") else TaikoNote.DON
                    existing.pitch = hit.pitch
                    existing.time_sec = hit.time_sec
                    existing.tom_color_locked = tom_lock
                    existing.tom_alternate = tom_alt
                # If the tom was first, retain its already mapped color and pitch.
                # Legacy retains its former color behavior for compatibility.
                elif not (existing.tom_color_locked or existing.tom_alternate):
                    old_mode, old_bias, _ = tom_settings(
                        overrides, _find_section_override(existing.time_sec, overrides), plan.difficulty)
                    if old_mode == "legacy":
                        existing.note_type = TaikoNote.KAT
                    else:
                        existing.note_type = TaikoNote.KAT if existing.note_type in (TaikoNote.KAT, TaikoNote.BIG_KAT) else TaikoNote.DON
                existing.priority = max(existing.priority, prio)
                existing.source = "drum:tom"
                continue

            if s_idx == 0 and "drum:kick" in pair:
                if existing.source != "drum:kick":
                    existing.note_type = TaikoNote.BIG_DON if (enable_big and note in (TaikoNote.BIG_DON, TaikoNote.BIG_KAT)) else TaikoNote.DON
                    existing.source = "drum:kick"
                    existing.pitch = hit.pitch
                    existing.tom_color_locked = False
                    existing.tom_alternate = False
                    existing.priority = max(existing.priority, prio)
                continue

            if prio > existing.priority:
                placed[key] = PlacedCandidate(
                    measure_idx=m_idx,
                    slot_idx=s_idx,
                    time_sec=hit.time_sec,
                    note_type=note,
                    priority=prio,
                    source=f"drum:{hit.drum_class}",
                    pitch=hit.pitch, tom_color_locked=tom_lock, tom_alternate=tom_alt,
                )

    core_times.sort()
    _rescue_solo_and_quiet_cymbals(placed, ignored_cymbals, core_times, slots, plans, cfg, overrides)
    alternate_tom_runs(placed, slots)
    _shape_drum_fills(placed, slots)
    _balance_don_heavy_tom_grooves(placed)
    _demote_stream_big_notes(placed)
    # Only existing audio-derived candidates are recolored; never add evidence.
    # Protect every grid cell with a genuine MIDI attack, including merged flams.
    audio_ratio=getattr(overrides,"audio_found_ka_ratio",None)
    cymbal_ratio=getattr(overrides,"isolated_cymbal_ka_ratio",None)
    unknown_ratio=getattr(overrides,"unknown_drum_ka_ratio",None)
    if any(r is not None for r in (audio_ratio,cymbal_ratio,unknown_ratio)):
        origins=defaultdict(set)
        voices=defaultdict(set)
        for hit in drum_hits:
            loc=time_to_measure_slot(hit.time_sec,slots)
            if loc is not None:
                origins[loc].add(hit.source)
                voices[loc].add(hit.drum_class)
        quotas={}
        for loc,cand in sorted(placed.items()):
            if not origins[loc] or cand.tom_color_locked or cand.note_type not in (1,2,3,4):continue
            if audio_ratio is not None and "tab" not in origins[loc]:
                kind,ratio="audio",audio_ratio
            elif cymbal_ratio is not None and voices[loc]<={"hihat","ride","crash"}:
                kind,ratio="cymbal",cymbal_ratio
            elif unknown_ratio is not None and "tab" in origins[loc] and "unknown" in voices[loc] and not voices[loc].intersection({"kick","snare","tom"}):
                kind,ratio="unknown",unknown_ratio
            else:continue
            if kind not in quotas:
                quotas[kind]=ColorQuota(ratio,plans[loc[0]].groove_triple_complexity)
            ka=quotas[kind].next_ka()
            cand.note_type=(4 if ka else 3) if cand.note_type in (3,4) else (2 if ka else 1)
    return placed