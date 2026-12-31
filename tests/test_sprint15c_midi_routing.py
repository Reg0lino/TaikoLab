from types import SimpleNamespace as NS
from taikolab.arranger.midi_routing import select_events, route_weight

def row(tid,role,n=8):
    return {"id":tid,"name":role,"role":role,"events":[{"time_sec":i*.25,"velocity":100,"pitch":40+i} for i in range(n)]}
def spec(ids,role=None,tracks=None,sha="test"):
    return NS(sha256=sha,selected_ids=ids,role_weights=role or {},track_weights=tracks or {})
def locate(t):return int(t//2),(t%2)*2
def data():return {"sha256":"test","tracks":[row("t0:ch0","bass"),row("t1:ch1","guitar"),row("t2:ch2","keys")]}

def test_exclusion():
    chosen,report=select_events(data(),spec(["t0:ch0"]),locate)
    assert len(chosen)==8
    assert {r[0]["id"] for r in chosen}=={"t0:ch0"}
    assert report["t1:ch1"]["weighted"]==0

def test_weights_multiply_and_are_monotonic():
    counts=[]
    for weight in (0,25,50,100):
        chosen,_=select_events(data(),spec(["t0:ch0"],{"bass":weight},{"t0:ch0":50}),locate)
        counts.append(len(chosen))
    assert counts==[0,1,2,4]

def test_threshold_and_bad_identity():
    chosen,_=select_events(data(),spec(["t1:ch1"]),locate,lambda *_:.9)
    assert not chosen
    for wrong in (spec(["bogus"]),spec(["t0:ch0"],sha="wrong")):
        try:select_events(data(),wrong,locate)
        except ValueError:pass
        else:raise AssertionError("Invalid selection accepted")

def test_candidate_collision_and_silence():
    # Uses the actual candidate contract in the installed TaikoLab repository.
    from taikolab.arranger.midi_routing import RouteContext
    ctx=RouteContext.__new__(RouteContext)
    ctx.events=[(row("t0:ch0","bass"),"bass",1.0,{"time_sec":0.0,"velocity":100,"pitch":40,"duration_sec":0}),
                (row("t1:ch1","guitar"),"guitar",.25,{"time_sec":0.0,"velocity":100,"pitch":60,"duration_sec":0})]
    ctx.primary={};ctx.coincident=0;ctx.source_bars=set();ctx.silent_bars_cleared=0
    ctx.report={"t0:ch0":{},"t1:ch1":{}}
    slots=[NS(grid_size=16,numerator=4,start_sec=0),NS(grid_size=16,numerator=4,start_sec=2)]
    result=ctx.candidates({},slots,lambda t:t,lambda t,slots:(0,0))
    assert len(result)==1 and ctx.primary[(0,0)]=="t0:ch0" and ctx.coincident==1
    measures=[NS(notes=[1]+[0]*15),NS(notes=[1]+[0]*15)]
    ctx.guard_source_silence(measures)
    assert measures[1].notes==[0]*16
    report=ctx.diagnostics(measures,slots)
    assert report["tracks"]["t0:ch0"]["retained_source_anchors"]==1
    assert report["tracks"]["t1:ch1"]["retained_source_anchors"]==0
