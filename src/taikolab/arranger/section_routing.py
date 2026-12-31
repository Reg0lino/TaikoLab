"""Resolve section-level MIDI routing without altering the underlying timing."""
from __future__ import annotations
import json




def explicit_spec(rule, inherited):
    mode=getattr(rule,"midi_routing_mode","inherit")
    if mode=="inherit":return inherited
    if mode=="legacy":return None
    spec=getattr(rule,"midi_routing",None)
    if spec is None:raise ValueError("A section uses MIDI track routing but has no track selection. Open Section & Sources and select tracks.")
    return spec


def routing_zones(overrides,slots,difficulty,rule_difficulty=None):
    if overrides is None:return []
    # Match the editor and locked section splicing: whole-bar midpoint ownership.
    groups={}
    for i,slot in enumerate(slots):
        t=(slot.start_sec+slot.end_sec)/2
        sec=next((x for x in overrides.sections if x.start_sec<=t<x.end_sec),None)
        spec=overrides.midi_routing
        if sec is not None:
            spec=explicit_spec(sec,spec)
            rule=sec.difficulty_rules.get(difficulty)
            if rule is None and rule_difficulty:rule=sec.difficulty_rules.get(rule_difficulty)
            if rule is None and (rule_difficulty or difficulty)=="ura" and overrides.include_ura:
                rule=sec.difficulty_rules.get("oni")
            if rule is not None:spec=explicit_spec(rule,spec)
        if spec is None:key=None
        else:
            payload=spec.model_dump()
            payload["selected_ids"]=sorted(payload["selected_ids"])
            key=json.dumps(payload,sort_keys=True,separators=(",",":"))
        if key not in groups:groups[key]=(spec,set())
        groups[key][1].add(slot.measure_idx)
    return list(groups.values())


def splice_variant(base,variant,mask):
    from taikolab.arranger.chart_rebuild import _replace_section_measures, geometry
    if len(base.measures)!=len(variant.measures) or [geometry(m) for m in base.measures]!=[geometry(m) for m in variant.measures]:
        raise ValueError("Instrument section candidate changed the chart grid. Rebuild cancelled.")
    return _replace_section_measures(base,variant,mask)
