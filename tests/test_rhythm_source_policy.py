"""Focused regression tests for explicit source control in chart generation."""
import unittest
from pathlib import Path

from taikolab.arranger.quantizer import MeasureSlot, build_base_and_warped_slots
from taikolab.arranger.chart_rebuild import geometry, rebuild_locked_chart
from taikolab.arranger.section_builder import (
    auto_build_sections, build_measure_plans, source_allowed_at_time,
    resolve_follow_mode_at_time,
)
from taikolab.arranger.rhythm_sources import MODES
from taikolab.arranger.mapper_drums import map_drum_hits
from taikolab.arranger.mapper_vocals import map_vocal_cadence, weave_hybrid_vocal_hooks
from taikolab.arranger.mapper_fusion import apply_guitar_fusion
from taikolab.arranger.difficulty import build_course
from taikolab.config import AppConfig, GlobalSettings, HoriProfile, GenrePreset
from taikolab.schemas import (
    DifficultyRuleOverride, DrumHit, OnsetEvent, EnergyPoint, SongAnalysis, SongOverrides,
    SectionOverride, SectionDifficultyRule, BeatEvent, TempoRegion, TaikoChart,
)


def fixture(mode="drums", policy="strict", *, honor=True, section=None, blend="simultaneous"):
    cfg = AppConfig(root_dir=Path("."), settings=GlobalSettings(), hori=HoriProfile(),
                    preset=GenrePreset(name="test"))
    slots = [MeasureSlot(i, 2*i, 2*(i+1), 120, 4, 4, 16) for i in range(8)]
    a = SongAnalysis(song_id="test", title="Test", audio_path="dummy.wav", duration_sec=16,
        drum_hits=[DrumHit(time_sec=2*i+.25, drum_class="snare", source="tab") for i in range(1,8)],
        vocal_events=[OnsetEvent(time_sec=2*i+.75, strength=.95, duration_sec=.8) for i in range(8)],
        guitar_events=[OnsetEvent(time_sec=2*i+1.25, strength=.95) for i in range(8)],
        energy_curve=[EnergyPoint(time_sec=2*i+.5, guitar_rms=.1) for i in range(8)])
    sec = section or SectionOverride(start_sec=0, end_sec=16, label="Verse", follow_mode="vocals")
    ov = SongOverrides(song_id="test", sections=[sec], section_phrase_variety=1,
                       default_blend_style=blend, default_phrasing_lead="vocals",
                       difficulty_overrides={"oni": DifficultyRuleOverride(
                           follow_mode=mode, source_policy=policy, honor_section_sources=honor)})
    return cfg, slots, a, ov


class RhythmSourceTests(unittest.TestCase):
    def test_strict_drums_overrides_hardcoded_sections_and_variation(self):
        cfg, slots, a, ov = fixture(blend="alt_2bar")
        plans = build_measure_plans(slots, a, "oni", cfg, ov)
        self.assertTrue(all(p.follow_mode == "drums" for p in plans))
        self.assertTrue(all(p.blend_style == "simultaneous" for p in plans))
        self.assertFalse(plans[0].low_energy_guitar)
        course = build_course(a, slots, "oni", cfg, ov)
        self.assertFalse(any(course.measures[0].notes))
        self.assertTrue(any(course.measures[1].notes))

    def test_every_combination_is_a_hard_limit(self):
        for mode, permitted in MODES.items():
            with self.subTest(mode=mode):
                cfg, slots, a, ov = fixture(mode)
                plans = build_measure_plans(slots, a, "oni", cfg, ov)
                for plan in plans:
                    for name in ("drums", "guitar", "vocals"):
                        self.assertEqual(source_allowed_at_time(name, 2*plan.measure_idx+0.5, plan, ov),
                                         name in MODES[plan.follow_mode])
                    self.assertLessEqual(MODES[plan.follow_mode], permitted)
                drum = map_drum_hits(a.drum_hits, slots, plans, cfg, ov)
                vocals = map_vocal_cadence(a.vocal_events, a.drum_hits, slots, plans, cfg, ov)
                fused = weave_hybrid_vocal_hooks({**drum, **vocals}, a.vocal_events, slots, plans, cfg, ov)
                fused = apply_guitar_fusion(fused, a.guitar_events, slots, plans, cfg, ov)
                for c in fused.values():
                    source = ("drums" if c.source.startswith(("drum:", "vocal_anchor:"))
                              else "guitar" if c.source.startswith("guitar") else "vocals")
                    self.assertIn(source, permitted)

    def test_preferred_fallback_only_in_empty_selected_bars(self):
        cfg, slots, a, ov = fixture(policy="preferred")
        plans = build_measure_plans(slots, a, "oni", cfg, ov)
        self.assertNotEqual(plans[0].follow_mode, "drums")
        self.assertTrue(all(p.follow_mode == "drums" for p in plans[1:]))

    def test_explicit_section_exception_and_rebuild_override(self):
        sec = SectionOverride(start_sec=0,end_sec=16,follow_mode="vocals",source_policy="strict")
        for honor in (True, False):
            cfg, slots, a, ov = fixture(section=sec, honor=honor)
            plans = build_measure_plans(slots, a, "oni", cfg, ov)
            self.assertEqual(plans[0].follow_mode, "vocals" if honor else "drums")

    def test_per_difficulty_manual_exception(self):
        sec = SectionOverride(start_sec=0,end_sec=16,follow_mode="guitar",
            difficulty_rules={"oni": SectionDifficultyRule(follow_mode="vocals",source_policy="strict")})
        cfg, slots, a, ov = fixture(section=sec)
        self.assertEqual(build_measure_plans(slots,a,"oni",cfg,ov)[0].follow_mode,"vocals")

    def test_midbar_exact_section(self):
        cfg, slots, a, ov = fixture(section=SectionOverride(start_sec=0,end_sec=.8,
            follow_mode="vocals",source_policy="strict"))
        p = build_measure_plans(slots,a,"oni",cfg,ov)[0]
        self.assertEqual(resolve_follow_mode_at_time(.75,p,ov),"vocals")
        self.assertEqual(resolve_follow_mode_at_time(1.25,p,ov),"drums")
        self.assertFalse(source_allowed_at_time("guitar",1.25,p,ov))

    def test_mixed_blend_never_adds_disallowed_lead(self):
        cfg, slots, a, ov = fixture("hybrid", blend="alt_2bar")
        plans = build_measure_plans(slots,a,"oni",cfg,ov)
        self.assertEqual({p.follow_mode for p in plans},{"drums","guitar"})

    def test_generated_sections_inherit_course(self):
        cfg, slots, a, ov = fixture()
        secs = auto_build_sections(a,slots,ov)
        self.assertTrue(secs)
        self.assertTrue(all(s.difficulty_rules["oni"].follow_mode=="auto" for s in secs))

    def test_legacy_projects_keep_section_rules(self):
        cfg, slots, a, ov = fixture(policy=None)
        plans = build_measure_plans(slots,a,"oni",cfg,ov)
        self.assertIsNone(plans[0].rhythm_sources)
        self.assertEqual(plans[0].follow_mode,"vocals")

    def test_locked_rebuild_changes_notes_not_geometry(self):
        cfg, slots, a, ov = fixture(policy=None)
        a.beats = [BeatEvent(time_sec=2*i, is_downbeat=True) for i in range(8)]
        a.tempo_regions = [TempoRegion(start_sec=0, end_sec=16, bpm=120)]
        a.drum_hits = [h for h in a.drum_hits if h.time_sec >= 4]
        base, warped = build_base_and_warped_slots(a, ov)
        initial = build_course(a, warped, "oni", cfg, ov, base_slots=base)
        other = build_course(a, warped, "hard", cfg, ov, base_slots=base)
        chart = TaikoChart(title="Test", wave_filename="dummy.wav", base_bpm=120,
                           courses=[initial,other])
        ov.difficulty_overrides["oni"].source_policy = "strict"
        new, _ = rebuild_locked_chart(a, cfg, ov, chart, ["oni"])
        self.assertEqual([geometry(m) for m in initial.measures],
                         [geometry(m) for m in new.courses[0].measures])
        self.assertEqual(new.courses[1], other)
        self.assertFalse(any(new.courses[0].measures[0].notes))

    def test_analysis_never_modified(self):
        cfg, slots, a, ov = fixture()
        before = a.model_dump_json()
        build_course(a,slots,"oni",cfg,ov)
        self.assertEqual(a.model_dump_json(),before)


if __name__ == "__main__":
    unittest.main()
