"""A2.2 compatibility projections; no engine changes."""
import itertools
import unittest

from taikolab.arranger.rhythm_sources import MODES, ORDER, select_mode
from taikolab.schemas import MidiTrackRouting
from taikolab.source_intent_compat import (
    project_legacy_sources, project_midi_route, project_portable_recipe,
)

SHA = "a" * 64
ROWS = [
    {"id": "t0:ch9", "role": "drums"},
    {"id": "t1:ch0", "role": "bass"},
    {"id": "t2:ch0", "role": "bass"},
    {"id": "t3:ch1", "role": "vocals"},
    {"id": "t4:ch2", "role": "guitar"},
]


class CompatibilityTests(unittest.TestCase):
    def test_legacy_strict_all_ordinary_modes(self):
        for mode, roles in MODES.items():
            if mode == "chaos_roll":
                continue
            with self.subTest(mode=mode):
                p = project_legacy_sources(mode, "strict")
                self.assertEqual(set(p.intent.authorization.roles), roles)
                self.assertEqual(p.intent.fallback, "never")
                self.assertEqual(p.evidence_domain, "legacy_aggregate")
                self.assertTrue(p.legacy_execution_required)

    def test_preferred_fallback_matches_legacy_source_pool(self):
        # Compare the intended pool (before any future engine integration)
        # against the actual old mode selector across all activity subsets.
        for mode, selected in MODES.items():
            if mode == "chaos_roll":
                continue
            p = project_legacy_sources(mode, "preferred")
            intent = p.intent
            for bits in itertools.product((False, True), repeat=len(ORDER)):
                present = frozenset(r for r, flag in zip(ORDER, bits) if flag)
                primary = set(intent.primary_roles or intent.authorization.roles)
                pool = primary & present
                if not pool and intent.fallback == "when_primary_absent":
                    pool = set(intent.authorization.roles) & present
                with self.subTest(mode=mode, present=present):
                    actual = MODES[select_mode("preferred", mode, present)] & present
                    self.assertEqual(pool, actual)

    def test_automatic_unmarked_and_special_not_guessed(self):
        for mode, policy in (("drums", None), ("auto", "strict"),
                             ("drums", "automatic"), ("chaos_roll", "strict"),
                             (None, "preferred")):
            with self.subTest(mode=mode, policy=policy):
                p = project_legacy_sources(mode, policy)
                self.assertIsNone(p.intent)
                self.assertTrue(p.legacy_execution_required)

    def test_legacy_instrument_lead_not_broadened(self):
        p = project_legacy_sources("hybrid", "strict", blend_style="alt_2bar",
                                   phrasing_lead="instruments")
        self.assertEqual(p.intent.lead_roles, ("guitar",))
        self.assertEqual(p.intent.blend, "alt_2bar")
        self.assertNotIn("bass", p.intent.authorization.roles)
        self.assertIn("fidelity_not_inferred", p.reason_codes)

    def test_route_identity_and_inactive_weights(self):
        route = MidiTrackRouting(
            sha256=SHA, selected_ids=["t1:ch0", "t0:ch9"],
            role_weights={"bass": 50, "drums": 0, "vocals": 90},
            track_weights={"t1:ch0": 60, "t2:ch0": 80},
            blend_mode="adaptive_handoff", instrument_development=90,
            instrument_phrasing=45, sustain_rolls=25, handoff_support=70,
        )
        before = route.model_dump()
        p = project_midi_route(route, inventory_sha256=SHA, tracks=ROWS)
        intent = p.intent
        self.assertTrue(p.legacy_execution_required)
        self.assertEqual(p.evidence_domain, "midi_tracks")
        self.assertEqual(intent.blend, "adaptive_handoff")
        self.assertEqual(intent.authorization.midi.track_ids, tuple(route.selected_ids))
        self.assertEqual(set(intent.authorization.roles), {"drums", "bass"})
        self.assertAlmostEqual(intent.nominal_inclusion(
            "bass", track_id="t1:ch0", source_sha256=SHA), .30)
        self.assertEqual(intent.nominal_inclusion(
            "drums", track_id="t0:ch9", source_sha256=SHA), 0)
        self.assertEqual(intent.nominal_inclusion(
            "bass", track_id="t2:ch0", source_sha256=SHA), 0)
        self.assertIn("inactive_weights_retained_in_original", p.reason_codes)
        self.assertEqual(MidiTrackRouting.model_validate_json(p.midi_route_json).model_dump(),
                         before)
        self.assertEqual(route.model_dump(), before)

    def test_route_fail_closed(self):
        route = MidiTrackRouting(sha256=SHA, selected_ids=["t1:ch0"])
        for sha, rows in (
            ("b"*64, ROWS), (SHA, [ROWS[0]]), (SHA, []),
            (SHA, [ROWS[1], ROWS[1]]),
            (SHA, [{"id": "t1:ch0", "role": "piano"}]),
            (SHA, [{"id": "bad", "role": "bass"}, ROWS[1]]),
        ):
            with self.subTest(sha=sha, rows=rows), self.assertRaises(ValueError):
                project_midi_route(route, inventory_sha256=sha, tracks=rows)

    def test_portable_profile_resolves_current_tracks(self):
        recipe = {"role_weights": {"bass": 70, "vocals": 0, "drums": 100},
                  "required_roles": ["bass"], "min_families": 2,
                  "instrument_development": 60}
        p = project_portable_recipe(recipe, inventory_sha256=SHA, tracks=ROWS)
        self.assertEqual(p.intent.authorization.midi.track_ids,
                         ("t0:ch9", "t1:ch0", "t2:ch0"))
        self.assertEqual(set(p.intent.authorization.roles), {"drums", "bass"})
        self.assertEqual(MidiTrackRouting.model_validate_json(
            p.midi_route_json).instrument_development, 60)
        self.assertIn("portable_recipe_resolved_against_current_inventory", p.reason_codes)

    def test_portable_profile_insufficient_families(self):
        recipe = {"role_weights": {"bass": 70, "drums": 100},
                  "required_roles": ["bass"], "min_families": 2}
        with self.assertRaises(ValueError):
            project_portable_recipe(recipe, inventory_sha256=SHA, tracks=[ROWS[0]])

    def test_inventory_more_than_selection_limit(self):
        # Inventory size is not limited to the maximum selected entries.
        rows = [{"id": f"t{i}:ch0", "role": "bass"} for i in range(513)]
        route = MidiTrackRouting(sha256=SHA, selected_ids=["t0:ch0"])
        p = project_midi_route(route, inventory_sha256=SHA, tracks=rows)
        self.assertEqual(p.intent.authorization.midi.track_ids, ("t0:ch0",))


if __name__ == "__main__":
    unittest.main()
