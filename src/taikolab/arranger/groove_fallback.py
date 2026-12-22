"""Use the original Phrases + Pockets engine outside recognized groove runs."""
from collections import Counter
from copy import copy

from .groove_aware import BLOCK_STYLE, EXPANDED_STYLE, STYLES, _roll_bars, apply_groove_aware, strict_source_at

HYBRID = "hybrid"
HITS = (1,2,3,4)


def _has_budget(p):
    return bool((p.groove_triple_density or 0)>0 or (getattr(p,"max_groove_triples",0) or 0)>0
                or p.groove_double_density>0 or p.groove_quad_density>0)


def apply_groove_with_fallback(analysis, measures, plans, candidates, overrides,
                               protected_bars=(), *, warped=False, strict_at=None,
                               drum_candidates=None, difficulty=None, engine=None, trace=None):
    trace={} if trace is None else trace
    default_engine=engine is None
    if engine is None:
        from .groove_triples import apply_groove_triples
        engine=apply_groove_triples
    strict_at = strict_source_at if strict_at is None else strict_at
    drum_candidates=candidates if drum_candidates is None else drum_candidates
    claimed = set()
    protected = set(protected_bars) | _roll_bars(measures)
    bounds = {t for sec in overrides.sections for t in (sec.start_sec, sec.end_sec)} if overrides else set()
    protected.update(i for i,m in enumerate(measures)
                     if any(m.start_sec<t<m.end_sec for t in bounds))
    # Preserve tom accents/fills and explicit manual placements (even though
    # manual notes are also restored by build_course after phrasing).
    protected.update(i for (i,_),c in drum_candidates.items() if c.source=="drum:tom")
    if overrides:
        for key in getattr(overrides,"note_edits",{}):
            parts=key.split(":",2)
            if len(parts)==3 and (difficulty is None or parts[0]==difficulty):
                try:protected.add(int(parts[1]))
                except ValueError:pass
    native, stats = apply_groove_aware(
        analysis, measures, plans, candidates, overrides,
        protected_bars=protected, warped=warped, strict_at=strict_at,
        claimed_bars=claimed, trace=trace,
    )
    eligible = set()
    skipped = Counter()
    requested = 0
    fallback_plans = list(plans)
    for i,(m,p) in enumerate(zip(native,plans)):
        if p.groove_triple_style not in STYLES:continue
        requested+=1
        prior=skipped.copy()
        if i in claimed:skipped["native_run"]+=1
        elif i in protected:skipped["protected"]+=1
        elif strict_at((m.start_sec+m.end_sec)/2,p,overrides):skipped["strict_source"]+=1
        elif p.difficulty not in ("hard","oni","ura"):skipped["course"]+=1
        elif (p.free_timing or m.free_timing or p.is_blast_zone or p.low_energy_guitar
              or p.density_scale<.999 or (m.numerator,m.denominator)!=(4,4)
              or len(m.notes) not in (16,32) or m.end_sec<=m.start_sec):
            skipped["grid_or_safety"]+=1
        elif (stats.get("fast_compound",{}).get("eligible",0)>0 and
              p.groove_triple_style==EXPANDED_STYLE and 180<=m.bpm<250):
            skipped["fast_source_preserved"]+=1
        elif p.groove_triple_style==BLOCK_STYLE:skipped["block_source_preserved"]+=1
        elif not _has_budget(p):skipped["zero_pattern_budget"]+=1
        else:
            eligible.add(i)
            temporary=copy(p)
            temporary.groove_triple_style=HYBRID
            fallback_plans[i]=temporary
        if i in eligible:trace.setdefault(i,{})["fallback_result"]="eligible_unchanged"
        else:
            reason=next((k for k in skipped if skipped[k]>prior[k]),"unknown")
            trace.setdefault(i,{})["fallback_result"]=reason
    stats.update(requested_bars=requested,fallback_engine="phrases_and_pockets",
                 fallback_eligible=len(eligible),fallback_changed=0,fallback_added=0,
                 fallback_removed=0,fallback_recolored=0,fallback_skipped=dict(skipped))
    if not eligible:return native,stats
    # Don't reset the old engine's sequence or its nearby-bar signature
    # context. Only full-phrase runs must break at section/settings changes.
    breaks={i for i in eligible if i and (
        plans[i].source_section is not plans[i-1].source_section
        or any(abs(native[i].start_sec-t)<.001 for t in bounds)
        or (native[i].numerator,native[i].denominator)!=(native[i-1].numerator,native[i-1].denominator)
        or abs(native[i].bpm/native[i-1].bpm-1)>.10
    )}
    from .groove_memory import settings_key
    breaks.update(i for i in eligible if i and settings_key(plans[i])!=settings_key(plans[i-1]))
    memory=None
    if default_engine:
        from .section_motifs import SectionMotifs
        memory=SectionMotifs(analysis,native,fallback_plans,set(range(len(native)))-eligible,warped=warped)
    proposed=engine(native,drum_candidates,fallback_plans,
                    plans[min(eligible)].difficulty,
                    protected_bars=set(range(len(native)))-eligible,
                    break_before=breaks, **({"section_motifs":memory} if memory is not None else {}))
    rolling_stats=None
    if memory is not None:
        from .rolling_triples import apply_rolling_triples
        proposed,rolling_stats=apply_rolling_triples(native,proposed,fallback_plans,drum_candidates,
                                                     set(range(len(native)))-eligible,memory)
    # Defense-in-depth: don't ever accept a change outside the fallback mask.
    out=list(native)
    for i in eligible:
        m,n=native[i],proposed[i]
        if len(m.notes)!=len(n.notes) or (m.start_sec,m.end_sec,m.bpm,m.numerator,m.denominator)!=(
            n.start_sec,n.end_sec,n.bpm,n.numerator,n.denominator):
            continue
        if m.notes==n.notes:continue
        trace.setdefault(i,{}).update(engine="classic_fallback",fallback_result="changed")
        out[i]=m.model_copy(update={"notes":list(n.notes)})
        stats["fallback_changed"]+=1
        stats["fallback_added"]+=sum(a==0 and b in HITS for a,b in zip(m.notes,n.notes))
        stats["fallback_removed"]+=sum(a in HITS and b==0 for a,b in zip(m.notes,n.notes))
        stats["fallback_recolored"]+=sum(a in HITS and b in HITS and a!=b for a,b in zip(m.notes,n.notes))
    if memory is not None:
        stats["section_motifs"]=memory.finish(native,out,trace)
        stats["section_motifs"]["rolling_triples"]=rolling_stats
        for bar in rolling_stats["bars"]:
            if out[bar-1].notes!=native[bar-1].notes:
                trace.setdefault(bar-1,{})["rolling_triple"]=True
    return out,stats
