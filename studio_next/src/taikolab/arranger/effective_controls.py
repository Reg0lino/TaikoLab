"""Compact diagnostics for requested versus actual per-bar controls."""
from collections import Counter
def effective_controls(overrides,plans,difficulty,rule_course,recovery,roll_evidence,measures,midi_patterns=None):
    def get_map(name,course):
        values=getattr(overrides,name,{}) or {}
        return values.get(course,values.get("oni") if course=="ura" else None)
    def bounds(attr):
        v=[getattr(p,attr,None) for p in plans]
        v=[x for x in v if isinstance(x,(int,float))]
        return [round(min(v),4),round(max(v),4)] if v else None
    difficulty_rule=(getattr(overrides,"difficulty_overrides",{}) or {}).get(difficulty)
    req={k:get_map(v,difficulty) for k,v in (
        ("roll_density","fill_roll_density_by_course"),("breathing_room","breathing_room_by_course"),
        ("recovery_cadence","recovery_cadence_by_course"),("highway_speed","target_highway_speed_by_course"),
        ("triples","groove_triple_density_by_course"),("doubles","groove_double_density_by_course"),
        ("quads","groove_quad_density_by_course"),("streams","groove_stream_density_by_course"))}
    req.update({
        "complexity":get_map("groove_triple_complexity_by_course",difficulty),
        "color_variation":getattr(difficulty_rule,"phrase_variation",None),
        "density_scale":getattr(difficulty_rule,"density_scale",None),
        "pattern_pockets_per_bar":getattr(overrides,"pattern_pockets_per_bar",None),
        "stream_rate_limit":getattr(overrides,"stream_rate_limit",None),
    })
    if req["complexity"] is None:
        req["complexity"]=getattr(overrides,"groove_triple_complexity",None)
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
    distributions=lambda attr:{str(k):v for k,v in Counter(
        "auto" if getattr(p,attr,None) is None else str(getattr(p,attr)) for p in plans).items()}
    return {"course":difficulty,"rule_course":rule_course,"requested":req,
        "planned_pattern_controls":{
            "triples":bounds("groove_triple_density"),"doubles":bounds("groove_double_density"),
            "quads":bounds("groove_quad_density"),"streams":bounds("groove_stream_density"),
            "complexity":bounds("groove_triple_complexity"),"color_variation":bounds("color_variation"),
            "density_scale":bounds("density_scale"),
            "pattern_pockets_per_bar":distributions("pattern_pockets_per_bar"),
            "stream_rate_limit":distributions("stream_rate_limit"),
        },
        "midi_pattern_generation":midi_patterns,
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
