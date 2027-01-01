"""A2.4 selection stage integration, synthetic evidence only."""
import copy
import unittest

from taikolab.arranger.midi_routing import select_events, select_intent_events
from taikolab.schemas import MidiTrackRouting
from taikolab.source_intent import (
    MidiSelection, RoleWeight, SourceAuthorization, SourceIntentV1, TrackWeight,
)
from taikolab.source_intent_resolver import (
    SourceIntentAdjustment, SourceScopeRule, resolve_source_scope,
)

SHA = "a" * 64
BASS = "t0:ch0"
DRUMS = "t1:ch9"
OTHER = "t2:ch0"


def row(tid, role, times, velocity=100, pitch=60):
    return {"id": tid, "role": role, "name": role, "events": [
        {"time_sec": t, "velocity": velocity, "pitch": pitch, "duration_sec": .1}
        for t in times
    ]}


def data(*rows):
    return {"sha256": SHA, "tracks": list(rows)}


def locate(t):
    return int(t // 2), (t % 2) * 2


def intent(**kwargs):
    return SourceIntentV1(
        authorization=SourceAuthorization(
            roles=("bass", "drums"),
            midi=MidiSelection(sha256=SHA, track_ids=(BASS, DRUMS)),
        ), **kwargs
    )


def signatures(chosen):
    return [(r[0]["id"], r[1], r[2], r[3]) for r in chosen]


class SourceSelectionTests(unittest.TestCase):
    def test_existing_selector_parity_without_primary_preference(self):
        d = data(row(BASS, "bass", [i*.25 for i in range(16)]),
                 row(DRUMS, "drums", [.5, 2.5], pitch=36))
        spec = MidiTrackRouting(sha256=SHA, selected_ids=[BASS, DRUMS],
                                role_weights={"bass": 50}, track_weights={BASS: 50})
        new = intent(role_weights=(RoleWeight(role="bass", percent=50),),
                     track_weights=(TrackWeight(track_id=BASS, percent=50),))
        old_events, old_report = select_events(d, spec, locate)
        events, report, _ = select_intent_events(d, new, locate)
        self.assertEqual(signatures(events), signatures(old_events))
        for tid, rec in old_report.items():
            self.assertEqual(rec, {key: report[tid][key] for key in rec})

    def test_fallback_is_local_to_bar_not_quota_window(self):
        d = data(row(BASS, "bass", [.25, 4.25]),
                 row(DRUMS, "drums", [.5, 2.5, 4.5, 6.5], pitch=36))
        events, report, activity = select_intent_events(
            d, intent(primary_roles=("bass",), fallback="when_primary_absent"), locate
        )
        self.assertEqual([(e[1], e[3]["time_sec"]) for e in events],
                         [("bass", .25), ("drums", 2.5), ("bass", 4.25), ("drums", 6.5)])
        self.assertEqual([a["status"] for a in activity],
                         ["primary", "fallback", "primary", "fallback"])
        self.assertEqual(report[DRUMS]["eligible"], 4)
        self.assertEqual(report[DRUMS]["after_activity"], 2)

    def test_fallback_before_quota_not_after(self):
        d = data(row(BASS, "bass", [.25]), row(DRUMS, "drums", [.5]))
        events, _, activity = select_intent_events(
            d, intent(primary_roles=("bass",), fallback="when_primary_absent",
                      track_weights=(TrackWeight(track_id=BASS, percent=1),)), locate
        )
        self.assertEqual(events, [])
        self.assertEqual(activity[0]["status"], "primary")

    def test_threshold_and_zero_weight_trigger_authorized_fallback(self):
        d = data(row(BASS, "bass", [.25], velocity=20), row(DRUMS, "drums", [.5]))
        for kwargs, threshold in (({}, lambda *_:.5),
                                  ({"role_weights": (RoleWeight(role="bass", percent=0),)},
                                   lambda *_:0)):
            with self.subTest(kwargs=kwargs):
                events, _, activity = select_intent_events(
                    d, intent(primary_roles=("bass",), fallback="when_primary_absent", **kwargs),
                    locate, threshold)
                self.assertEqual([e[1] for e in events], ["drums"])
                self.assertEqual(activity[0]["status"], "fallback")

    def test_activity_exclusion_does_not_spend_quota(self):
        d = data(row(BASS, "bass", [.25]),
                 row(DRUMS, "drums", [.5, 2.5], pitch=36))
        events, report, _ = select_intent_events(
            d, intent(primary_roles=("bass",), fallback="when_primary_absent",
                      track_weights=(TrackWeight(track_id=DRUMS, percent=50),)), locate)
        self.assertEqual([e[3]["time_sec"] for e in events], [.25, 2.5])
        self.assertEqual(report[DRUMS]["after_activity"], 1)

    def test_unselected_family_track_never_recruited(self):
        d = data(row(BASS, "bass", []), row(DRUMS, "drums", []),
                 row(OTHER, "bass", [.25]))
        events, report, _ = select_intent_events(
            d, intent(primary_roles=("bass",), fallback="when_primary_absent"), locate)
        self.assertEqual(events, [])
        self.assertEqual(report[OTHER]["authorization"], "not_authorized")

    def test_family_only_dedup_uses_existing_engine(self):
        d = data(row(BASS, "bass", [0,.5,1]), row(OTHER, "bass", [.004,.5,1]))
        new = SourceIntentV1(authorization=SourceAuthorization(roles=("bass",)))
        events, _, _ = select_intent_events(d, new, locate)
        self.assertEqual(len(events), 3)

    def test_all_seven_families_can_select_attacks(self):
        for i, role in enumerate(("drums", "bass", "guitar", "keys", "vocals", "percussion", "other")):
            new=SourceIntentV1(authorization=SourceAuthorization(roles=(role,)))
            with self.subTest(role=role):
                events, _, _ = select_intent_events(data(row(f"t{i}:ch0",role,[.25])), new, locate)
                self.assertEqual([e[1] for e in events], [role])

    def test_scope_resolved_intent_drives_actual_selection(self):
        d = data(row(BASS,"bass",[.25]),row(DRUMS,"drums",[.5]))
        patch = SourceScopeRule(mode="adjust", adjustment=SourceIntentAdjustment(
            expected_source_sha256=SHA, role_weights=(RoleWeight(role="bass", percent=0),)))
        scope = resolve_source_scope(song=intent(primary_roles=("bass",),
                                                  fallback="when_primary_absent"),
                                     section_course=patch)
        events, _, activity = select_intent_events(d, scope.intent, locate)
        self.assertEqual([e[1] for e in events], ["drums"])
        self.assertEqual(activity[0]["status"], "fallback")

    def test_source_data_unchanged_and_fidelity_independent(self):
        d = data(row(BASS,"bass",[.25]),row(DRUMS,"drums",[.5]))
        before = copy.deepcopy(d)
        results = [select_intent_events(d,intent(fidelity=f), locate)
                   for f in ("preserve", "revoice", "develop")]
        self.assertEqual(results[0],results[1])
        self.assertEqual(results[1],results[2])
        self.assertEqual(d,before)

    def test_bad_identity_even_without_events(self):
        d = data(row(BASS,"bass",[]),row(DRUMS,"drums",[]))
        for invalid in ({**d,"sha256":"b"*64},data(d["tracks"][0]),data(d["tracks"][0],d["tracks"][0])):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                select_intent_events(invalid,intent(),locate)


if __name__ == "__main__":
    unittest.main()
