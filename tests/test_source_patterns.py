from copy import deepcopy
from types import SimpleNamespace as NS

from taikolab.arranger.source_patterns import apply_source_patterns, choose_pattern, pattern_pool


class Measure(NS):
    def model_copy(self, deep=False):
        return deepcopy(self)


def fixture(indices, **settings):
    notes = [0] * 16
    for j in indices:
        notes[j] = 2
    measure = Measure(notes=notes, free_timing=False, numerator=4,
                      denominator=4, bpm=120, start_sec=0, end_sec=2)
    plan = NS(groove_triple_style="source_patterns", difficulty="oni",
              groove_double_density=1., groove_triple_density=1.,
              groove_quad_density=1., groove_stream_density=1.,
              groove_triple_complexity=.9, groove_don_kat_balance=.0,
              groove_triple_max_bpm=235, free_timing=False,
              is_blast_zone=False, low_energy_guitar=False)
    vars(plan).update(settings)
    candidates = {(0,j): NS(source="drum:hihat", note_type=2) for j in indices}
    return measure, plan, candidates


def apply(m,p,c,**kw):
    return apply_source_patterns([m],[p],c,**kw)[0]


def test_quad_and_stream_have_independent_preferences():
    m,p,c = fixture(range(1,5), groove_stream_density=0)
    out = apply(m,p,c)
    assert out.notes != m.notes
    assert [i for i,n in enumerate(out.notes) if n] == [1,2,3,4]
    p.groove_quad_density = 0
    assert apply(m,p,c).notes == m.notes
    m,p,c = fixture(range(1,7), groove_quad_density=0)
    assert apply(m,p,c).notes != m.notes
    p.groove_stream_density = 0
    assert apply(m,p,c).notes == m.notes


def test_anchors_and_big_notes_preserved():
    m,p,c = fixture(range(1,9))
    for j,source in [(2,"drum:kick"),(3,"drum:snare"),(5,"drum:tom"),(6,"drum:crash")]:
        c[0,j].source = source
    m.notes[7] = 4
    out = apply(m,p,c)
    for j in (1,2,3,4,5,6,7,8):
        assert out.notes[j] == m.notes[j]


def test_no_mutation_and_protected_bars():
    m,p,c = fixture(range(1,7))
    before = m.notes.copy()
    out = apply(m,p,c)
    assert m.notes == before
    assert out.notes != before
    assert apply(m,p,c,protected_bars={0}).notes == before
    p.groove_triple_style = "hybrid"
    assert apply(m,p,c).notes == before
    p.groove_triple_style = "source_patterns"
    p.free_timing = True
    assert apply(m,p,c).notes == before


def test_roll_spanning_bars_is_protected():
    m,p,c = fixture(range(1,7))
    first = deepcopy(m)
    first.notes = [0]*15 + [5]
    m.notes[-1] = 8
    out = apply_source_patterns([first,m],[p,p],{(1,j):v for (_,j),v in c.items()})
    assert out[1].notes == m.notes


def test_fast_switch_limit_and_complexity():
    orig = "KKKKKK"
    assert choose_pattern(orig,[True,False,False,False,False,False],1.,0.,[.06]*5) == orig
    assert set(pattern_pool(3,0.)) == {"DDD","KKK"}
    assert "DKD" not in pattern_pool(3,.5)
    assert "DKD" in pattern_pool(3,.9)


def test_unknown_and_mismatched_note_identity_is_fixed():
    m,p,c = fixture(range(1,7))
    c[0,2].source = "unknown"
    c[0,3].note_type = 1
    out = apply(m,p,c)
    assert out.notes[2:4] == m.notes[2:4]


def test_ura_opt_in_and_source_policy_inheritance():
    from taikolab.schemas import SongOverrides
    base = {"song_id":"test", "difficulty_overrides":{"oni":{
        "follow_mode":"drums", "source_policy":"strict", "star_rating":7}},
        "sections":[{"start_sec":0,"end_sec":5,"label":"intro",
                     "difficulty_rules":{"oni":{"follow_mode":"drums","source_policy":"strict"}}}]}
    legacy = SongOverrides.model_validate(base)
    assert not legacy.include_ura
    assert "ura" not in legacy.difficulty_overrides
    opt = SongOverrides.model_validate(dict(base, include_ura=True))
    ura = opt.difficulty_overrides["ura"]
    assert ura.follow_mode == "drums" and ura.source_policy == "strict"
    assert ura.star_rating is None
    assert opt.sections[0].difficulty_rules["ura"].source_policy == "strict"
    ura.follow_mode = "guitar"
    assert opt.difficulty_overrides["oni"].follow_mode == "drums"
    assert SongOverrides.model_validate_json(opt.model_dump_json()).include_ura


def test_stream_density_validation():
    from taikolab.schemas import ChartControlSettings
    from pydantic import ValidationError
    assert ChartControlSettings().groove_stream_density_by_course == {}
    assert ChartControlSettings(groove_stream_density_by_course={"ura":.7}).groove_stream_density_by_course["ura"] == .7
    try:
        ChartControlSettings(groove_stream_density_by_course={"ura":1.1})
    except ValidationError:
        pass
    else:
        raise AssertionError("Out of range stream density was accepted")


def test_ura_export_is_an_independent_edit_course():
    from taikolab.schemas import TaikoChart, ChartDifficulty, ChartMeasure
    from taikolab.exporters.tja_writer import render_tja_text
    measure = ChartMeasure(measure_idx=0,start_sec=0,end_sec=2,bpm=120,notes=[1,2,1,2])
    chart = TaikoChart(title="Test",wave_filename="test.wav",base_bpm=120,
                       courses=[ChartDifficulty(difficulty="oni",measures=[measure]),
                                ChartDifficulty(difficulty="ura",measures=[measure])])
    tja = render_tja_text(chart)
    assert "COURSE:Oni" in tja and "COURSE:Edit" in tja
    assert tja.count("#START") == 2
