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
    return {"course":difficulty,"rule_course":rule_course,"requested":req,
        "planned_roll_density":roll_range,"planned_modes":dict(Counter(getattr(p,"follow_mode","unknown") for p in plans)),
        "planned_cadence_bars":recovery.get("cadence_modes",{}),"planned_breathing_pct":recovery.get("strength_range_pct"),
        "legacy_roll_caps":roll_evidence.get("legacy_roll_caps",[]),"section_overrides":section_count,
        "final_big_hits":sum(n in (3,4) for m in measures for n in m.notes),
        "manual_edit_keys":sum(k.startswith(difficulty+":") for k in (getattr(overrides,"note_edits",{}) or {})),
        "warnings":warnings}
