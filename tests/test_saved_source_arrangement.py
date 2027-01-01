"""A7 saved arrangement execution and explicit migration."""
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from taikolab.arranger.engine import arrange_song
from taikolab.arranger.chart_rebuild import rebuild_locked_chart,geometry,_check_scoped_source_spacing
from taikolab.schemas import SongOverrides, SectionOverride, SectionDifficultyRule, ChartControlSettings, SavedProject
from taikolab.source_arrangement import SourceArrangementSettings, SectionIntentSettings, draft_midi_migration, preflight_new_song
from taikolab.source_intent_resolver import SourceScopeRule
from test_source_intent_course import intent, hits
from test_sprint15h_section_routing import fixture, route, BASS, DRUMS, GUITAR, DIGEST


def replace(value):
    return SourceScopeRule(mode="replace",intent=value)


class SavedArrangementTests(unittest.TestCase):
    def setUp(self):
        self.cfg,self.slots,self.analysis,self.data=fixture()
        self.ov=SongOverrides(song_id="synthetic",midi_routing=route(DRUMS))
        self.ref_patch=patch("taikolab.arranger.midi_routing.references",return_value=self.data)
        self.ref_patch.start();self.addCleanup(self.ref_patch.stop)

    def build(self,overrides=None):
        with redirect_stdout(StringIO()):
            return arrange_song(self.analysis,self.cfg,overrides or self.ov,("oni","hard"))

    def test_old_project_unmodified_and_song_opt_in_roundtrip(self):
        legacy=self.build()
        self.assertEqual(legacy.courses[0].build_report["midi_routing"]["mode"],"weighted_midi_tracks")
        self.ov.source_arrangement=SourceArrangementSettings(song=intent())
        saved=SavedProject(project_name="Test",mode="song",song_id="synthetic",overrides=self.ov)
        loaded=SavedProject.model_validate_json(saved.model_dump_json())
        chart=self.build(loaded.overrides)
        for course in chart.courses:
            r=course.build_report["midi_routing"]
            self.assertEqual(r["mode"],"scoped_source_intent_v1")
            self.assertGreater(r["tracks"][BASS]["weighted"],0)
            self.assertEqual(r["tracks"][DRUMS]["weighted"],0)
        self.assertEqual(loaded.overrides.midi_routing,self.ov.midi_routing)
        self.assertNotIn("source_arrangement",ChartControlSettings.model_fields)
        self.ov.source_arrangement=None
        self.assertEqual(hits(self.build().courses[0]),hits(legacy.courses[0]))

    def test_course_and_section_in_saved_engine_and_locked_rebuild(self):
        self.ov.sections=[SectionOverride(start_sec=2,end_sec=4)]
        self.ov.source_arrangement=SourceArrangementSettings(song=intent(),
            course_rules={"hard":replace(intent(("drums",)))},
            sections=(SectionIntentSettings(section_index=0,start_sec=2,end_sec=4,
                by_course={"oni":replace(intent(("guitar",)))}),))
        chart=self.build()
        oni,hard=chart.courses
        r=oni.build_report["midi_routing"]
        self.assertEqual(r["tracks"][GUITAR]["weighted"],1)
        self.assertEqual(r["tracks"][BASS]["weighted"],3)
        self.assertEqual(hard.build_report["midi_routing"]["tracks"][DRUMS]["weighted"],4)
        self.ov.source_arrangement=self.ov.source_arrangement.model_copy(update={"song":intent(("drums",))})
        with redirect_stdout(StringIO()):
            rebuilt,new_ov=rebuild_locked_chart(self.analysis,self.cfg,self.ov,chart,["oni"])
        self.assertEqual(rebuilt.courses[1],hard)
        self.assertEqual([geometry(m) for m in rebuilt.courses[0].measures],[geometry(m) for m in oni.measures])
        self.assertEqual(rebuilt.courses[0].build_report["midi_routing"]["tracks"][DRUMS]["weighted"],3)
        self.assertEqual(new_ov.source_arrangement,self.ov.source_arrangement)

    def test_migration_explicit_and_original_reversible(self):
        self.ov.sections=[SectionOverride(start_sec=2,end_sec=4,midi_routing_mode="tracks",midi_routing=route(GUITAR),
            difficulty_rules={"oni":SectionDifficultyRule(midi_routing_mode="tracks",midi_routing=route(BASS))})]
        old=self.ov.model_dump_json()
        draft=draft_midi_migration(self.ov,DIGEST,self.data["tracks"])
        self.assertEqual(self.ov.model_dump_json(),old)
        self.assertTrue(draft.supersede_legacy_sections)
        self.ov.source_arrangement=draft
        chart=self.build()
        self.assertEqual(chart.courses[0].build_report["midi_routing"]["tracks"][BASS]["weighted"],1)
        self.assertEqual(self.ov.sections[0].midi_routing_mode,"tracks")
        self.ov.source_arrangement=None
        self.assertEqual(self.build().courses[0].build_report["midi_routing"]["mode"],"section_variants")

    def test_migration_refuses_unrepresentable_without_choice(self):
        self.ov.midi_routing=route(DRUMS,blend_mode="adaptive_handoff")
        with self.assertRaisesRegex(ValueError,"explicitly choose"):draft_midi_migration(self.ov,DIGEST,self.data["tracks"])
        draft=draft_midi_migration(self.ov,DIGEST,self.data["tracks"],blend_override="simultaneous")
        self.assertEqual(draft.song.blend,"simultaneous")
        self.ov.sections=[SectionOverride(start_sec=2,end_sec=4,midi_routing_mode="legacy")]
        with self.assertRaisesRegex(ValueError,"Legacy-only"):draft_midi_migration(self.ov,DIGEST,self.data["tracks"],blend_override="simultaneous")

    def test_wizard_preflight_complete_inventory_and_no_stale_sections(self):
        scan={**self.data,"midi_type":1}
        settings=draft_midi_migration(self.ov,DIGEST,self.data["tracks"])
        preflight_new_song(settings,scan)
        with self.assertRaises(ValueError):preflight_new_song(settings,{**scan,"sha256":"b"*64})
        with self.assertRaises(ValueError):preflight_new_song(settings,{**scan,"midi_type":2})
        self.ov.sections=[SectionOverride(start_sec=2,end_sec=4,midi_routing_mode="tracks",midi_routing=route(BASS))]
        scoped=draft_midi_migration(self.ov,DIGEST,self.data["tracks"])
        with self.assertRaisesRegex(ValueError,"old section timing"):preflight_new_song(scoped,scan)

    def test_locked_scope_rejects_new_unsafe_cross_boundary(self):
        c=self.build().courses[0]
        for m in c.measures:m.notes=[0]*16
        c.measures[0].notes[15]=1
        candidate=c.model_copy(deep=True)
        candidate.measures[1].notes[0]=1
        with self.assertRaisesRegex(ValueError,"selection boundary"):
            _check_scoped_source_spacing(c,candidate,{1},200)
        _check_scoped_source_spacing(c,candidate,{1},100)
        _check_scoped_source_spacing(candidate,candidate,{1},200)

    def test_saved_strength_does_not_force_preserve_course(self):
        self.ov.source_arrangement=SourceArrangementSettings(song=intent(),development_strength=70,
            course_rules={"hard":replace(intent(fidelity="develop"))})
        chart=self.build()
        self.assertEqual(chart.courses[0].build_report["midi_routing"]["source_intent"]["development_strength"],0)
        self.assertEqual(chart.courses[1].build_report["midi_routing"]["source_intent"]["development_strength"],70)
