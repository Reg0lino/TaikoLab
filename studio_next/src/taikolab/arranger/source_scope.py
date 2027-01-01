"""A5: resolve source scopes onto the existing output bar grid."""
from dataclasses import dataclass
from pydantic import Field, model_validator
from taikolab.source_intent import SourceIntentV1, _IntentValue
from taikolab.source_intent_resolver import SourceScopeRule, resolve_source_scope


class SectionSourceScope(_IntentValue):
    """Bind an edit to the exact section snapshot; reject stale timing."""
    section_index: int = Field(strict=True, ge=0)
    start_sec: float = Field(ge=0, allow_inf_nan=False)
    end_sec: float = Field(gt=0, allow_inf_nan=False)
    shared: SourceScopeRule | None = None
    course: SourceScopeRule | None = None

    @model_validator(mode="after")
    def validate_span(self):
        if self.end_sec<=self.start_sec:
            raise ValueError("Section source scope must have a positive span.")
        return self


class CourseSourceScopes(_IntentValue):
    """Overrides for the particular course being built, not saved state."""
    course: SourceScopeRule | None = None
    sections: tuple[SectionSourceScope,...] = ()
    honor_section_sources: bool = True

    @model_validator(mode="after")
    def unique_sections(self):
        if len({s.section_index for s in self.sections})!=len(self.sections):
            raise ValueError("Duplicate section source scopes.")
        return self


@dataclass(frozen=True)
class IntentZone:
    start: int
    stop: int
    owner: int | None
    intent: SourceIntentV1
    trace: tuple[tuple[str,str],...]

    def report(self):
        return {"first_bar":self.start+1,"last_bar":self.stop,
                "section_index":self.owner,"effective":self.intent.model_dump(mode="json"),
                "trace":[list(x) for x in self.trace]}


def validate_build_intent(intent):
    if intent is None:
        raise ValueError("Legacy source shadow is not supported in a scoped SourceIntent build.")
    if intent.blend not in ("simultaneous","phrase_focus") or intent.lead_roles:
        raise ValueError("SourceIntent supports simultaneous and automatic phrase focus only; explicit leads and other blends are not yet wired.")


def resolve_course_zones(song,scopes,sections,slots):
    scopes=CourseSourceScopes.model_validate(scopes)
    edits={s.section_index:s for s in scopes.sections} if scopes.honor_section_sources else {}
    for i,edit in edits.items():
        if i>=len(sections):
            raise ValueError("Section source scope refers to a missing section.")
        sec=sections[i]
        if (sec.start_sec,sec.end_sec)!=(edit.start_sec,edit.end_sec):
            raise ValueError("Section source scope timing changed; refresh the section selection.")
    zones=[]
    cache={}
    for i,slot in enumerate(slots):
        mid=(slot.start_sec+slot.end_sec)/2
        owners=[n for n,sec in enumerate(sections) if sec.start_sec<=mid<sec.end_sec]
        if len(owners)>1 and scopes.honor_section_sources:
            raise ValueError(f"Overlapping sections at bar {i+1}; source scope is ambiguous.")
        owner=owners[0] if owners and scopes.honor_section_sources else None
        if owner not in cache:
            edit=edits.get(owner)
            r=resolve_source_scope(song=song,course=scopes.course,
                section=edit.shared if edit else None,section_course=edit.course if edit else None,
                honor_section_sources=scopes.honor_section_sources)
            validate_build_intent(r.intent)
            cache[owner]=r
        r=cache[owner]
        if zones and zones[-1].owner==owner:
            prev=zones[-1]
            zones[-1]=IntentZone(prev.start,i+1,owner,r.intent,r.trace)
        else:
            zones.append(IntentZone(i,i+1,owner,r.intent,r.trace))
    return tuple(zones)


def select_scoped_events(data,zones,locate,threshold,select):
    """Partition attacks once, retaining complete inventory identity per zone."""
    by_bar={i:zone for zone in zones for i in range(zone.start,zone.stop)}
    windows={i:(z.start,(i-z.start)//4) for i,z in by_bar.items()}
    buckets={z.start:{} for z in zones}
    for row in data["tracks"]:
        for event in row["events"]:
            pos=locate(event["time_sec"])
            if pos is None or pos[0] not in by_bar:continue
            zone=by_bar[pos[0]]
            buckets[zone.start].setdefault(row["id"],[]).append(event)
    events=[];activity=[];summaries=[];combined={}
    metrics=("eligible","after_activity","after_track_weight","family_unique","weighted")
    for zone in zones:
        rows=[{**row,"events":buckets[zone.start].get(row["id"],[])} for row in data["tracks"]]
        selected,report,active=select({**data,"tracks":rows},zone.intent,locate,threshold,windows.__getitem__)
        events.extend(selected)
        activity.extend(active)
        summaries.append({**zone.report(),"tracks":{
            tid:{key:r[key] for key in ("eligible","after_activity","weighted")}
            for tid,r in report.items() if r["eligible"] or r["weighted"]}})
        for row in data["tracks"]:
            tid=row["id"];r=report[tid]
            if tid not in combined:
                combined[tid]={**r,"source_attacks":len(row["events"]),
                               **{key:0 for key in metrics},"scope_weights":[]}
            target=combined[tid]
            for key in metrics:target[key]+=r.get(key,0)
            target["scope_weights"].append({"first_bar":zone.start+1,"last_bar":zone.stop,
                "weight_pct":r["weight_pct"],"authorization":r["authorization"]})
            if target["weight_pct"]!=r["weight_pct"]:target["weight_pct"]=None
            if target["authorization"]!=r["authorization"]:target["authorization"]="varies_by_scope"
    return events,combined,activity,summaries,by_bar,windows
