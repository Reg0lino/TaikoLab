"""Portable, validated profile recipes; never serialize concrete MIDI identities."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

from taikolab.schemas import ChartControlSettings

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
    return output
