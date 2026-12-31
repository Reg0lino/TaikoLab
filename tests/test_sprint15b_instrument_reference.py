from types import SimpleNamespace as NS
from taikolab.ingest.instrument_reference import build_references, piecewise_warp, source_clock

class Track(list):
    def __init__(self,name,*messages):
        super().__init__(messages); self.name=name

def note(kind, time, pitch, ch=0, velocity=90):
    return NS(type=kind,time=time,note=pitch,channel=ch,velocity=velocity)

def fixture():
    mid=NS(type=1,ticks_per_beat=480,tracks=[
        Track("Bass", note("note_on",0,40),note("note_off",480,40)),
        Track("Vocals", note("note_on",0,60),note("note_off",960,60)),
        Track("Lead Guitar",note("note_on",0,64),note("note_on",0,67),note("note_off",240,64),note("note_off",240,67)),
        Track("Keys",note("note_on",480,70)), # missing note-off: no synthetic duration
    ])
    side={"midi_sha256":"test","ticks_per_quarter":480,
          "score_knots_sec":[0,0.5,1.5],"audio_knots_sec":[0.1,0.7,1.9],
          "source_tempos":[{"tick":0,"elapsed_microseconds":"0","microseconds_per_quarter":500000},
                           {"tick":480,"elapsed_microseconds":"500000","microseconds_per_quarter":1000000}]}
    return mid,side

def test_projection_and_duration():
    mid,side=fixture()
    data=build_references(mid,side,"test",2.0)
    rows=data["tracks"]
    assert [r["role"] for r in rows]==["bass","vocals","guitar","keys"]
    assert rows[0]["events"][0]["duration_sec"]==0.6
    assert rows[1]["events"][0]["duration_sec"]==1.8
    assert rows[2]["events"][0]["chord_size"]==2
    assert rows[2]["events"][0]["duration_sec"]==0.6
    assert rows[3]["events"][0]["duration_sec"]==0.0

def test_wrong_hash_rejected():
    mid,side=fixture()
    try: build_references(mid,side,"other",2)
    except ValueError: pass
    else: raise AssertionError("Wrong source hash accepted")

def test_monotonic_map():
    try: piecewise_warp([0,1,1],[0,1,2])
    except ValueError: pass
    else: raise AssertionError("Bad map accepted")
