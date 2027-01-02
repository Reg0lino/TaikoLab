"""Persisted opt-in source arrangement, independent of portable chart profiles."""
from typing import Literal
from pydantic import Field, model_validator
from taikolab.source_intent import SourceIntentV1, Percent, SourceRole, TrackID, _IntentValue
from taikolab.source_intent_resolver import SourceScopeRule, resolve_source_scope

CourseName=Literal["easy","normal","hard","oni","ura"]
COURSES=("easy","normal","hard","oni","ura")


class SectionIntentSettings(_IntentValue):
    section_index: int = Field(strict=True,ge=0)
    start_sec: float = Field(ge=0,allow_inf_nan=False)
    end_sec: float = Field(gt=0,allow_inf_nan=False)
    shared: SourceScopeRule | None = None
    by_course: dict[CourseName,SourceScopeRule] = Field(default_factory=dict)

    @model_validator(mode="after")
    def positive_span(self):
        if self.end_sec<=self.start_sec:
            raise ValueError("Section intent must have positive length.")
        return self


class SourceArrangementSettings(_IntentValue):
    schema_version: Literal["1.0"]="1.0"
    song: SourceIntentV1
    # Song-wide track classification, tied to the exact song MIDI fingerprint.
    track_role_overrides: dict[TrackID, SourceRole] = Field(default_factory=dict, max_length=512)
    course_rules: dict[CourseName,SourceScopeRule] = Field(default_factory=dict)
    sections: tuple[SectionIntentSettings,...] = ()
    development_strength: Percent = 0
    strength_by_course: dict[CourseName,Percent] = Field(default_factory=dict)
    honor_section_sources: dict[CourseName,bool] = Field(default_factory=dict)
    # Only explicit adoption may supersede old saved section source settings.
    # They remain in SongOverrides for rollback; no legacy fields are deleted.
    supersede_legacy_sections: bool = False

    @model_validator(mode="after")
    def unique_sections(self):
        if self.track_role_overrides and self.song.authorization.midi is None:
            raise ValueError("Instrument assignments require an exact song MIDI fingerprint.")
        if len({s.section_index for s in self.sections})!=len(self.sections):
            raise ValueError("Duplicate section intent bindings.")
        return self


def _course_value(values,difficulty,alias,default=None):
    return values.get(difficulty,values.get(alias,default))


def saved_build_inputs(overrides,difficulty,rule_difficulty=None):
    """Resolve persisted intent into the existing opt-in builder arguments."""
    from taikolab.arranger.source_scope import CourseSourceScopes, SectionSourceScope
    settings=SourceArrangementSettings.model_validate(overrides.source_arrangement.model_dump())
    alias=rule_difficulty or difficulty
    bindings={s.section_index:SectionSourceScope(section_index=s.section_index,start_sec=s.start_sec,end_sec=s.end_sec,
        shared=s.shared,course=_course_value(s.by_course,difficulty,alias)) for s in settings.sections}
    for i,sec in enumerate(overrides.sections):
        rule=sec.difficulty_rules.get(difficulty) or sec.difficulty_rules.get(alias)
        local=getattr(rule,"source_adjustment",None)
        shared=getattr(sec,"source_adjustment",None)
        if local is None and shared is None:continue
        if i in bindings:
            raise ValueError("Section has an existing advanced source scope; resolve it before applying a new local adjustment.")
        bindings[i]=SectionSourceScope(section_index=i,start_sec=sec.start_sec,end_sec=sec.end_sec,
            shared=SourceScopeRule(mode="adjust",adjustment=shared) if shared else None,
            course=SourceScopeRule(mode="adjust",adjustment=local) if local else None)
    scopes=CourseSourceScopes(
        course=_course_value(settings.course_rules,difficulty,alias),
        sections=tuple(bindings.values()),
        honor_section_sources=_course_value(settings.honor_section_sources,difficulty,alias,True))
    strength=_course_value(settings.strength_by_course,difficulty,alias,settings.development_strength)
    # A global strength does not force a preserve/revoice course to develop.
    # The explicit builder still rejects contradictory direct-call arguments.
    # For saved settings, actual effective scopes determine whether strength is used.
    if settings.supersede_legacy_sections:
        overrides=overrides.model_copy(deep=True)
        for sec in overrides.sections:
            sec.midi_routing_mode="inherit"
            for rule in sec.difficulty_rules.values():rule.midi_routing_mode="inherit"
    return overrides,settings.song,scopes,strength


def preflight_new_song(settings,scan):
    """Validate exact MIDI identities before the wizard replaces any workspace."""
    from taikolab.arranger.source_scope import validate_build_intent
    from taikolab.source_intent_resolver import SourceInventory,InventoryTrack,resolve_source_activity
    if settings.sections:
        raise ValueError("New song source arrangement cannot bind old section timing; use the Customizer after alignment.")
    if scan["midi_type"]==2:
        raise ValueError("Source arrangement requires a MIDI with a shared timeline.")
    from taikolab.ingest.midi_tracks import apply_role_overrides
    if settings.track_role_overrides:
        scan=apply_role_overrides(scan,settings.track_role_overrides,settings.song.authorization.midi.sha256)
    inventory=SourceInventory(sha256=scan["sha256"],tracks=tuple(
        InventoryTrack(track_id=r["id"],role=r["role"]) for r in scan["tracks"]))
    for course in COURSES:
        result=resolve_source_scope(song=settings.song,course=settings.course_rules.get(course))
        validate_build_intent(result.intent)
        resolve_source_activity(result.intent,(),inventory=inventory)


def draft_midi_migration(overrides,inventory_sha256,tracks,*,blend_override=None,development_strength=0,carry_expression=False):
    """Explicit draft, not a parity guarantee or automatic migration."""
    from taikolab.source_intent_compat import project_midi_route
    from taikolab.arranger.section_routing import explicit_spec
    if overrides.midi_routing is None:
        raise ValueError("Legacy aggregate follow rules cannot be migrated exactly; select verified MIDI tracks first.")
    supported=(None,"simultaneous","phrase_focus","adaptive_handoff") if carry_expression else (None,"simultaneous","phrase_focus")
    if blend_override not in supported:
        raise ValueError("Choose a supported blend for migration.")
    if type(development_strength) is not int or not 0<=development_strength<=100:
        raise ValueError("Development strength must be an integer from 0 to 100.")
    if carry_expression and development_strength:
        raise ValueError("Choose either saved expression settings or an explicit development strength, not both.")
    def convert(route):
        if route is None:raise ValueError("Legacy-only section routing requires an explicit MIDI source choice.")
        p=project_midi_route(route,inventory_sha256=inventory_sha256,tracks=tracks)
        intent=p.intent
        blend=blend_override or intent.blend
        if blend not in supported:
            raise ValueError("Adaptive handoff cannot be migrated yet; explicitly choose a supported blend.")
        if carry_expression:
            active=bool(route.instrument_development or route.sustain_rolls)
            return SourceIntentV1.model_validate({**intent.model_dump(),"blend":blend,
                "fidelity":"develop" if active else "preserve",
                "development_strength":route.instrument_development if active else 0,
                "phrase_awareness":route.instrument_phrasing if active else 0,
                "sustain_rolls":route.sustain_rolls if active else 0,
                "handoff_support":route.handoff_support if blend=="adaptive_handoff" else 0})
        return SourceIntentV1.model_validate({**intent.model_dump(),"blend":blend,
                 "fidelity":"develop" if development_strength else "preserve"})
    song=convert(overrides.midi_routing)
    sections=[]
    for i,sec in enumerate(overrides.sections):
        inherited=explicit_spec(sec,overrides.midi_routing)
        shared=SourceScopeRule(mode="replace",intent=convert(inherited)) if sec.midi_routing_mode!="inherit" else None
        rules={}
        for course,rule in sec.difficulty_rules.items():
            if rule.midi_routing_mode!="inherit":
                rules[course]=SourceScopeRule(mode="replace",intent=convert(explicit_spec(rule,inherited)))
        if shared is not None or rules:
            sections.append(SectionIntentSettings(section_index=i,start_sec=sec.start_sec,end_sec=sec.end_sec,
                                                  shared=shared,by_course=rules))
    return SourceArrangementSettings(song=song,sections=tuple(sections),development_strength=development_strength,
                                    supersede_legacy_sections=bool(sections))
