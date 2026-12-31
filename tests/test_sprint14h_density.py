"""Focused synthetic regressions for phrase-aware density. No media required."""
from types import SimpleNamespace as NS
from taikolab.arranger.dense_enrichment import apply,_chain_safe
from taikolab.schemas import ChartMeasure

def setup(meter=(3,4),style="dense_meter",stream=1.,triple=0.,strict=False,manual=False,
          scale=2.1,bars=1,bpm=120,course="oni",section_overlay=False,fill_bar=None):
    n,d=meter
    dur=60/bpm*n*4/d
    length=max(6,n*16//d)
    if fill_bar is not None:length=24
    section=NS(groove_triple_style="compound_overlay",difficulty_rules={},start_sec=0,end_sec=dur*bars) if section_overlay else None
    measures=[];plans=[];fused={};originals=[]
    for i in range(bars):
        notes=[0]*length
        base=(0,length//3,2*length//3) if bars==1 else tuple(range(0,length,max(1,length//6)))
        for k,j in enumerate(base):notes[j]=1 if k%2==0 else 2
        if i==fill_bar:
            for j in (12,14,16,18):notes[j]=2
        m=ChartMeasure(measure_idx=i,start_sec=i*dur,end_sec=(i+1)*dur,bpm=bpm,numerator=n,denominator=d,notes=notes)
        p=NS(groove_triple_style=style,groove_triple_density=triple,groove_quad_density=0.,
             groove_stream_density=stream,groove_double_density=0.,groove_triple_complexity=1.,
             density_scale=1.,max_nps=24.,min_gap_ms=35.,source_section=section,
             groove_phrase_cadence="classic_4bar",free_timing=False,low_energy_guitar=False,gp_tremolo=False,is_blast_zone=False)
        for j,c in enumerate(notes):
            if c:fused[(i,j)]=NS(note_type=c,time_sec=m.start_sec+j*dur/length,
                source="drum:tom" if i==fill_bar and j in (12,14,16,18) else "drum:kick")
        measures.append(m);plans.append(p);originals.append(notes)
    ov=NS(difficulty_overrides={course:NS(density_scale=scale)},sections=[section] if section else [],
          note_edits={f"{course}:0:p0/1":1} if manual else {})
    r=apply(measures,[NS(midi_triplet_evidence=i==fill_bar) for i in range(bars)],plans,fused,
        ov,course,course,set(),{},strict_at=lambda *_:strict,allowed_at=lambda *_:True,source_of=lambda _: "drums")
    return measures,originals,r

def test_native_and_overlay_preserve_geometry_and_original_hits():
    for meter in ((3,4),(6,8),(4,4),(5,4),(7,8)):
        for style in ("dense_meter","compound_overlay"):
            mm,old,r=setup(meter,style,section_overlay=style=="compound_overlay")
            m=mm[0];old=old[0]
            assert r["added"]>0,(meter,style,r)
            assert (m.numerator,m.denominator)==meter and m.bpm==120
            assert m.start_sec==0 and m.end_sec==2*meter[0]/meter[1]
            assert all(m.notes[j*len(m.notes)//len(old)]==c for j,c in enumerate(old) if c)
            times=[j*m.end_sec/len(m.notes) for j,c in enumerate(m.notes) if c]
            assert all(b-a>=.035-1e-7 for a,b in zip(times,times[1:]))
            assert len(times)<=int(24*m.end_sec)

def test_no_change_in_strict_manual_or_ordinary_profile():
    for kwargs in ({"strict":True},{"manual":True},{"style":"hybrid","scale":1.2},{"stream":0.}):
        mm,old,r=setup(**kwargs)
        assert list(mm[0].notes)==old[0] and r["added"]==0

def test_native_triples_and_automatic_high_density():
    mm,old,r=setup(stream=0.,triple=1.)
    assert 0<r["added"]<=2*sum(bool(n) for n in old[0])
    mm,old,r=setup(style="hybrid",scale=2.1)
    assert r["added"]>0

def test_fast_repeated_groove_has_plain_responses_and_bounded_growth():
    for course in ("hard","oni","ura"):
        mm,old,r=setup((4,4),bars=12,bpm=193,course=course)
        # Hard at 193 BPM is above the new generated-sixteenth speed cap;
        # preserving its source groove rather than forcing additions is correct.
        assert (r["changed"]==0 if course=="hard" else 0<r["changed"]<12),(course,r)
        assert r["added"]<=12*6,(course,r)
        assert r["rejections"].get("plain_response_bar",0)>0
        assert any(m.notes==o for m,o in zip(mm,old))
        for m,o in zip(mm,old):
            assert all(m.notes[j*len(m.notes)//len(o)]==v for j,v in enumerate(o) if v)

def test_compound_overlay_only_on_actual_fill_or_explicit_section():
    mm,old,r=setup((4,4),style="compound_overlay",bars=8,bpm=150,course="ura")
    assert r["added"]==0 and r["rejections"].get("compound_requires_section_override")==8
    mm,old,r=setup((4,4),style="compound_overlay",bars=8,bpm=150,course="ura",fill_bar=3)
    assert r["changed"]==0 and r["added"]==0,(r,)
    assert all(m.notes==o for m,o in zip(mm,old))
    mm,old,r=setup((4,4),style="compound_overlay",bars=8,bpm=150,course="ura",section_overlay=True)
    assert 0<r["changed"]<8

def test_chain_guard_includes_adjacent_bars():
    # Existing notes on opposite sides of a barline; no bridging into a
    # seven-hit contiguous chain when course limit is six.
    assert not _chain_safe([.75,.85,.95,1.15,1.25,1.35],[1.05],.10,6,.85)
    assert _chain_safe([.75,.85,.95,1.35],[1.05],.10,6,.85)


def test_ordinary_138_bpm_grooves_do_not_get_doubletime():
    for stream,triple in ((1.,0.),(0.,1.)):
        for bpm in (127,138):
            for course in ("hard","oni","ura"):
                mm,old,r=setup((4,4),bars=12,bpm=bpm,course=course,stream=stream,triple=triple)
                assert 0<r["changed"]<12,(course,r)
                assert all(x["grid"]<=16 and x["groups"]==1 for x in r["examples"]),r
                assert r["max_generated_equiv_bpm"]<=r["speed_cap_equiv_bpm"]
                assert all(m.notes[j*len(m.notes)//len(o)]==v for m,o in zip(mm,old) for j,v in enumerate(o) if v)
                assert all(sum(bool(v) for v in m.notes)-sum(bool(v) for v in o)<=4 for m,o in zip(mm,old))

def test_native_triple_meters_remain_developable_and_rate_capped():
    for meter in ((3,4),(6,8)):
        mm,old,r=setup(meter,bpm=110,bars=8,course="oni")
        assert r["added"]>0,r
        assert r["max_generated_equiv_bpm"]<=210
        assert any(m.notes==o for m,o in zip(mm,old))
        assert all((m.numerator,m.denominator)==meter for m in mm)
