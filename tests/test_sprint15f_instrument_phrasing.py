from taikolab.arranger.instrument_phrasing import index_tracks,describe,pocket_bonus,next_pitch_change,phrase_colors
from taikolab.arranger.instrument_development import develop
from types import SimpleNamespace as NS

def notes(role,ts,pitches,dur=.1,tid="t0:ch0"):
    return [(t,t+dur,role,.8,p,tid) for t,p in zip(ts,pitches)]

def test_local_groove_riff_and_run():
    for rows,expected in [
        (notes("bass",[0,.5,1,1.5],[40,40,40,40]),"repeated_groove"),
        (notes("guitar",[0,.5,1,1.5],[40,44,47,43]),"moving_riff"),
        (notes("keys",[0,.25,.5,.75],[60,62,64,65]),"melodic_run"),
        (notes("keys",[0,.5,1,1.5],[60,62,64,65],dur=.8),"sustain"),
    ]:
        assert describe(index_tracks(rows),rows[1],.5,0,2)["kind"]==expected

def test_track_identity_and_chord_dedup():
    a=notes("guitar",[0,0,.5],[40,44,40])
    b=notes("guitar",[0,.25,.5,.75],[70,71,72,73],tid="t1:ch0")
    idx=index_tracks(a+b)
    assert len(idx["t0:ch0"][1])==2
    assert describe(idx,a[0],.5,0,2)["kind"]=="sparse"
    assert not next_pitch_change(idx,a[0],2)
    assert describe(idx,b[1],.5,0,2)["kind"]=="melodic_run"

def test_section_boundary():
    rows=notes("bass",[0,.5,1,1.5],[40,40,44,44])
    idx=index_tracks(rows)
    assert describe(idx,rows[1],.5,0,1)["events"]==2
    assert not next_pitch_change(idx,rows[1],1)

def test_shape_and_color_preferences():
    repeated={"kind":"repeated_groove"}
    riff={"kind":"moving_riff"}
    run={"kind":"melodic_run"}
    assert pocket_bonus(repeated,"bass",3,.125,.5,0)>pocket_bonus(repeated,"bass",5,.125,.5,0)
    assert pocket_bonus(riff,"guitar",4,.125,.5,0)>pocket_bonus(riff,"guitar",2,.125,.5,0)
    assert pocket_bonus(run,"keys",5,.125,.5,0)>pocket_bonus(run,"keys",2,.125,.5,0)
    assert phrase_colors(repeated,"bass",1,4,"ura",True)==[1,1,1]
    assert len(phrase_colors(run,"keys",1,5,"oni",True))==4

def fixture(awareness,dur=.1):
    m=NS(start_sec=0.,end_sec=2.,numerator=4,denominator=4,notes=[1,0,0,0]*4,free_timing=False)
    p=NS(groove_triple_density=1.,groove_quad_density=1.,groove_stream_density=.7,groove_double_density=.5,
        groove_triple_max_hits=7,min_gap_ms=55.,max_nps=12.,rhythm_speed_mode="mixed",rhythm_pulse_multiplier=1.,
        burst_speed_ceiling=220.,free_timing=False,is_blast_zone=False)
    route=NS(events=[({"id":"t0:ch0"},"bass",1.,{"time_sec":i*.5,"duration_sec":dur,"velocity":100,"pitch":40}) for i in range(4)],
        primary={(0,i*4):"t0:ch0" for i in range(4)},instrument_development=100,instrument_phrasing=awareness)
    original=tuple(m.notes)
    r=develop([m],[NS(grid_size=16,midi_triplet_evidence=False)],[p],route,lambda t:t,NS(sections=[],note_edits={}),
        "oni","oni",set(),[original],{})
    return m,r,original

def test_integrated_repeated_groove():
    m,r,orig=fixture(100)
    assert r["added"]>0 and r["phrase_applied"]=={"repeated_groove":1}
    assert all(m.notes[i*len(m.notes)//len(orig)]==n for i,n in enumerate(orig) if n)
    assert (m.start_sec,m.end_sec,m.numerator,m.denominator)==(0.,2.,4,4)
    assert set(m.notes)<={0,1}

def test_sustain_guard_and_legacy_comparison():
    m,r,orig=fixture(100,.8)
    assert r["added"]==0 and tuple(m.notes)==orig and r["rejections"]["phrase_sustain"]>0
    m,r,orig=fixture(0,.8)
    assert r["added"]>0 and not r["phrase_evidence"]

def test_determinism():
    a,ra,_=fixture(100)
    b,rb,_=fixture(100)
    assert a.notes==b.notes and ra==rb
