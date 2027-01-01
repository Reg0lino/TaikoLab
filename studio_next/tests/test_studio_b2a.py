"""Synthetic end-to-end source routing and pattern regression tests."""
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from taikolab.arranger.difficulty import build_course
from taikolab.arranger.quantizer import MeasureSlot
from taikolab.arranger.source_scope import CourseSourceScopes, SectionSourceScope
from taikolab.config import AppConfig, GlobalSettings, HoriProfile, GenrePreset
from taikolab.schemas import SongOverrides, SongAnalysis, SectionOverride, BeatEvent, TempoRegion
from taikolab.source_intent import SourceAuthorization, SourceIntentV1
from taikolab.source_intent_resolver import SourceScopeRule, SourceIntentAdjustment

ROLES=("drums","bass","guitar","keys","vocals","percussion","other")
def row(role,index,times):
    return {"id":f"t{index}:ch{9 if role=='drums' else index}","role":role,"name":role,
            "events":[dict(time_sec=t,pitch=36 if role=="drums" else 60,velocity=120,duration_sec=.1) for t in times]}

def intent(roles,**kw):
    return SourceIntentV1(authorization=SourceAuthorization(roles=roles),**kw)

class StudioB2Tests(unittest.TestCase):
    def setUp(self):
        self.dur=240/90
        d=self.dur
        self.slots=[MeasureSlot(i,d*i,d*(i+1),90,4,4,16) for i in range(8)]
        self.cfg=AppConfig(root_dir=Path("."),settings=GlobalSettings(),hori=HoriProfile(),preset=GenrePreset(name="test"))
        self.analysis=SongAnalysis(song_id="synthetic",title="Test",audio_path="dummy.wav",duration_sec=8*d,
            beats=[BeatEvent(time_sec=d/4*i,is_downbeat=i%4==0) for i in range(32)],
            tempo_regions=[TempoRegion(start_sec=0,end_sec=8*d,bpm=90)])
        self.ov=SongOverrides(song_id="synthetic",max_nps_oni=12,rhythm_speed_mode="mixed")
        self.data={"sha256":"a"*64,"tracks":[row("bass",0,[d*i for i in (0,1,3,4,5,6,7)]),
            row("drums",1,[d*i+d/2 for i in range(8)]),row("guitar",2,[d*i+d/4 for i in range(8)])]}
    def build(self,value,scopes=None,strength=0):
        with patch("taikolab.arranger.midi_routing.references",return_value=self.data),redirect_stdout(StringIO()):
            return build_course(self.analysis,self.slots,"oni",self.cfg,self.ov,source_intent=value,
                                source_scopes=scopes,development_strength=strength)
    def test_handoff_preference_and_fallback(self):
        r=self.build(intent(("bass","drums"),blend="adaptive_handoff",lead_roles=("bass",))).build_report["midi_routing"]
        self.assertEqual([x["role"] for x in r["handoff"]["spans"]],["bass","bass"])
        self.assertEqual(r["handoff"]["fallbacks"],[{"bar":3,"from":"bass","to":"drums"}])
        self.assertEqual(r["tracks"]["t2:ch2"]["weighted"],0)
        self.assertEqual(r["handoff"]["support_slots"] if "support_slots" in r["handoff"] else 0,0)
        self.assertEqual(r["unattributed_generated_hits"],0)
    def test_support_is_bounded_and_authorized(self):
        value=intent(("bass","drums"),blend="adaptive_handoff",lead_roles=("bass",),handoff_support=100)
        r=self.build(value).build_report["midi_routing"]
        self.assertGreater(r["handoff"]["support_slots"],0)
        self.assertLessEqual(r["handoff"]["support_slots"],14)
        self.assertEqual(r["tracks"]["t2:ch2"]["primary_candidates"],0)
    def test_scope_lead_does_not_leak(self):
        d=self.dur
        self.ov.sections=[SectionOverride(start_sec=2*d,end_sec=4*d)]
        local=intent(("bass","drums"),blend="adaptive_handoff",lead_roles=("bass",))
        scopes=CourseSourceScopes(sections=(SectionSourceScope(section_index=0,start_sec=2*d,end_sec=4*d,
            shared=SourceScopeRule(mode="replace",intent=local)),))
        r=self.build(intent(("drums","bass")),scopes).build_report["midi_routing"]
        zones=r["handoff"]["zones"]
        self.assertEqual([(z["first_bar"],z["last_bar"]) for z in zones],[(3,4)])
        self.assertEqual(zones[0]["fallbacks"],[{"bar":3,"from":"bass","to":"drums"}])
    def test_phrase_preference_falls_back_to_available_roles(self):
        a=self.build(intent(("bass","drums"),blend="phrase_focus",lead_roles=("bass",)))
        self.assertTrue(all(x["role"]=="bass" for x in a.build_report["midi_routing"]["phrase_leads"]))
        self.data["tracks"][0]["events"]=[]
        a=self.build(intent(("bass","drums"),blend="phrase_focus",lead_roles=("bass",)))
        self.assertTrue(all(x["role"]=="drums" for x in a.build_report["midi_routing"]["phrase_leads"]))
    def test_simultaneous_lead_bias_only_collisions(self):
        d=self.dur
        self.data["tracks"]=[row("bass",0,[d*i for i in range(8)]),
            row("guitar",1,[d*i for i in range(8)]+[d*i+d/2 for i in range(8)])]
        a=self.build(intent(("bass","guitar"),lead_roles=("bass",)))
        r=a.build_report["midi_routing"]
        self.assertEqual(r["tracks"]["t0:ch0"]["primary_candidates"],8)
        self.assertEqual(r["tracks"]["t1:ch1"]["primary_candidates"],8)
    def test_unimplemented_blends_still_rejected(self):
        for blend in ("alt_2bar","alt_4bar","adaptive"):
            with self.subTest(blend=blend),self.assertRaises(ValueError):
                self.build(intent(("bass",),blend=blend))
    def test_switching_blend_clears_inapplicable_support(self):
        a=intent(("bass",),blend="adaptive_handoff",handoff_support=45)
        b=SourceIntentAdjustment(blend="simultaneous").resolve(a)
        self.assertEqual(b.handoff_support,0)
        with self.assertRaises(ValueError):intent(("bass",),handoff_support=45)
    def test_every_role_and_pattern_family(self):
        d=self.dur
        for role in ROLES:
            self.data["tracks"]=[row(role,0,[d*i+d*j/4 for i in range(8) for j in range(4)])]
            for family in ("double","triple","quad","stream"):
                with self.subTest(role=role,family=family):
                    for f in ("double","triple","quad","stream"):
                        setattr(self.ov,"groove_"+f+"_density_by_course",{"oni":float(f==family)})
                    chart=self.build(intent((role,),blend="adaptive_handoff",fidelity="develop"),strength=100)
                    r=chart.build_report["midi_routing"]["instrument_development"]
                    self.assertGreater(r["families"][family]["retained"],0)
                    self.assertEqual([m.start_sec for m in chart.measures],[s.start_sec for s in self.slots])

if __name__=="__main__":unittest.main()
