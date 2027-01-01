"""A2.1: source intent is validated but does not change the legacy pipeline."""
import unittest

from pydantic import ValidationError

from taikolab.schemas import ChartControlSettings, SongOverrides
from taikolab.source_intent import (
    MidiSelection, RoleWeight, SourceAuthorization, SourceIntentV1, TrackWeight,
)

SHA = "a" * 64
OTHER_SHA = "b" * 64
TRACK = "t0:ch9"
BASS = "t1:ch0"


def exact():
    return SourceAuthorization(
        roles=("drums", "bass"),
        midi=MidiSelection(sha256=SHA, track_ids=(TRACK, BASS)),
    )


class SourceIntentTests(unittest.TestCase):
    def test_all_seven_roles(self):
        roles = ("drums", "bass", "guitar", "keys", "vocals", "percussion", "other")
        selection = SourceAuthorization(roles=roles)
        for role in roles:
            self.assertTrue(selection.permits(role))
        self.assertFalse(selection.permits("unknown"))

    def test_strict_role_boundary_independent_of_fidelity(self):
        auth = SourceAuthorization(roles=("bass",))
        for fidelity in ("preserve", "revoice", "develop"):
            intent = SourceIntentV1(authorization=auth, fidelity=fidelity)
            with self.subTest(fidelity=fidelity):
                self.assertEqual(intent.nominal_inclusion("bass"), 1)
                self.assertEqual(intent.nominal_inclusion("drums"), 0)
                self.assertEqual(intent.fallback, "never")

    def test_exact_selection_requires_both_id_and_sha(self):
        auth = exact()
        self.assertTrue(auth.permits("drums", track_id=TRACK, source_sha256=SHA))
        self.assertFalse(auth.permits("drums", track_id=TRACK))
        self.assertFalse(auth.permits("drums", track_id=TRACK, source_sha256=OTHER_SHA))
        self.assertFalse(auth.permits("drums", track_id="t2:ch9", source_sha256=SHA))
        self.assertFalse(auth.permits("vocals", track_id=TRACK, source_sha256=SHA))
        self.assertFalse(auth.permits("drums", source_sha256=SHA))

    def test_weights_multiply_but_do_not_grant_authorization(self):
        intent = SourceIntentV1(
            authorization=exact(),
            role_weights=(RoleWeight(role="bass", percent=50),),
            track_weights=(TrackWeight(track_id=BASS, percent=60),),
        )
        self.assertAlmostEqual(
            intent.nominal_inclusion("bass", track_id=BASS, source_sha256=SHA), .30
        )
        self.assertEqual(
            intent.nominal_inclusion("drums", track_id=TRACK, source_sha256=SHA), 1
        )
        self.assertEqual(
            intent.nominal_inclusion("bass", track_id=BASS, source_sha256=OTHER_SHA), 0
        )

    def test_zero_weight_not_eligible_but_remains_authorized(self):
        intent = SourceIntentV1(
            authorization=exact(),
            role_weights=(RoleWeight(role="bass", percent=0),),
            track_weights=(TrackWeight(track_id=TRACK, percent=0),),
        )
        for role, track in (("bass", BASS), ("drums", TRACK)):
            self.assertTrue(intent.authorization.permits(
                role, track_id=track, source_sha256=SHA
            ))
            self.assertEqual(intent.nominal_inclusion(
                role, track_id=track, source_sha256=SHA
            ), 0)

    def test_fallback_requires_explicit_alternative(self):
        intent = SourceIntentV1(
            authorization=exact(), primary_roles=("bass",),
            fallback="when_primary_absent", blend="adaptive_handoff",
        )
        self.assertEqual(intent.primary_roles, ("bass",))
        self.assertFalse(intent.authorization.permits("vocals"))
        for auth, primary in ((exact(), ()), (exact(), ("bass", "drums")),
                              (SourceAuthorization(roles=("bass",)), ("bass",))):
            with self.subTest(primary=primary), self.assertRaises(ValidationError):
                SourceIntentV1(
                    authorization=auth, primary_roles=primary,
                    fallback="when_primary_absent",
                )

    def test_invalid_priority_cannot_expand_authorization(self):
        for field in ("primary_roles", "lead_roles"):
            for roles in (("vocals",), ("bass", "bass")):
                with self.subTest(field=field, roles=roles), self.assertRaises(ValidationError):
                    SourceIntentV1(authorization=exact(), **{field: roles})

    def test_invalid_weight_references(self):
        for values in (
            {"role_weights": (RoleWeight(role="keys", percent=100),)},
            {"role_weights": (RoleWeight(role="bass", percent=50),) * 2},
            {"track_weights": (TrackWeight(track_id="t7:ch3", percent=100),)},
            {"track_weights": (TrackWeight(track_id=BASS, percent=100),) * 2},
        ):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                SourceIntentV1(authorization=exact(), **values)
        with self.assertRaises(ValidationError):
            SourceIntentV1(
                authorization=SourceAuthorization(roles=("bass",)),
                track_weights=(TrackWeight(track_id=BASS, percent=100),),
            )

    def test_invalid_percentages(self):
        for pct in (-1, 101, 50.5, True, "50"):
            with self.subTest(pct=pct), self.assertRaises(ValidationError):
                RoleWeight(role="bass", percent=pct)
            with self.assertRaises(ValidationError):
                TrackWeight(track_id=BASS, percent=pct)

    def test_invalid_authorization(self):
        for roles in ((), ("bass", "bass"), ("piano",)):
            with self.subTest(roles=roles), self.assertRaises(ValidationError):
                SourceAuthorization(roles=roles)
        for kwargs in (
            {"sha256": "", "track_ids": (TRACK,)},
            {"sha256": OTHER_SHA.upper(), "track_ids": (TRACK,)},
            {"sha256": SHA, "track_ids": ()},
            {"sha256": SHA, "track_ids": (TRACK, TRACK)},
            {"sha256": SHA, "track_ids": ("t0:ch16",)},
            {"sha256": SHA, "track_ids": ("t0:chnine",)},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValidationError):
                MidiSelection(**kwargs)

    def test_round_trip_and_unknown_fields(self):
        intent = SourceIntentV1(
            authorization=exact(),
            primary_roles=("bass",), lead_roles=("bass",),
            fallback="when_primary_absent", blend="phrase_focus", fidelity="develop",
            role_weights=(RoleWeight(role="bass", percent=75),),
            track_weights=(TrackWeight(track_id=BASS, percent=60),),
        )
        self.assertEqual(SourceIntentV1.model_validate_json(intent.model_dump_json()), intent)
        for patch in (
            {"schema_version": "2.0"},
            {"fidelity": "unknown"},
            {"fallback": "always"},
            {"blend": "unknown"},
            {"unknown_property": True},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValidationError):
                SourceIntentV1.model_validate({**intent.model_dump(), **patch})

    def test_frozen_nested_models(self):
        intent = SourceIntentV1(authorization=exact())
        with self.assertRaises(ValidationError):
            intent.fidelity = "develop"
        with self.assertRaises(ValidationError):
            intent.authorization.roles = ("vocals",)
        with self.assertRaises(ValidationError):
            intent.authorization.midi.track_ids = ("t2:ch5",)

    def test_no_implicit_persistence_or_legacy_model_change(self):
        self.assertNotIn("source_intent", ChartControlSettings.model_fields)
        legacy = SongOverrides(song_id="synthetic")
        self.assertNotIn("source_intent", legacy.model_dump())
        self.assertIsNone(legacy.midi_routing)
        self.assertEqual(
            SongOverrides.model_validate_json(legacy.model_dump_json()).model_dump(),
            legacy.model_dump(),
        )


if __name__ == "__main__":
    unittest.main()
