"""Read-only A2.2 projections of existing source settings.

No caller may substitute these projections for the old arrangement engine.
They describe source intent, not full legacy rhythmic behavior. Scope
resolution and evidence-window resolution belong to A2.3.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Mapping, Sequence

from taikolab.arranger.rhythm_sources import MODES, ORDER
from taikolab.schemas import BlendStyle, FollowMode, MidiTrackRouting, PhrasingLead, RhythmSourcePolicy
from taikolab.source_intent import (
    MidiSelection, RoleWeight, SourceAuthorization, SourceIntentV1, TrackWeight,
)

_ROLES = ("drums", "bass", "guitar", "keys", "vocals", "percussion", "other")


@dataclass(frozen=True)
class CompatibilityProjection:
    """Informational snapshot; legacy execution remains authoritative."""

    intent: SourceIntentV1 | None
    evidence_domain: Literal["legacy_aggregate", "midi_tracks"]
    reason_codes: tuple[str, ...]
    # Retained for inspection, never written back to a user's stored settings.
    original: tuple[tuple[str, str | None], ...] = ()
    midi_route_json: str | None = None

    @property
    def legacy_execution_required(self) -> bool:
        return True


def project_legacy_sources(
    follow_mode: FollowMode | None,
    source_policy: RhythmSourcePolicy | None,
    *,
    blend_style: BlendStyle = "simultaneous",
    phrasing_lead: PhrasingLead = "auto",
) -> CompatibilityProjection:
    """Project an already-resolved legacy rule, not raw section inheritance.

    Legacy guitar means the old aggregate guitar/instrument evidence stream,
    not all newly classified pitched MIDI families. Unmarked or automatic
    rules depend on the old per-measure heuristics; do not invent a selection.
    """
    original = (
        ("follow_mode", follow_mode), ("source_policy", source_policy),
        ("blend_style", blend_style), ("phrasing_lead", phrasing_lead),
    )
    if follow_mode == "chaos_roll":
        return CompatibilityProjection(None, "legacy_aggregate", (
            "legacy_special_mode", "legacy_execution_required",
        ), original)
    if source_policy not in ("strict", "preferred") or follow_mode not in MODES:
        return CompatibilityProjection(None, "legacy_aggregate", (
            "legacy_automatic_or_implicit_rule", "legacy_execution_required",
        ), original)

    selected = tuple(role for role in ORDER if role in MODES[follow_mode])
    # Preferred falls back only when none of the selected roles are present.
    # The entire old three-family evidence domain is then authorized.
    fallback = source_policy == "preferred" and set(selected) != set(ORDER)
    allowed = ORDER if fallback else selected
    lead = "guitar" if phrasing_lead == "instruments" else phrasing_lead
    lead_roles = (lead,) if lead in allowed else ()
    intent = SourceIntentV1(
        authorization=SourceAuthorization(roles=allowed),
        primary_roles=selected if fallback else (),
        fallback="when_primary_absent" if fallback else "never",
        blend=blend_style,
        lead_roles=lead_roles,
        # The new fidelity permission is not inferred from old strictness.
        # This conservative value is a draft only; execution remains legacy.
        fidelity="preserve",
    )
    return CompatibilityProjection(intent, "legacy_aggregate", (
        "legacy_aggregate_evidence_only",
        "fidelity_not_inferred",
        "legacy_blend_requires_existing_resolver",
        "legacy_execution_required",
    ), original)


def _inventory_roles(
    sha256: str, tracks: Sequence[Mapping[str, object]]
) -> dict[str, str]:
    """Validate source fingerprint, track identity and classification.

    Uses the public A2.1 identity contract, without loading audio or MIDI.
    A caller must still obtain the inventory from the actual selected source.
    """
    if not tracks:
        raise ValueError("MIDI source inventory contains no tracks")
    ids = tuple(row.get("id") for row in tracks)
    roles = {}
    for tid, row in zip(ids, tracks):
        MidiSelection(sha256=sha256, track_ids=(tid,))
        if tid in roles:
            raise ValueError("Duplicate MIDI inventory track IDs")
        role = row.get("role")
        if role not in _ROLES:
            raise ValueError(f"Unknown MIDI source role for {tid}")
        roles[tid] = role
    return roles


def project_midi_route(
    route: MidiTrackRouting,
    *,
    inventory_sha256: str,
    tracks: Sequence[Mapping[str, object]],
) -> CompatibilityProjection:
    """Project explicit MIDI routing using verified track classifications.

    A SHA mismatch or missing selected track is an error, never a fallback
    to legacy sources. The original JSON snapshot retains inactive weights
    and all four development/phrase/handoff/sustain settings.
    """
    # Revalidate even if a caller supplied a model via unchecked copy().
    route = MidiTrackRouting.model_validate(route.model_dump())
    if route.sha256 != inventory_sha256:
        raise ValueError("MIDI routing selection belongs to another source")
    inventory_roles = _inventory_roles(inventory_sha256, tracks)
    if not set(route.selected_ids) <= set(inventory_roles):
        raise ValueError("MIDI routing contains unavailable selected track IDs")

    selected = tuple(route.selected_ids)
    roles = tuple(role for role in _ROLES if role in {inventory_roles[t] for t in selected})
    intent = SourceIntentV1(
        authorization=SourceAuthorization(
            roles=roles,
            midi=MidiSelection(sha256=route.sha256, track_ids=selected),
        ),
        role_weights=tuple(
            RoleWeight(role=role, percent=route.role_weights[role])
            for role in roles if role in route.role_weights
        ),
        track_weights=tuple(
            TrackWeight(track_id=tid, percent=route.track_weights[tid])
            for tid in selected if tid in route.track_weights
        ),
        blend=route.blend_mode,
        fidelity="preserve",
    )
    reasons = ["fidelity_not_inferred", "legacy_midi_development_controls_retained",
               "legacy_execution_required"]
    if set(route.role_weights) - set(roles) or set(route.track_weights) - set(selected):
        reasons.append("inactive_weights_retained_in_original")
    return CompatibilityProjection(
        intent, "midi_tracks", tuple(reasons), midi_route_json=route.model_dump_json()
    )


def project_portable_recipe(
    recipe: Mapping[str, object],
    *,
    inventory_sha256: str,
    tracks: Sequence[Mapping[str, object]],
) -> CompatibilityProjection:
    """Inspect an explicit portable recipe after resolving the current inventory.

    Recipes carry no concrete IDs. Match the existing JS recipe resolution:
    only positive family weights activate tracks, required/minimum families
    are checked against the detected inventory. Absent/null recipes remain
    the caller's legacy profile decision and are not converted here.
    """
    from taikolab.ui.profile_recipes import MidiRoutingRecipe

    validated = MidiRoutingRecipe.model_validate(recipe)
    roles = _inventory_roles(inventory_sha256, tracks)
    ids = [tid for tid, role in roles.items() if validated.role_weights.get(role, 0) > 0]
    found = {roles[tid] for tid in ids}
    if not set(validated.required_roles) <= found or len(found) < validated.min_families:
        raise ValueError("MIDI profile needs more detected instrument families")
    route = MidiTrackRouting(
        sha256=inventory_sha256, selected_ids=ids,
        role_weights={role: validated.role_weights.get(role, 0) for role in _ROLES},
        blend_mode=validated.blend_mode,
        instrument_development=validated.instrument_development,
        instrument_phrasing=validated.instrument_phrasing,
        sustain_rolls=validated.sustain_rolls,
        handoff_support=validated.handoff_support,
    )
    projected = project_midi_route(
        route, inventory_sha256=inventory_sha256, tracks=tracks
    )
    return CompatibilityProjection(
        projected.intent, projected.evidence_domain,
        (*projected.reason_codes, "portable_recipe_resolved_against_current_inventory"),
        midi_route_json=projected.midi_route_json,
    )
