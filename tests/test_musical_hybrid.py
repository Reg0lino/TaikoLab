from copy import deepcopy
from types import SimpleNamespace as NS
from taikolab.arranger.musical_hybrid import apply_musical_hybrid, _patterns
from taikolab.arranger.hihat_policy import allowed_hat_indices

class Measure(NS):
    def model_copy(self,deep=False):
        return deepcopy(self)

def fixture(difficulty="hard", **kw):
    notes=[0]*16
    notes[0],notes[4],notes[8],notes[12]=1,2,1,2
    m=Measure(notes=notes,numerator=4,denominator=4,free_timing=False,bpm=120,start_sec=0.,end_sec=2.)
    p=NS(groove_triple_style="musical_hybrid",difficulty=difficulty,free_timing=False,is_blast_zone=False,
         low_energy_guitar=False,density_scale=1.,groove_triple_max_bpm=235,
         min_gap_ms=55,max_nps=10.,groove_double_density=0.,groove_triple_density=1.,
         groove_quad_density=0.,groove_stream_density=0.,groove_triple_complexity=.8,
         groove_triple_max_hits=6,source_section=None,groove_phrase_cadence="escalate_4bar",follow_mode="drums")
    vars(p).update(kw)
    c={(0,j):NS(source="drum:kick" if n==1 else "drum:snare",note_type=n,priority=.9)
       for j,n in enumerate(notes) if n}
    return m,p,c

def run(f,**kw):
    m,p,c=f
    return apply_musical_hybrid([m],[p],c,**kw)[0]

def groups(notes):
    out=[]; run=[]
    for n in notes+[0]:
        if n: run.append(n)
        elif run: out.append(run);run=[]
    return out

def test_hard_creative_style_actually_adds_same_color_triple():
    f=fixture(); m,p,c=f
    out=run(f)
    assert sum(bool(n) for n in out.notes)==6
    assert any(len(g)==3 and len(set(g))==1 for g in groups(out.notes))
    assert all(out.notes[j]==m.notes[j] for j in range(0,16,4))
    assert sum(bool(n) for n in m.notes)==4

def test_hard_doubles_slider_generates_double():
    f=fixture(groove_triple_density=0.,groove_double_density=1.)
    assert any(len(g)==2 for g in groups(run(f).notes))

def test_hard_never_generates_new_stream_with_only_stream_slider():
    f=fixture(groove_triple_density=0.,groove_stream_density=1.)
    assert run(f).notes==f[0].notes

def stream_fixture(diff):
    m,p,c=fixture(diff,groove_triple_density=0.,groove_stream_density=1.)
    m.notes[2]=1
    c[0,2]=NS(source="drum:kick",note_type=1,priority=.9)
    # A real source-supported stream around the first two beats; third beat
    # remains a separate onset.
    return m,p,c

def test_oni_and_ura_have_distinct_stream_lengths():
    oni=stream_fixture("oni")
    ura=stream_fixture("ura")
    # Extra actual source evidence on the last subdivision makes an
    # eight-note Ura motif preferable; Oni cannot create that length.
    ura[2][0,7]=NS(source="drum:snare",note_type=2,priority=.9)
    # Beat at slot 8 must be isolated from the proposed 8-note stream.
    for f in (oni,ura):
        f[0].notes[8]=0
        f[2].pop((0,8))
    o,u=run(oni),run(ura)
    assert max(map(len,groups(o.notes)))==6
    assert max(map(len,groups(u.notes)))==8

def test_no_changes_when_slider_zero_or_density_full():
    for f in (fixture(groove_triple_density=0.),fixture(max_nps=2.),
              fixture(density_scale=.8),fixture(groove_triple_style="hybrid")):
        assert run(f).notes==f[0].notes

def test_protected_timing_roll_and_non4_4():
    f=fixture()
    assert run(f,protected_bars={0}).notes==f[0].notes
    f[0].notes[1]=5;f[0].notes[3]=8
    assert run(f).notes==f[0].notes
    f=fixture();f[0].numerator=7
    assert run(f).notes==f[0].notes

def test_offbeat_and_fast_pattern_guards():
    assert set(_patterns(3,1.,True,False,False))=={"DDD","KKK"}
    assert set(_patterns(6,1.,False,True,False))=={"DDDDDD","KKKKKK"}
    assert "DKDKDK" not in set(_patterns(6,1.,False,False,True))

def test_no_generation_from_hat_only_bar():
    f=fixture()
    for c in f[2].values():c.source="drum:hihat"
    assert run(f).notes==f[0].notes

def test_preserves_rest_on_quarter_beat():
    f=fixture("oni",groove_triple_density=0.,groove_stream_density=1.)
    f[0].notes[4]=0; f[2].pop((0,4))
    assert run(f).notes[4]==0

def test_musical_modes_profile_roundtrip():
    from taikolab.schemas import SongOverrides
    ov=SongOverrides(song_id="test",hihat_mode="adaptive",groove_triple_style="musical_hybrid")
    other=SongOverrides.model_validate_json(ov.model_dump_json())
    assert other.hihat_mode=="adaptive" and other.groove_triple_style=="musical_hybrid"
    assert SongOverrides(song_id="old").hihat_mode=="legacy"

def test_hihat_adaptive_preserves_solo_but_reduces_busy_groove():
    slots=[NS(numerator=4,denominator=4,grid_size=16)]
    hats=[NS(time_sec=j,drum_class="hihat",velocity=.6,pitch=42) for j in range(16)]
    def locate(t,s):return 0,int(t)
    assert allowed_hat_indices(hats,slots,locate,"adaptive")==set(range(16))
    hits=hats+[NS(time_sec=j,drum_class="kick",velocity=.8,pitch=36) for j in (0,8)]
    assert allowed_hat_indices(hits,slots,locate,"adaptive")=={2,6,10,14}
    assert allowed_hat_indices(hits,slots,locate,"ignore")==set()
    assert allowed_hat_indices(hits,slots,locate,"legacy") is None
    assert allowed_hat_indices(hits,slots,locate,"full") is None

def test_hihat_open_accent_preferred_and_independent():
    slots=[NS(numerator=4,denominator=4,grid_size=16)]
    hits=[NS(time_sec=j,drum_class="hihat",velocity=.9,pitch=42) for j in (0,2,4)]
    hits += [NS(time_sec=3,drum_class="hihat",velocity=.5,pitch=46)]
    hits += [NS(time_sec=j,drum_class="snare",velocity=.8,pitch=38) for j in (4,12)]
    def locate(t,s):return 0,int(t)
    assert allowed_hat_indices(hits,slots,locate,"adaptive")=={3}
    assert allowed_hat_indices(hits,slots,locate,"accents")=={2,3}


def test_chart_dna_confirms_generated_triples_and_no_hard_streams():
    from taikolab.exporters.chart_dna import analyze_chart_dna
    f=fixture()
    before=analyze_chart_dna(NS(difficulty="hard",measures=[f[0]]))
    after=analyze_chart_dna(NS(difficulty="hard",measures=[run(f)]))
    assert before["groups"].get("triple",0)==0
    assert after["groups"].get("triple",0)==1
    assert after["groups"].get("stream",0)==0
    assert after["groups"].get("mini_stream",0)==0
    assert after["total_hits"]==before["total_hits"]+2


def test_32_slot_subdivision_cannot_create_accidental_hard_stream():
    m,p,c=fixture()
    m.notes=[n for v in m.notes for n in (v,0)]
    # Existing extra subdivisions surround all possible quarter anchors.
    for j in (1,9,17,25):
        m.notes[j]=2
    c={(0,j*2):v for (_,j),v in c.items()}
    out=run((m,p,c))
    assert out.notes==m.notes
