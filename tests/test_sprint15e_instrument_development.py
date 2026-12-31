from types import SimpleNamespace as NS
from taikolab.arranger.instrument_development import develop,sustain_rolls

def setup(meter=(4,4),duration=2.,n=16,attacks=(0,.5,1,1.5),role="guitar",sustain=0,development=100,course="oni"):
    m=NS(start_sec=0.,end_sec=duration,numerator=meter[0],denominator=meter[1],notes=[0]*n,free_timing=False)
    row={"id":"t0:ch0"}
    events=[];primary={}
    for i,t in enumerate(attacks):
        j=round(t/duration*n);m.notes[j]=1
        events.append((row,role,1.,{"time_sec":t,"duration_sec":1.4 if i==0 else .1,"velocity":100,"pitch":40+i}))
        primary[(0,j)]="t0:ch0"
    route=NS(events=events,primary=primary,instrument_development=development,sustain_rolls=sustain)
    slots=[NS(grid_size=n,midi_triplet_evidence=False)]
    plan=NS(groove_triple_density=1.,groove_quad_density=0.,groove_stream_density=0.,groove_double_density=0.,
            groove_triple_max_hits=8, min_gap_ms=55.,max_nps=12.,rhythm_speed_mode="mixed",
            rhythm_pulse_multiplier=1.,burst_speed_ceiling=220.,free_timing=False,is_blast_zone=False)
    return [m],slots,[plan],route,NS(sections=[],note_edits={})

def run(data,course="oni"):
    measures,slots,plans,route,ov=data
    baseline=[tuple(m.notes) for m in measures]
    result=develop(measures,slots,plans,route,lambda t:t,ov,course,course,set(),baseline,{})
    return result,baseline

def test_development_does_not_move_anchors():
    data=setup();result,base=run(data)
    assert result["added"]>=2
    m=data[0][0]
    for i,n in enumerate(base[0]):
        if n:assert m.notes[i*len(m.notes)//len(base[0])]==n
    assert (m.start_sec,m.end_sec,m.numerator,m.denominator)==(0,2,4,4)
def test_fidelity_and_drum_only_untouched():
    for data in (setup(development=0),setup(role="drums")):
        result,base=run(data)
        assert result["added"]==0 and tuple(data[0][0].notes)==base[0]
def test_fast_ceiling_and_authored_triplet_protected():
    d=setup(duration=.8,attacks=(0,.2,.4,.6))
    result,base=run(d);assert result["added"]==0 and tuple(d[0][0].notes)==base[0]
    d=setup();d[1][0].midi_triplet_evidence=True
    result,base=run(d);assert result["added"]==0
def test_three_four_native():
    d=setup(meter=(3,4),duration=1.5,n=12,attacks=(0,.5,1))
    result,base=run(d)
    assert result["added"]>=2 and len(d[0][0].notes) in (12,24)
    assert d[0][0].numerator==3
def test_no_burst_in_silent_gap():
    d=setup(attacks=(0,1.5))
    result,base=run(d)
    assert result["added"]==0
def test_sustain_uses_real_noteoff_and_clearance():
    d=setup(attacks=(0,1.5),role="vocals",sustain=100)
    measures,slots,plans,route,ov=d
    r=sustain_rolls(measures,slots,route,lambda t:t,ov,"normal","normal")
    assert r["created"]==1 and measures[0].notes[0]==5
    j=measures[0].notes.index(8)
    assert j*2/16<=1.25+1e-7 and measures[0].notes[12]==1
def test_sustain_respects_other_selected_sources_and_disable():
    d=setup(attacks=(0,1.5),role="vocals",sustain=100)
    measures,slots,plans,route,ov=d
    route.events.append(({"id":"t1:ch9"},"drums",1.,{"time_sec":.3,"duration_sec":0,"velocity":100,"pitch":36}))
    assert sustain_rolls(measures,slots,route,lambda t:t,ov,"normal","normal")["created"]==0
    route.sustain_rolls=0
    assert sustain_rolls(measures,slots,route,lambda t:t,ov,"normal","normal")["created"]==0
def test_sustain_respects_section_and_manual_boundary():
    d=setup(attacks=(0,1.5),role="keys",sustain=100)
    measures,slots,plans,route,ov=d
    ov.sections=[NS(start_sec=0.,end_sec=.5)]
    assert sustain_rolls(measures,slots,route,lambda t:t,ov,"normal","normal")["created"]==0
    ov.sections=[];ov.note_edits={"normal:0:p1/2":2}
    assert sustain_rolls(measures,slots,route,lambda t:t,ov,"normal","normal")["created"]==0

def test_six_eight_native():
    d=setup(meter=(6,8),duration=1.5,n=12,attacks=(0,.5,1))
    result,base=run(d)
    assert result["added"]>=2 and len(d[0][0].notes) in (12,24)
    assert (d[0][0].numerator,d[0][0].denominator)==(6,8)

def test_multi_bar_sustain_and_final_report():
    from taikolab.arranger.instrument_development import finalize_report
    d=setup(attacks=(0,),role="keys",sustain=100)
    measures,slots,plans,route,ov=d
    route.events[0][3]["duration_sec"]=3.1
    route.events.append(({"id":"t0:ch0"},"keys",1.,{"time_sec":3.5,"duration_sec":.1,"velocity":100,"pitch":44}))
    measures.append(NS(start_sec=2.,end_sec=4.,numerator=4,denominator=4,notes=[0]*12+[1]+[0]*3,free_timing=False))
    slots.append(NS(grid_size=16,midi_triplet_evidence=False))
    route.primary[(1,12)]="t0:ch0"
    r=sustain_rolls(measures,slots,route,lambda t:t,ov,"normal","normal")
    assert r["created"]==1 and r["examples"][0]["end_bar"]==2
    assert measures[1].notes[12]==1 and 8 in measures[1].notes
    assert finalize_report(r,measures,True)["retained"]==1

def test_final_report_counts_retained_notes():
    from taikolab.arranger.instrument_development import finalize_report
    d=setup()
    result,base=run(d)
    assert finalize_report(result,d[0])["retained"]==result["added"]
