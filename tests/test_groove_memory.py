import unittest
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace as NS
from test_groove_expansion import fixture
from test_groove_aware import run
from taikolab.arranger.groove_memory import MotifMemory,match_score,settings_key,Motif
from taikolab.arranger.musical_tempo_audit import _bars,_groups

def repeat_fixture(sections=(("Verse 1",8,200),("Chorus",8,200),("Verse 2",8,200))):
    ms=[];ps=[];c={};spans=[];hits=[];markers=[]
    t=0.
    for label,count,bpm in sections:
        a,local,plans,cand,data=fixture(bpm)
        end=local[count-1].end_sec
        markers.append(dict(label=label,time_sec=t))
        offset=len(ms)
        for m,p in zip(local[:count],plans[:count]):
            ms.append(replace(m,start_sec=m.start_sec+t,end_sec=m.end_sec+t))
            p.groove_triple_density=.5
            ps.append(p)
        c.update({(offset+i,j):v for (i,j),v in cand.items() if i<count})
        spans.extend(dict(b,start_sec=b["start_sec"]+t,end_sec=b["end_sec"]+t,solver_bar_index=offset+i)
                     for i,b in enumerate(data["midi_measure_spans"][:count]))
        hits.extend(dict(h,time_sec=h["time_sec"]+t) for h in data["drum_hits"] if h["time_sec"]<end-1e-7)
        t+=end
    data=dict(midi_measure_spans=spans,drum_hits=hits,gp_hints=dict(sections=markers))
    return NS(model_dump=lambda **_:data),ms,ps,c,data

class MotifTests(unittest.TestCase):
    def test_repeated_verse_identity_and_rests(self):
        a,ms,ps,c,data=repeat_fixture()
        before=deepcopy(ms)
        out,st=run(a,ms,ps,c)
        self.assertEqual(ms,before)
        self.assertEqual([m.notes for m in out[:8]],[m.notes for m in out[16:24]])
        self.assertEqual(st["motifs_reused"],4)
        self.assertEqual(st["rests_reused"],4)
        again,st2=run(a,ms,ps,c)
        self.assertEqual(out,again)
        self.assertEqual(st,st2)

    def test_short_repeat_keeps_plain_bars(self):
        a,ms,ps,c,data=repeat_fixture((("Chorus 1",8,200),("Chorus 2",6,200)))
        out,st=run(a,ms,ps,c)
        self.assertEqual([m.notes for m in out[:6]],[m.notes for m in out[8:14]])
        # Six bars contain three paired-triple call positions and three
        # intentionally plain responses under the newer fast-phrase policy.
        self.assertEqual(st["motifs_reused"],3)
        self.assertEqual(st["rests_reused"],3)

    def test_explicit_final_chorus_can_use_remaining_budget_at_end(self):
        # Midtempo allows escalation; fast 200 BPM calls are already capped
        # at alternating phrase positions and must not overrun that limit.
        a,ms,ps,c,data=repeat_fixture((("Chorus",8,170),("Final Chorus",6,170)))
        baseline,st=run(a,ms,ps,c)
        self.assertEqual(st["motifs_reused"],2)
        self.assertEqual([m.notes for m in baseline[:6]],[m.notes for m in baseline[8:14]])
        for p in ps:p.groove_phrase_cadence="escalate_4bar"
        trace={}
        out,st=run(a,ms,ps,c,trace=trace)
        self.assertEqual(st["motifs_reused"],2)
        self.assertEqual(st["recovery_bars"],4)
        self.assertEqual([m.notes for m in out[:8]],[m.notes for m in baseline[:8]])
        self.assertEqual([m.notes for m in out[8:13]],[m.notes for m in baseline[8:13]])
        self.assertNotEqual(out[13].notes,baseline[13].notes)
        self.assertEqual(trace[13]["pattern_target"],3)
        self.assertEqual(st["selected_patterns"][3],7)

    def test_different_labels_and_settings_not_reused(self):
        a,ms,ps,c,data=repeat_fixture((("Verse",8,200),("Pre-Chorus",8,200),("Verse",8,200)))
        for p in ps[16:]:p.groove_triple_complexity=.7
        _,st=run(a,ms,ps,c)
        self.assertEqual(st["motifs_reused"],0)
        self.assertEqual(st["rests_reused"],0)

    def test_protected_bar_does_not_reset_phase(self):
        a,ms,ps,c,data=repeat_fixture((("Verse 1",8,200),("Verse 2",8,200)))
        baseline,_=run(a,ms,ps,c)
        out,st=run(a,ms,ps,c,protected_bars={10})
        self.assertEqual(out[10],ms[10])
        self.assertEqual(out[11].notes,baseline[11].notes)
        self.assertGreater(st["motifs_reused"],0)

    def test_recalled_motif_revalidated_at_faster_tempo(self):
        a,ms,ps,c,data=repeat_fixture((("Chorus 1",8,200),("Chorus 2",8,290)))
        out,st=run(a,ms,ps,c)
        # Insert a real burst while trading weaker notes; total note count
        # need not grow under the density budget.
        self.assertTrue(any(n and not o for before,after in zip(ms[:8],out[:8])
                            for o,n in zip(before.notes,after.notes)))
        self.assertTrue(all(o or not n for before,after in zip(ms[8:],out[8:])
                            for o,n in zip(before.notes,after.notes)))
        self.assertEqual(st["motifs_reused"],0)

    def test_memory_key_requires_same_source_grid_and_accent_signature(self):
        a,ms,ps,c,data=repeat_fixture((("Verse 1",8,200),("Verse 2",8,200)))
        bars=_bars(data)
        rows=_groups(bars,data["drum_hits"])
        memory=MotifMemory(data,bars)
        key=memory.key(2,ms[2],ps[2],rows[2],"fast_driving")
        self.assertEqual(key,memory.key(10,ms[10],ps[10],rows[10],"fast_driving"))
        altered=rows[10]+[(.3125,dict(source="tab",drum_class="crash"))]
        self.assertNotEqual(key,memory.key(10,ms[10],ps[10],altered,"fast_driving"))
        self.assertNotEqual(key,memory.key(10,ms[10],ps[10],rows[10],"gallop"))

    def test_fast_confirmed_pairs_use_logical_phase_only(self):
        a,ms,ps,c,data=repeat_fixture((("Verse",8,290),("Chorus",8,200)))
        memory=MotifMemory(data,_bars(data))
        self.assertEqual([memory.phase(i) for i in range(8)],[0,0,1,1,2,2,3,3])
        self.assertEqual([memory.phase(i) for i in range(8,16)],list(range(8)))
        out,st=run(a,ms,ps,c)
        self.assertTrue(all((x.start_sec,x.end_sec,x.bpm)==(y.start_sec,y.end_sec,y.bpm)
                            for x,y in zip(ms,out)))

    def test_matching_rhythm_is_not_unrelated_recolor(self):
        entry=Motif(0,3,(1,0,1,0),(1,1,1,0))
        self.assertEqual(match_score(entry,(1,0,1,0),(1,1,1,0)),3)
        self.assertEqual(match_score(entry,(2,0,2,0),(2,2,2,0)),1)
        self.assertEqual(match_score(entry,(1,0,1,0),(1,0,1,1)),0)

    def test_rest_only_recalled_if_baseline_matches(self):
        a,ms,ps,c,data=repeat_fixture((("Verse 1",8,200),("Verse 2",8,200)))
        bars=_bars(data);rows=_groups(bars,data["drum_hits"]);memory=MotifMemory(data,bars)
        key=memory.key(0,ms[0],ps[0],rows[0],"fast_driving")
        memory.remember(key,0,0,ms[0].notes,ms[0].notes)
        self.assertIsNotNone(memory.recall(key,8,ms[8].notes))
        changed=list(ms[8].notes);changed[1]=2
        self.assertIsNone(memory.recall(key,8,changed))

if __name__=="__main__": unittest.main()
