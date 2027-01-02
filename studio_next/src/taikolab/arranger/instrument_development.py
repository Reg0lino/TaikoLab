"""Opt-in source-anchored instrument bursts and real MIDI sustain rolls.
All time signatures and bar boundaries remain immutable. No source reconstruction.
"""
from __future__ import annotations
from bisect import bisect_left, bisect_right, insort
from collections import Counter, defaultdict
from fractions import Fraction
from math import floor, lcm, isfinite

HITS={1,2,3,4}
STARTS={5,6,7,9}
INSTRUMENTS={"guitar","bass","keys"}
SUSTAIN_ROLES=INSTRUMENTS|{"vocals"}
EPS=1e-7
SOURCE_ROLES=INSTRUMENTS|{"drums","vocals","percussion","other"}
# Course ceilings for optional additions, not for authored MIDI attacks.
COURSE_BURST_MAX={"easy":2,"normal":3,"hard":5,"oni":6,"ura":7}
COURSE_PHRASE_BUDGET={"easy":1,"normal":2,"hard":2,"oni":3,"ura":4}

def _pattern_family(n):
    return {2:"double",3:"triple",4:"quad"}.get(n,"stream")

def _unified_shapes(p,course):
    cap=min(COURSE_BURST_MAX[course],int(getattr(p,"groove_triple_max_hits",8) or 8))
    controls=((2,"groove_double_density"),(3,"groove_triple_density"),
              (4,"groove_quad_density"),*((n,"groove_stream_density") for n in range(cap,4,-1)))
    return [(n,float(getattr(p,key,0) or 0)) for n,key in controls
            if 2<=n<=cap
            and float(getattr(p,key,0) or 0)>0]

def _unified_colors(p,role,anchor,n,course,bar,pitch_change,step,variation_key=None):
    from .source_patterns import choose_pattern
    base=_colors(role,anchor,n,course,bar,pitch_change)
    original="".join("D" if x in (1,3) else "K" for x in [anchor,*base])
    chosen=choose_pattern(original,[True]+[False]*(n-1),
        float(getattr(p,"groove_triple_complexity",.25)),
        float(getattr(p,"groove_don_kat_balance",.35)),[step]*(n-1),variation_key=variation_key,
        color_variation=float(getattr(p,"color_variation",0.0)),course=course)
    return [1 if c=="D" else 2 for c in chosen[1:]]


def _manual_bars(overrides,course):
    result=set()
    for key in getattr(overrides,"note_edits",{}) or {}:
        parts=key.split(":")
        if len(parts)==3 and parts[0]==course:
            try:result.add(int(parts[1]))
            except ValueError:pass
    return result

def _roll_bars(measures):
    protected=set();opened=False
    for i,m in enumerate(measures):
        if opened:protected.add(i)
        for n in m.notes:
            if n in STARTS:opened=True;protected.add(i)
            elif n==8:opened=False;protected.add(i)
    return protected

def _boundaries(overrides):
    return sorted({float(t) for sec in getattr(overrides,"sections",[]) or [] for t in (sec.start_sec,sec.end_sec)})

def _printed(measures):
    return [(m.start_sec+(m.end_sec-m.start_sec)*j/len(m.notes),i,j,int(n))
            for i,m in enumerate(measures) for j,n in enumerate(m.notes) if n]

def _events(route,warp):
    result=[]
    for row,role,weight,event in route.events:
        if weight<=0:continue
        t=warp(event["time_sec"])
        end=warp(event["time_sec"]+max(0,event.get("duration_sec",0)))
        if isfinite(t) and isfinite(end):
            result.append((t,max(t,end),role,event["velocity"]/127,event["pitch"],row["id"]))
    return sorted(result,key=lambda x:(x[0],x[2],x[5],x[4]))

def _source_anchors(measures,slots,route,events):
    """Only anchors which survived the normal arrangement and still occupy
    their original rational position may seed new patterns."""
    result=defaultdict(list)
    by_track=defaultdict(list)
    for e in events:by_track[e[5]].append(e)
    track_times={tid:[e[0] for e in rows] for tid,rows in by_track.items()}
    for (i,j),tid in route.primary.items():
        if not 0<=i<len(measures) or tid not in by_track:continue
        m=measures[i];f=Fraction(j,slots[i].grid_size);k=f*len(m.notes)
        if k.denominator!=1 or not 0<=int(k)<len(m.notes) or m.notes[int(k)] not in HITS:continue
        t=m.start_sec+float(f)*(m.end_sec-m.start_sec)
        rows=by_track[tid];times=track_times[tid];pos=bisect_left(times,t)
        opts=rows[max(0,pos-1):pos+1]
        if not opts:continue
        e=min(opts,key=lambda v:abs(v[0]-t))
        # Do not develop an anchor that was heavily quantized from its source.
        if abs(e[0]-t)>.045+EPS:continue
        result[i].append((f,t,int(m.notes[int(k)]),e))
    return result

def _metric_grids(m,p):
    base=Fraction(m.numerator*16,m.denominator)*Fraction(str(getattr(p,"rhythm_pulse_multiplier",None) or 1.))
    mode=getattr(p,"rhythm_speed_mode",None) or "auto"
    # No finer fallback in automatic mode. Mixed is an explicit request.
    factors=(2,) if mode=="double" else (1,2) if mode=="mixed" else (1,)
    return [int(base*x) for x in factors if (base*x).denominator==1 and 3<=base*x<=240]

def _shapes(p,course):
    max_hits=min({"hard":4,"oni":5,"ura":7}.get(course,0),int(getattr(p,"groove_triple_max_hits",8) or 8))
    pairs=[(3,float(getattr(p,"groove_triple_density",0) or 0)),
           (4,float(getattr(p,"groove_quad_density",0) or 0)),
           (max_hits,float(getattr(p,"groove_stream_density",0) or 0)),
           (2,float(getattr(p,"groove_double_density",0) or 0))]
    return sorted([(n,w) for n,w in pairs if 2<=n<=max_hits and w>0],key=lambda x:(-x[1],-x[0]))

def _colors(role,anchor,n,course,bar,pitch_change):
    color=1 if anchor in (1,3) else 2
    other=3-color
    if role=="bass":
        # Stamina-friendly repeated hand motion, variation at a real pitch change.
        return [color if not (course=="ura" and pitch_change and k==n-1) else other for k in range(1,n)]
    if role=="keys":
        return [other if (k+bar)%3==1 else color for k in range(1,n)]
    return [other if (pitch_change and k==n-1) or (course=="ura" and n>=4 and k%3==2) else color for k in range(1,n)]

def _safe(times,new,gap,max_hits,max_nps,step):
    merged=list(times)
    for t in new:
        k=bisect_left(merged,t)
        if (k and t-merged[k-1]<gap-EPS) or (k<len(merged) and merged[k]-t<gap-EPS):return False
        insort(merged,t)
    close=max(step*1.10,min(.14,step*1.6))
    for t in new:
        k=bisect_left(merged,t);left=right=k
        while left and merged[left]-merged[left-1]<=close+EPS:left-=1
        while right+1<len(merged) and merged[right+1]-merged[right]<=close+EPS:right+=1
        if right-left+1>max_hits or merged[right]-merged[left]>.9+EPS:return False
        # Sliding one-second ceiling around every new hit. Existing fast source
        # runs are not modified; simply don't add to an already saturated run.
        lo=bisect_right(merged,t-1+EPS)
        for start in merged[lo:k+1]:
            if bisect_right(merged,start+1-EPS)-bisect_left(merged,start)>max_nps+EPS:return False
    return True

def develop(measures,slots,plans,route,warp,overrides,course,actual_course,protected,baseline,trace,*,unified=False):
    strength=int(getattr(route,"instrument_development",0) or 0)
    report={"strength":strength,"eligible_bars":0,"changed":0,"added":0,"bars":[],"examples":[],"rejections":{}}
    if not strength or course not in (COURSE_BURST_MAX if unified else ("hard","oni","ura")):return {**report,"status":"disabled"}
    # Explicit extra pockets are a high-difficulty opt-in; ordinary profiles
    # keep the original one-pocket-per-bar / three-per-phrase behavior.
    pockets_cap=min({"easy":1,"normal":1,"hard":2,"oni":3,"ura":3}.get(course,1),
                    int(getattr(overrides,"pattern_pockets_per_bar",None) or 1)) if unified else 1
    stream_rate=getattr(overrides,"stream_rate_limit",None) if unified else None
    report["stream_rate_limit"]=stream_rate
    course_cap={"easy":1,"normal":1,"hard":2,"oni":3,"ura":3}.get(course,1)
    caps=[min(course_cap,getattr(p,"pattern_pockets_per_bar",pockets_cap)) if unified else 1 for p in plans]
    rates=[getattr(p,"stream_rate_limit",stream_rate) if unified else None for p in plans]
    report["pockets_per_bar_cap"]=max(caps,default=pockets_cap)
    report["pockets"]=0
    rejects=Counter()
    protected=set(protected)|_manual_bars(overrides,actual_course)|_roll_bars(measures)
    events=_events(route,warp)
    anchors=_source_anchors(measures,slots,route,events)
    awareness=int(getattr(route,"instrument_phrasing",0) or 0)/100
    max_awareness=awareness
    scoped_expression=getattr(route,"expression_by_bar",None) if unified else None
    from .instrument_phrasing import index_tracks,describe,pocket_bonus,phrase_colors,next_pitch_change
    tracked=index_tracks(events,all_roles=unified) if awareness else {}
    phrase_kinds=Counter()
    applied_kinds=Counter()
    report["phrase_awareness_pct"]=round(awareness*100)
    family=defaultdict(list)
    roles=SOURCE_ROLES if unified else INSTRUMENTS
    for e in events:
        if e[2] in roles:family[e[5] if unified else e[2]].append(e)
    times_by_role={role:[e[0] for e in rows] for role,rows in family.items()}
    bounds=_boundaries(overrides)
    occupied=sorted(t for t,_,_,n in _printed(measures) if n in HITS or n in STARTS or n==8)
    options=defaultdict(list)
    if unified:
        report["engine"]="unified_source_patterns"
        report["families"]={name:{"eligible_bars":0,"selected":0,"added":0,"retained":0}
                            for name in ("double","triple","quad","stream")}
    for i,m in enumerate(measures):
        p=plans[i]
        pockets_cap=caps[i];stream_rate=rates[i]
        if scoped_expression is not None:
            if not scoped_expression[i]["development_strength"]:
                rejects["development_disabled"]+=1;continue
            awareness=scoped_expression[i]["phrase_awareness"]/100
        else:awareness=max_awareness
        if i in protected or getattr(m,"free_timing",False) or getattr(p,"free_timing",False) or getattr(p,"is_blast_zone",False):
            rejects["protected"]+=1;continue
        if getattr(slots[i],"midi_triplet_evidence",False) or tuple(m.notes)!=tuple(baseline[i]):
            rejects["authored_or_already_developed"]+=1;continue
        if any(m.start_sec+EPS<t<m.end_sec-EPS for t in bounds):
            rejects["section_boundary"]+=1;continue
        if unified and m.bpm>float(getattr(p,"groove_triple_max_bpm",235) or 235):
            rejects["pattern_bpm_limit"]+=1;continue
        shapes=(_unified_shapes(p,course) if unified else _shapes(p,course));grids=_metric_grids(m,p)
        if not shapes or not grids:rejects["pattern_controls"]+=1;continue
        dur=m.end_sec-m.start_sec;beat=dur/(m.numerator*4/m.denominator)
        cap=float(getattr(p,"burst_speed_ceiling",None) or 220.)
        gap=max(float(getattr(p,"min_gap_ms",0))/1000,15./cap)
        nps=float(p.max_nps)
        room=floor(nps*dur+EPS)-sum(n in HITS for n in m.notes)
        if room<1:rejects["density"]+=1;continue
        chain_cap=(min(COURSE_BURST_MAX[course],int(getattr(p,"groove_triple_max_hits",8) or 8)) if unified else min({"hard":5,"oni":7,"ura":9}[course],int(getattr(p,"groove_triple_max_hits",8) or 8)+2))
        anchor_at={f:e for f,_,_,e in anchors.get(i,[])}
        for f,t,anchor,e in anchors.get(i,[]):
            role=e[2]
            if role not in roles:continue
            # If the optional phrase-focus mode has selected another family,
            # do not insert new instrumental hits into its phrase.
            lead=getattr(route,"lead_by_bar",{}).get(i) or getattr(route,"phrase_focus_by_bar",{}).get(i) or getattr(route,"phrase_leads",{}).get(i//4)
            if lead and lead!=role:continue
            key=e[5] if unified else role
            rows=family[key];times=times_by_role[key];k=bisect_right(times,e[0]+.008)
            if k>=len(rows):continue
            nxt=rows[k];interval=nxt[0]-e[0]
            # A local call must actually lead into another attack, not use a
            # long sustain, an empty section, or a different phrase as filler.
            if interval>beat*(2.0 if pockets_cap>1 and role!="vocals" else 1.10)+EPS or nxt[0]>=m.end_sec-EPS:continue
            if unified and role=="vocals" and e[1]-e[0]>=.3 and e[1]>=nxt[0]-.045:
                rejects["vocal_sustain"]+=1;continue
            info=None
            if awareness:
                k0=bisect_right(bounds,t+EPS)
                lo=bounds[k0-1] if k0 else measures[0].start_sec
                hi=bounds[k0] if k0<len(bounds) else measures[-1].end_sec
                if unified and hasattr(route,"intent_by_bar"):
                    zone=route.intent_by_bar[i]
                    lo=max(lo,measures[zone.start].start_sec)
                    hi=min(hi,measures[zone.stop-1].end_sec)
                info=describe(tracked,e,beat,lo,hi)
                phrase_kinds[info["kind"]]+=1
                if awareness>=.5 and info["kind"]=="sustain":
                    rejects["phrase_sustain"]+=1;continue
            # Preserve phrase ends and any following printed note.
            if (((route.window_for_bar(i)[0]+4*(route.window_for_bar(i)[1]+1)==i+1
                  or route.intent_by_bar[i].stop==i+1) if unified and hasattr(route,"intent_by_bar") else i%4==3)
                    or any(abs(m.end_sec-b)<.03 for b in bounds)) and t>=m.end_sec-beat*.75:continue
            limit=min(nxt[0],m.end_sec)
            future=bisect_right(occupied,t+EPS)
            if future<len(occupied):limit=min(limit,occupied[future])
            for n,preference in shapes:
                shape_gap=max(gap,1.0/stream_rate) if stream_rate and n>=5 else gap
                if (n-(2 if unified and (n in (3,4) or (pockets_cap>1 and n>=5)) else 1))>room or (n==2 and (m.numerator,m.denominator)!=(4,4)):continue
                for grid in grids:
                    step=dur/grid
                    if step<shape_gap-EPS or (f*grid).denominator!=1:
                        if stream_rate and n>=5 and step<shape_gap-EPS:rejects["stream_rate_limit"]+=1
                        continue
                    expanded=lcm(len(m.notes),grid)
                    if expanded>240:continue
                    fractions=[f+Fraction(k,grid) for k in range(1,n)]
                    if fractions[-1]>=1:continue
                    # A real surviving next attack may be the final note in
                    # a burst. Fill its interior instead of requiring a spare
                    # extra slot before it. Never replace either anchor.
                    endpoint=anchor_at.get(fractions[-1])
                    if unified and (n in (3,4) or (pockets_cap>1 and n>=5)) and endpoint and endpoint[5]==e[5] and abs(endpoint[0]-nxt[0])<=.008:
                        fractions=fractions[:-1]
                    if not fractions or len(fractions)>room:continue
                    new=[m.start_sec+float(x)*dur for x in fractions]
                    if new[-1]+shape_gap>limit+EPS:continue
                    if not _safe(occupied,new,shape_gap,chain_cap,
                                 max(1,int(nps)),step):continue
                    # Strong attacks and pitch changes make more useful calls.
                    score=preference*.55+e[3]*.35+(.12 if e[4]!=nxt[4] else 0)+(.08 if i%4 in (0,2) else 0)
                    colors=(_unified_colors(p,role,anchor,n,course,i,e[4]!=nxt[4],step,variation_key=i*7+int(f*240))
                            if unified else _colors(role,anchor,n,course,i,e[4]!=nxt[4]))
                    kind="legacy"
                    if info:
                        kind=info["kind"]
                        score+=awareness*(pocket_bonus(info,role,n,step,beat,(t-m.start_sec)/beat)+.12*(int(next_pitch_change(tracked,e,hi))-int(e[4]!=nxt[4])))
                        if awareness>=.5:
                            colors=phrase_colors(info,role,anchor,n,course,next_pitch_change(tracked,e,hi))
                            if unified:
                                from .source_patterns import choose_pattern
                                seed="".join("D" if x in (1,3) else "K" for x in [anchor,*colors])
                                chosen=choose_pattern(seed,[True]+[False]*(n-1),
                                    float(getattr(p,"groove_triple_complexity",.25)),
                                    float(getattr(p,"groove_don_kat_balance",.35)),[step]*(n-1),variation_key=i*7+int(f*240),
                                    color_variation=float(getattr(p,"color_variation",0.0)),course=course)
                                colors=[1 if c=="D" else 2 for c in chosen[1:]]
                    options[i].append((score,role,f,grid,expanded,fractions,new,colors[:len(fractions)],kind,n))
                    if not awareness:break
        if not options[i]:rejects["no_safe_source_pocket"]+=1
    eligible=[i for i,v in options.items() if v];report["eligible_bars"]=len(eligible)
    phrases=defaultdict(list)
    for i in eligible:phrases[route.window_for_bar(i) if unified and hasattr(route,"intent_by_bar") else i//4].append(i)
    debt=.5
    family_debt=defaultdict(lambda:.5)
    previous_zone=None
    for phrase,bars in sorted(phrases.items()):
        if isinstance(phrase,tuple) and phrase[0]!=previous_zone:
            debt=.5
            family_debt.clear()
            previous_zone=phrase[0]
        if scoped_expression is not None:
            # Phrase windows cannot cross a source-intent zone.
            strength=scoped_expression[bars[0]]["development_strength"]
        capacity={i:min(caps[i],len({v[2] for v in options[i]})) for i in bars}
        pockets_cap=max(caps[i] for i in bars)
        total_capacity=sum(capacity.values())
        budget=min(total_capacity,(COURSE_PHRASE_BUDGET if unified else {"hard":2,"oni":3,"ura":4})[course]*pockets_cap)*strength/100+debt
        count=min(total_capacity,floor(budget+EPS));debt=budget-count
        remaining={}
        if unified:
            for name,stats in report["families"].items():
                eligible_weights=[]
                for i in bars:
                    shapes=dict(_unified_shapes(plans[i],course))
                    weights=[shapes[v[9]] for v in options[i]
                             if _pattern_family(v[9])==name]
                    if weights:
                        stats["eligible_bars"]+=1
                        # Budget distinct source anchors, not alternate grids.
                        by_anchor={}
                        for v in options[i]:
                            if _pattern_family(v[9])==name:
                                by_anchor[v[2]]=max(by_anchor.get(v[2],0),shapes[v[9]])
                        eligible_weights.extend(sorted(by_anchor.values(),reverse=True)[:capacity[i]])
                raw=sum(eligible_weights)*strength/100+family_debt[name]
                remaining[name]=min(len(eligible_weights),floor(raw+EPS))
                family_debt[name]=raw-floor(raw+EPS)
        ranked=sorted(bars,key=lambda i:(-max(v[0] for v in options[i]),i))
        used=Counter()
        blocked=set()
        applied=0
        while applied<count:
            if unified:
                # Prefer rarer permitted families within the requested pocket cap.
                # A zero quota for one family cannot consume another's budget.
                viable=[(i,v) for i in ranked if i not in blocked and used[i]<capacity[i] for v in options[i]
                        if remaining.get(_pattern_family(v[9]),0)>0]
                if not viable:break
                i,_=min(viable,key=lambda pair:(
                    report["families"][_pattern_family(pair[1][9])]["selected"],
                    -pair[1][0],pair[0],pair[1][2],pair[1][3]))
            else:
                i=ranked[applied]
            m=measures[i];p=plans[i];dur=m.end_sec-m.start_sec;stream_rate=rates[i]
            ordered=sorted(options[i],key=lambda v:(
                report["families"][_pattern_family(v[9])]["selected"] if unified else 0,
                -v[0],v[2],v[3]))
            for score,role,f,grid,expanded,fractions,new,colors,kind,shape_length in ordered:
                name=_pattern_family(shape_length)
                if unified and remaining.get(name,0)<=0:continue
                gap=max(float(p.min_gap_ms)/1000,15./float(getattr(p,"burst_speed_ceiling",None) or 220.))
                chain_cap=(min(COURSE_BURST_MAX[course],int(getattr(p,"groove_triple_max_hits",8) or 8)) if unified else min({"hard":5,"oni":7,"ura":9}[course],int(getattr(p,"groove_triple_max_hits",8) or 8)+2))
                if stream_rate and name=="stream":gap=max(gap,1.0/stream_rate)
                if not _safe(occupied,new,gap,chain_cap,max(1,int(p.max_nps)),dur/grid):continue
                old=list(m.notes)
                # A previous pocket may have refined this measure's grid.
                expanded=lcm(len(old),grid)
                if expanded>240:continue
                if len(new)>floor(float(p.max_nps)*dur+EPS)-sum(n in HITS for n in old):continue
                notes=[0]*expanded
                for j,n in enumerate(old):notes[j*expanded//len(old)]=n
                for x,color in zip(fractions,colors):notes[int(x*expanded)]=color
                m.notes=notes
                for t in new:insort(occupied,t)
                if not used[i]:
                    report["changed"]+=1;report["bars"].append(i+1)
                used[i]+=1
                report["pockets"]+=1;report["added"]+=len(new)
                applied_kinds[kind]+=1
                positions=[(i,x.numerator,x.denominator) for x in fractions]
                report.setdefault("_positions",[]).extend(positions)
                if unified:
                    remaining[name]-=1
                    report["families"][name]["selected"]+=1
                    report["families"][name]["added"]+=len(new)
                    report.setdefault("_family_positions",{}).setdefault(name,[]).extend(positions)
                if len(report["examples"])<12:report["examples"].append({"bar":i+1,"role":role,"grid":grid,"added":len(new),"phrase_kind":kind,**({"family":name} if unified else {})})
                trace.setdefault(i,{})["engine"]="unified_source_patterns" if unified else "instrument_development"
                applied+=1
                break
            else:
                rejects["neighbor_collision"]+=1
                blocked.add(i)
                if not unified:applied+=1
    report["status"]="active";report["rejections"]=dict(rejects)
    report["phrase_evidence"]=dict(phrase_kinds)
    report["phrase_applied"]=dict(applied_kinds)
    return report

def sustain_rolls(measures,slots,route,warp,overrides,course,actual_course,min_roll=.35,gap_for=None,*,protected=(),unified=False,plans=None):
    strength=int(getattr(route,"sustain_rolls",0) or 0)
    report={"strength":strength,"eligible":0,"created":0,"examples":[],"rejections":{}}
    if not strength or (not unified and course not in ("easy","normal","hard")):return {**report,"status":"disabled"}
    rejects=Counter();events=_events(route,warp)
    times=[e[0] for e in events]
    anchors=_source_anchors(measures,slots,route,events)
    scoped_expression=getattr(route,"expression_by_bar",None)
    zones=getattr(route,"intent_by_bar",None)
    blocked=_manual_bars(overrides,actual_course)|_roll_bars(measures)|set(protected)
    if scoped_expression is not None:
        blocked.update(i for i,v in scoped_expression.items() if not v["sustain_rolls"])
    blocked|={i for i,m in enumerate(measures) if getattr(m,"free_timing",False)}
    bounds=_boundaries(overrides)
    gap_for=gap_for or (lambda m,c:{"easy":.30,"normal":.25,"hard":.18,"oni":.12,"ura":.10}[c])
    candidates=[]
    for i,rows in sorted(anchors.items()):
        if i in blocked:continue
        m=measures[i];beat=(m.end_sec-m.start_sec)/(m.numerator*4/m.denominator)
        for f,t,code,e in rows:
            if not unified and getattr(route,"lead_by_bar",{}).get(i,e[2])!=e[2]:continue
            if e[2] not in (SOURCE_ROLES-{"drums"} if unified else SUSTAIN_ROLES) or e[1]-e[0]<max(.65,beat*1.25,min_roll):continue
            # Stop at the actual note-off, the next selected-source attack,
            # or the first explicit section boundary. Never consume other hits.
            k=bisect_right(times,e[0]+.008)
            limit=min(e[1],measures[-1].end_sec)
            if zones is not None:limit=min(limit,measures[zones[i].stop-1].end_sec)
            if k<len(times):limit=min(limit,times[k])
            next_boundary=bisect_right(bounds,t+EPS)
            if next_boundary<len(bounds):limit=min(limit,bounds[next_boundary]-EPS)
            if limit-t<max(.60,min_roll):continue
            candidates.append((i,f,t,code,e,limit))
    report["eligible"]=len(candidates)
    debt=.5
    balloon_debt=0.5
    share=float(getattr(overrides,"source_balloon_share",0)) if unified else 0.0
    from .phrase_recovery import _pulse
    from .roll_spacing import source_balloon_target
    previous_zone=None
    for i,f,t,code,e,limit in candidates:
        if zones is not None and zones[i].start!=previous_zone:
            debt=.5
            previous_zone=zones[i].start
        if scoped_expression is not None:strength=scoped_expression[i]["sustain_rolls"]
        debt+=strength/100
        if debt<1-EPS:continue
        debt-=1
        if i in blocked:continue
        m=measures[i];start=int(f*len(m.notes))
        if m.notes[start] not in HITS:continue
        printed=_printed(measures)
        play=[x for x in printed if x[0]>t+EPS]
        following=play[0] if play else None
        end=None
        for j in range(i,len(measures)):
            bar=measures[j]
            mask=getattr(route,"routing_mask",None)
            if j in blocked or bar.start_sec>=limit-EPS or (mask is not None and bar.measure_idx not in mask):break
            span=bar.end_sec-bar.start_sec
            safe_limit=limit
            if following:
                gap=gap_for(bar,course)
                # Long holds spanning bars need a musical recovery interval
                # before the next playable hit, not just a few milliseconds.
                if unified and limit>m.end_sec+EPS:
                    gap=max(gap,2*_pulse(bar))
                safe_limit=min(safe_limit,following[0]-gap)
            if safe_limit<bar.start_sec:break
            index=min(len(bar.notes)-1,floor((safe_limit-bar.start_sec)/span*len(bar.notes)+EPS))
            if index>=0:
                pos=bar.start_sec+span*index/len(bar.notes)
                if bar.notes[index]==0 and pos-t>=max(.60,min_roll)-EPS:
                    end=(j,index,pos)
            if bar.end_sec>safe_limit+EPS:break
        if end is None:rejects["clearance_or_short_sustain"]+=1;continue
        j,index,pos=end
        if any(x[0]>t+EPS and x[0]<=pos+EPS for x in printed):rejects["existing_hit"]+=1;continue
        balloon_debt+=(plans[i].source_balloon_share if unified and plans is not None else share)
        marker=7 if balloon_debt>=1-EPS else 5
        if marker==7:
            if unified and following and following[0]-pos<max(gap_for(measures[j],course),_pulse(measures[j]))-EPS:
                marker=5
                rejects["balloon_recovery_to_roll"]+=1
            else:
                balloon_debt-=1
                report.setdefault("_balloon_targets",{})[(m.measure_idx,f,7)]=source_balloon_target(pos-t,m,course)
        m.notes[start]=marker;measures[j].notes[index]=8
        blocked.update(range(i,j+1));report["created"]+=1
        report.setdefault("_positions",[]).append((i,f.numerator,f.denominator))
        if len(report["examples"])<12:report["examples"].append({"bar":i+1,"end_bar":j+1,"role":e[2],"duration_ms":round((pos-t)*1000),"source_ms":round((e[1]-e[0])*1000)})
    report["status"]="active";report["rejections"]=dict(rejects)
    return report


def finalize_report(report,measures,rolls=False):
    """Count generated positions still present after all automatic safety passes."""
    count=0
    for bar,num,den in report.pop("_positions",[]):
        if not 0<=bar<len(measures):continue
        m=measures[bar];idx=Fraction(num,den)*len(m.notes)
        if idx.denominator==1 and 0<=int(idx)<len(m.notes):
            if m.notes[int(idx)] in ({5,6,7,9} if rolls else HITS):count+=1
    report["retained"]=count
    for name,positions in report.pop("_family_positions",{}).items():
        report["families"][name]["retained"]=sum(
            1 for bar,num,den in positions if 0<=bar<len(measures)
            and (idx:=Fraction(num,den)*len(measures[bar].notes)).denominator==1
            and 0<=int(idx)<len(measures[bar].notes) and measures[bar].notes[int(idx)] in HITS)
    return report
