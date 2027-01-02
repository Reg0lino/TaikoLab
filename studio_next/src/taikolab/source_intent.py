"""Versioned, engine-independent source intent for future arrangements.

This is an opt-in value contract, not a persisted SongOverrides field or a
new routing engine. Legacy builds continue to use their existing settings.
Only an inventory-aware resolver may turn this intent into actual candidates.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SourceRole = Literal["drums", "bass", "guitar", "keys", "vocals", "percussion", "other"]
SourceFallback = Literal["never", "when_primary_absent"]
RhythmicFidelity = Literal["preserve", "revoice", "develop"]
SourceBlend = Literal[
    "simultaneous", "phrase_focus", "adaptive_handoff",
    "alt_2bar", "alt_4bar", "adaptive",
]
TrackID = Annotated[str, Field(pattern=r"^t\d+:ch(?:[0-9]|1[0-5])$")]
SourceSHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Percent = Annotated[int, Field(strict=True, ge=0, le=100)]


class _IntentValue(BaseModel):
    """Immutable snapshots; reject misspelled or unsupported settings."""

    model_config = ConfigDict(extra="forbid", frozen=True, revalidate_instances="always")


def _unique(values, field: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"{field} must not contain duplicates")


class MidiSelection(_IntentValue):
    """Exact track/channel authorization tied to one MIDI fingerprint."""

    sha256: SourceSHA
    track_ids: tuple[TrackID, ...] = Field(min_length=1, max_length=512)

    @model_validator(mode="after")
    def unique_tracks(self) -> MidiSelection:
        _unique(self.track_ids, "track_ids")
        return self


class SourceAuthorization(_IntentValue):
    """Hard source boundary, independent of fallback, blend and fidelity.

    Without a MIDI selection, the boundary is role-based. With one, both
    the role and exact source fingerprint + track/channel must match.
    The resolver must obtain role/track identity from verified evidence,
    never from a caller's arbitrary label.
    """

    roles: tuple[SourceRole, ...] = Field(min_length=1, max_length=7)
    midi: MidiSelection | None = None

    @model_validator(mode="after")
    def unique_roles(self) -> SourceAuthorization:
        _unique(self.roles, "roles")
        return self

    def permits(
        self,
        role: SourceRole,
        *,
        track_id: str | None = None,
        source_sha256: str | None = None,
    ) -> bool:
        if role not in self.roles:
            return False
        if self.midi is None:
            return True
        return (
            source_sha256 == self.midi.sha256
            and track_id in self.midi.track_ids
        )


class RoleWeight(_IntentValue):
    role: SourceRole
    percent: Percent


class TrackWeight(_IntentValue):
    track_id: TrackID
    percent: Percent


class SourceIntentV1(_IntentValue):
    """One complete intent at one scope; scope inheritance is a later step.

    primary_roles: empty means all authorized roles are in the primary pool.
    Otherwise a resolver uses this pool first. A fallback pool is authorized
    roles outside that pool, used only if explicitly enabled and no eligible
    primary evidence is present in the arrangement window.

    lead_roles and blend express musical priorities within the active pool;
    they cannot grant permission to unselected material. Weights are inclusion
    preferences, not audio gain. Zero disables eligibility but is not a way
    to grant or revoke authorization.

    Fidelity describes creative permission after source selection:
    preserve = no intentional rhythmic invention or optional revoicing;
    revoice = may change flexible colors without adding/moving/removing hits;
    develop = may add source-anchored material and explicitly enabled sustain rolls within safety limits.
    None promises a one-to-one final chart or overrides quantization,
    playability, existing edits or alignment locks.
    """

    schema_version: Literal["1.0"] = "1.0"
    authorization: SourceAuthorization
    primary_roles: tuple[SourceRole, ...] = ()
    fallback: SourceFallback = "never"
    blend: SourceBlend = "simultaneous"
    lead_roles: tuple[SourceRole, ...] = ()
    handoff_support: Percent = 0
    role_weights: tuple[RoleWeight, ...] = ()
    track_weights: tuple[TrackWeight, ...] = ()
    fidelity: RhythmicFidelity = "preserve"
    # None inherits the existing course/song development budget.
    development_strength: Percent | None = None
    phrase_awareness: Percent = 0
    sustain_rolls: Percent = 0
    vocal_sustain_priority: bool = False
    audio_fill_rolls: bool = False

    @model_validator(mode="after")
    def validate_intent(self) -> SourceIntentV1:
        if self.handoff_support and self.blend != "adaptive_handoff":
            raise ValueError("Handoff support requires adaptive handoff blend")
        if self.fidelity != "develop" and (self.development_strength or self.phrase_awareness or self.sustain_rolls):
            raise ValueError("Rhythmic development, phrase awareness and sustain rolls require develop fidelity")
        roles = set(self.authorization.roles)
        for name in ("primary_roles", "lead_roles"):
            values = getattr(self, name)
            _unique(values, name)
            if not set(values) <= roles:
                raise ValueError(f"{name} must be within authorized roles")
        if self.fallback == "when_primary_absent":
            if not self.primary_roles or not roles.difference(self.primary_roles):
                raise ValueError("fallback requires primary roles and distinct authorized alternatives")

        weighted_roles = tuple(w.role for w in self.role_weights)
        _unique(weighted_roles, "role_weights")
        if not set(weighted_roles) <= roles:
            raise ValueError("role_weights must refer to authorized roles")
        weighted_tracks = tuple(w.track_id for w in self.track_weights)
        _unique(weighted_tracks, "track_weights")
        if weighted_tracks:
            if self.authorization.midi is None:
                raise ValueError("track_weights require an explicit MIDI selection")
            if not set(weighted_tracks) <= set(self.authorization.midi.track_ids):
                raise ValueError("track_weights must refer to authorized track IDs")
        return self

    def nominal_inclusion(
        self,
        role: SourceRole,
        *,
        track_id: str | None = None,
        source_sha256: str | None = None,
    ) -> float:
        """Return a bounded inclusion preference, not actual retained density.

        Deliberately does not resolve primary/fallback, blending, activity,
        family deduplication, quota, thresholds or course playability.
        """
        if not self.authorization.permits(
            role, track_id=track_id, source_sha256=source_sha256
        ):
            return 0.0
        role_pct = next((w.percent for w in self.role_weights if w.role == role), 100)
        track_pct = next(
            (w.percent for w in self.track_weights if w.track_id == track_id), 100
        )
        return role_pct * track_pct / 10000
