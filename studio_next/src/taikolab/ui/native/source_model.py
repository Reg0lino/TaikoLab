"""Qt-independent MIDI inspection and source-arrangement draft state."""
from dataclasses import dataclass
from hashlib import sha256
import io
import json
from pathlib import Path

from taikolab.ingest.midi_tracks import inventory, MAX_MIDI_BYTES
from taikolab.source_intent import MidiSelection, SourceAuthorization, SourceIntentV1, RoleWeight, TrackWeight
from taikolab.source_arrangement import SourceArrangementSettings, COURSES, draft_midi_migration
from taikolab.source_intent_resolver import SourceInventory, InventoryTrack, resolve_source_activity, resolve_source_scope
from taikolab.schemas import SongOverrides
from taikolab.arranger.source_scope import validate_build_intent

ROLES=("drums","bass","guitar","keys","vocals","percussion","other")
LABELS={"drums":"Drums","bass":"Bass","guitar":"Guitar","keys":"Keys / synth",
        "vocals":"Vocals","percussion":"Percussion","other":"Other"}
BINS=120


@dataclass(frozen=True)
class Track:
    id: str
    name: str
    role: str
    channel: int
    note_count: int
    activity: tuple[int,...]


@dataclass(frozen=True)
class SourceData:
    path: Path
    sha256: str
    midi_type: int
    tracks: tuple[Track,...]
    domain: str
    extent: float
    warnings: tuple[str,...]=()
    overrides: SongOverrides | None=None

    @property
    def inventory(self):
        return SourceInventory(sha256=self.sha256,tracks=tuple(
            InventoryTrack(track_id=t.id,role=t.role) for t in self.tracks))

    def scan_rows(self):
        return [{"id":t.id,"role":t.role,"name":t.name} for t in self.tracks]


def _bin(position,extent):
    return min(BINS-1,max(0,int(position/max(extent,1e-9)*BINS)))


def load_source(path,workspace=False):
    """Read MIDI once for raw inventory and fixed-size score activity bins.

    Aligned workspace evidence is used for the plot only when independently
    verified by the existing reference reader. No new alignment is performed.
    """
    import mido
    from taikolab.ingest.instrument_reference import load_references
    path=Path(path)
    folder=path if workspace else None
    if workspace:
        path=next((folder/n for n in ("input.mid","input.midi") if (folder/n).is_file()),None)
        if path is None:raise ValueError("Workspace has no staged input.mid or input.midi.")
    if path.suffix.lower() not in (".mid",".midi") or not path.is_file():
        raise ValueError("Choose an existing MIDI file.")
    with path.open("rb") as stream:raw=stream.read(MAX_MIDI_BYTES+1)
    if len(raw)>MAX_MIDI_BYTES:raise ValueError("MIDI exceeds the 64 MB scan limit.")
    mid=mido.MidiFile(file=io.BytesIO(raw))
    scan=inventory(mid,sha256(raw).hexdigest())
    if not scan["tracks"]:raise ValueError("MIDI contains no playable note attacks.")
    warnings=list(scan["warnings"])
    bins={r["id"]:[0]*BINS for r in scan["tracks"]}
    extent=max((sum(msg.time for msg in track) for track in mid.tracks),default=0)
    for i,track in enumerate(mid.tracks):
        tick=0
        for msg in track:
            tick+=msg.time
            if msg.type=="note_on" and msg.velocity:
                bins[f"t{i}:ch{msg.channel}"][_bin(tick,extent)]+=1
    domain="MIDI score position" if mid.type!=2 else "Independent track positions"
    overrides=None
    if workspace:
        try:
            ref=load_references(folder)
            if ref["sha256"]!=scan["sha256"]:raise ValueError("Reference MIDI does not match the scanned file.")
            duration=float(json.loads((folder/"analysis.json").read_text(encoding="utf-8"))["duration_sec"])
            aligned={key:[0]*BINS for key in bins}
            for row in ref["tracks"]:
                for event in row["events"]:aligned[row["id"]][_bin(event["time_sec"],duration)]+=1
            extent=duration;bins=aligned;domain="Aligned audio time"
        except (ValueError,OSError,KeyError,TypeError,ImportError,EOFError) as exc:
            warnings.append(f"Aligned reference unavailable: {exc}")
        override_path=folder/"overrides.json"
        if override_path.is_file():
            try:overrides=SongOverrides.model_validate_json(override_path.read_text(encoding="utf-8"))
            except (ValueError,OSError) as exc:warnings.append(f"Saved settings unavailable: {exc}")
    tracks=tuple(Track(r["id"],r["name"],r["role"],r["channel"],r["note_count"],tuple(bins[r["id"]]))
                 for r in scan["tracks"])
    return SourceData(path,scan["sha256"],scan["midi_type"],tracks,domain,extent,tuple(warnings),overrides)


class SourceDraft:
    def __init__(self,data:SourceData):
        self.data=data
        self.selected={t.id for t in data.tracks}
        self.role_weights={r:100 for r in ROLES}
        self.track_weights={t.id:100 for t in data.tracks}
        self.primary=set()
        self.fallback=False
        self.blend="simultaneous"
        self.fidelity="preserve"
        self.strength=0
        self.base=None

    @property
    def selected_roles(self):
        return {t.role for t in self.data.tracks if t.id in self.selected}

    def set_selected(self,tid,enabled):
        if enabled:self.selected.add(tid)
        else:self.selected.discard(tid)
        self._normalize()

    def set_family(self,role,enabled):
        for t in self.data.tracks:
            if t.role==role:
                if enabled:self.selected.add(t.id)
                else:self.selected.discard(t.id)
        self._normalize()

    def _normalize(self):
        self.primary.intersection_update(self.selected_roles)
        if not self.primary or not self.selected_roles-self.primary:self.fallback=False

    def load(self,settings):
        settings=SourceArrangementSettings.model_validate(settings)
        intent=settings.song
        validate_build_intent(intent)
        resolve_source_activity(intent,(),inventory=self.data.inventory)
        selected={t.id for t in self.data.tracks if intent.authorization.permits(
            t.role,track_id=t.id,source_sha256=self.data.sha256)}
        if not selected:raise ValueError("Draft has no matching MIDI tracks.")
        if {t.role for t in self.data.tracks if t.id in selected}!=set(intent.authorization.roles):
            raise ValueError("Draft authorizes families without matching tracks; review source choices before converting.")
        if intent.authorization.midi is not None and selected!=set(intent.authorization.midi.track_ids):
            raise ValueError("Draft track/role authorization cannot be represented safely in this inspector.")
        # Commit only after identity and supported blend validation.
        self.selected=selected
        self.role_weights={r:100 for r in ROLES}
        self.role_weights.update({w.role:w.percent for w in intent.role_weights})
        self.track_weights={t.id:100 for t in self.data.tracks}
        self.track_weights.update({w.track_id:w.percent for w in intent.track_weights})
        self.primary=set(intent.primary_roles)
        self.fallback=intent.fallback=="when_primary_absent"
        self.blend=intent.blend;self.fidelity=intent.fidelity
        self.strength=settings.development_strength
        self.base=settings
        self._normalize()

    def migrate(self,blend_override=None):
        if self.data.overrides is None:raise ValueError("No saved workspace routing is available.")
        self.load(draft_midi_migration(self.data.overrides,self.data.sha256,self.data.scan_rows(),blend_override=blend_override))

    def build(self):
        if self.data.midi_type==2:raise ValueError("Format 2 is scan-only; independent track timelines cannot be arranged.")
        roles=tuple(r for r in ROLES if r in self.selected_roles)
        ids=tuple(t.id for t in self.data.tracks if t.id in self.selected)
        if not ids:raise ValueError("Select at least one MIDI track.")
        intent=SourceIntentV1(authorization=SourceAuthorization(roles=roles,
            midi=MidiSelection(sha256=self.data.sha256,track_ids=ids)),
            primary_roles=tuple(r for r in roles if r in self.primary),
            fallback="when_primary_absent" if self.fallback else "never",
            blend=self.blend,fidelity=self.fidelity,
            role_weights=tuple(RoleWeight(role=r,percent=self.role_weights[r]) for r in roles if self.role_weights[r]!=100),
            track_weights=tuple(TrackWeight(track_id=t,percent=self.track_weights[t]) for t in ids if self.track_weights[t]!=100))
        payload=self.base.model_dump() if self.base else {}
        payload.update(song=intent.model_dump(),development_strength=self.strength)
        settings=SourceArrangementSettings.model_validate(payload)
        # Existing scope snapshots are retained, not silently removed. Verify
        # all effective scope identities before allowing a new draft to save.
        if settings.sections:
            if self.data.overrides is None:
                raise ValueError("Section-bound drafts require the original workspace, not a standalone MIDI file.")
            for sec in settings.sections:
                if sec.section_index>=len(self.data.overrides.sections):
                    raise ValueError("Section-bound draft refers to a missing workspace section.")
                source=self.data.overrides.sections[sec.section_index]
                if (source.start_sec,source.end_sec)!=(sec.start_sec,sec.end_sec):
                    raise ValueError("Section-bound draft timing changed; reload the workspace section settings.")
        inv=self.data.inventory
        for course in COURSES:
            rule=settings.course_rules.get(course)
            for sec in (None,*settings.sections):
                result=resolve_source_scope(song=settings.song,course=rule,
                    section=sec.shared if sec else None,section_course=sec.by_course.get(course) if sec else None,
                    honor_section_sources=settings.honor_section_sources.get(course,True))
                validate_build_intent(result.intent)
                resolve_source_activity(result.intent,(),inventory=inv)
        return settings
