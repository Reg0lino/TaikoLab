"""Dense hand-percussion spans from aligned source evidence, before recovery.
Quantized roll markers only; measure boundaries, tempo and manual edits retained.
"""
from bisect import bisect_left,bisect_right
from collections import Counter
from statistics import median
from .roll_spacing import required_gap,manual_bars,_pairs
from .phrase_recovery import _pulse
from .roll_evidence import RollEvidence

def apply_extended_rolls(measures,plans,analysis,overrides,difficulty,*,strict_at,allowed_at,section_at,min_roll=.35):
    report={"status":"disabled","source_runs":0,"eligible":0,"created":0,"extended_existing":0,
            "removed_hits":0,"examples":[],"rejections":{}}
    if difficulty not in ("easy","normal","hard") or not measures:return report
    density=getattr(overrides,"fill_roll_density_by_course",{}) or {}
    breath=getattr(overrides,"breathing_room_by_course",{}) or {}
    values=[]
    for m,p in zip(measures,plans):
        value=getattr(p,"fill_roll_density",None)
        values.append(float(density.get(difficulty,0) if value is None else value))
    report["density_range_pct"]=[round(100*min(values)),round(100*max(values))] if values else [0,0]
    if not any(values):
        return report
    report["status"]="active"
    manual=manual_bars(overrides,difficulty)
    rejects=Counter()
    evidence=RollEvidence(measures,analysis)
    report["source_bar_types"]=dict(Counter(evidence.kinds))
    starts=[m.start_sec for m in measures]
    def idx(t):return max(0,min(len(measures)-1,bisect_right(starts,t)-1))
    def time(i,j):
        m=measures[i];return m.start_sec+(m.end_sec-m.start_sec)*j/len(m.notes)
    drums=sorted((d for d in analysis.drum_hits if d.drum_class in ("kick","snare","tom","crash")),key=lambda d:d.time_sec)
    times=[d.time_sec for d in drums]
    hands=[d for d in drums if d.drum_class in ("snare","tom") and measures[0].start_sec<=d.time_sec<measures[-1].end_sec]
    spans=[];group=[]
    for d in hands:
        i=idx(d.time_sec);pulse=_pulse(measures[i]);intro=i<12
        if evidence.kinds[i] in ("repeating_groove","mixed_blast"):
            if group:spans.append(group);group=[]
            rejects["protected_groove_source_hits"]+=1
            continue
        limit=min(.65,pulse*1.45) if intro else min(.30,max(.10,pulse*.72))
        if group:
            first=group[0].time_sec;last=group[-1].time_sec
            if d.time_sec-last>limit or section_at(d.time_sec,overrides) is not section_at(first,overrides):
                spans.append(group);group=[]
        group.append(d)
    if group:spans.append(group)
    candidates=[]
    for run in spans:
        if len(run)<5:continue
        a,b=run[0].time_sec,run[-1].time_sec;i,k=idx(a),idx(b)
        length=b-a
        if length<max(.65,min_roll):continue
        blocked=next((evidence.kinds[j] for j in range(i,k+1)
                      if evidence.kinds[j] in ("repeating_groove","mixed_blast")),None)
        if blocked:
            rejects[blocked]+=1
            continue
        report["source_runs"]+=1
        pulse=max(.05,_pulse(measures[i]))
        nearby=drums[bisect_left(times,a-.02):bisect_right(times,b+.02)]
        ratio=len(run)/max(1,len(nearby))
        rate=len(run)/max(.001,length);pulse_rate=rate*pulse
        intro=ratio>=.86 and len(run)>=7 and k>i and pulse_rate>=1.0
        dense=(ratio>=.78 and pulse_rate>=1.65) or (ratio>=.65 and pulse_rate>=2.6 and sum(d.drum_class=="tom" for d in run)>=3)
        if not (intro or dense):
            rejects["ordinary_groove"]+=1;continue
        strength=min(values[i:k+1])
        if strength<=0 or (difficulty=="hard" and (strength<.65 or not dense or length<1.0)):
            rejects["course_or_density"]+=1;continue
        candidates.append((a,b,i,k,rate,strength,"sustained_percussion" if intro else "dense_fill",len(run)))
    report["eligible"]=len(candidates)
    # Slider chooses a proportion of evidenced candidates rather than creating
    # rolls on ordinary grooves. Prefer sustained runs and longer dense fills.
    limit=round(sum(c[5] for c in candidates))
    if candidates and limit==0:limit=1
    selected=sorted(sorted(candidates,key=lambda c:(-(c[1]-c[0]),-c[4],c[0]))[:limit],key=lambda c:c[0])
    rejects["density_budget"]+=len(candidates)-len(selected)
    for a,b,i,k,rate,strength,kind,nh in selected:
        if any(j in manual or getattr(measures[j],"free_timing",False) or getattr(plans[j],"free_timing",False) for j in range(i,k+1)):
            rejects["manual_or_free_timing"]+=1;continue
        if any(strict_at((measures[j].start_sec+measures[j].end_sec)/2,plans[j],overrides) or not allowed_at("drums",(measures[j].start_sec+measures[j].end_sec)/2,plans[j],overrides) for j in range(i,k+1)):
            rejects["source_policy"]+=1;continue
        if any(section_at((measures[j].start_sec+measures[j].end_sec)/2,overrides) is not section_at(a,overrides) for j in range(i,k+1)):
            rejects["section_boundary"]+=1;continue
        # Keep marked crash accents, manually authored or other special notes.
        rows=[(time(j,l),j,l,code) for j,m in enumerate(measures) for l,code in enumerate(m.notes) if code]
        hits=[r for r in rows if a-.035<=r[0]<=a+min(.25,_pulse(measures[i])*.65) and r[3] in (1,2,5,6)]
        hit=min(hits,key=lambda r:abs(r[0]-a),default=None)
        if hit is None:rejects["no_chart_onset"]+=1;continue
        st,si,sj,old=hit
        cutoff=min(b+min(.06,_pulse(measures[k])*.18),measures[k].end_sec-1e-7)
        if si!=i or section_at(st,overrides) is not section_at(a,overrides) or strict_at(st,plans[si],overrides) or not allowed_at("drums",st,plans[si],overrides):
            rejects["protected_start"]+=1;continue
        inside=[r for r in rows if st-1e-7<=r[0]<=cutoff]
        if any(r[3] in (3,4,7,9) for r in inside):
            rejects["accent_or_balloon"]+=1;continue
        if any(strict_at(r[0],plans[r[1]],overrides) or not allowed_at("drums",r[0],plans[r[1]],overrides) for r in inside):
            rejects["source_policy"]+=1;continue
        if any(d.drum_class=="crash" and d.velocity>=.75 and st+.1<d.time_sec<cutoff-.05 for d in drums[bisect_left(times,st):bisect_right(times,cutoff)]):
            rejects["crash_inside"]+=1;continue
        pairs,malformed=_pairs(measures)
        overlaps=[(x,y) for x,y,_ in pairs if x[0]<=cutoff and y[0]>=st]
        if malformed or any(x[0]<st-1e-7 or y[0]>cutoff or x[3] not in (5,6) for x,y in overlaps):
            rejects["crossing_or_special_roll"]+=1;continue
        following=next((r[0] for r in rows if r[0]>cutoff and r[3] in (1,2,3,4,5,6,7,9)),float("inf"))
        # Dense passages reserve more release time; compare both seconds and
        # tempo-relative pulses, rather than shortening rests at fast BPM.
        recent=len(drums[bisect_left(times,b-2):bisect_right(times,b)])/2
        pulse=_pulse(measures[k])
        gap=max(required_gap(measures[k],difficulty),
            min(.85,pulse*(1.4 if difficulty=="easy" else 1.05 if difficulty=="normal" else .65)+max(0,recent-5)*.025))
        end=min(b,following-gap)
        # End on a free generated slot no later than cap. Refine one endpoint
        # bar if necessary; no existing note position is moved.
        if end-st<min_roll:rejects["post_roll_clearance"]+=1;continue
        ei=idx(end);m=measures[ei]
        if ei in manual or strict_at(end,plans[ei],overrides) or not allowed_at("drums",end,plans[ei],overrides):rejects["protected_end"]+=1;continue
        if any(code in (7,9) for code in m.notes):rejects["endpoint_balloon"]+=1;continue
        factor=4 if len(m.notes)*4<=4096 else 1
        length=len(m.notes)*factor
        ej=min(length-1,int((end-m.start_sec)*length/(m.end_sec-m.start_sec)+1e-7))
        actual=m.start_sec+(m.end_sec-m.start_sec)*ej/length
        if actual-st<min_roll or (overlaps and actual<=max(y[0] for _,y in overlaps)+.04):
            rejects["not_longer_or_too_short"]+=1;continue
        # Only remove notes supported by the candidate span. The following
        # accent remains in its original position.
        for _,j,l,_ in inside:measures[j].notes[l]=0
        grid=[0]*length
        for l,code in enumerate(m.notes):grid[l*factor]=code
        m.notes=grid
        if si==ei:sj*=factor
        measures[si].notes[sj]=5;measures[ei].notes[ej]=8
        report["created"]+=1;report["extended_existing"]+=bool(overlaps)
        report["removed_hits"]+=sum(code in (1,2) for _,_,_,code in inside)-int(old in (1,2))
        if len(report["examples"])<12:report["examples"].append({"kind":kind,"bar":si+1,"end_bar":ei+1,"duration_sec":round(actual-st,3),"source_hits":nh,"source_nps":round(rate,2),"post_gap_ms":round((following-actual)*1000) if following!=float("inf") else None})
    report["rejections"]=dict(rejects)
    return report
