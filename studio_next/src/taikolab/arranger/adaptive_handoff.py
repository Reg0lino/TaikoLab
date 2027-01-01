"""Phrase-level selection of already-selected MIDI candidate families.

Work on unioned candidate slots, not channel count. Never introduce notes,
change meter, alter timing, or use unselected MIDI tracks.
"""
from collections import defaultdict,Counter
from math import floor,isfinite

def _role_slots(by_slot):
    bars=defaultdict(lambda:defaultdict(dict))
    for (bar,slot),options in by_slot.items():
        for score,tid,role,cand in options:
            if score>0 and isfinite(score):
                old=bars[bar][role].get(slot,0.)
                bars[bar][role][slot]=max(score,old)
    return bars

def _bar_score(hits):
    if not hits:return 0.
    # Saturate count at a modest level; a dense riff or many channels cannot
    # overwhelm a distinct, sparser but strongly weighted instrument.
    top=sorted(hits.values(),reverse=True)[:4]
    peak=top[0]
    mean=sum(top)/len(top)
    return (.55*peak+.45*mean)*(.78+.22*min(1.,len(hits)/4))

def _groups(slots,sections):
    groups=[]
    previous=None
    for i,slot in enumerate(slots):
        mid=(slot.start_sec+slot.end_sec)/2
        # Same midpoint ownership convention as Section Builder.
        ident=next((k for k,(a,b) in enumerate(sections) if a<=mid<b),None)
        if not groups or ident!=previous:
            groups.append([])
        groups[-1].append(i)
        previous=ident
    return groups

def _window_scores(window,bars):
    totals=defaultdict(float)
    for i in window:
        for role,hits in bars.get(i,{}).items():totals[role]+=_bar_score(hits)
    return {role:score/len(window) for role,score in totals.items() if score>0}

def _path(windows):
    """Globally stable winners within a section; silence breaks continuity."""
    out=[]
    pending=[]
    def solve(items):
        if not items:return []
        # Penalty is modest compared with strong measured evidence but
        # discourages alternating on ties. No mandatory switches.
        states={role:(score,(role,)) for role,score in items[0][1].items()}
        for _,scores in items[1:]:
            nxt={}
            scale=max(scores.values())
            for role,score in sorted(scores.items()):
                choices=[(total+score-(.15*scale if role!=prev else 0.),history+(role,))
                          for prev,(total,history) in states.items()]
                nxt[role]=max(choices,key=lambda x:(x[0],x[1]))
            states=nxt
        history=max(states.values(),key=lambda x:(x[0],x[1]))[1]
        return [(w,role,scores) for (w,scores),role in zip(items,history)]
    for window,scores in windows:
        if scores:pending.append((window,scores))
        else:
            out.extend(solve(pending));pending=[]
    out.extend(solve(pending))
    return out

def select(by_slot,slots,sections=(),support=0,*,groups=None,preferred_roles=()):
    """Lead candidates + bounded secondary accents + bar-local fallback.
    Supporting accent percent is a quota of eligible off-lead attacks,
    capped at two per bar. No lead candidates are removed by this function.
    """
    bars=_role_slots(by_slot)
    by_bar=defaultdict(list)
    for loc in by_slot:by_bar[loc[0]].append(loc)
    selected={}
    per_bar={}
    kinds={}
    spans=[]
    fallbacks=[]
    totals=Counter()
    debt=.5
    def prefer(scores):
        preferred={r:v for r,v in scores.items() if r in preferred_roles}
        return preferred or scores
    for group in (_groups(slots,sections) if groups is None else groups):
        debt=.5
        windows=[group[j:j+4] for j in range(0,len(group),4)]
        for window,lead,scores in _path([(w,prefer(_window_scores(w,bars))) for w in windows]):
            spans.append({"first_bar":window[0]+1,"last_bar":window[-1]+1,"role":lead,
                          "evidence":{r:round(v,3) for r,v in sorted(scores.items())}})
            for i in window:
                roles=bars.get(i,{})
                if not roles:continue
                actual=lead
                if actual not in roles:
                    actual=max(prefer({r:_bar_score(hits) for r,hits in roles.items()}),key=lambda r:(_bar_score(roles[r]),r))
                    totals["fallback_bars"]+=1
                    fallbacks.append({"bar":i+1,"from":lead,"to":actual})
                per_bar[i]=actual
                leading=roles[actual]
                lead_positions=sorted(leading)
                peak=max(leading.values())
                slot=slots[i]
                beat_slots=slot.grid_size/(slot.numerator*4/getattr(slot,"denominator",4))
                eligible=[]
                for loc in sorted(by_bar[i]):
                    options=[o for o in by_slot[loc] if o[0]>0 and isfinite(o[0])]
                    primary=[o for o in options if o[2]==actual]
                    if primary:
                        selected[loc]=primary;kinds[loc]="lead"
                        totals["lead_slots"]+=1
                        continue
                    totals["secondary_slots"]+=1
                    if not options or not support:continue
                    best=max(options,key=lambda o:(o[0],o[1]))
                    phase=loc[1]/beat_slots
                    # Favor metrically intelligible accents, not random
                    # ghost notes or filling every empty subdivision.
                    if best[0]<.65*peak or abs(phase*2-round(phase*2))>.10:continue
                    if min(abs(loc[1]-j) for j in lead_positions)<beat_slots*.49:continue
                    eligible.append((best[0],loc,best))
                totals["eligible_support_slots"]+=len(eligible)
                budget=min(2,len(eligible))*max(0,min(100,support))/100+debt
                count=min(2,len(eligible),floor(budget+1e-9))
                debt=budget-count
                placed=[]
                for score,loc,best in sorted(eligible,key=lambda x:(-x[0],x[1])):
                    if len(placed)>=count:break
                    if any(abs(loc[1]-j)<beat_slots*.49 for j in placed):continue
                    selected[loc]=[best];kinds[loc]="support";placed.append(loc[1])
                    totals["support_slots"]+=1
    totals["discarded_secondary_slots"]=totals["secondary_slots"]-totals["support_slots"]
    # Only adjacent active phrase windows can constitute a musical handoff.
    totals["phrase_switches"]=sum(a["last_bar"]+1==b["first_bar"] and a["role"]!=b["role"] for a,b in zip(spans,spans[1:]))
    return selected,per_bar,kinds,{"spans":spans,"fallbacks":fallbacks,"support_pct":support,**dict(totals)}
