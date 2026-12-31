from types import SimpleNamespace as NS
from taikolab.ingest.midi_tracks import classify_track
from taikolab.schemas import SongOverrides, MidiTrackRouting
from taikolab.arranger.section_routing import routing_zones
import pytest

@pytest.mark.parametrize("label,channel,programs,role",[
    ("Artist | Gibson Les Paul | Lead Guitar",1,[],"guitar"),
    ("Artist | Spector Euro 4XL | Bass",2,[],"bass"),
    ("Artist | Talk Box",3,[],"guitar"),
    ("Synths 1",4,[],"keys"),
    ("Bassoon",1,[70],"other"),
    ("Backing Vox",1,[],"vocals"),
    ("Shaker",9,[],"percussion"),
    ("Bass drum",9,[],"drums"),
    ("unnamed",0,[25],"guitar"),
    ("unnamed",0,[0],"other"),
])
def test_family_labels(label,channel,programs,role):
    assert classify_track(label,channel,programs)==role

def test_section_routing_scopes():
    spec=MidiTrackRouting(sha256="a"*64,selected_ids=["t1:ch0"],role_weights={"guitar":100,"drums":0})
    ov=SongOverrides(song_id="synthetic",sections=[{"start_sec":2,"end_sec":4,"difficulty_rules":{"oni":{"midi_routing_mode":"tracks","midi_routing":spec}}}])
    slots=[NS(start_sec=i,end_sec=i+1,measure_idx=i) for i in range(6)]
    zones=routing_zones(ov,slots,"oni")
    assert zones==[(None,{0,1,4,5}),(spec,{2,3})]
    assert routing_zones(ov,slots,"normal")==[(None,set(range(6)))]
    assert SongOverrides.model_validate_json(ov.model_dump_json()).sections[0].difficulty_rules["oni"].midi_routing==spec

def test_legacy_override_of_global_route():
    spec=MidiTrackRouting(sha256="b"*64,selected_ids=["t3:ch1"])
    ov=SongOverrides(song_id="synthetic",midi_routing=spec,sections=[{"start_sec":1,"end_sec":2,"midi_routing_mode":"legacy"}])
    slots=[NS(start_sec=i,end_sec=i+1,measure_idx=i) for i in range(3)]
    assert routing_zones(ov,slots,"easy")==[(spec,{0,2}),(None,{1})]
