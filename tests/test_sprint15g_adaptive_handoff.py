from types import SimpleNamespace as NS
from taikolab.arranger.adaptive_handoff import select
from taikolab.schemas import MidiTrackRouting,SongOverrides
from taikolab.ui.chart_profiles import BUILTIN_PROFILES,PROFILE_INFO

def slots(n=12):
    return [NS(start_sec=i*2,end_sec=(i+1)*2,grid_size=16,numerator=4,denominator=4) for i in range(n)]
def add(d,bar,j,role,p=.8,tid=None):
    d.setdefault((bar,j),[]).append((p,tid or role,role,None))
def test_switch_on_evidence_and_keep_all_lead_attacks():
    d={}
    for b in range(12):
        for j in (0,4,8,12):
            add(d,b,j,"guitar",.9 if b<4 or b>=8 else .3)
            add(d,b,j,"bass",.9 if 4<=b<8 else .3)
    out,lead,kinds,r=select(d,slots())
    assert [p["role"] for p in r["spans"]]==["guitar","bass","guitar"]
    assert r["phrase_switches"]==2 and len(out)==48
    assert all(v[0][2]==lead[b] for (b,j),v in out.items())

def test_hysteresis_prevents_near_tie_switches():
    d={}
    for b in range(12):
        for j in (0,4,8,12):
            add(d,b,j,"guitar",.81 if b<4 or b>=8 else .78)
            add(d,b,j,"bass",.79 if b<4 or b>=8 else .80)
    _,_,_,r=select(d,slots())
    assert r["phrase_switches"]==0

def test_silent_lead_bar_fallback_and_no_fake_notes():
    d={}
    for b in (0,1,3):
        for j in (0,4,8,12):add(d,b,j,"keys")
    add(d,2,0,"bass",.4)
    out,lead,_,r=select(d,slots(8))
    assert lead[2]=="bass" and r["fallbacks"]==[{"bar":3,"from":"keys","to":"bass"}]
    assert set(out)<=set(d) and all(i<4 for i,j in out)

def test_support_clearance_and_cap():
    d={}
    for b in range(4):
        for j in (0,8):add(d,b,j,"guitar",1.)
        for j in (1,2,4,6,10,12,14):add(d,b,j,"bass",.68)
    a,_,_,ra=select(d,slots(4),support=0)
    b,_,k,rb=select(d,slots(4),support=100)
    assert rb["support_slots"]==8 and ra.get("support_slots",0)==0
    assert set(a)<set(b)<=set(d)
    assert all(j!=1 for (i,j),kind in k.items() if kind=="support")

def test_section_boundaries_break_windows():
    d={}
    for b in range(8):
        for j in (0,4,8,12):add(d,b,j,"keys" if b<3 else "bass")
    _,_,_,r=select(d,slots(8),[(0.,6.),(6.,16.)])
    assert [(x["first_bar"],x["last_bar"],x["role"]) for x in r["spans"]]==[(1,3,"keys"),(4,7,"bass"),(8,8,"bass")]

def test_duplicate_channels_do_not_influence_lead():
    d={}
    for b in range(4):
        for j in (0,4,8,12):
            add(d,b,j,"bass",.9)
            add(d,b,j,"guitar",.7)
    _,_,_,r=select(d,slots(4))
    for b in range(4):
        for j in (0,4,8,12):
            for k in range(20):add(d,b,j,"guitar",.7,str(k))
    _,_,_,r2=select(d,slots(4))
    assert r==r2 and r["spans"][0]["role"]=="bass"

def test_single_family_passthrough_and_silence():
    d={(0,0):[(.9,"g","guitar",None)],(2,8):[(.9,"g","guitar",None)]}
    assert select(d,slots(8))[0]==d
    assert not select({},slots(8))[0]

def test_profile_schema_and_matched_controls():
    for letter,base in zip("WXY","LVL"):
        x=next(k for k in BUILTIN_PROFILES if k.startswith("MIDI Test - "+letter+" - "))
        y=next(k for k in BUILTIN_PROFILES if k.startswith("MIDI Test - "+base+" - "))
        assert BUILTIN_PROFILES[x]==BUILTIN_PROFILES[y]
        recipe=PROFILE_INFO[x]["midi_routing_recipe"]
        spec=MidiTrackRouting(sha256="a"*64,selected_ids=["t0:ch0"],role_weights=recipe["role_weights"],blend_mode=recipe["blend_mode"],handoff_support=recipe["handoff_support"])
        ov=SongOverrides(song_id="synthetic",midi_routing=spec)
        assert SongOverrides.model_validate_json(ov.model_dump_json()).midi_routing==spec
        assert spec.blend_mode=="adaptive_handoff"
    assert MidiTrackRouting(sha256="b"*64,selected_ids=["t0:ch0"]).blend_mode=="simultaneous"
