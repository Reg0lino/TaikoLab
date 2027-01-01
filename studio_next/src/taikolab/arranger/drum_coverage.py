"""Read-only arranger audit of cached aligned drum hits.

Cell occupancy is not one-to-one hit recall: simultaneous limbs and distinct
onsets quantized into one cell are intentionally reported separately. No audio
scan, export, or production arrangement settings are changed.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

PLAYABLE = {1, 2, 3, 4}
CORE = {"kick", "snare", "tom", "crash"}
STAGES = ("mapper", "source_fusion", "roll_pool", "spacing", "density",
          "phrase_priority", "ergonomic", "patterns", "final")


class DrumCoverageAudit:
    def __init__(self):
        self.rows = []
        self._by_id = {}
        self.stages = {}
        self.plans = []
        self.slots = []
        self.grid_refinements = []

    def begin(self, hits, slots, plans, locate, original_hits=None):
        self.slots = list(slots)
        for i, slot in enumerate(slots):
            plan = plans[i]
            self.plans.append({
                "bar": i+1, "start_sec": slot.start_sec, "end_sec": slot.end_sec,
                "grid": slot.grid_size, "meter": f"{slot.numerator}/{slot.denominator}",
                "triplet_evidence": bool(getattr(slot, "midi_triplet_evidence", False)),
                "max_nps": plan.max_nps, "min_gap_ms": plan.min_gap_ms,
                "density_scale": plan.density_scale,
                "follow_mode": plan.follow_mode,
                "rhythm_sources": sorted(plan.rhythm_sources) if plan.rhythm_sources is not None else None,
            })
        originals = hits if original_hits is None else original_hits
        for i, hit in enumerate(hits):
            loc = locate(hit.time_sec, slots)
            cell = self._key(*loc) if loc is not None else None
            row = {
                "hit_id": i, "class": hit.drum_class, "source": hit.source,
                "pitch": hit.pitch, "velocity": hit.velocity,
                "analysis_time_sec": originals[i].time_sec,
                "time_sec": hit.time_sec,
                "bar": loc[0]+1 if loc is not None else None,
                "slot": loc[1] if loc is not None else None,
                "grid": slots[loc[0]].grid_size if loc is not None else None,
                "mapper_decision": "", "_cell": cell,
            }
            if loc is not None:
                slot = slots[loc[0]]
                row["grid_error_ms"] = round(1000*(slot.start_sec +
                    (slot.end_sec-slot.start_sec)*loc[1]/slot.grid_size-hit.time_sec), 3)
            else:
                row["grid_error_ms"] = None
            self._by_id[id(hit)] = row
            self.rows.append(row)

    def decision(self, hit, reason):
        row = self._by_id.get(id(hit))
        if row is not None:
            row["mapper_decision"] = reason

    def flam(self, hand, foot, merged):
        self.decision(foot, "flam_merged_foot")
        self.decision(hand, "flam_retained_hand")
        if id(hand) in self._by_id:
            self._by_id[id(merged)] = self._by_id[id(hand)]

    def _key(self, bar, slot):
        return (bar, Fraction(slot, self.slots[bar].grid_size))

    def candidates(self, stage, candidates):
        self.stages[stage] = {
            self._key(m, s): (int(c.note_type), str(c.source), float(c.time_sec))
            for (m, s), c in candidates.items()
            if int(c.note_type) in PLAYABLE
        }

    def pool(self, stage, by_measure, exclude=()):
        self.candidates(stage, {
            (m, s): c for m, bar in enumerate(by_measure) if m not in exclude
            for s, c in bar.items()
        })

    def measures(self, stage, measures):
        self.stages[stage] = {
            (i, Fraction(s, len(m.notes))): (int(note), "", None)
            for i, m in enumerate(measures)
            for s, note in enumerate(m.notes) if int(note) in PLAYABLE
        }

    def report(self):
        groups = defaultdict(list)
        for row in self.rows:
            if row["_cell"] is not None:
                groups[row["_cell"]].append(row)
        final = self.stages.get("final", {})
        mapper = self.stages.get("mapper", {})
        result = []
        for row in self.rows:
            cell = row["_cell"]
            peers = groups.get(cell, [])
            occupied = {stage: cell in self.stages.get(stage, {}) for stage in STAGES}
            # Direct mapper identity is corroborated by source AND its input
            # timestamp. A slam or another instrument sharing the cell is not
            # counted as an individual retained hit.
            mapped = mapper.get(cell)
            direct = bool(mapped and mapped[1] == "drum:"+row["class"] and
                          abs(mapped[2]-row["time_sec"]) < 1e-6 and
                          row["mapper_decision"] != "flam_merged_foot")
            if cell is None:
                loss = "outside_grid"
            elif occupied["final"]:
                loss = "occupied"
            elif not any(occupied.values()):
                loss = row["mapper_decision"] or "not_mapped"
            else:
                last = max(i for i, stage in enumerate(STAGES) if occupied[stage])
                loss = "lost_at_"+STAGES[last+1] if last+1 < len(STAGES) else "occupied"
            result.append({
                **{k: v for k, v in row.items() if k != "_cell"},
                "shared_cell_hits": len(peers), "mapper_direct": direct,
                "mapper_source": mapped[1] if mapped else "",
                **occupied, "final_note": final[cell][0] if cell in final else 0,
                "outcome": loss,
            })
        class_summary = {}
        for name in sorted({r["class"] for r in result}):
            subset = [r for r in result if r["class"] == name]
            class_summary[name] = {
                "hits": len(subset),
                "mapper_direct_hits": sum(r["mapper_direct"] for r in subset),
                "final_occupied_hit_targets": sum(r["final"] for r in subset),
                "shared_target_hits": sum(r["shared_cell_hits"] > 1 for r in subset),
                "mapper_decisions": dict(Counter(r["mapper_decision"] or "no_explicit_skip" for r in subset)),
                "outcomes": dict(Counter(r["outcome"] for r in subset)),
            }
        core_cells = {c for c, g in groups.items() if any(r["class"] in CORE for r in g)}
        all_cells = set(groups)
        collisions = [c for c, g in groups.items()
                      if max(r["time_sec"] for r in g)-min(r["time_sec"] for r in g) > .005]
        core_collisions = [c for c, g in groups.items() if len(
            {r["time_sec"] for r in g if r["class"] in CORE}) > 1 and
            max(r["time_sec"] for r in g if r["class"] in CORE)-
            min(r["time_sec"] for r in g if r["class"] in CORE) > .005]
        collision_details = []
        for cell in core_collisions:
            hits = sorted((r for r in groups[cell] if r["class"] in CORE), key=lambda r:r["time_sec"])
            collision_details.append({
                "bar": cell[0]+1, "slot": hits[0]["slot"], "grid": hits[0]["grid"],
                "span_ms": round(1000*(hits[-1]["time_sec"]-hits[0]["time_sec"]),3),
                "hits": [{"class":r["class"],"time_sec":r["time_sec"]} for r in hits],
            })
        collision_details.sort(key=lambda x:(-x["span_ms"],x["bar"],x["slot"]))
        coverage = {stage: {
            "all": len(all_cells & self.stages.get(stage, {}).keys()),
            "core": len(core_cells & self.stages.get(stage, {}).keys()),
            "playable_cells": len(self.stages.get(stage, {})),
        } for stage in STAGES}
        bars = []
        for plan in self.plans:
            bar = plan["bar"]
            cells = {c for c in core_cells if c[0] == bar-1}
            if not cells:
                continue
            missed = len(cells-final.keys())
            if missed:
                bars.append({**plan, "core_targets": len(cells), "core_missing": missed,
                             "core_missing_fraction": round(missed/len(cells), 4)})
        bars.sort(key=lambda r: (-r["core_missing"], -r["core_missing_fraction"], r["bar"]))
        return {
            "input_hits": len(result), "tab_hits": sum(r["source"] == "tab" for r in result),
            "target_cells": len(all_cells), "core_target_cells": len(core_cells),
            "distinct_onset_collision_cells": len(collisions),
            "core_distinct_onset_collision_cells": len(core_collisions),
            "core_collision_cells_ge_35ms": sum(c["span_ms"] >= 35 for c in collision_details),
            "core_collision_details": collision_details,
            "grid_refinements": self.grid_refinements,
            "stage_coverage": coverage, "by_class": class_summary,
            "mapper_decisions": dict(Counter(r["mapper_decision"] or "no_explicit_skip" for r in result)),
            "core_mapper_decisions": dict(Counter(r["mapper_decision"] or "no_explicit_skip" for r in result if r["class"] in CORE)),
            "core_outcomes": dict(Counter(r["outcome"] for r in result if r["class"] in CORE)),
            "worst_bars": bars, "rows": result,
        }


def run_workspace(workspace, difficulty="oni", strict_drums=False):
    from taikolab.arranger.difficulty import build_course
    from taikolab.arranger.quantizer import build_base_and_warped_slots, build_measure_slots
    from taikolab.arranger.section_builder import auto_build_sections
    from taikolab.config import load_config, apply_chart_controls_to_config
    from taikolab.schemas import SongAnalysis, SongOverrides, DifficultyRuleOverride

    analysis = SongAnalysis.model_validate_json((workspace/"analysis.json").read_text(encoding="utf-8"))
    overrides_path = workspace/"overrides.json"
    overrides = (SongOverrides.model_validate_json(overrides_path.read_text(encoding="utf-8"))
                 if overrides_path.is_file() else None)
    cfg = load_config(overrides.preset if overrides else None)
    apply_chart_controls_to_config(cfg, overrides)
    auto = (overrides.auto_section_on_build if overrides and overrides.auto_section_on_build is not None
            else bool(analysis.gp_hints and analysis.gp_hints.sections))
    if auto and (overrides is None or not overrides.sections):
        sections = auto_build_sections(analysis, build_measure_slots(analysis, overrides), overrides)
        if sections:
            overrides = overrides or SongOverrides(song_id=analysis.song_id, preset=cfg.preset.name)
            overrides.sections = sections
    if strict_drums:
        overrides = overrides or SongOverrides(song_id=analysis.song_id, preset=cfg.preset.name)
        key = overrides.course_sources.get(difficulty, difficulty)
        old = overrides.difficulty_overrides.get(key) or DifficultyRuleOverride()
        overrides.difficulty_overrides[key] = old.model_copy(update={
            "follow_mode":"drums", "source_policy":"strict", "honor_section_sources":False,
        })
    base, slots = build_base_and_warped_slots(analysis, overrides)
    audit = DrumCoverageAudit()
    build_course(analysis, slots, difficulty, cfg, overrides,
                 base_slots=base, rule_difficulty=overrides.course_sources.get(difficulty, difficulty)
                 if overrides else difficulty, audit=audit)
    report = audit.report()
    report.update({"song_id": analysis.song_id, "difficulty": difficulty,
                   "strict_drums_override": strict_drums, "preset": cfg.preset.name,
                   "cached_energy_available": bool(analysis.energy_curve),
                   "scope": "cached aligned hits; cell occupancy, not one-to-one recall or original MIDI completeness"})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspaces", nargs="+", type=Path)
    parser.add_argument("--course", choices=("easy","normal","hard","oni","ura"), default="oni")
    parser.add_argument("--strict-drums", action="store_true", help="Force only source policy in memory")
    args = parser.parse_args()
    for workspace in args.workspaces:
        report = run_workspace(workspace, args.course, args.strict_drums)
        suffix = args.course + ("-strict" if args.strict_drums else "")
        stem = workspace/f"drum_coverage_{suffix}"
        summary = {k:v for k,v in report.items() if k != "rows"}
        stem.with_suffix(".json").write_text(json.dumps(summary, indent=2),encoding="utf-8")
        with stem.with_suffix(".csv").open("w",encoding="utf-8",newline="") as f:
            if report["rows"]:
                writer = csv.DictWriter(f,fieldnames=list(report["rows"][0]))
                writer.writeheader()
                writer.writerows(report["rows"])
        print(f"\n{report['song_id']} [{args.course}; {suffix}] | {report['input_hits']} cached hits ({report['tab_hits']} tab)")
        print(f"Target cells {report['target_cells']}; core {report['core_target_cells']}; "
              f"distinct-onset collisions {report['distinct_onset_collision_cells']} (core {report['core_distinct_onset_collision_cells']})")
        print("Core target cells occupied: "+ " -> ".join(f"{s} {v['core']}" for s,v in report["stage_coverage"].items()))
        print("Grid refinements:", report["grid_refinements"])
        print("Remaining core collision spans (bar, ms):", [(c["bar"],c["span_ms"]) for c in report["core_collision_details"][:20]],
              "| >=35ms:", report["core_collision_cells_ge_35ms"])
        for c,v in report["by_class"].items():
            print(f"  {c}: {v['hits']} hits; mapper direct {v['mapper_direct_hits']}; "
                  f"final occupied targets {v['final_occupied_hit_targets']} (shared {v['shared_target_hits']})")
        print("Core mapper decisions:", report["core_mapper_decisions"])
        print("Core outcomes (hit targets, not unique notes):", report["core_outcomes"])
        print("Worst bars (1-based):", [(b["bar"],b["core_missing"],b["core_targets"]) for b in report["worst_bars"][:10]])
        if not report["cached_energy_available"]:
            print("Note: no cached energy; result may differ from original export.")
        print("Saved", stem.with_suffix(".json"), "and", stem.with_suffix(".csv"))


if __name__ == "__main__":
    main()
