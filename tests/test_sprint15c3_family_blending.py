from types import SimpleNamespace as NS
from taikolab.arranger.midi_routing import select_events, phrase_focus_leads, DRUM_CLASSES

def row(tid,role,times,pitch=60,velocity=100):
    return {"id":tid,"name":role,"role":role,"events":[{"time_sec":t,"duration_sec":.1,"velocity":velocity,"pitch":pitch} for t in times]}
def run(rows,weights=None,track_weights=None):
    spec=NS(sha256="test",selected_ids=[r["id"] for r in rows],role_weights=weights or {},track_weights=track_weights or {})
    return select_events({"sha256":"test","tracks":rows},spec,lambda t:(int(t//2),t%2*2))

def test_family_weight_invariant_to_doubled_tracks():
    times=[i*.25 for i in range(32)]
    guitar=row("t0:ch0","guitar",times)
    doubled=row("t1:ch1","guitar",times)
    a,_=run([guitar],{"guitar":25})
    b,report=run([guitar,doubled],{"guitar":25})
    assert len(a)==len(b)==8
    assert [r[3]["time_sec"] for r in a]==[r[3]["time_sec"] for r in b]
    assert sum(r["family_unique"] for r in report.values())==32

def test_family_keeps_distinct_rhythms_and_exclusions():
    a=row("t0:ch0","guitar",[0,.5,1])
    b=row("t1:ch1","guitar",[.005,.75,1.5])
    bass=row("t2:ch2","bass",[0,.5])
    chosen,_=run([a,b,bass],{"bass":0})
    assert len(chosen)==5 and all(r[1]=="guitar" for r in chosen)
    chosen,_=run([a,b],track_weights={"t1:ch1":0})
    assert len(chosen)==3 and all(r[0]["id"]=="t0:ch0" for r in chosen)

def test_drums_preserve_simultaneous_voices():
    a=row("t0:ch9","drums",[0,.5],36)
    b=row("t1:ch9","drums",[0,.5],38)
    copy=row("t2:ch9","drums",[0,.5],36)
    chosen,_=run([a,b,copy])
    assert len(chosen)==4 and {r[3]["pitch"] for r in chosen}=={36,38}
    assert DRUM_CLASSES[46]=="hihat"

def test_phrase_focus_uses_coverage_not_track_count():
    options={(i,0):[(.9,"d","drums",None)] for i in range(4)}
    options[(0,1)]=[(.8,str(i),"guitar",None) for i in range(20)]
    options[(4,0)]=[(.8,"g","guitar",None)]
    assert phrase_focus_leads(options)=={0:"drums",1:"guitar"}

def test_longest_sustain_survives_union():
    a=row("t0:ch0","keys",[0])
    b=row("t1:ch1","keys",[.004])
    b["events"][0]["duration_sec"]=1
    chosen,_=run([a,b])
    assert len(chosen)==1 and chosen[0][3]["duration_sec"]>=1

def test_inventory_canonical_role():
    from taikolab.ingest.midi_tracks import classify_track
    assert classify_track("Drums / Percussion",9,[])=="drums"
    assert classify_track("Drums | Shaker",9,[])=="percussion"
    assert classify_track("Synths 1",1,[])=="keys"

def test_equivalent_section_routing_uses_one_variant():
    from taikolab.schemas import SongOverrides, MidiTrackRouting
    from taikolab.arranger.section_routing import routing_zones
    a=MidiTrackRouting(sha256="a"*64,selected_ids=["t1:ch1","t0:ch0"],role_weights={"drums":100,"guitar":40})
    b=MidiTrackRouting(sha256="a"*64,selected_ids=["t0:ch0","t1:ch1"],role_weights={"guitar":40,"drums":100})
    ov=SongOverrides(song_id="synthetic",midi_routing=a,sections=[{"start_sec":1,"end_sec":2,"midi_routing_mode":"tracks","midi_routing":b}])
    slots=[NS(start_sec=i,end_sec=i+1,measure_idx=i) for i in range(3)]
    assert routing_zones(ov,slots,"oni")==[(a,{0,1,2})]
    assert SongOverrides.model_validate_json(ov.model_dump_json()).midi_routing.blend_mode=="simultaneous"

def test_duplicate_family_does_not_boost_candidate_priority():
    from taikolab.arranger.midi_routing import RouteContext
    def convert(rows):
        ctx=RouteContext.__new__(RouteContext)
        ctx.events=[(r,"guitar",1.,r["events"][0]) for r in rows]
        ctx.primary={};ctx.coincident=0;ctx.source_bars=set();ctx.silent_bars_cleared=0
        notes=ctx.candidates({},[NS(grid_size=16,numerator=4,start_sec=0)],lambda t:t,lambda t,slots:(0,0))
        assert ctx.coincident==0
        return notes[(0,0)].priority
    a=row("t0:ch0","guitar",[0])
    b=row("t1:ch1","guitar",[0])
    assert convert([a])==convert([a,b])
