"""Historical per-course arrangement report; no filesystem side effects."""
from collections import Counter
from datetime import datetime, timezone

HITS = (1,2,3,4)


def make_build_report(measures, plans, baseline, patterned, trace, groove, pace, protected, section_motifs=None):
    rows = []
    for i, (m, p, old, new) in enumerate(zip(measures, plans, baseline, patterned)):
        info = trace.get(i, {})
        engine = info.get("engine", "unchanged")
        rows.append(dict(bar=i+1, start_sec=round(m.start_sec,3), bpm=round(m.bpm,1),
                         style=p.groove_triple_style, engine=engine,
                         family=info.get("family"), section=info.get("section"),
                         native_eligible=info.get("native_eligible",False),
                         native_result=info.get("native_result"),
                         fallback_result=info.get("fallback_result"),
                         pattern_target=info.get("pattern_target",0),
                         motif_compatible_reference=info.get("motif_compatible_reference"),
                         rolling_triple=info.get("rolling_triple",False),
                         fast_compound=info.get("fast_compound"),
                         block_role=info.get("block_role"),
                         motif_match=info.get("motif_match"),
                         motif_reference_bar=info.get("motif_reference_bar"),
                         protected=i in protected,
                         added=sum(a==0 and b in HITS for a,b in zip(old,new)),
                         removed=sum(a in HITS and b==0 for a,b in zip(old,new)),
                         recolored=sum(a in HITS and b in HITS and a!=b for a,b in zip(old,new)),
                         final_changed=tuple(m.notes)!=new,
                         final_hits=sum(n in HITS for n in m.notes)))
    return dict(version="groove-blocks-1", built_at=datetime.now(timezone.utc).isoformat(),
                engines=dict(Counter(row["engine"] for row in rows)),
                groove=groove, pace=pace, section_motifs=section_motifs or {}, bars=rows)
