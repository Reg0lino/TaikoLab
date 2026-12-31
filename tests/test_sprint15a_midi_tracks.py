from types import SimpleNamespace as NS

from taikolab.ingest.midi_tracks import inventory, classify_track


def msg(kind, ch=0, velocity=90, program=0):
    return NS(type=kind, channel=ch, velocity=velocity, program=program)


class Track(list):
    def __init__(self, name, *messages):
        super().__init__(messages)
        self.name = name


def test_scan_preserves_tracks_and_channels():
    mid = NS(type=1, ticks_per_beat=480, tracks=[
        Track("Tempo"),
        Track("Rhythm Guitar", msg("program_change", program=29), msg("note_on"), msg("note_on", velocity=0)),
        Track("Bass", msg("program_change", program=33), msg("note_on"), msg("note_on", ch=9)),
        Track("Lead Guitar", msg("note_on")),
        Track("Vocals", msg("note_on")),
        Track("", msg("note_on")),
    ])
    data = inventory(mid, "fixture")
    assert [r["id"] for r in data["tracks"]] == ["t1:ch0","t2:ch0","t2:ch9","t3:ch0","t4:ch0","t5:ch0"]
    assert [r["role"] for r in data["tracks"]] == ["guitar","bass","drums","guitar","vocals","other"]
    assert data["note_count"] == 6
    assert data["track_count"] == 6
    assert classify_track("", 0, [33]) == "bass"
    assert classify_track("", 0, [0]) == "other"


def test_format_two_warning():
    assert inventory(NS(type=2,ticks_per_beat=480,tracks=[]),"fixture")["warnings"]


def test_real_midi_roundtrip(tmp_path):
    import mido
    from taikolab.ingest.midi_tracks import scan_midi
    mid = mido.MidiFile()
    for name, ch, program in [("Bass",1,33),("Lead Guitar",2,27),("Drums",9,0)]:
        track = mido.MidiTrack()
        mid.tracks.append(track)
        track.append(mido.MetaMessage("track_name",name=name))
        track.append(mido.Message("program_change",channel=ch,program=program))
        track.append(mido.Message("note_on",channel=ch,note=60,velocity=80))
        track.append(mido.Message("note_off",channel=ch,note=60,time=480))
    path = tmp_path / "synthetic.mid"
    mid.save(path)
    result = scan_midi(path)
    assert [r["role"] for r in result["tracks"]] == ["bass","guitar","drums"]
    assert result["note_count"] == 3 and len(result["sha256"]) == 64
