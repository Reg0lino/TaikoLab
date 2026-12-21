from types import SimpleNamespace as NS
from taikolab.arranger.phrase_placement import prioritize_phrases, _cadence_weights


def case(**overrides):
    slot = NS(numerator=4,denominator=4,grid_size=32,bpm=120,start_sec=0.,end_sec=2.)
    plan = NS(groove_triple_style="evidence_phrases", difficulty="oni", free_timing=False,
              is_blast_zone=False, low_energy_guitar=False, source_section=None,
              groove_phrase_cadence="escalate_4bar", follow_mode="drums",
              groove_double_density=1., groove_triple_density=1., groove_quad_density=1.,
              groove_stream_density=1., groove_triple_complexity=.8, groove_triple_max_bpm=235)
    vars(plan).update(overrides)
    def hit(source, priority, note_type):
        return NS(source=source,priority=priority,note_type=note_type)
    pool = {0:hit("drum:kick",.95,1), 3:hit("drum:hihat",.21,2),
            11:hit("drum:ride",.22,2), 16:hit("drum:snare",.95,2),
            18:hit("drum:hihat",.20,2), 20:hit("drum:tom",.9,1)}
    baseline = {j:c for j,c in pool.items() if j!=18}
    return baseline, pool, slot, plan


def run(case, **kwargs):
    a,b,s,p = case
    return prioritize_phrases([a],[b],[s],[p],**kwargs)[0]


def test_restores_complete_source_backed_triple_without_raising_density():
    fixture = case()
    a,b,s,p = fixture
    out = run(fixture)
    assert set(out) == {0,11,16,18,20}
    assert len(out)==len(a)
    assert all(out[j] is b[j] for j in out)
    assert 3 in a and 18 not in a


def test_zero_density_and_legacy_styles_are_noops():
    for settings in ({"groove_triple_density":0.}, {"groove_triple_style":"hybrid"},
                     {"groove_triple_style":"source_patterns"}, {"difficulty":"normal"}):
        fixture = case(**settings)
        assert run(fixture) == fixture[0]


def test_protected_fill_free_timing_and_blast():
    fixture = case()
    assert run(fixture, protected_bars={0}) == fixture[0]
    for settings in ({"free_timing":True}, {"is_blast_zone":True}, {"low_energy_guitar":True}):
        fixture = case(**settings)
        assert run(fixture) == fixture[0]


def test_never_drops_strong_anchors_or_complete_groups():
    fixture = case()
    baseline,pool,slot,plan = fixture
    baseline[3].source = "drum:kick"
    baseline[11].note_type = 4
    assert run(fixture) == baseline
    fixture = case()
    a,b,s,p = fixture
    # Turn donor locations into an already completed burst.
    for j in (5,7,9):
        a[j] = b[j] = NS(source="drum:hihat",priority=.2,note_type=2)
    assert run(fixture) == a


def test_cadence_prioritizes_real_groups_late_in_phrase():
    cases = [case(groove_triple_density=.25) for _ in range(4)]
    a,b,s,p = map(list,zip(*cases))
    out = prioritize_phrases(a,b,s,p)
    assert [i for i,bar in enumerate(out) if 18 in bar] == [3]


def test_cadence_restarts_on_section_boundary():
    cases = [case() for _ in range(6)]
    a,b,s,p = map(list,zip(*cases))
    section1,section2 = object(),object()
    for i,plan in enumerate(p):
        plan.source_section = section1 if i<2 else section2
    w = _cadence_weights(p,s)
    assert w[2] == 0.0 and w[3] == .35 and w[5] == 1.


def test_quads_and_streams_independent():
    a,b,s,p = case(groove_stream_density=0.0)
    a[22] = b[22] = NS(source="drum:kick",priority=.9,note_type=1)
    assert 18 in run((a,b,s,p))
    a[24] = b[24] = NS(source="drum:kick",priority=.9,note_type=1)
    assert 18 not in run((a,b,s,p))
    p.groove_stream_density = 1.
    p.groove_quad_density = 0.
    assert 18 in run((a,b,s,p))


def test_weak_missing_sources_cannot_displace_stronger_hits():
    a,b,s,p = case()
    a[3].priority = .8
    a[11].priority = .85
    assert run((a,b,s,p)) == a


def test_unknown_source_does_not_promote_group():
    a,b,s,p = case()
    b[18].source = "unknown"
    assert run((a,b,s,p)) == a


def test_compound_meter_beats_are_protected():
    from taikolab.arranger.phrase_placement import _beat
    s = NS(numerator=9,denominator=8,grid_size=36)
    assert [i for i in range(s.grid_size) if _beat(i,s)] == [0,12,24]


def test_schema_roundtrip():
    from taikolab.schemas import SongOverrides
    ov = SongOverrides(song_id="test",groove_triple_style="evidence_phrases",
                       groove_stream_density_by_course={"oni":.75})
    saved = SongOverrides.model_validate_json(ov.model_dump_json())
    assert saved.groove_triple_style=="evidence_phrases"
    assert saved.groove_stream_density_by_course["oni"]==.75
