"""Portable, validated profile recipes; never serialize concrete MIDI identities."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

from taikolab.schemas import ChartControlSettings
from taikolab.source_intent import SourceRole, RhythmicFidelity

ROLES = ("drums", "bass", "guitar", "keys", "vocals", "percussion", "other")


class MidiRoutingRecipe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role_weights: dict[str, int]
    blend_mode: Literal["simultaneous", "phrase_focus", "adaptive_handoff"] = "simultaneous"
    instrument_development: int = Field(default=0, ge=0, le=100)
    instrument_phrasing: int = Field(default=0, ge=0, le=100)
    sustain_rolls: int = Field(default=0, ge=0, le=100)
    handoff_support: int = Field(default=0, ge=0, le=100)
    required_roles: list[str] = Field(default_factory=list, max_length=7)
    min_families: int = Field(default=1, ge=1, le=7)

    @model_validator(mode="after")
    def validate_families(self):
        if set(self.role_weights) - set(ROLES):
            raise ValueError("Unknown MIDI instrument family in profile recipe.")
        if any(not 0 <= v <= 100 for v in self.role_weights.values()):
            raise ValueError("Instrument inclusion values must be 0–100.")
        active = {r for r, v in self.role_weights.items() if v > 0}
        if len(active) < self.min_families or not set(self.required_roles) <= active:
            raise ValueError("Profile recipe needs enough enabled instrument families.")
        return self



class StudioSourceRecipe(BaseModel):
    """Portable source behavior; no MIDI identity or assignment may enter."""
    model_config = ConfigDict(extra="forbid")
    fidelity: RhythmicFidelity = "develop"
    lead: SourceRole | Literal["auto"] = "auto"
    primary: Literal["blend", "only", "fallback"] = "blend"
    vocalSustainPriority: bool = False
    audioFillRolls: bool = False
    courseFocus: dict[Literal["easy","normal","hard","oni","ura"], str] = Field(default_factory=dict)

    def validate_route(self, route: MidiRoutingRecipe):
        active={role for role,weight in route.role_weights.items() if weight>0}
        if self.lead!="auto" and self.lead not in active:
            raise ValueError("Profile lead must have positive inclusion.")
        if self.primary!="blend" and self.lead=="auto":
            raise ValueError("Profile priority requires a lead.")
        if self.primary=="fallback" and len(active)<2:
            raise ValueError("Profile fallback requires another family.")
        for choice in self.courseFocus.values():
            if choice in ("all","inherit"):continue
            role,sep,policy=choice.partition(":")
            if not sep or role not in active or policy not in ("only","prefer","fallback"):
                raise ValueError("Invalid course source focus.")
            if policy=="fallback" and len(active)<2:
                raise ValueError("Course fallback requires another family.")
        return self


def saved_profile(controls: dict, previous: dict | None = None) -> dict:
    """An absent recipe (old client) preserves existing semantics; null means legacy."""
    output = ChartControlSettings.model_validate(controls).model_dump(
        exclude_none=True, exclude={"midi_routing"}
    )
    for incoming in (controls, previous or {}):
        if "midi_routing_recipe" not in incoming:
            continue
        recipe = incoming["midi_routing_recipe"]
        output["midi_routing_recipe"] = (
            None if recipe is None else MidiRoutingRecipe.model_validate(recipe).model_dump()
        )
        break
    # Explicit null removes a previous Studio recipe; older clients preserve it.
    for incoming in (controls, previous or {}):
        if "studio_source_recipe" not in incoming:continue
        recipe=incoming["studio_source_recipe"]
        if recipe is None:
            output["studio_source_recipe"]=None
        else:
            route=output.get("midi_routing_recipe")
            if not route:raise ValueError("Source-guided profile needs a MIDI family recipe.")
            output["studio_source_recipe"]=StudioSourceRecipe.model_validate(recipe).validate_route(
                MidiRoutingRecipe.model_validate(route)).model_dump()
        break
    return output
