from copy import deepcopy
from dataclasses import dataclass, replace
from types import SimpleNamespace as NS

from taikolab.arranger.groove_aware import detect, apply_groove_aware
from taikolab.arranger.groove_fallback import apply_groove_with_fallback
from taikolab.arranger.groove_triples import apply_groove_triples


@dataclass
class Measure:
    start_sec: float
    end_sec: float
    bpm: float
    notes: list
    numerator: int = 4
    denominator: int = 4
    free_timing: bool = False

    def model_copy(self, update=None, deep=False):
        obj = deepcopy(self) if deep else self
        return replace(obj, **(update or {}))


def fixture(regions=(("Verse", 120, (0,4,8,12)),), style="groove_expanded"):
    measures, plans, candidates, spans, hits, markers = [], [], {}, [], [], []
    t = 0.
    for label, bpm, pattern in regions:
        markers.append(dict(label=label,time_sec=t))
        section = object()
        for _ in range(8):
            i=len(measures); dur=240/bpm; notes=[0]*16
            for j in pattern:
                drum="snare" if j in (4,12) else "kick"
                n=2 if drum=="snare" else 1
                notes[j]=n
                hits.append(dict(time_sec=t+dur*j/16,source="tab",drum_class=drum))
                candidates[i,j]=NS(source="drum:"+drum,note_type=n,priority=.9)
            measures.append(Measure(t,t+dur,bpm,notes))
            plans.append(NS(groove_triple_style=style,difficulty="oni",follow_mode="drums",
                free_timing=False,is_blast_zone=False,low_energy_guitar=False,density_scale=1.,
                groove_double_density=0.,groove_triple_density=.5,groove_quad_density=0.,
                groove_stream_density=0.,groove_triple_complexity=.2,groove_phrase_cadence="classic_4bar",
                groove_triple_max_bpm=235.,groove_triple_max_hits=8,min_gap_ms=55.,
                max_nps=12.,ride_cymbal_mode="ignore",source_section=section,
                max_groove_triples=None,groove_triple_ramp=.5,groove_syncopation_variety=.2,
                groove_don_kat_balance=.35,snare_upbeat_triple_chance=.15))
            spans.append(dict(start_sec=t,end_sec=t+dur,numerator=4,denominator=4,solver_bar_index=i))
            t+=dur
    data=dict(midi_measure_spans=spans,drum_hits=hits,gp_hints=dict(sections=markers))
    return NS(model_dump=lambda **_:data),measures,plans,candidates,data


def run(a,m,p,c,**kwargs):
    return apply_groove_with_fallback(a,m,p,c,kwargs.pop("overrides",None),
                                      strict_at=kwargs.pop("strict_at",lambda *args:False),**kwargs)

def test_unrecognized_uses_original_phrases_and_pockets():
    for style in ("groove_aware","groove_expanded"):
        for family in ("double","triple"):
            _assert_unrecognized_matches_hybrid(style,family)


def _assert_unrecognized_matches_hybrid(style,family):
    a,m,p,c,data=fixture(style=style)
    for plan in p:
        plan.groove_double_density=float(family=="double")
        plan.groove_triple_density=float(family=="triple")
    diag={}
    assert detect(data,diag)==[]
    assert diag["feature_rejections"]=={"below_155_bpm":8}
    old=deepcopy(m)
    out,stats=run(a,m,p,c)
    expected=apply_groove_triples(m,c,[NS(**dict(vars(x),groove_triple_style="hybrid")) for x in p],"oni")
    assert out==expected and out!=m
    assert stats["status"]=="no_confirmed_runs"
    assert stats["fallback_changed"]>0
    assert stats["fallback_engine"]=="phrases_and_pockets"
    assert m==old
    assert all(x.groove_triple_style==style for x in p)
    assert all(replace(x,notes=[])==replace(y,notes=[]) for x,y in zip(m,out))
    assert stats["fallback_added"]>=0


def test_recognized_run_owns_intentional_rests_mixed_song():
    a,m,p,c,_=fixture((("Chorus",200,(0,2,4,6,8,10,12,14)),("Verse",120,(0,4,8,12))))
    native,st=apply_groove_aware(a,m,p,c,None,strict_at=lambda *args:False)
    out,stats=run(a,m,p,c)
    assert st["changed"]>0
    assert out[:8]==native[:8]
    assert any(m[i]==out[i] for i in range(8))
    assert stats["fallback_eligible"]==8
    assert stats["fallback_changed"]>0
    assert out[8:]!=m[8:]


def test_warped_rebuild_fallback_keeps_locked_geometry():
    a,m,p,c,_=fixture()
    m=[replace(x,start_sec=x.start_sec+.023,end_sec=x.end_sec+.023) for x in m]
    out,st=run(a,m,p,c,warped=True)
    assert st["status"]=="warped_grid" and st["fallback_changed"]>0
    assert all(replace(x,notes=[])==replace(y,notes=[]) for x,y in zip(m,out))


def test_protected_strict_roll_and_section_boundary_not_rephrased():
    a,m,p,c,_=fixture()
    m[2].notes[1]=5
    m[3].notes[1]=8
    ov=NS(sections=[NS(start_sec=m[4].start_sec+.1,end_sec=m[4].end_sec)],hihat_mode="adaptive")
    out,st=run(a,m,p,c,protected_bars={0},overrides=ov,
               strict_at=lambda t,*_:m[1].start_sec<=t<m[1].end_sec)
    assert out[:5]==m[:5]
    assert st["fallback_skipped"]["strict_source"]==1


def test_no_fallback_when_zero_budget_or_unsafe_grid():
    a,m,p,c,_=fixture()
    for plan in p: plan.groove_triple_density=0
    assert run(a,m,p,c)[0]==m
    for plan in p: plan.groove_triple_density=1
    for x in m:x.numerator=6;x.denominator=8
    assert run(a,m,p,c)[0]==m


def test_do_not_reapply_other_style_or_bypass_strict():
    a,m,p,c,_=fixture()
    p[0].groove_triple_style="musical_hybrid"
    assert run(a,m,p,c,strict_at=lambda *args:True)[0]==m
    out,st=run(a,m,p,c)
    assert out[0]==m[0]
    assert st["fallback_changed"]>0


def test_manual_tom_and_section_boundaries_are_protected():
    a,m,p,c,_=fixture()
    c[1,0].source="drum:tom"
    ov=NS(sections=[NS(start_sec=m[4].start_sec,end_sec=m[-1].end_sec)],
          note_edits={"oni:2:p0/1":1,"hard:5:p0/1":1},hihat_mode="adaptive")
    seen={}
    def spy(ms,dc,plans,diff,*,protected_bars,break_before):
        seen.update(protected=protected_bars,breaks=break_before)
        # Even a broken engine cannot overwrite a protected bar.
        return [replace(x,notes=[2]*len(x.notes)) for x in ms]
    out,st=run(a,m,p,c,overrides=ov,difficulty="oni",engine=spy)
    assert {1,2}<=seen["protected"] and 5 not in seen["protected"]
    assert 4 in seen["breaks"]
    assert out[1:3]==m[1:3]
    assert st["fallback_changed"]>0
