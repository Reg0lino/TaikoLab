"""Compact diagnostics for requested versus actual per-bar controls."""
from collections import Counter
def effective_controls(overrides,plans,difficulty,rule_course,recovery,roll_evidence,measures):
    def get_map(name,course):
        return (getattr(overrides,name,{}) or {}).get(course)
    def bounds(attr):
        v=[getattr(p,attr,None) for p in plans]
        v=[x for x in v if isinstance(x,(int,float))]
        return [round(min(v),4),round(max(v),4)] if v else None
    req={k:get_map(v,difficulty) for k,v in (
        ("roll_density","fill_roll_density_by_course"),("breathing_room","breathing_room_by_course"),
        ("recovery_cadence","recovery_cadence_by_course"),("highway_speed","target_highway_speed_by_course"),
        ("triples","groove_triple_density_by_course"),("doubles","groove_double_density_by_course"),
        ("quads","groove_quad_density_by_course"),("streams","groove_stream_density_by_course"))}
    roll_range=bounds("fill_roll_density")
    section_count=len(getattr(overrides,"sections",[]) or [])
    warnings=[]
    if req["roll_density"] is not None and rule_course==difficulty:
        if roll_range is None:
            warnings.append("explicit_roll_density_not_in_plans")
        elif not roll_range[0]-1e-6<=req["roll_density"]<=roll_range[1]+1e-6:
            warnings.append("roll_density_differs_from_course_request_check_sections")
    styles=Counter(getattr(p,"groove_triple_style","unknown") for p in plans)
    requested_style=getattr(overrides,"groove_triple_style",None)
    local_style=Counter()
    for p in plans:
        sec=getattr(p,"source_section",None)
        rule=(getattr(sec,"difficulty_rules",{}) or {}).get(rule_course)
        explicit=getattr(rule,"groove_triple_style",None) or getattr(sec,"groove_triple_style",None)
        if explicit:local_style[explicit]+=1
    if requested_style and any(s!=requested_style for s in styles):
        warnings.append("phrase_style_differs_check_section_overrides")
    by_meter={}
    for m,p in zip(measures,plans):
        label=f"{m.numerator}/{m.denominator}"
        by_meter.setdefault(label,Counter())[getattr(p,"groove_triple_style","unknown")]+=1
    return {"course":difficulty,"rule_course":rule_course,"requested":req,
        "requested_phrase_style":requested_style,"planned_phrase_styles":dict(styles),
        "requested_pulse":getattr(overrides,"rhythm_pulse_multiplier",None),
        "requested_speed_mode":getattr(overrides,"rhythm_speed_mode",None),
        "requested_burst_ceiling":getattr(overrides,"burst_speed_ceiling",None),
        "planned_pulse":dict(Counter(str(getattr(p,"rhythm_pulse_multiplier",1.)) for p in plans)),
        "planned_speed_mode":dict(Counter(getattr(p,"rhythm_speed_mode","auto") for p in plans)),
        "planned_burst_ceiling":dict(Counter(str(getattr(p,"burst_speed_ceiling",None)) for p in plans)),
        "styles_by_meter":{k:dict(v) for k,v in by_meter.items()},
        "explicit_section_styles":dict(local_style),
        "planned_roll_density":roll_range,"planned_modes":dict(Counter(getattr(p,"follow_mode","unknown") for p in plans)),
        "planned_cadence_bars":recovery.get("cadence_modes",{}),"planned_breathing_pct":recovery.get("strength_range_pct"),
        "legacy_roll_caps":roll_evidence.get("legacy_roll_caps",[]),"section_overrides":section_count,
        "final_big_hits":sum(n in (3,4) for m in measures for n in m.notes),
        "manual_edit_keys":sum(k.startswith(difficulty+":") for k in (getattr(overrides,"note_edits",{}) or {})),
        "warnings":warnings}
