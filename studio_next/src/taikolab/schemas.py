"""Strict data contracts connecting ingest, arranger, exporters, and UI."""

from __future__ import annotations

from enum import IntEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from taikolab.source_arrangement import SourceArrangementSettings
from taikolab.source_intent_resolver import SourceIntentAdjustment

DrumClass = Literal["kick", "snare", "hihat", "tom", "crash", "ride", "unknown"]
DifficultyLevel = Literal["easy", "normal", "hard", "oni", "ura"]
RhythmSourcePolicy = Literal["strict", "preferred", "automatic"]
TomMode = Literal["legacy", "faithful", "creative"]
BlendStyle = Literal["simultaneous", "alt_2bar", "alt_4bar", "adaptive"]
PhrasingLead = Literal["auto", "vocals", "drums", "instruments"]
GrooveTripleStyle = Literal["pockets", "full_phrases", "hybrid", "universal", "source_patterns", "evidence_phrases", "musical_hybrid", "groove_aware", "groove_expanded", "groove_blocks", "dense_meter", "compound_overlay"]
PhraseCadence = Literal["classic_4bar", "turnaround", "escalate_4bar", "call_resp_8bar", "asymmetric"]
FollowMode = Literal[
    "auto",
    "drums",
    "vocals",
    "guitar",
    "hybrid",
    "drums_vocals",
    "vocals_guitar",
    "all_balanced",
    "chaos_roll",
]
TaikoTarget = Literal["don", "kat", "big_don", "big_kat", "ignore"]


class TaikoNote(IntEnum):
    REST = 0
    DON = 1
    KAT = 2
    BIG_DON = 3
    BIG_KAT = 4
    DRUMROLL = 5
    BIG_DRUMROLL = 6
    BALLOON = 7
    END = 8
    KUSUDAMA = 9


# ---------------------------------------------------------------------------
# Stage 1 -> Stage 2 Contract: Cached Audio / Tab Analysis (analysis.json)
# ---------------------------------------------------------------------------


class StemPaths(BaseModel):
    drums: str | None = None
    vocals: str | None = None
    bass: str | None = None
    instruments: str | None = None


class BeatEvent(BaseModel):
    time_sec: float = Field(ge=0.0)
    is_downbeat: bool = False
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class TempoRegion(BaseModel):
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    bpm: float = Field(gt=20.0, lt=500.0)
    numerator: int = Field(default=4, ge=1, le=32)
    denominator: int = Field(default=4, ge=1, le=32)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class DrumHit(BaseModel):
    time_sec: float = Field(ge=0.0)
    drum_class: DrumClass
    velocity: float = Field(default=0.8, ge=0.0, le=1.0)
    source: Literal["adtof", "dsp", "hybrid", "tab"] = "hybrid"
    pitch: int | None = Field(default=None, ge=0, le=127)


class OnsetEvent(BaseModel):
    time_sec: float = Field(ge=0.0)
    strength: float = Field(default=0.8, ge=0.0, le=1.0)
    duration_sec: float = Field(default=0.0, ge=0.0)
    pitch_hz: float | None = Field(default=None, ge=0.0)


class EnergyPoint(BaseModel):
    time_sec: float = Field(ge=0.0)
    drums_rms: float = Field(default=0.0, ge=0.0)
    vocals_rms: float = Field(default=0.0, ge=0.0)
    guitar_rms: float = Field(default=0.0, ge=0.0)


class GpSectionMarker(BaseModel):
    bar_idx: int = Field(ge=0)
    label: str
    role: str = "unknown"
    time_sec: float | None = Field(default=None, ge=0.0)


class GpHints(BaseModel):
    sections: list[GpSectionMarker] = Field(default_factory=list)
    bar_meters: dict[int, tuple[int, int]] = Field(default_factory=dict)
    accent_bars: list[int] = Field(default_factory=list)
    tremolo_bars: list[int] = Field(default_factory=list)
    palm_mute_bars: list[int] = Field(default_factory=list)
    track_roles: list[str] = Field(default_factory=list)


class MidiMeasureSpan(BaseModel):
    """One retained MIDI solver span, in decoded audio coordinates.

    This is the accepted output geometry, not an assertion that the source
    recording or original MIDI arrangement is correct.
    """
    solver_bar_index: int = Field(ge=0)
    start_sec: float = Field(ge=0.0, allow_inf_nan=False)
    end_sec: float = Field(gt=0.0, allow_inf_nan=False)
    numerator: int = Field(ge=1, le=32)
    denominator: int = Field(ge=1, le=32)
    # True only for a verified authored 4/4 dense bar that would otherwise split.
    musicxml_dense_grid: bool = False

    @model_validator(mode="after")
    def _validate_span(self) -> MidiMeasureSpan:
        if self.end_sec <= self.start_sec:
            raise ValueError("MIDI measure must have positive duration")
        return self


class SongAnalysis(BaseModel):
    schema_version: str = "1.0"
    song_id: str
    title: str
    artist: str = "Unknown"
    audio_path: str
    duration_sec: float = Field(gt=0.0)
    stems: StemPaths = Field(default_factory=StemPaths)
    beats: list[BeatEvent] = Field(default_factory=list)
    tempo_regions: list[TempoRegion] = Field(default_factory=list)
    drum_hits: list[DrumHit] = Field(default_factory=list)
    # Independently detected audio evidence on the accepted audio clock.
    audio_drum_hits: list[DrumHit] = Field(default_factory=list)
    vocal_events: list[OnsetEvent] = Field(default_factory=list)
    guitar_events: list[OnsetEvent] = Field(default_factory=list)
    energy_curve: list[EnergyPoint] = Field(default_factory=list)
    gp_hints: GpHints | None = None
    # Optional binding to an independently versioned, local alignment sidecar.
    alignment_id: str | None = None
    # Exact retained MIDI output spans, published with the analysis itself.
    # Old projects intentionally retain their pre-existing quantizer path.
    midi_measure_spans: tuple[MidiMeasureSpan, ...] | None = None
    # Opt in on fresh imports; preserve saved chart slot identities.
    midi_subdivision_version: Literal[1] | None = None


# ---------------------------------------------------------------------------
# User / Director's Console Overrides (overrides.json)
# ---------------------------------------------------------------------------


class TempoAnchor(BaseModel):
    time_sec: float = Field(ge=0.0)
    bpm: float | None = Field(default=None, gt=20.0, lt=500.0)
    bpm_multiplier: float = Field(default=1.0, gt=0.1, le=4.0)
    numerator: int = Field(default=4, ge=1, le=32)
    denominator: int = Field(default=4, ge=1, le=32)


class MidiTrackRouting(BaseModel):
    instrument_development: int = Field(default=0, ge=0, le=100)
    instrument_phrasing: int = Field(default=0, ge=0, le=100)
    sustain_rolls: int = Field(default=0, ge=0, le=100)
    handoff_support: int = Field(default=0, ge=0, le=100)
    blend_mode: Literal["simultaneous","phrase_focus","adaptive_handoff"] = "simultaneous"
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    selected_ids: list[str] = Field(min_length=1, max_length=512)
    role_weights: dict[str, int] = Field(default_factory=dict)
    track_weights: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_routing(self):
        import re
        if len(set(self.selected_ids)) != len(self.selected_ids):
            raise ValueError("Duplicate MIDI track selection.")
        if any(not re.fullmatch(r"t\d+:ch(?:[0-9]|1[0-5])", key) for key in [*self.selected_ids,*self.track_weights]):
            raise ValueError("Invalid MIDI track ID.")
        if set(self.role_weights)-{"drums","bass","guitar","keys","vocals","percussion","other"}:
            raise ValueError("Unknown MIDI instrument weight.")
        if any(not 0<=w<=100 for w in [*self.role_weights.values(),*self.track_weights.values()]):
            raise ValueError("MIDI inclusion values must be 0–100.")
        return self


class MidiRoutingAdjustment(BaseModel):
    """Sparse section overrides; absent fields and weight keys inherit."""
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    selected_ids: list[str] | None = Field(default=None, min_length=1, max_length=512)
    role_weights: dict[str, int] = Field(default_factory=dict)
    track_weights: dict[str, int] = Field(default_factory=dict)
    blend_mode: Literal["simultaneous","phrase_focus","adaptive_handoff"] | None = None
    instrument_development: int | None = Field(default=None, ge=0, le=100)
    instrument_phrasing: int | None = Field(default=None, ge=0, le=100)
    sustain_rolls: int | None = Field(default=None, ge=0, le=100)
    handoff_support: int | None = Field(default=None, ge=0, le=100)

    def resolve(self, inherited: MidiTrackRouting | None) -> MidiTrackRouting:
        if inherited is None:
            raise ValueError("Section MIDI adjustments require inherited MIDI routing. Enable song routing or choose Custom MIDI tracks.")
        if inherited.sha256 != self.sha256:
            raise ValueError("Section MIDI adjustments belong to another MIDI source. Re-select section routing.")
        data = inherited.model_dump()
        patch = self.model_dump(exclude_none=True)
        for field in ("role_weights", "track_weights"):
            data[field].update(patch.pop(field, {}))
        data.update(patch)
        return MidiTrackRouting.model_validate(data)


class SectionDifficultyRule(BaseModel):
    profile_key: str | None = Field(default=None, max_length=256)
    profile_modified: bool = False
    source_adjustment: SourceIntentAdjustment | None = None
    groove_stream_density: float | None = Field(default=None, ge=0, le=1)
    source_balloon_share: float | None = Field(default=None, ge=0, le=1)
    pattern_pockets_per_bar: int | None = Field(default=None, ge=1, le=3)
    stream_rate_limit: int | None = Field(default=None, ge=5, le=20)
    midi_routing_mode: Literal["inherit","legacy","tracks","adjust"] = "inherit"
    midi_routing: MidiTrackRouting | None = None
    midi_routing_adjustment: MidiRoutingAdjustment | None = None
    recovery_cadence: Literal["adaptive","4","8","16","sections"] | None = None
    breathing_room: float | None = Field(default=None, ge=0.0, le=1.0)
    tom_mode: TomMode | None = None
    tom_ka_bias: float | None = Field(default=None, ge=0.0, le=1.0)
    tom_alternate: bool | None = None
    source_policy: RhythmSourcePolicy | None = None
    follow_mode: FollowMode = "auto"
    drum_sensitivity: float = Field(default=1.0, ge=0.1, le=3.0)
    vocal_sensitivity: float = Field(default=1.0, ge=0.1, le=3.0)
    enable_big_notes: bool = True
    fold_blasts_to_rolls: bool | None = None
    max_nps: float | None = Field(default=None, gt=0.5, le=30.0)
    scroll_multiplier: float = Field(default=1.0, ge=0.10, le=5.0)
    density_scale: float = Field(default=1.0, ge=0.30, le=2.50)
    big_note_threshold: float | None = Field(default=None, ge=0.6, le=0.98)
    vocal_min_strength: float | None = Field(default=None, ge=0.1, le=0.95)
    guitar_min_strength: float | None = Field(default=None, ge=0.1, le=0.95)
    cymbal_sensitivity: float | None = Field(default=None, ge=0.0, le=2.0)
    ride_cymbal_mode: Literal["accents_and_solo", "full_kat", "ignore"] | None = None
    quiet_guitar_rms_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    quiet_guitar_behavior: Literal["downbeat", "empty"] | None = None
    groove_triple_density: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_double_density: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_triple_complexity: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_triple_max_hits: int | None = Field(default=None, ge=4, le=10)
    groove_triple_max_bpm: float | None = Field(default=None, ge=120.0, le=300.0)
    rhythm_pulse_multiplier: Literal[0.5, 1.0, 2.0] | None = None
    rhythm_speed_mode: Literal["auto", "regular", "mixed", "double"] | None = None
    burst_speed_ceiling: float | None = Field(default=None, ge=120.0, le=300.0)
    groove_triple_style: GrooveTripleStyle | None = None
    groove_phrase_cadence: PhraseCadence | None = None
    groove_quad_density: float | None = Field(default=None, ge=0.0, le=1.0)
    snare_upbeat_triple_chance: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_syncopation_variety: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_don_kat_balance: float | None = Field(default=None, ge=0.0, le=1.0)
    fill_roll_density: float | None = Field(default=None, ge=0.0, le=1.0)
    kusudama_density: float | None = Field(default=None, ge=0.0, le=1.0)
    invert_colors: bool = False
    gogo_time: bool = False
    barline_off: bool = False
    free_timing: bool = False
    blend_style: BlendStyle = "simultaneous"
    phrasing_lead: PhrasingLead = "auto"


class SectionOverride(BaseModel):
    profile_key: str | None = Field(default=None, max_length=256)
    profile_modified: bool = False
    source_adjustment: SourceIntentAdjustment | None = None
    groove_stream_density: float | None = Field(default=None, ge=0, le=1)
    source_balloon_share: float | None = Field(default=None, ge=0, le=1)
    pattern_pockets_per_bar: int | None = Field(default=None, ge=1, le=3)
    stream_rate_limit: int | None = Field(default=None, ge=5, le=20)
    midi_routing_mode: Literal["inherit","legacy","tracks","adjust"] = "inherit"
    midi_routing: MidiTrackRouting | None = None
    midi_routing_adjustment: MidiRoutingAdjustment | None = None
    recovery_cadence: Literal["adaptive","4","8","16","sections"] | None = None
    breathing_room: float | None = Field(default=None, ge=0.0, le=1.0)
    tom_mode: TomMode | None = None
    tom_ka_bias: float | None = Field(default=None, ge=0.0, le=1.0)
    tom_alternate: bool | None = None
    source_policy: RhythmSourcePolicy | None = None
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    label: str = ""
    follow_mode: FollowMode = "auto"
    bpm: float | None = Field(default=None, gt=20.0, lt=500.0)
    bpm_multiplier: float = Field(default=1.0, gt=0.1, le=4.0)
    offset_shift_ms: float = Field(default=0.0, ge=-2000.0, le=2000.0)
    numerator: int | None = Field(default=None, ge=1, le=32)
    denominator: int | None = Field(default=None, ge=1, le=32)
    drum_sensitivity: float = Field(default=1.0, ge=0.1, le=3.0)
    vocal_sensitivity: float = Field(default=1.0, ge=0.1, le=3.0)
    enable_big_notes: bool = True
    fold_blasts_to_rolls: bool | None = None
    max_nps: float | None = Field(default=None, gt=0.5, le=30.0)
    scroll_multiplier: float = Field(default=1.0, ge=0.10, le=5.0)
    density_scale: float = Field(default=1.0, ge=0.30, le=2.50)
    big_note_threshold: float | None = Field(default=None, ge=0.6, le=0.98)
    vocal_min_strength: float | None = Field(default=None, ge=0.1, le=0.95)
    guitar_min_strength: float | None = Field(default=None, ge=0.1, le=0.95)
    cymbal_sensitivity: float | None = Field(default=None, ge=0.0, le=2.0)
    ride_cymbal_mode: Literal["accents_and_solo", "full_kat", "ignore"] | None = None
    quiet_guitar_rms_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    quiet_guitar_behavior: Literal["downbeat", "empty"] | None = None
    groove_triple_density: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_double_density: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_triple_complexity: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_triple_max_hits: int | None = Field(default=None, ge=4, le=10)
    groove_triple_max_bpm: float | None = Field(default=None, ge=120.0, le=300.0)
    rhythm_pulse_multiplier: Literal[0.5, 1.0, 2.0] | None = None
    rhythm_speed_mode: Literal["auto", "regular", "mixed", "double"] | None = None
    burst_speed_ceiling: float | None = Field(default=None, ge=120.0, le=300.0)
    fill_roll_density: float | None = Field(default=None, ge=0.0, le=1.0)
    kusudama_density: float | None = Field(default=None, ge=0.0, le=1.0)
    invert_colors: bool = False
    gogo_time: bool = False
    barline_off: bool = False
    free_timing: bool = False
    blend_style: BlendStyle = "simultaneous"
    phrasing_lead: PhrasingLead = "auto"
    groove_triple_style: GrooveTripleStyle | None = None
    groove_phrase_cadence: PhraseCadence | None = None
    groove_quad_density: float | None = Field(default=None, ge=0.0, le=1.0)
    snare_upbeat_triple_chance: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_syncopation_variety: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_don_kat_balance: float | None = Field(default=None, ge=0.0, le=1.0)
    difficulty_rules: dict[DifficultyLevel, SectionDifficultyRule] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_time_range(self) -> SectionOverride:
        if self.end_sec <= self.start_sec:
            raise ValueError("SectionOverride end_sec must be greater than start_sec")
        return self


class DownbeatMarker(BaseModel):
    time_sec: float = Field(ge=0.0)
    numerator: int | None = Field(default=None, ge=1, le=32)
    denominator: int | None = Field(default=None, ge=1, le=32)
    locked: bool = True


class AlignmentAnchor(BaseModel):
    # Zero-based retained MIDI span and stable solver identity, not GP written numbering.
    source_bar_index: int = Field(ge=0)
    solver_bar_index: int = Field(ge=0)
    alignment_id: str = Field(min_length=1, max_length=200)
    audio_time_sec: float = Field(ge=0.0, allow_inf_nan=False)


class DifficultyRuleOverride(BaseModel):
    follow_mode: FollowMode | None = None
    source_policy: RhythmSourcePolicy | None = None
    honor_section_sources: bool = True
    max_nps: float | None = Field(default=None, gt=0.5, le=30.0)
    star_rating: int | None = Field(default=None, ge=1, le=12)
    density_scale: float | None = Field(default=None, ge=0.5, le=2.5)
    phrase_variation: float | None = Field(default=None, ge=0.0, le=1.0)
    blend_style: BlendStyle | None = None
    phrasing_lead: PhrasingLead | None = None


class HoriOverrides(BaseModel):
    """Song-level overrides of active Hori playability defaults."""
    max_nps_easy: float | None = Field(default=None, gt=0.5, le=30.0)
    min_gap_ms_easy: float | None = Field(default=None, ge=20.0, le=2000.0)
    max_nps_normal: float | None = Field(default=None, gt=0.5, le=30.0)
    min_gap_ms_normal: float | None = Field(default=None, ge=20.0, le=2000.0)
    max_nps_hard: float | None = Field(default=None, gt=0.5, le=30.0)
    min_gap_ms_hard: float | None = Field(default=None, ge=20.0, le=2000.0)
    max_nps_oni: float | None = Field(default=None, gt=0.5, le=30.0)
    min_gap_ms_oni: float | None = Field(default=None, ge=20.0, le=2000.0)
    max_nps_ura: float | None = Field(default=None, gt=0.5, le=30.0)
    min_gap_ms_ura: float | None = Field(default=None, ge=20.0, le=2000.0)
    blast_bpm_threshold: float | None = Field(default=None, gt=60.0, le=600.0)
    min_roll_duration_sec: float | None = Field(default=None, gt=0.05, le=10.0)


class ChartControlSettings(BaseModel):
    source_balloon_share: float = Field(default=0.0, ge=0, le=1)
    midi_routing: MidiTrackRouting | None = None
    recovery_cadence_by_course: dict[DifficultyLevel, Literal["adaptive","4","8","16","sections"]] = Field(default_factory=dict)
    breathing_room_by_course: dict[DifficultyLevel, float] = Field(default_factory=dict)
    hori_overrides: HoriOverrides = Field(default_factory=HoriOverrides)
    tom_mode: TomMode = "legacy"
    tom_ka_bias: float = Field(default=0.5, ge=0.0, le=1.0)
    tom_alternate: bool = False
    hihat_mode: Literal["legacy", "full", "adaptive", "accents", "ignore"] = "legacy"
    target_highway_speed: float | None = Field(default=None, ge=70.0, le=280.0)
    target_highway_speed_by_course: dict[DifficultyLevel, float] = Field(default_factory=dict)
    big_note_threshold: float | None = Field(default=None, ge=0.6, le=0.98)
    quiet_guitar_rms_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    quiet_guitar_behavior: Literal["downbeat", "empty"] | None = None
    fill_rolls_by_course: dict[DifficultyLevel, int] = Field(default_factory=dict)
    fill_roll_density_by_course: dict[DifficultyLevel, float] = Field(default_factory=dict)
    fill_rolls_per_course: int | None = Field(default=None, ge=0, le=12)
    groove_triple_density_by_course: dict[DifficultyLevel, float] = Field(default_factory=dict)
    groove_double_density_by_course: dict[DifficultyLevel, float] = Field(default_factory=dict)
    groove_triples_by_course: dict[DifficultyLevel, int] = Field(default_factory=dict)
    groove_triple_complexity_by_course: dict[DifficultyLevel, float] = Field(default_factory=dict)
    groove_triple_complexity: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_triple_ramp: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_triple_max_bpm: float | None = Field(default=None, ge=120.0, le=300.0)
    rhythm_pulse_multiplier: Literal[0.5, 1.0, 2.0] | None = None
    rhythm_speed_mode: Literal["auto", "regular", "mixed", "double"] | None = None
    burst_speed_ceiling: float | None = Field(default=None, ge=120.0, le=300.0)
    groove_triple_max_hits: int | None = Field(default=None, ge=4, le=10)
    section_phrase_variety: float | None = Field(default=None, ge=0.0, le=1.0)
    auto_section_on_build: bool | None = None
    enable_big_notes: bool | None = None
    fold_blasts_to_rolls: bool | None = None
    ride_cymbal_mode: Literal["accents_and_solo", "full_kat", "ignore"] | None = None
    cymbal_sensitivity: float | None = Field(default=None, ge=0.0, le=2.0)
    vocal_min_strength: float | None = Field(default=None, ge=0.1, le=0.95)
    guitar_min_strength: float | None = Field(default=None, ge=0.1, le=0.95)
    default_blend_style: BlendStyle | None = None
    default_phrasing_lead: PhrasingLead | None = None
    selective_phrase_parts: bool | None = None
    groove_triple_style: GrooveTripleStyle | None = None
    groove_phrase_cadence: PhraseCadence | None = None
    groove_quad_density_by_course: dict[DifficultyLevel, float] = Field(default_factory=dict)
    groove_stream_density_by_course: dict[DifficultyLevel, float] = Field(default_factory=dict)
    include_ura: bool = False
    snare_upbeat_triple_chance: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_syncopation_variety: float | None = Field(default=None, ge=0.0, le=1.0)
    groove_don_kat_balance: float | None = Field(default=None, ge=0.0, le=1.0)
    pattern_pockets_per_bar: int | None = Field(default=None, ge=1, le=3)
    stream_rate_limit: int | None = Field(default=None, ge=5, le=20)
    isolated_cymbal_ka_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    unknown_drum_ka_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    audio_found_ka_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    kusudama_density: float | None = Field(default=None, ge=0.0, le=1.0)
    scene_preset: str | None = None
    difficulty_overrides: dict[DifficultyLevel, DifficultyRuleOverride] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def _validate_course_roll_caps(self) -> ChartControlSettings:
        for difficulty, strength in self.breathing_room_by_course.items():
            if not 0.0 <= strength <= 1.0:
                raise ValueError(f"Breathing room for {difficulty} must be between 0 and 1")
        for difficulty, speed in self.target_highway_speed_by_course.items():
            if not 70.0 <= speed <= 280.0:
                raise ValueError(f"Highway speed for {difficulty} must be between 70 and 280")
        for difficulty, cap in self.fill_rolls_by_course.items():
            if not 0 <= cap <= 12:
                raise ValueError(
                    f"Fill-roll cap for {difficulty} must be between 0 and 12"
                )
        for difficulty, density in self.fill_roll_density_by_course.items():
            if not 0.0 <= density <= 1.0:
                raise ValueError(
                    f"Fill-roll density for {difficulty} must be between 0.0 and 1.0"
                )
        for difficulty, count in self.groove_triples_by_course.items():
            if not 0 <= count <= 60:
                raise ValueError(
                    f"Groove-triple amount for {difficulty} must be between 0 and 60"
                )
        for difficulty, density in self.groove_triple_density_by_course.items():
            if not 0.0 <= density <= 1.0:
                raise ValueError(
                    f"Groove-triple density for {difficulty} must be between 0.0 and 1.0"
                )
        for difficulty, density in self.groove_double_density_by_course.items():
            if not 0.0 <= density <= 1.0:
                raise ValueError(
                    f"Groove-double density for {difficulty} must be between 0.0 and 1.0"
                )
        for difficulty, density in self.groove_quad_density_by_course.items():
            if not 0.0 <= density <= 1.0:
                raise ValueError(
                    f"Groove-quad density for {difficulty} must be between 0.0 and 1.0"
                )
        for difficulty, density in self.groove_stream_density_by_course.items():
            if not 0.0 <= density <= 1.0:
                raise ValueError(f"Groove-stream density for {difficulty} must be between 0.0 and 1.0")
        for difficulty, comp in self.groove_triple_complexity_by_course.items():
            if not 0.0 <= comp <= 1.0:
                raise ValueError(
                    f"Groove-triple complexity for {difficulty} must be between 0.0 and 1.0"
                )
        return self


class SongOverrides(ChartControlSettings):
    source_arrangement: SourceArrangementSettings | None = None
    editor_append_tag: str = ""
    schema_version: str = "1.0"
    song_id: str
    title: str | None = None
    artist: str | None = None
    preset: str = "punk_gallop"
    global_offset_ms: float | None = None
    startup_preroll_sec: Literal[0, 2] | None = None  # Simulator-only, never a grid shift.
    tempo_anchors: list[TempoAnchor] = Field(default_factory=list)
    sections: list[SectionOverride] = Field(default_factory=list)
    note_edits: dict[str, int] = Field(default_factory=dict)
    balloon_counts_by_course: dict[DifficultyLevel, list[int]] = Field(default_factory=dict)
    custom_downbeats: list[DownbeatMarker] = Field(default_factory=list)
    barline_times: list[float] = Field(default_factory=list)
    alignment_anchors: list[AlignmentAnchor] = Field(default_factory=list)
    # Source-aligned 3/4 pairs; retain original source geometry, group only at arrangement.
    meter_pair_starts: list[int] = Field(default_factory=list)
    meter_pair_source_count: int | None = Field(default=None, ge=1)
    # Unpaired original 3/4 bars use 3/8 at half quarter-note BPM.
    meter_pair_singletons: list[int] = Field(default_factory=list)
    # True for new conversions or explicitly repaired legacy scroll.
    meter_pair_scroll_fixed: bool = False
    course_sources: dict[DifficultyLevel, DifficultyLevel] = Field(default_factory=dict)
    disabled_courses: list[DifficultyLevel] = Field(default_factory=list)
    tap_latency_ms: float = Field(default=0.0, ge=-250.0, le=250.0)
    trim_end_sec: float | None = Field(default=None, gt=0.0)
    outro_bars: int = Field(default=0, ge=0, le=8)
    audio_fade_duration_sec: float | None = Field(default=None, gt=0.0, le=30.0)

    @model_validator(mode="after")
    def _validate_balloon_counts(self) -> SongOverrides:
        if self.include_ura and "ura" not in self.course_sources:
            if "ura" not in self.difficulty_overrides and "oni" in self.difficulty_overrides:
                self.difficulty_overrides["ura"] = self.difficulty_overrides["oni"].model_copy(update={"star_rating": None})
            for section in self.sections:
                if "ura" not in section.difficulty_rules and "oni" in section.difficulty_rules:
                    section.difficulty_rules["ura"] = section.difficulty_rules["oni"].model_copy(deep=True)
        if self.audio_fade_duration_sec is not None and self.trim_end_sec is None:
            raise ValueError("An audio fade requires a chart tail trim.")
        for difficulty, counts in self.balloon_counts_by_course.items():
            if any(count < 1 or count > 1000 for count in counts):
                raise ValueError(f"Balloon counts for {difficulty} must be between 1 and 1000")
        if self.meter_pair_starts or self.meter_pair_singletons:
            pairs = set(self.meter_pair_starts)
            singles = set(self.meter_pair_singletons)
            count = self.meter_pair_source_count
            if (count is None or len(pairs)!=len(self.meter_pair_starts)
                or len(singles)!=len(self.meter_pair_singletons)
                or any(i<0 or i+1>=count or i+1 in pairs for i in pairs)
                or any(i<0 or i>=count or i in pairs or i-1 in pairs for i in singles)):
                raise ValueError("Invalid paired source meter mapping.")
        anchors = sorted(self.alignment_anchors, key=lambda a:a.source_bar_index)
        if any(b.source_bar_index<=a.source_bar_index or b.solver_bar_index<=a.solver_bar_index
               or b.audio_time_sec<=a.audio_time_sec or b.alignment_id!=a.alignment_id
               for a,b in zip(anchors,anchors[1:])):
            raise ValueError("Alignment anchors must be unique, ordered, and belong to one captured source.")
        self.alignment_anchors = anchors
        if self.barline_times:
            if len(self.barline_times) < 2:
                raise ValueError("barline_times must contain at least 2 timestamps")
            for idx, t in enumerate(self.barline_times):
                if t < 0.0:
                    raise ValueError("barline_times cannot be negative")
                if idx > 0 and t <= self.barline_times[idx - 1]:
                    raise ValueError("barline_times must be strictly increasing")
        return self


# ---------------------------------------------------------------------------
# Stage 2 -> Stage 3 Contract: Quantized Taiko Chart IR
# ---------------------------------------------------------------------------


class ChartMeasure(BaseModel):
    measure_idx: int = Field(ge=0)
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    bpm: float = Field(gt=20.0, lt=500.0)
    numerator: int = Field(default=4, ge=1, le=32)
    denominator: int = Field(default=4, ge=1, le=32)
    scroll: float = Field(default=1.0, gt=0.0, le=10.0)
    gogo: bool = False
    barline_off: bool = False
    free_timing: bool = False
    notes: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_measure(self) -> ChartMeasure:
        if self.end_sec <= self.start_sec:
            raise ValueError("ChartMeasure end_sec must be greater than start_sec")
        if len(self.notes) == 0:
            raise ValueError("ChartMeasure notes grid must not be empty")
        valid_values = {n.value for n in TaikoNote}
        for val in self.notes:
            if val not in valid_values:
                raise ValueError(f"Invalid Taiko note code: {val}")
        return self


class ChartDifficulty(BaseModel):
    # Last generated source anchors; not a live attribution of manual edits.
    source_bar_trace: dict[int, list[str]] = Field(default_factory=dict)
    build_report: dict | None = None
    difficulty: DifficultyLevel
    level_stars: int = Field(default=5, ge=1, le=12)
    measures: list[ChartMeasure] = Field(default_factory=list)
    balloon_counts: list[int] = Field(default_factory=list)


class TaikoChart(BaseModel):
    title: str
    subtitle: str = ""
    wave_filename: str
    offset_sec: float = 0.0
    demo_start_sec: float = 0.0
    base_bpm: float = Field(gt=20.0, lt=500.0)
    genre: str = "Punk / Hardcore"
    scene_preset: str = ""
    courses: list[ChartDifficulty] = Field(default_factory=list)


class SavedProject(BaseModel):
    schema_version: str = "1.0"
    project_name: str
    mode: Literal["song", "imported_tja"]
    song_id: str | None = None
    source_tja_path: str | None = None
    overrides: SongOverrides
    active_difficulty: DifficultyLevel = "hard"
    playhead_sec: float = Field(default=0.0, ge=0.0)
    lane_zoom: float = Field(default=340.0, ge=90.0, le=1240.0)
    chart_snapshot: TaikoChart | None = None
    saved_at: str = ""
