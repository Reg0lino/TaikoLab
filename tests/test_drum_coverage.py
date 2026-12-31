import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from taikolab.arranger.drum_coverage import DrumCoverageAudit
from taikolab.arranger.difficulty import build_course
from taikolab.arranger.quantizer import MeasureSlot, time_to_measure_slot
from taikolab.arranger.mapper_drums import _merge_flam_drum_hits
from taikolab.config import AppConfig, GenrePreset, GlobalSettings, HoriProfile
from taikolab.schemas import DrumHit, SongAnalysis, SongOverrides, DifficultyRuleOverride


class CoverageTests(unittest.TestCase):
    def setup_data(self, hits, gridsize=24):
        slots=[MeasureSlot(0,0,1.2,200,4,4,gridsize)]
        plans=[NS(max_nps=11.5,min_gap_ms=55,density_scale=1.,
                  follow_mode="drums",rhythm_sources={"drums"})]
        audit=DrumCoverageAudit()
        audit.begin(hits,slots,plans,time_to_measure_slot)
        return audit,slots

    def test_shared_cell_never_claims_individual_hit_recall(self):
        hits=[DrumHit(time_sec=.1,drum_class="kick",source="tab"),
              DrumHit(time_sec=.1,drum_class="crash",source="tab"),
              DrumHit(time_sec=.119,drum_class="snare",source="tab")]
        a,slots=self.setup_data(hits)
        a.candidates("mapper",{(0,2):NS(note_type=1,source="drum:kick",time_sec=.1)})
        a.measures("final",[NS(notes=[0,0,1]+[0]*21)])
        r=a.report()
        self.assertEqual(r["input_hits"],3)
        self.assertEqual(r["core_target_cells"],1)
        self.assertEqual(r["core_distinct_onset_collision_cells"],1)
        self.assertEqual(r["stage_coverage"]["final"]["core"],1)
        self.assertEqual(sum(x["mapper_direct"] for x in r["rows"]),1)

    def test_flam_trace_preserves_alias(self):
        hits=[DrumHit(time_sec=.1,drum_class="kick",source="tab"),
              DrumHit(time_sec=.15,drum_class="snare",source="tab")]
        a,_=self.setup_data(hits)
        merged=_merge_flam_drum_hits(hits,audit=a)
        self.assertEqual(len(merged),1)
        a.decision(merged[0],"mapping_ignore")
        r=a.report()
        self.assertEqual(r["rows"][0]["mapper_decision"],"flam_merged_foot")
        self.assertEqual(r["rows"][1]["mapper_decision"],"mapping_ignore")

    def test_exact_fraction_across_grid_expansion(self):
        hits=[DrumHit(time_sec=.1,drum_class="kick",source="tab")]
        a,_=self.setup_data(hits)
        a.candidates("mapper",{(0,2):NS(note_type=1,source="drum:kick",time_sec=.1)})
        a.measures("final",[NS(notes=[0]*4+[1]+[0]*43)])
        self.assertTrue(a.report()["rows"][0]["final"])

    def test_stage_loss_and_recovery_are_not_double_counted(self):
        hits=[DrumHit(time_sec=.1,drum_class="kick",source="tab")]
        a,_=self.setup_data(hits)
        item={(0,2):NS(note_type=1,source="drum:kick",time_sec=.1)}
        for stage in ("mapper","source_fusion","roll_pool","spacing"):
            a.candidates(stage,item)
        a.candidates("density",{})
        a.candidates("phrase_priority",{})
        self.assertEqual(a.report()["rows"][0]["outcome"],"lost_at_density")
        a.measures("final",[NS(notes=[0,0,1]+[0]*21)])
        self.assertEqual(a.report()["rows"][0]["outcome"],"occupied")

    def test_real_course_unchanged_with_trace(self):
        slots=[MeasureSlot(i,i*1.2,(i+1)*1.2,200.,4,4,24) for i in range(3)]
        hits=[DrumHit(time_sec=i*.05, drum_class=("kick" if i%3 else "snare"),
                      source="tab",velocity=.8) for i in range(68)]
        analysis=SongAnalysis(song_id="test",title="synthetic",duration_sec=3.6,
                              audio_path="unused.wav",drum_hits=hits)
        cfg=AppConfig(root_dir=Path("."),settings=GlobalSettings(),hori=HoriProfile(),
                      preset=GenrePreset(name="test",fold_blasts_to_rolls=False,enable_big_notes=False))
        overrides=SongOverrides(song_id="test",enable_big_notes=False,fold_blasts_to_rolls=False,
              difficulty_overrides={"oni":DifficultyRuleOverride(follow_mode="drums",source_policy="strict",
                                                                   honor_section_sources=False)})
        baseline=build_course(analysis,slots,"oni",cfg,overrides)
        audit=DrumCoverageAudit()
        traced=build_course(analysis,slots,"oni",cfg,overrides,audit=audit)
        plain, audited = baseline.model_dump(), traced.model_dump()
        # Diagnostic wall-clock time is not part of the arrangement.
        for course in (plain, audited):
            course["build_report"].pop("built_at", None)
        self.assertEqual(plain, audited)
        report=audit.report()
        self.assertEqual(report["input_hits"],68)
        self.assertGreater(report["mapper_decisions"].get("authored_pair_preserved",0),0)
        self.assertEqual(report["stage_coverage"]["final"]["playable_cells"],
                         sum(n in (1,2,3,4) for m in traced.measures for n in m.notes))

if __name__=="__main__":
    unittest.main()
