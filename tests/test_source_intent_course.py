"""A3 end-to-end course tests using entirely synthetic MIDI evidence."""
import unittest
from contextlib import redirect_stdout
from fractions import Fraction
from io import StringIO
from unittest.mock import patch

from taikolab.arranger.difficulty import build_course
from taikolab.schemas import SongOverrides, SectionOverride, SectionDifficultyRule, DifficultyRuleOverride
from taikolab.source_intent import SourceAuthorization, SourceIntentV1, MidiSelection, RoleWeight
from test_sprint15h_section_routing import fixture, row, route, BASS, DRUMS, GUITAR, DIGEST


def hits(chart):
    return {(i,Fraction(j,len(m.notes))):n for i,m in enumerate(chart.measures)
            for j,n in enumerate(m.notes) if n in (1,2,3,4)}


def intent(roles=("bass",), **kwargs):
    return SourceIntentV1(authorization=SourceAuthorization(roles=roles), **kwargs)


class IntentCourseTests(unittest.TestCase):
    def setUp(self):
        self.cfg,self.slots,self.analysis,self.data=fixture()
        self.data["tracks"]=[
            row(BASS,"bass",[(2*i+t,120,.1) for i in (0,1,3) for t in (0,.5,1,1.5)]),
            row(DRUMS,"drums",[(2*i+.25,120,.1) for i in range(4)]),
            row(GUITAR,"guitar",[(2*i+.375,120,.1) for i in range(4)]),
        ]
        self.ov=SongOverrides(song_id="synthetic",midi_routing=route(DRUMS),
            groove_triple_density_by_course={"oni":1.0},
            groove_double_density_by_course={"oni":0.0},
            groove_quad_density_by_course={"oni":0.0},
            groove_stream_density_by_course={"oni":0.0},
            rhythm_speed_mode="mixed", max_nps_oni=12,
            fill_roll_density_by_course={"oni":1.0},
            difficulty_overrides={"oni":DifficultyRuleOverride(follow_mode="drums",source_policy="strict")})

    def build(self, value=None, strength=0, course="oni"):
        with patch("taikolab.arranger.midi_routing.references",return_value=self.data), redirect_stdout(StringIO()):
            return build_course(self.analysis,self.slots,course,self.cfg,self.ov,
                               source_intent=value,development_strength=strength)

    def test_explicit_authorization_overrides_legacy_source_but_not_saved_settings(self):
        original=self.ov.model_dump_json()
        source=self.build(intent())
        report=source.build_report["midi_routing"]
        self.assertEqual(report["mode"],"source_intent_v1")
        self.assertGreater(report["tracks"][BASS]["weighted"],0)
        self.assertEqual(report["tracks"][DRUMS]["weighted"],0)
        self.assertEqual(report["tracks"][GUITAR]["weighted"],0)
        self.assertTrue(hits(source))
        self.assertEqual(report["unattributed_generated_hits"],0)
        self.assertFalse(any(source.measures[2].notes))
        self.assertTrue(all(n in (0,1,2,3,4) for m in source.measures for n in m.notes))
        self.assertEqual(self.ov.model_dump_json(),original)
        old=self.build()
        self.assertEqual(old.build_report["midi_routing"]["mode"],"weighted_midi_tracks")
        self.assertGreater(old.build_report["midi_routing"]["tracks"][DRUMS]["weighted"],0)

    def test_development_independent_of_source_strictness(self):
        plain=self.build(intent())
        developed=self.build(intent(fidelity="develop"),100)
        self.assertEqual(hits(plain),{k:v for k,v in hits(developed).items() if k in hits(plain)})
        self.assertGreater(len(hits(developed)),len(hits(plain)))
        self.assertGreater(developed.build_report["midi_routing"]["instrument_development"]["retained"],0)
        self.assertEqual(sum(r["added"] for r in developed.build_report["bars"]),len(hits(developed))-len(hits(plain)))
        self.assertEqual(sum(r["removed"] for r in developed.build_report["bars"]),0)
        self.assertFalse(any(developed.measures[2].notes))
        self.assertEqual([(m.start_sec,m.end_sec,m.numerator,m.denominator,m.bpm) for m in plain.measures],
                         [(m.start_sec,m.end_sec,m.numerator,m.denominator,m.bpm) for m in developed.measures])
        self.assertEqual(hits(plain),hits(self.build(intent(fidelity="develop"),0)))

    def test_revoice_keeps_hit_positions_and_has_real_effect(self):
        self.data["tracks"]=[row(BASS,"bass",[(2*i+t,120,.1) for i in range(4) for t in (.5,.625,.75)])]
        self.ov.groove_don_kat_balance=1.0
        self.ov.groove_triple_complexity=1.0
        a=self.build(intent())
        b=self.build(intent(fidelity="revoice"))
        self.assertEqual(hits(a).keys(),hits(b).keys())
        self.assertNotEqual(hits(a),hits(b))
        self.assertTrue(all(m.notes==n.notes for m,n in zip(b.measures,self.build(intent(fidelity="revoice")).measures)))

    def test_local_fallback_and_silence_are_reported(self):
        a=self.build(intent(("bass","drums"),primary_roles=("bass",),fallback="when_primary_absent"))
        r=a.build_report["midi_routing"]
        self.assertEqual([item["status"] for item in r["source_intent"]["activity"]],
                         ["primary","primary","fallback","primary"])
        self.assertTrue(any(a.measures[2].notes))
        self.assertEqual(r["tracks"][DRUMS]["after_activity"],1)
        quiet=self.build(intent(role_weights=(RoleWeight(role="bass",percent=0),)))
        self.assertFalse(hits(quiet))

    def test_late_attack_does_not_cross_fallback_boundary(self):
        self.data["tracks"]=[row(BASS,"bass",[(1.99,120,.1)]),row(DRUMS,"drums",[(2.5,120,.1)])]
        a=self.build(intent(("bass","drums"),primary_roles=("bass",),fallback="when_primary_absent"))
        self.assertNotIn((1,Fraction(0)),hits(a))
        self.assertEqual(a.build_report["midi_routing"]["source_intent"]["boundary_quantization_rejections"],1)

    def test_manual_edit_survives_source_silence(self):
        self.ov.note_edits={"oni:2:4":4}
        a=self.build(intent(fidelity="develop"),100)
        self.assertEqual(a.measures[2].notes[4],4)

    def test_invalid_or_unimplemented_requests_fail_explicitly(self):
        for value,strength in ((intent(blend="adaptive_handoff"),0),(intent(lead_roles=("bass",)),0),
                               (intent(),1),(intent(fidelity="develop"),101),(intent(fidelity="develop"),True),
                               (intent(fidelity="develop"),-1),(None,1)):
            with self.subTest(value=value,strength=strength), self.assertRaises(ValueError):
                self.build(value,strength)
        self.ov.sections=[SectionOverride(start_sec=0,end_sec=2,difficulty_rules={
            "oni":SectionDifficultyRule(midi_routing_mode="tracks",midi_routing=route(DRUMS))})]
        with self.assertRaisesRegex(ValueError,"explicit section"):
            self.build(intent())

    def test_all_courses_and_roles_can_preserve_selected_attacks(self):
        for role in ("drums","bass","guitar","keys","vocals","percussion","other"):
            self.data["tracks"]=[row(BASS,role,[(.5,120,.1),(2.5,120,.1)])]
            for course in ("easy","normal","hard","oni","ura"):
                with self.subTest(role=role,course=course):
                    c=self.build(intent((role,)),course=course)
                    self.assertTrue(hits(c))
                    self.assertEqual(c.build_report["midi_routing"]["unattributed_generated_hits"],0)
                    self.assertFalse(any(c.measures[2].notes))
                    self.assertFalse(any(c.measures[3].notes))

    def test_phrase_focus_and_strength_threshold_are_explicit(self):
        self.data["tracks"]=[row(BASS,"bass",[(.5,20,.1)]),
                             row(DRUMS,"drums",[(.5,120,.1)])]
        self.ov.guitar_min_strength=0
        c=self.build(intent(("bass","drums"),blend="phrase_focus"))
        r=c.build_report["midi_routing"]
        self.assertEqual(r["blend_mode"],"phrase_focus")
        self.assertEqual(r["tracks"][BASS]["eligible"],1)
        self.assertTrue(r["phrase_leads"])
        self.ov.guitar_min_strength=.5
        c=self.build(intent(("bass","drums"),blend="phrase_focus"))
        self.assertEqual(c.build_report["midi_routing"]["tracks"][BASS]["eligible"],0)

    def test_exact_inventory_mismatch_fails(self):
        x=SourceIntentV1(authorization=SourceAuthorization(roles=("bass",),
                       midi=MidiSelection(sha256="b"*64,track_ids=(BASS,))))
        with self.assertRaises(ValueError):
            self.build(x)


if __name__=="__main__":
    unittest.main()
