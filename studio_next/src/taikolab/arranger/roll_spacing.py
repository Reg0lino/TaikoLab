"""Generated-roll clearance, independent of phrase style and source policy.
No barline changes, no note movement except generated end markers.
"""
from bisect import bisect_right
from collections import Counter
from .phrase_recovery import _pulse

GAPS={"easy":.30,"normal":.25,"hard":.18,"oni":.12,"ura":.10}
STARTS={5,6,7,9}
PLAY={1,2,3,4}|STARTS
EPS=1e-7

def required_gap(measure,difficulty):
    # At slower tempos, allow slightly more release time (bounded).
    pulse=_pulse(measure)
    return max(GAPS.get(difficulty,.18),min(.45,pulse*{"easy":.45,"normal":.38,"hard":.30,"oni":.20,"ura":.16}.get(difficulty,.30)))

def source_balloon_target(duration,measure,difficulty):
    """Conservative tempo-sensitive target, leaving a short animation margin."""
    base={"easy":3,"normal":4,"hard":5,"oni":6,"ura":7}[difficulty]
    pulse=max(.12,_pulse(measure))
    tempo_scale=max(.75,min(1.25,(.5/pulse)**.5))
    return max(2,int(max(0.,duration-.12)*base*tempo_scale))

def manual_bars(overrides,difficulty):
    out=set()
    for key in getattr(overrides,"note_edits",{}) or {}:
        parts=key.split(":")
        if len(parts)==3 and parts[0]==difficulty:
            try:out.add(int(parts[1]))
            except ValueError:pass
    return out

def _events(measures):
    rows=[]
    for i,m in enumerate(measures):
        for j,n in enumerate(m.notes):
            if n:rows.append((m.start_sec+(m.end_sec-m.start_sec)*j/len(m.notes),i,j,n))
    return rows

def _pairs(measures):
    rows=_events(measures)
    result=[]; opened=None; malformed=0
    for k,row in enumerate(rows):
        if row[3] in STARTS:
            if opened is not None:malformed+=1
            opened=row
        elif row[3]==8:
            if opened is None:malformed+=1;continue
            following=next((p for p in rows[k+1:] if p[3] in PLAY),None)
            result.append((opened,row,following))
            opened=None
    if opened is not None:malformed+=1
    return result,malformed

def assess(measures,difficulty):
    pairs,malformed=_pairs(measures)
    gaps=[];bad=[]
    for a,b,nxt in pairs:
        if nxt is None:continue
        gap=nxt[0]-b[0];limit=required_gap(measures[b[1]],difficulty)
        gaps.append(gap)
        if gap+EPS<limit:
            bad.append({"bar":b[1]+1,"next_bar":nxt[1]+1,"gap_ms":round(gap*1000),"required_ms":round(limit*1000)})
    return {"rolls":len(pairs),"violations":len(bad),"malformed":malformed,
            "minimum_gap_ms":round(min(gaps)*1000) if gaps else None,"examples":bad[:12]}

def enforce(measures,difficulty,overrides=None,*,min_roll=.35,scope=None):
    """Trim earlier or revert to one hit; never consume the next note.
    scope, when provided, holds *list indices* allowed to change.
    Manual-edited and free-timing bars are reported, not modified.
    """
    report={"before":assess(measures,difficulty),"shortened":0,"rejected_to_single":0,
            "balloon_to_roll":0,"skipped":{},"examples":[]}
    pairs,malformed=_pairs(measures)
    skips=Counter()
    if malformed:
        report["skipped"]={"malformed_markers":malformed};report["after"]=report["before"];return report
    protected=manual_bars(overrides,difficulty)
    if scope is not None:protected.update(i for i in range(len(measures)) if i not in scope)
    protected.update(i for i,m in enumerate(measures) if getattr(m,"free_timing",False))
    for a,b,nxt in pairs:
        if nxt is None:continue
        # Use the current end-bar target; if the earlier end sits in another
        # meter, also meet that bar's floor.
        gap=required_gap(measures[b[1]],difficulty)
        if nxt[0]-b[0]+EPS>=gap:continue
        if any(i in protected for i in range(a[1],b[1]+1)):
            skips["manual_free_or_scope"]+=1;continue
        target=nxt[0]-gap
        chosen=None
        for i in range(b[1],a[1]-1,-1):
            m=measures[i];span=m.end_sec-m.start_sec
            if span<=0 or not m.notes:continue
            bar_limit=min(target,nxt[0]-required_gap(m,difficulty))
            for j in range(len(m.notes)-1,-1,-1):
                t=m.start_sec+span*j/len(m.notes)
                if t>bar_limit+EPS or t>=b[0]-EPS:continue
                if t-a[0]<min_roll-EPS:break
                if m.notes[j]==0:
                    chosen=(t,i,j);break
            if chosen:break
        if chosen:
            t,i,j=chosen
            measures[b[1]].notes[b[2]]=0
            measures[i].notes[j]=8
            # A shortened balloon's original target can become impossible;
            # use a free-hit roll instead of inventing a new hit target.
            if a[3] in (7,9):
                measures[a[1]].notes[a[2]]=5
                report["balloon_to_roll"]+=1
            report["shortened"]+=1
            action="shortened"
            end=t
        else:
            measures[b[1]].notes[b[2]]=0
            measures[a[1]].notes[a[2]]=1
            report["rejected_to_single"]+=1
            action="single"
            end=a[0]
        if len(report["examples"])<12:
            report["examples"].append({"bar":a[1]+1,"action":action,"old_gap_ms":round((nxt[0]-b[0])*1000),
                "new_gap_ms":round((nxt[0]-end)*1000),"required_ms":round(gap*1000)})
    report["skipped"]=dict(skips)
    report["after"]=assess(measures,difficulty)
    return report
