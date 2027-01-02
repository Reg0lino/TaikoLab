"""A2.3: resolve new intent scopes and verified source activity.

Pure backend functions; no persistence, grid mutation, MIDI decoding or
arrangement-engine integration. The caller chooses the section and window.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Literal

from pydantic import Field, model_validator

from taikolab.source_intent import (
    _IntentValue, Percent, RhythmicFidelity, RoleWeight, SourceBlend, SourceFallback,
    SourceIntentV1, SourceRole, SourceSHA, TrackID, TrackWeight,
)


class SourceIntentAdjustment(_IntentValue):
    """Sparse changes to an inherited complete intent.

    None inherits; an empty preference tuple clears. Weight entries overlay
    matching keys; an explicit empty weight tuple resets all corresponding
    weights. Authorization changes require a complete replacement.
    """

    expected_source_sha256: SourceSHA | None = None
    primary_roles: tuple[SourceRole, ...] | None = None
    fallback: SourceFallback | None = None
    blend: SourceBlend | None = None
    lead_roles: tuple[SourceRole, ...] | None = None
    handoff_support: Percent | None = None
    role_weights: tuple[RoleWeight, ...] | None = None
    track_weights: tuple[TrackWeight, ...] | None = None
    fidelity: RhythmicFidelity | None = None
    development_strength: Percent | None = None
    phrase_awareness: Percent | None = None
    sustain_rolls: Percent | None = None
    vocal_sustain_priority: bool | None = None
    audio_fill_rolls: bool | None = None

    def resolve(self, inherited: SourceIntentV1 | None) -> SourceIntentV1:
        if inherited is None:
            raise ValueError("Source adjustment requires an inherited intent")
        parent = SourceIntentV1.model_validate(inherited)
        midi = parent.authorization.midi
        if self.expected_source_sha256 != (midi.sha256 if midi else None):
            raise ValueError("Source adjustment belongs to another source or lacks its fingerprint")
        result = parent.model_dump()
        data = self.model_dump(exclude_none=True, exclude={"expected_source_sha256"})
        for field, key in (("role_weights", "role"), ("track_weights", "track_id")):
            if field not in data:
                continue
            rows = data.pop(field)
            if not rows:
                result[field] = ()
                continue
            keys = [row[key] for row in rows]
            if len(keys) != len(set(keys)):
                raise ValueError(f"Duplicate adjustment {field}")
            merged = {row[key]: row for row in result[field]}
            merged.update((row[key], row) for row in rows)
            result[field] = tuple(merged.values())
        if data.get("blend", parent.blend) != "adaptive_handoff" and "handoff_support" not in data:
            result["handoff_support"] = 0
        if parent.fidelity == "develop" and data.get("fidelity", parent.fidelity) != "develop":
            for key in ("development_strength","phrase_awareness","sustain_rolls"):
                if key not in data:result[key]=0
        result.update(data)
        return SourceIntentV1.model_validate(result)


class SourceScopeRule(_IntentValue):
    mode: Literal["inherit", "replace", "adjust", "legacy"] = "inherit"
    intent: SourceIntentV1 | None = None
    adjustment: SourceIntentAdjustment | None = None

    @model_validator(mode="after")
    def validate_rule(self) -> SourceScopeRule:
        if (self.intent is not None) != (self.mode == "replace"):
            raise ValueError("Only replace requires a complete intent")
        if (self.adjustment is not None) != (self.mode == "adjust"):
            raise ValueError("Only adjust requires a sparse adjustment")
        return self


@dataclass(frozen=True)
class ScopeResolution:
    intent: SourceIntentV1 | None
    # Scope and action, in resolution order, including shadowed scopes.
    trace: tuple[tuple[str, str], ...]


def resolve_source_scope(
    *,
    song: SourceIntentV1 | None = None,
    course: SourceScopeRule | None = None,
    section: SourceScopeRule | None = None,
    section_course: SourceScopeRule | None = None,
    honor_section_sources: bool = True,
) -> ScopeResolution:
    """Resolve song -> course -> shared section -> section course.

    A more specific complete replacement or explicit legacy selection does
    not depend on stale adjustments at less-specific scopes. Do not resolve
    shadowed adjustments. The caller owns section membership and course alias
    decisions; no implicit Ura or section timing policy is invented here.
    """
    rules = (
        ("song", SourceScopeRule(mode="replace", intent=song) if song is not None else None),
        ("course", course),
        ("section", section),
        ("section_course", section_course),
    )
    normalized = [
        (name, SourceScopeRule.model_validate(rule) if rule is not None else None)
        for name, rule in rules
    ]
    enabled = [honor_section_sources or i < 2 for i in range(len(rules))]
    # A complete replacement/legacy reset makes all prior intent irrelevant.
    barrier = max(
        (i for i, (_, rule) in enumerate(normalized)
         if enabled[i] and rule is not None and rule.mode in ("replace", "legacy")),
        default=-1,
    )
    intent = None
    trace = []
    for i, (name, rule) in enumerate(normalized):
        if not enabled[i]:
            trace.append((name, "section_sources_disabled"))
        elif i < barrier:
            trace.append((name, "shadowed"))
        elif rule is None or rule.mode == "inherit":
            trace.append((name, "inherit"))
        else:
            try:
                if rule.mode == "replace":
                    intent = rule.intent
                elif rule.mode == "legacy":
                    intent = None
                else:
                    intent = rule.adjustment.resolve(intent)
            except ValueError as exc:
                raise ValueError(f"{name} source intent: {exc}") from exc
            trace.append((name, rule.mode))
    return ScopeResolution(intent, tuple(trace))


class InventoryTrack(_IntentValue):
    track_id: TrackID
    role: SourceRole


class SourceInventory(_IntentValue):
    """Snapshot from the existing verified MIDI inventory, not a parser."""

    sha256: SourceSHA
    tracks: tuple[InventoryTrack, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_tracks(self) -> SourceInventory:
        if len({t.track_id for t in self.tracks}) != len(self.tracks):
            raise ValueError("Duplicate MIDI inventory track IDs")
        return self


class EvidencePresence(_IntentValue):
    """One source identity with eligible evidence in the supplied window.

    The caller supplies threshold-qualified activity, not raw note counts.
    For MIDI, both identity fields are required and classification is checked
    against the inventory. Aggregate evidence has neither identity field.
    """

    role: SourceRole
    track_id: TrackID | None = None
    source_sha256: SourceSHA | None = None

    @model_validator(mode="after")
    def validate_identity(self) -> EvidencePresence:
        if (self.track_id is None) != (self.source_sha256 is None):
            raise ValueError("MIDI evidence requires both track ID and fingerprint")
        return self


@dataclass(frozen=True)
class ActivityResolution:
    status: Literal["primary", "fallback", "silent"]
    active: tuple[EvidencePresence, ...]
    active_roles: tuple[SourceRole, ...]
    eligible_leads: tuple[SourceRole, ...]
    # Counts distinct identities, not notes or final chart hits.
    rejected: tuple[tuple[str, int], ...]


def resolve_source_activity(
    intent: SourceIntentV1,
    present: Iterable[EvidencePresence],
    *,
    inventory: SourceInventory | None = None,
) -> ActivityResolution:
    """Resolve active source pool prior to quotas/voicing/generation.

    An exact selection fails closed on stale inventory or missing selected
    IDs. A MIDI presence cannot self-declare a different role. The function
    never makes new hits and never chooses a phrase lead/changes timing.
    """
    intent = SourceIntentV1.model_validate(intent)
    if inventory is not None:
        inventory = SourceInventory.model_validate(inventory)
    roles_by_track = {t.track_id: t.role for t in inventory.tracks} if inventory else {}
    midi = intent.authorization.midi
    if midi is not None:
        if inventory is None or inventory.sha256 != midi.sha256:
            raise ValueError("Exact MIDI source intent requires the matching inventory")
        if not set(midi.track_ids) <= roles_by_track.keys():
            raise ValueError("Exact MIDI source intent contains unavailable track IDs")

    unique = dict.fromkeys(EvidencePresence.model_validate(p) for p in present)
    primary_roles = set(intent.primary_roles or intent.authorization.roles)
    primary = []
    alternatives = []
    rejects = Counter()
    for p in unique:
        if p.track_id is not None:
            if inventory is None or p.source_sha256 != inventory.sha256:
                raise ValueError("MIDI evidence belongs to an unverified source")
            if roles_by_track.get(p.track_id) != p.role:
                raise ValueError("MIDI evidence role or track is inconsistent with inventory")
        elif midi is not None:
            rejects["missing_midi_identity"] += 1
            continue

        identity = {"track_id": p.track_id, "source_sha256": p.source_sha256}
        if not intent.authorization.permits(p.role, **identity):
            rejects["not_authorized"] += 1
            continue
        if intent.nominal_inclusion(p.role, **identity) <= 0:
            rejects["zero_weight"] += 1
            continue
        if p.role in primary_roles:
            primary.append(p)
        else:
            alternatives.append(p)

    if primary:
        active, status = primary, "primary"
        rejects["primary_present"] += len(alternatives)
    elif alternatives and intent.fallback == "when_primary_absent":
        active, status = alternatives, "fallback"
    else:
        active, status = [], "silent"
        rejects["fallback_disabled"] += len(alternatives)

    # Stable canonical role order is the authorization order. Preserve input
    # identity order for future per-track attribution; no event-count ranking.
    actual = {p.role for p in active}
    active_roles = tuple(r for r in intent.authorization.roles if r in actual)
    return ActivityResolution(
        status, tuple(active), active_roles,
        tuple(r for r in intent.lead_roles if r in actual),
        tuple(sorted((reason, n) for reason, n in rejects.items() if n)),
    )
