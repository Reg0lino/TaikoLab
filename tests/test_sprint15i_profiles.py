"""Portable recipes, profile API persistence, and routing diagnostic contracts."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from taikolab.ui import server
from taikolab.config import load_wizard_preferences, save_wizard_preferences
from taikolab.ui.profile_recipes import MidiRoutingRecipe
from taikolab.ui.chart_profiles import PROFILE_INFO
from taikolab.arranger.difficulty import build_course
from taikolab.arranger.section_routing import routing_zones
from taikolab.schemas import MidiRoutingAdjustment, SectionOverride, SectionDifficultyRule, SongOverrides
from test_sprint15h_section_routing import fixture, route, GUITAR, DRUMS, DIGEST

RECIPE = {"role_weights":{"drums":0,"guitar":75,"bass":0,"keys":0},
          "blend_mode":"adaptive_handoff","instrument_development":80,
          "instrument_phrasing":65,"handoff_support":0,"sustain_rolls":40}


class ProfileRecipeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        cfg=server.load_config("punk_gallop")
        cfg.root_dir=self.root
        cfg.settings.workspace_dir="workspace"
        cfg.settings.opentaiko_songs_dir=str(self.root/"Songs")
        obj=patch.object(server,"load_config",return_value=cfg)
        obj.start()
        self.addCleanup(obj.stop)
        self.client=TestClient(server.create_app())
        self.addCleanup(self.client.close)

    def save(self,name,body):
        return self.client.post(f"/api/slider-profiles/{name}",json=body)

    def test_portable_api_roundtrip_and_no_song_specific_identity(self):
        result=self.save("My-riffs",{"midi_routing_recipe":RECIPE,
                                   "midi_routing":route(GUITAR).model_dump(),
                                   "enable_big_notes":True})
        self.assertEqual(result.status_code,200,result.text)
        saved=result.json()["profiles"]["My-riffs"]
        self.assertTrue(saved["enable_big_notes"])
        self.assertNotIn("midi_routing",saved)
        self.assertNotIn("sha256",saved["midi_routing_recipe"])
        self.assertNotIn("selected_ids",saved["midi_routing_recipe"])
        self.assertNotIn("track_weights",saved["midi_routing_recipe"])
        self.assertEqual(saved["midi_routing_recipe"],MidiRoutingRecipe.model_validate(RECIPE).model_dump())
        self.assertEqual(load_wizard_preferences(self.root)["slider_profiles"]["My-riffs"],saved)
        self.assertEqual(self.client.get("/api/slider-profiles").json()["profiles"]["My-riffs"],saved)
        state=self.client.get("/api/wizard/state")
        self.assertEqual(state.status_code,200,state.text)
        self.assertEqual(state.json()["slider_profiles"]["My-riffs"],saved)
        node=shutil.which("node")
        if node:
            subprocess.run([node,str(Path(__file__).with_suffix(".js"))],
                           input=json.dumps(saved),text=True,encoding="utf-8",check=True)

    def test_legacy_and_old_client_update_preserve_recipe_semantics(self):
        save_wizard_preferences(self.root,slider_profiles={"Old":{"enable_big_notes":False}})
        old=self.client.get("/api/slider-profiles").json()["profiles"]["Old"]
        self.assertNotIn("midi_routing_recipe",old)
        self.assertEqual(self.save("My-riffs",{"midi_routing_recipe":RECIPE}).status_code,200)
        updated=self.save("My-riffs",{"enable_big_notes":True}).json()["profiles"]["My-riffs"]
        self.assertEqual(updated["midi_routing_recipe"],MidiRoutingRecipe.model_validate(RECIPE).model_dump())
        off=self.save("My-riffs",{"midi_routing_recipe":None}).json()["profiles"]["My-riffs"]
        self.assertIsNone(off["midi_routing_recipe"])
        self.assertIn("Old",self.client.get("/api/slider-profiles").json()["profiles"])

    def test_invalid_recipes_do_not_overwrite(self):
        self.assertEqual(self.save("My-riffs",{"midi_routing_recipe":RECIPE}).status_code,200)
        before=load_wizard_preferences(self.root)
        for bad in ({**RECIPE,"sha256":DIGEST},{**RECIPE,"selected_ids":[GUITAR]},
                    {**RECIPE,"track_weights":{GUITAR:50}},{**RECIPE,"role_weights":{"guitar":101}},
                    {**RECIPE,"role_weights":{"violin":50}},{**RECIPE,"role_weights":{"guitar":0}},
                    {**RECIPE,"required_roles":["drums"]},{**RECIPE,"handoff_support":101}):
            with self.subTest(bad=bad):
                self.assertEqual(self.save("My-riffs",{"midi_routing_recipe":bad}).status_code,422)
                self.assertEqual(load_wizard_preferences(self.root),before)

    def test_builtin_recipes_validate(self):
        for name,info in PROFILE_INFO.items():
            self.assertIn("midi_routing_recipe", info)
            recipe=info.get("midi_routing_recipe")
            if recipe is not None:MidiRoutingRecipe.model_validate(recipe)

    def test_ui_binding_and_portable_resolution(self):
        node=shutil.which("node")
        if not node:self.skipTest("Node unavailable")
        subprocess.run([node,str(Path(__file__).with_suffix(".js"))],
                       input=json.dumps({"midi_routing_recipe":RECIPE}),text=True,encoding="utf-8",check=True)


class RoutingReportTests(unittest.TestCase):
    def test_zone_diagnostics_identify_effective_selection_and_scope(self):
        cfg,slots,analysis,data=fixture()
        ov=SongOverrides(song_id="synthetic",midi_routing=route(GUITAR),
            sections=[SectionOverride(label="Breakdown",start_sec=2,end_sec=4,
                difficulty_rules={"oni":SectionDifficultyRule(midi_routing_mode="tracks",midi_routing=route(DRUMS,role_weights={"drums":100},blend_mode="adaptive_handoff",handoff_support=0))})])
        with patch("taikolab.arranger.midi_routing.references",return_value=data):
            course=build_course(analysis,slots,"oni",cfg,ov)
        zones=course.build_report["midi_routing"]["zones"]
        breakdown=next(z["routing"] for z in zones if z["bars"]==[2])
        self.assertEqual(breakdown["requested"]["selected_ids"],[DRUMS])
        self.assertEqual(breakdown["requested"]["handoff_support"],0)
        self.assertEqual(breakdown["scope"]["bar_count"],1)
        self.assertEqual(breakdown["scope"]["kind"],"section_zone")
        self.assertEqual(breakdown["families"]["guitar"]["weighted"],0)

    def test_invalid_inherited_route_reports_section_and_course(self):
        _,slots,_,_=fixture()
        ov=SongOverrides(song_id="synthetic",sections=[SectionOverride(
            label="Verse",start_sec=2,end_sec=4,difficulty_rules={"oni":SectionDifficultyRule(
                midi_routing_mode="adjust",midi_routing_adjustment=MidiRoutingAdjustment(sha256=DIGEST,handoff_support=0))})])
        with self.assertRaisesRegex(ValueError,"ONI section 'Verse', bar 2"):
            routing_zones(ov,slots,"oni")
        self.assertEqual(routing_zones(ov,slots,"hard"),[(None,{0,1,2,3})])


if __name__=="__main__":
    unittest.main()
