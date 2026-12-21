import unittest
from pathlib import Path
from dataclasses import replace

from taikolab.arranger.drum_coverage import DrumCoverageAudit
from taikolab.arranger.drum_fidelity import preserve_authored_pair, authored_cell
from taikolab.arranger.mapper_drums import _merge_flam_drum_hits
from taikolab.arranger.quantizer import MeasureSlot
from taikolab.arranger.section_builder import MeasurePlan
from taikolab.arranger.difficulty import build_course
from taikolab.config import AppConfig, GlobalSettings, HoriProfile, GenrePreset
from taikolab.schemas import DrumHit, DifficultyRuleOverride, SongOverrides, SongAnalysis


class FidelityTests(unittest.TestCase):
    def setup_case(self, policy="strict", difficulty="oni", source="tab"):
        slots=[MeasureSlot(0,0,1.2,200,4,4,24)]
        plans=[MeasurePlan(0,"drums",difficulty=difficulty,course_source_mode="drums")]
        ov=SongOverrides(song_id="test",difficulty_overrides={
            difficulty:DifficultyRuleOverride(follow_mode="drums",source_policy=policy)})
        a=DrumHit(time_sec=.10,drum_class="kick",source=source)
        b=DrumHit(time_sec=.15,drum_class="snare",source=source)
        return a,b,slots,plans,ov

    def test_authored_triplet_is_not_a_flam(self):
        a,b,s,p,o=self.setup_case()
        self.assertTrue(preserve_authored_pair(a,b,s,p,o))
        merged=_merge_flam_drum_hits([a,b],preserve_pair=lambda a,b:preserve_authored_pair(a,b,s,p,o))
        self.assertEqual(merged,[a,b])

    def test_real_close_flam_still_merges(self):
        a,b,s,p,o=self.setup_case()
        b=b.model_copy(update={"time_sec":.111})
        self.assertFalse(preserve_authored_pair(a,b,s,p,o))
        self.assertEqual(len(_merge_flam_drum_hits([a,b],preserve_pair=lambda a,b:preserve_authored_pair(a,b,s,p,o))),1)

    def test_off_grid_and_same_cell_not_protected(self):
        a,b,s,p,o=self.setup_case()
        b=b.model_copy(update={"time_sec":.127})
        self.assertFalse(preserve_authored_pair(a,b,s,p,o))
        self.assertFalse(preserve_authored_pair(a,b.model_copy(update={"time_sec":.139}),
                                                 s,p,o))
        self.assertIsNone(authored_cell(.127,s,p,o))

    def test_legacy_preferred_lower_courses_and_audio_do_not_change(self):
        for kwargs in ({"policy":"preferred"},{"difficulty":"hard"},{"source":"adtof"}):
            with self.subTest(kwargs=kwargs):
                a,b,s,p,o=self.setup_case(**kwargs)
                self.assertFalse(preserve_authored_pair(a,b,s,p,o))

    def test_ura_and_explicit_strict_section(self):
        a,b,s,p,o=self.setup_case(difficulty="ura")
        self.assertTrue(preserve_authored_pair(a,b,s,p,o))
        self.assertFalse(preserve_authored_pair(a,b,s,[replace(p[0],free_timing=True)],o))

    def test_full_course_recovers_authored_50ms_hits(self):
        slots=[MeasureSlot(0,0,1.2,200,4,4,24)]
        hits=[DrumHit(time_sec=i*.05,drum_class="kick" if i%2==0 else "snare",
                      velocity=.8,source="tab") for i in range(16)]
        analysis=SongAnalysis(song_id="test",title="synthetic",duration_sec=1.2,
                              audio_path="unused.wav",drum_hits=hits)
        cfg=AppConfig(root_dir=Path("."),settings=GlobalSettings(),hori=HoriProfile(),
                      preset=GenrePreset(name="test",fold_blasts_to_rolls=False,enable_big_notes=False))
        ov=SongOverrides(song_id="test",fold_blasts_to_rolls=False,enable_big_notes=False,
             groove_triple_density_by_course={"oni":0},groove_double_density_by_course={"oni":0},
             groove_quad_density_by_course={"oni":0},groove_stream_density_by_course={"oni":0},
             groove_triples_by_course={"oni":0},
             difficulty_overrides={"oni":DifficultyRuleOverride(follow_mode="drums",source_policy="strict",max_nps=30)})
        audit=DrumCoverageAudit()
        build_course(analysis,slots,"oni",cfg,ov,audit=audit)
        report=audit.report()
        self.assertEqual(report["stage_coverage"]["mapper"]["core"],16)
        self.assertEqual(report["stage_coverage"]["spacing"]["core"],16)
        self.assertEqual(report["stage_coverage"]["final"]["core"],16)

if __name__=="__main__":
    unittest.main()
