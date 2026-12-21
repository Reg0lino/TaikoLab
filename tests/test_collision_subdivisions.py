import unittest
from pathlib import Path
from dataclasses import replace

from taikolab.arranger.collision_subdivisions import refine_collision_slots
from taikolab.arranger.drum_coverage import DrumCoverageAudit
from taikolab.arranger.difficulty import build_course
from taikolab.arranger.quantizer import MeasureSlot, time_to_measure_slot
from taikolab.arranger.section_builder import MeasurePlan
from taikolab.config import AppConfig, GenrePreset, GlobalSettings, HoriProfile
from taikolab.schemas import DrumHit, SongAnalysis, SongOverrides, DifficultyRuleOverride


def hits_at(*times, source="tab"):
    return [DrumHit(time_sec=t,drum_class=("kick" if i%2==0 else "snare"),
                    velocity=.8,source=source) for i,t in enumerate(times)]


class CollisionTests(unittest.TestCase):
    def fixture(self,policy="strict",difficulty="oni",grid=16):
        slots=[MeasureSlot(0,0,1.2,200,4,4,grid)]
        plans=[MeasurePlan(0,"drums",difficulty=difficulty,course_source_mode="drums")]
        ov=SongOverrides(song_id="test",difficulty_overrides={
            difficulty:DifficultyRuleOverride(follow_mode="drums",source_policy=policy)})
        return slots,plans,ov

    def test_mixed_triplet_pair_resolved_without_mutating_geometry(self):
        s,p,o=self.fixture()
        new,changes=refine_collision_slots(s,p,hits_at(.05,.1,.3,.6),o,"oni")
        self.assertEqual(s[0].grid_size,16)
        self.assertEqual(new[0],replace(s[0],grid_size=48))
        self.assertEqual(changes,[{"bar":1,"old_grid":16,"new_grid":48,"split_collision_cells":1}])

    def test_true_flam_and_simultaneous_onsets_not_split(self):
        s,p,o=self.fixture()
        for hits in (hits_at(.075,.075,.3),hits_at(.07,.08,.3)):
            with self.subTest(hits=hits):
                self.assertEqual(refine_collision_slots(s,p,hits,o,"oni")[1],[])

    def test_close_limb_pair_coalesces_while_later_attack_separates(self):
        s,p,o=self.fixture()
        new,changes=refine_collision_slots(s,p,hits_at(.05,.055,.1),o,"oni")
        self.assertTrue(changes)
        self.assertEqual(time_to_measure_slot(.05,new),time_to_measure_slot(.055,new))
        self.assertNotEqual(time_to_measure_slot(.05,new),time_to_measure_slot(.1,new))

    def test_off_lattice_pair_not_promoted(self):
        s,p,o=self.fixture()
        self.assertEqual(refine_collision_slots(s,p,hits_at(.052,.112,.3),o,"oni")[1],[])

    def test_uncontested_core_position_protected(self):
        s,p,o=self.fixture()
        # .31 is not supported on the old quantized cell after expansion to 48.
        self.assertEqual(refine_collision_slots(s,p,hits_at(.05,.1,.316),o,"oni")[1],[])

    def test_manual_edits_legacy_audio_and_lower_course(self):
        s,p,o=self.fixture()
        o.note_edits={"oni:0:1":1}
        self.assertEqual(refine_collision_slots(s,p,hits_at(.05,.1),o,"oni")[1],[])
        for policy,diff,source in (("preferred","oni","tab"),("strict","hard","tab"),("strict","oni","adtof")):
            s,p,o=self.fixture(policy,diff)
            self.assertEqual(refine_collision_slots(s,p,hits_at(.05,.1,source=source),o,diff)[1],[])

    def test_full_course_recovers_mixed_grid_notes(self):
        s,p,o=self.fixture()
        h=hits_at(.05,.1,.3,.6)
        a=SongAnalysis(song_id="test",title="test",duration_sec=1.2,audio_path="unused.wav",drum_hits=h)
        cfg=AppConfig(root_dir=Path("."),settings=GlobalSettings(),hori=HoriProfile(),
                      preset=GenrePreset(name="test",fold_blasts_to_rolls=False,enable_big_notes=False))
        audit=DrumCoverageAudit()
        chart=build_course(a,s,"oni",cfg,o,audit=audit)
        r=audit.report()
        self.assertEqual(r["core_target_cells"],4)
        self.assertEqual(r["stage_coverage"]["final"]["core"],4)
        self.assertEqual(r["core_distinct_onset_collision_cells"],0)
        self.assertEqual(len(chart.measures[0].notes),48)
        self.assertEqual(s[0].grid_size,16)
        self.assertEqual(chart.measures[0].end_sec,1.2)
        self.assertEqual(len(r["grid_refinements"]),1)

if __name__=="__main__":
    unittest.main()
