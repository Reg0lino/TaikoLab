"""A5 scope resolution, single-pass selection and fidelity."""
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
from dataclasses import replace

from taikolab.arranger.difficulty import build_course
from taikolab.arranger.source_scope import CourseSourceScopes, SectionSourceScope
from taikolab.source_intent_resolver import SourceScopeRule, SourceIntentAdjustment
from taikolab.source_intent import RoleWeight, SourceAuthorization, SourceIntentV1, MidiSelection
from taikolab.schemas import SectionOverride
from test_source_intent_course import intent, hits
from test_sprint15h_section_routing import row, BASS, DRUMS, GUITAR
from test_unified_source_patterns import setup_case, configure


def replacement(value):
    return SourceScopeRule(mode="replace",intent=value)


def section(index,start,end,shared=None,course=None):
    return SectionSourceScope(section_index=index,start_sec=start,end_sec=end,shared=shared,course=course)


class ScopedIntentTests(unittest.TestCase):
    def setUp(self):
        self.c=setup_case(bpm=90,bars=8)
        self.dur=self.c.slots[0].end_sec
        self.c.ov.sections=[SectionOverride(start_sec=2*self.dur,end_sec=4*self.dur),
                            SectionOverride(start_sec=4*self.dur,end_sec=6*self.dur)]
        self.c.data["tracks"]=[
            row(BASS,"bass",[(i*self.dur+j*self.dur/4,120,.1) for i in range(8) for j in range(4)]),
            row(DRUMS,"drums",[(i*self.dur+.5*self.dur,120,.1) for i in range(8)]),
            row(GUITAR,"guitar",[(i*self.dur+.75*self.dur,120,.1) for i in range(8)])]
        configure(self.c,triple=1.)

    def build(self,scopes,strength=0,base=None,base_slots=None):
        c=self.c
        with patch("taikolab.arranger.midi_routing.references",return_value=c.data),redirect_stdout(StringIO()):
            return build_course(c.analysis,c.slots,"oni",c.cfg,c.ov,base_slots=base_slots,
                source_intent=base or intent(),source_scopes=scopes,development_strength=strength)

    def test_scope_precedence_and_silence(self):
        scopes=CourseSourceScopes(course=replacement(intent(("drums",))),sections=(
            section(0,2*self.dur,4*self.dur,replacement(intent(("guitar",))),
                    replacement(intent(("bass",),role_weights=(RoleWeight(role="bass",percent=0),)))),
            section(1,4*self.dur,6*self.dur,replacement(intent(("guitar",))))))
        chart=self.build(scopes)
        r=chart.build_report["midi_routing"]
        self.assertEqual(r["mode"],"scoped_source_intent_v1")
        self.assertEqual([tuple(z["effective"]["authorization"]["roles"]) for z in r["source_intent"]["zones"]],
                         [("drums",),("bass",),("guitar",),("drums",)])
        self.assertTrue(all(not any(chart.measures[i].notes) for i in (2,3)))
        self.assertEqual(r["tracks"][DRUMS]["weighted"],4)
        self.assertEqual(r["tracks"][GUITAR]["weighted"],2)
        self.assertEqual(r["tracks"][BASS]["weighted"],0)
        self.assertEqual(r["tracks"][DRUMS]["source_attacks"],8)
        self.assertEqual(r["unattributed_generated_hits"],0)
        self.assertEqual(r["tracks"][DRUMS]["authorization"],"varies_by_scope")

    def test_fidelity_per_section_and_manual_edits(self):
        scopes=CourseSourceScopes(sections=(
            section(0,2*self.dur,4*self.dur,replacement(intent(fidelity="develop"))),
            section(1,4*self.dur,6*self.dur,replacement(intent(fidelity="revoice")))))
        self.c.ov.note_edits={"oni:3:2":4}
        original=self.c.ov.model_dump_json()
        baseline=self.build(scopes,0)
        developed=self.build(scopes,100)
        additions=hits(developed).keys()-hits(baseline).keys()
        self.assertTrue(additions)
        self.assertEqual({i for i,_ in additions},{2})
        self.assertEqual(developed.measures[3].notes[2],4)
        self.assertEqual(self.c.ov.model_dump_json(),original)
        self.assertEqual([(m.start_sec,m.end_sec,m.numerator,m.denominator) for m in baseline.measures],
                         [(m.start_sec,m.end_sec,m.numerator,m.denominator) for m in developed.measures])

    def test_local_quota_and_fallback(self):
        self.c.data["tracks"]=[row(BASS,"bass",[(self.dur*2+.25,120,.1),(self.dur*2+.5,120,.1)]),
                               row(DRUMS,"drums",[(self.dur*i+.5,120,.1) for i in range(8)])]
        base=intent(("bass","drums"),primary_roles=("bass",),fallback="when_primary_absent")
        adj=SourceScopeRule(mode="adjust",adjustment=SourceIntentAdjustment(
            role_weights=(RoleWeight(role="bass",percent=50),)))
        scopes=CourseSourceScopes(sections=(section(0,2*self.dur,4*self.dur,adj),))
        chart=self.build(scopes,base=base)
        r=chart.build_report["midi_routing"]
        self.assertEqual(r["tracks"][BASS]["weighted"],1)
        self.assertEqual(r["tracks"][DRUMS]["weighted"],7)
        self.assertEqual(r["source_intent"]["activity"][2]["status"],"primary")

    def test_phrase_focus_does_not_leak_to_simultaneous_scope(self):
        scopes=CourseSourceScopes(sections=(
            section(0,2*self.dur,4*self.dur,replacement(intent(("bass","drums"),blend="phrase_focus"))),))
        r=self.build(scopes).build_report["midi_routing"]
        self.assertTrue(r["phrase_leads"])
        self.assertEqual({x["first_bar"] for x in r["phrase_leads"]},{3})

    def test_stale_timing_legacy_shadow_and_overlap_rejected(self):
        stale=CourseSourceScopes(sections=(section(0,0,1,replacement(intent())),))
        with self.assertRaisesRegex(ValueError,"timing changed"):self.build(stale)
        legacy=CourseSourceScopes(sections=(section(0,2*self.dur,4*self.dur,SourceScopeRule(mode="legacy")),))
        with self.assertRaisesRegex(ValueError,"Legacy source shadow"):self.build(legacy)
        ignored=stale.model_copy(update={"honor_section_sources":False})
        self.assertTrue(hits(self.build(ignored)))
        self.c.ov.sections.append(SectionOverride(start_sec=2*self.dur,end_sec=4*self.dur))
        with self.assertRaisesRegex(ValueError,"Overlapping sections"):self.build(CourseSourceScopes())

    def test_scope_inventory_mismatch_fails_even_if_silent(self):
        wrong=SourceIntentV1(authorization=SourceAuthorization(roles=("bass",),
            midi=MidiSelection(sha256="b"*64,track_ids=(BASS,))))
        self.c.data["tracks"][0]["events"]=[]
        scopes=CourseSourceScopes(sections=(section(0,2*self.dur,4*self.dur,replacement(wrong)),))
        with self.assertRaises(ValueError):self.build(scopes)

    def test_scope_uses_warped_output_ownership_and_source_clock(self):
        base=list(self.c.slots)
        self.c.slots=[replace(s,start_sec=s.start_sec+1,end_sec=s.end_sec+1) for s in base]
        self.c.ov.sections=[SectionOverride(start_sec=2*self.dur+1,end_sec=4*self.dur+1)]
        scopes=CourseSourceScopes(sections=(section(0,2*self.dur+1,4*self.dur+1,replacement(intent(("drums",)))),))
        chart=self.build(scopes,base_slots=base)
        r=chart.build_report["midi_routing"]
        self.assertEqual(r["tracks"][DRUMS]["weighted"],2)
        self.assertEqual(r["tracks"][BASS]["weighted"],24)
        self.assertEqual([m.start_sec for m in chart.measures],[s.start_sec for s in self.c.slots])

    def test_single_global_spacing_pass_at_boundary(self):
        # Two authorized attacks straddle one scope boundary. Their quantized
        # timestamps are 0.167s apart; the global min-gap is deliberately larger.
        self.c.cfg.hori.min_gap_ms_oni=200
        boundary=2*self.dur
        self.c.data["tracks"]=[row(BASS,"bass",[(boundary-self.dur/16,120,.1)]),
                               row(DRUMS,"drums",[(boundary,120,.1)])]
        scopes=CourseSourceScopes(sections=(section(0,boundary,4*self.dur,replacement(intent(("drums",)))),))
        chart=self.build(scopes)
        self.assertEqual(len(hits(chart)),1)
