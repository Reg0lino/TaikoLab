"""A2.3 synthetic scope and activity resolution contracts."""
import unittest
from pydantic import ValidationError

from taikolab.source_intent import (
    MidiSelection, RoleWeight, SourceAuthorization, SourceIntentV1, TrackWeight,
)
from taikolab.source_intent_resolver import (
    EvidencePresence, InventoryTrack, SourceIntentAdjustment, SourceInventory,
    SourceScopeRule, resolve_source_activity, resolve_source_scope,
)

SHA = "a" * 64
OTHER = "b" * 64


def base():
    return SourceIntentV1(
        authorization=SourceAuthorization(roles=("bass", "drums")),
        primary_roles=("bass",), fallback="when_primary_absent",
        role_weights=(RoleWeight(role="bass", percent=80), RoleWeight(role="drums", percent=40)),
        lead_roles=("bass",),
    )


def adj(**kwargs):
    return SourceScopeRule(mode="adjust", adjustment=SourceIntentAdjustment(**kwargs))


def replace(intent):
    return SourceScopeRule(mode="replace", intent=intent)


def exact():
    return SourceIntentV1(
        authorization=SourceAuthorization(
            roles=("bass", "drums"),
            midi=MidiSelection(sha256=SHA, track_ids=("t1:ch0", "t0:ch9")),
        ),
        primary_roles=("bass",), fallback="when_primary_absent",
    )


def inv():
    return SourceInventory(sha256=SHA, tracks=(
        InventoryTrack(track_id="t1:ch0", role="bass"),
        InventoryTrack(track_id="t0:ch9", role="drums"),
        InventoryTrack(track_id="t2:ch0", role="bass"),
    ))


def evidence(role, tid=None, sha=SHA):
    return EvidencePresence(role=role, track_id=tid, source_sha256=sha if tid else None)


class ScopeTests(unittest.TestCase):
    def test_all_four_levels_and_explicit_zero(self):
        parent = base()
        original = parent.model_dump()
        result = resolve_source_scope(
            song=parent,
            course=adj(fidelity="develop", role_weights=(RoleWeight(role="bass", percent=60),)),
            section=adj(blend="phrase_focus", role_weights=(RoleWeight(role="drums", percent=0),)),
            section_course=adj(fidelity="revoice", lead_roles=()),
        )
        intent = result.intent
        self.assertEqual(intent.fidelity, "revoice")
        self.assertEqual(intent.blend, "phrase_focus")
        self.assertEqual(intent.lead_roles, ())
        self.assertEqual(intent.nominal_inclusion("bass"), .60)
        self.assertEqual(intent.nominal_inclusion("drums"), 0)
        self.assertEqual(parent.model_dump(), original)
        self.assertEqual(result.trace, (("song", "replace"), ("course", "adjust"),
                                        ("section", "adjust"), ("section_course", "adjust")))

    def test_empty_weights_clear_inherited_and_none_inherits(self):
        self.assertEqual(resolve_source_scope(song=base(), course=adj()).intent, base())
        result = resolve_source_scope(song=base(), course=adj(role_weights=())).intent
        self.assertEqual(result.role_weights, ())
        self.assertEqual(result.nominal_inclusion("bass"), 1)

    def test_more_specific_replace_shadows_stale_adjustment(self):
        replacement = SourceIntentV1(authorization=SourceAuthorization(roles=("vocals",)))
        result = resolve_source_scope(
            song=exact(), section=adj(expected_source_sha256=OTHER),
            section_course=replace(replacement),
        )
        self.assertEqual(result.intent, replacement)
        self.assertIn(("section", "shadowed"), result.trace)

    def test_legacy_reset_and_independent_replace(self):
        result = resolve_source_scope(
            song=base(), section=SourceScopeRule(mode="legacy"),
        )
        self.assertIsNone(result.intent)
        self.assertIn(("section", "legacy"), result.trace)
        self.assertEqual(resolve_source_scope(course=replace(base())).intent, base())
        with self.assertRaisesRegex(ValueError, "section_course source intent"):
            resolve_source_scope(song=base(), section=SourceScopeRule(mode="legacy"),
                                 section_course=adj(fidelity="develop"))

    def test_honor_sections_false(self):
        result = resolve_source_scope(
            song=base(), course=adj(fidelity="develop"), section=SourceScopeRule(mode="legacy"),
            section_course=adj(role_weights=()), honor_section_sources=False,
        )
        self.assertEqual(result.intent.fidelity, "develop")
        self.assertEqual(result.intent.role_weights, base().role_weights)
        self.assertIn(("section_course", "section_sources_disabled"), result.trace)

    def test_invalid_adjustment_never_broadens(self):
        for adjustment in (
            adj(primary_roles=("vocals",)),
            adj(role_weights=(RoleWeight(role="vocals", percent=100),)),
            adj(role_weights=(RoleWeight(role="bass", percent=50),)*2),
            adj(primary_roles=()),  # inherited fallback would become invalid
        ):
            with self.subTest(adjustment=adjustment), self.assertRaisesRegex(ValueError, "course"):
                resolve_source_scope(song=base(), course=adjustment)
        with self.assertRaisesRegex(ValueError, "course"):
            resolve_source_scope(course=adj(fidelity="develop"))

    def test_exact_adjustment_requires_fingerprint(self):
        for source in (None, OTHER):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "fingerprint"):
                resolve_source_scope(song=exact(), course=adj(expected_source_sha256=source))
        result = resolve_source_scope(
            song=exact(), course=adj(expected_source_sha256=SHA,
                                    track_weights=(TrackWeight(track_id="t1:ch0", percent=0),)),
        )
        self.assertEqual(result.intent.nominal_inclusion(
            "bass", track_id="t1:ch0", source_sha256=SHA), 0)

    def test_scope_rule_wrong_payload_rejected(self):
        for mode in ("inherit", "legacy", "adjust"):
            with self.subTest(mode=mode), self.assertRaises(ValidationError):
                SourceScopeRule(mode=mode, intent=base())
        with self.assertRaises(ValidationError):
            SourceScopeRule(mode="replace")


class ActivityTests(unittest.TestCase):
    def test_primary_not_displaced_by_alternatives(self):
        result = resolve_source_activity(base(), [evidence("drums"), evidence("bass")])
        self.assertEqual(result.status, "primary")
        self.assertEqual(result.active_roles, ("bass",))
        self.assertEqual(result.eligible_leads, ("bass",))
        self.assertEqual(dict(result.rejected), {"primary_present": 1})

    def test_fallback_only_authorized_when_primary_absent(self):
        result = resolve_source_activity(base(), [evidence("drums"), evidence("vocals")])
        self.assertEqual(result.status, "fallback")
        self.assertEqual(result.active_roles, ("drums",))
        self.assertEqual(result.eligible_leads, ())
        self.assertEqual(dict(result.rejected), {"not_authorized": 1})

    def test_disabled_fallback_and_empty_window(self):
        intent = SourceIntentAdjustment(fallback="never").resolve(base())
        result = resolve_source_activity(intent, [evidence("drums")])
        self.assertEqual(result.status, "silent")
        self.assertEqual(dict(result.rejected), {"fallback_disabled": 1})
        self.assertEqual(resolve_source_activity(base(), []).status, "silent")

    def test_zero_primary_weight_allows_explicit_fallback(self):
        intent = SourceIntentAdjustment(
            role_weights=(RoleWeight(role="bass", percent=0),)
        ).resolve(base())
        result = resolve_source_activity(intent, [evidence("bass"), evidence("drums")])
        self.assertEqual(result.status, "fallback")
        self.assertEqual(result.active_roles, ("drums",))
        self.assertEqual(dict(result.rejected), {"zero_weight": 1})

    def test_exact_selected_only_and_dedup(self):
        result = resolve_source_activity(exact(), [
            evidence("bass", "t1:ch0"), evidence("bass", "t1:ch0"),
            evidence("bass", "t2:ch0"), evidence("drums", "t0:ch9"), evidence("bass"),
        ], inventory=inv())
        self.assertEqual(result.status, "primary")
        self.assertEqual(len(result.active), 1)
        self.assertEqual(dict(result.rejected), {
            "missing_midi_identity": 1, "not_authorized": 1, "primary_present": 1,
        })

    def test_exact_never_uses_unselected_as_fallback(self):
        result = resolve_source_activity(
            exact(), [evidence("bass", "t2:ch0")], inventory=inv())
        self.assertEqual(result.status, "silent")
        self.assertEqual(dict(result.rejected), {"not_authorized": 1})

    def test_wrong_role_or_sha_rejected(self):
        for p in (evidence("drums", "t1:ch0"), evidence("bass", "t1:ch0", OTHER),
                  evidence("bass", "t99:ch0")):
            with self.subTest(p=p), self.assertRaises(ValueError):
                resolve_source_activity(exact(), [p], inventory=inv())

    def test_missing_or_stale_inventory_rejected_even_if_no_activity(self):
        for inventory in (None, SourceInventory(sha256=OTHER, tracks=inv().tracks),
                          SourceInventory(sha256=SHA, tracks=inv().tracks[1:])):
            with self.subTest(inventory=inventory), self.assertRaises(ValueError):
                resolve_source_activity(exact(), [], inventory=inventory)

    def test_fidelity_does_not_change_active_pool(self):
        outputs = []
        for fidelity in ("preserve", "revoice", "develop"):
            intent = SourceIntentAdjustment(fidelity=fidelity).resolve(base())
            outputs.append(resolve_source_activity(intent, [evidence("bass")]))
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[1], outputs[2])

    def test_partial_identity_and_duplicate_inventory_rejected(self):
        with self.assertRaises(ValidationError):
            EvidencePresence(role="bass", track_id="t1:ch0")
        with self.assertRaises(ValidationError):
            SourceInventory(sha256=SHA, tracks=(inv().tracks[0],)*2)


if __name__ == "__main__":
    unittest.main()
