"""Scoped routing and sparse inheritance regression tests."""
import unittest
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch
from taikolab.arranger.chart_rebuild import geometry, rebuild_locked_chart
from taikolab.arranger.difficulty import build_course
from taikolab.arranger.midi_routing import RouteContext
from taikolab.arranger.quantizer import MeasureSlot, build_base_and_warped_slots
from taikolab.arranger.section_routing import routing_zones
from taikolab.config import AppConfig, GlobalSettings, HoriProfile, GenrePreset
from taikolab.schemas import (
    MidiTrackRouting, MidiRoutingAdjustment, SongOverrides, SongAnalysis,
    SectionOverride, SectionDifficultyRule, BeatEvent, TempoRegion, TaikoChart,
)

DIGEST="a"*64
GUITAR="t0:ch0"
BASS="t1:ch1"
DRUMS="t2:ch9"

def route(*ids, **values):
    return MidiTrackRouting(sha256=DIGEST,selected_ids=list(ids),**values)

def row(tid,role,events):
    return {"id":tid,"role":role,"name":role,"events":[
        dict(time_sec=t,pitch=36 if role=="drums" else 60,velocity=v,duration_sec=d)
        for t,v,d in events]}

def fixture():
    cfg=AppConfig(root_dir=Path("."),settings=GlobalSettings(),hori=HoriProfile(),preset=GenrePreset(name="test"))
    slots=[MeasureSlot(i,2*i,2*(i+1),120,4,4,16) for i in range(4)]
    analysis=SongAnalysis(song_id="synthetic",title="Test",audio_path="dummy.wav",duration_sec=8,
                          beats=[BeatEvent(time_sec=.5*i,is_downbeat=i%4==0) for i in range(16)],
                          tempo_regions=[TempoRegion(start_sec=0,end_sec=8,bpm=120)])
    data={"sha256":DIGEST,"tracks":[
        row(GUITAR,"guitar",[(2*i+.25,120,.25) for i in range(4)]),
        row(BASS,"bass",[(2*i+1.25,120,.25) for i in range(4)]),
        row(DRUMS,"drums",[(2*i+.5,120,.1) for i in range(4)])]}
    return cfg,slots,analysis,data

class SectionRoutingTests(unittest.TestCase):
    def test_ui_routing_bindings(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        subprocess.run([node,str(Path(__file__).with_suffix(".js"))],check=True)

    def test_sparse_inheritance_explicit_zero_and_roundtrip(self):
        inherited=route(GUITAR,BASS,role_weights={"guitar":85,"bass":60},handoff_support=25,blend_mode="adaptive_handoff")
        adjustment=MidiRoutingAdjustment(sha256=DIGEST,role_weights={"bass":0},handoff_support=0)
        ov=SongOverrides(song_id="synthetic",midi_routing=inherited,
            sections=[SectionOverride(start_sec=2,end_sec=4,difficulty_rules={
                "oni":SectionDifficultyRule(midi_routing_mode="adjust",midi_routing_adjustment=adjustment)})])
        _,slots,_,_=fixture()
        ov=SongOverrides.model_validate_json(ov.model_dump_json())
        zones=routing_zones(ov,slots,"oni")
        spec=next(s for s,bars in zones if bars=={1})
        self.assertEqual(spec.role_weights,{"guitar":85,"bass":0})
        self.assertEqual(spec.handoff_support,0)
        ov.midi_routing.role_weights["guitar"]=45
        spec=next(s for s,bars in routing_zones(ov,slots,"oni") if bars=={1})
        self.assertEqual(spec.role_weights,{"guitar":45,"bass":0})
        self.assertEqual(routing_zones(ov,slots,"hard"),[(ov.midi_routing,{0,1,2,3})])
        self.assertEqual(ov.midi_routing.role_weights["bass"],60)
        with self.assertRaisesRegex(ValueError,"inherited MIDI"):
            adjustment.resolve(None)
        with self.assertRaisesRegex(ValueError,"another MIDI"):
            adjustment.resolve(route(GUITAR).model_copy(update={"sha256":"b"*64}))

    def test_scope_prevents_unrelated_attacks_spending_weight_budget(self):
        cfg,slots,analysis,data=fixture()
        data["tracks"]=[row(BASS,"bass",[(.25,127,0),(2.25,90,3.0),(3.25,85,0),(4.25,127,0),(6.25,127,0)])]
        ov=SongOverrides(song_id="synthetic",midi_routing=route(BASS,role_weights={"bass":50}),
                         sections=[SectionOverride(start_sec=2,end_sec=4)])
        with patch("taikolab.arranger.midi_routing.references",return_value=data):
            ctx=RouteContext(analysis,slots,cfg,ov,"oni",slots,routing_mask={1})
        self.assertEqual(len(ctx.events),1)
        self.assertEqual(ctx.events[0][3]["time_sec"],2.25)
        self.assertAlmostEqual(ctx.events[0][3]["duration_sec"],1.75)
        self.assertEqual(ctx.report[BASS]["eligible"],2)
        self.assertEqual(data["tracks"][0]["events"][1]["duration_sec"],3.0)
        with patch("taikolab.arranger.midi_routing.references",return_value=data):
            silent=RouteContext(analysis,slots,cfg,ov,"oni",slots,routing_mask=set())
        self.assertEqual(silent.events,[])

    def test_real_course_generation_source_switch_and_silent_zone(self):
        cfg,slots,analysis,data=fixture()
        ov=SongOverrides(song_id="synthetic",midi_routing=route(GUITAR),
            sections=[SectionOverride(start_sec=2,end_sec=4,difficulty_rules={
                "oni":SectionDifficultyRule(midi_routing_mode="tracks",midi_routing=route(DRUMS))})])
        with patch("taikolab.arranger.midi_routing.references",return_value=data):
            course=build_course(analysis,slots,"oni",cfg,ov)
        self.assertEqual([geometry(m)[:5] for m in course.measures],[(s.measure_idx,s.start_sec,s.end_sec,s.bpm,s.numerator) for s in slots])
        reports=course.build_report["midi_routing"]["zones"]
        for item in reports:
            active=DRUMS if item["bars"]==[2] else GUITAR
            tracks=item["routing"]["tracks"]
            self.assertGreater(tracks[active]["weighted"],0)
            self.assertTrue(all(x["weighted"]==0 for k,x in tracks.items() if k!=active))
        self.assertTrue(all(any(m.notes) for m in course.measures))
        data["tracks"][2]["events"]=[e for e in data["tracks"][2]["events"] if not 2<=e["time_sec"]<4]
        with patch("taikolab.arranger.midi_routing.references",return_value=data):
            silent=build_course(analysis,slots,"oni",cfg,ov)
        self.assertFalse(any(silent.measures[1].notes))

    def test_locked_section_preserves_other_bars_and_course(self):
        cfg,_,analysis,data=fixture()
        ov=SongOverrides(song_id="synthetic",midi_routing=route(DRUMS),
            barline_times=[0,2,4,6,8],sections=[SectionOverride(start_sec=2,end_sec=4)])
        base,slots=build_base_and_warped_slots(analysis,ov)
        with patch("taikolab.arranger.midi_routing.references",return_value=data):
            oni=build_course(analysis,slots,"oni",cfg,ov,base_slots=base)
            hard=build_course(analysis,slots,"hard",cfg,ov,base_slots=base)
            before=TaikoChart(title="Test",wave_filename="dummy.wav",base_bpm=120,courses=[oni,hard])
            ov.sections[0].difficulty_rules["oni"]=SectionDifficultyRule(midi_routing_mode="tracks",midi_routing=route(BASS))
            rebuilt,accepted=rebuild_locked_chart(analysis,cfg,ov,before,["oni"],False,[(2,4)])
        after=rebuilt.courses[0]
        self.assertEqual([geometry(m) for m in oni.measures],[geometry(m) for m in after.measures])
        for i in (0,2,3):
            self.assertEqual(oni.measures[i],after.measures[i])
        self.assertNotEqual(oni.measures[1].notes,after.measures[1].notes)
        self.assertEqual(rebuilt.courses[1],hard)
        self.assertEqual(accepted.sections[0].difficulty_rules["oni"].midi_routing,route(BASS))

if __name__=="__main__":
    unittest.main()
