"""Native draft storage. Never writes published chart or canonical overrides."""
from hashlib import sha256
from pathlib import Path
import os
import tempfile
from typing import Literal
from pydantic import BaseModel,ConfigDict
from taikolab.config import load_config
from taikolab.schemas import TaikoChart,SongOverrides
from taikolab.source_arrangement import SourceArrangementSettings
from taikolab.arranger.chart_rebuild import geometry
from .preview_model import _validate_rolls
from .source_model import SourceDraft

DRAFT_NAME="native_session_draft.json"
MAX_BYTES=128*1024*1024


def workspace_root():
    cfg=load_config()
    return (cfg.root_dir/Path(cfg.settings.workspace_dir)).resolve()


def list_workspaces(root):
    """Immediate workspace folders only; no audio/JSON decoding."""
    try:entries=list(Path(root).iterdir())
    except FileNotFoundError:return []
    return sorted((p for p in entries if p.is_dir() and any(
        (p/name).is_file() for name in ("analysis.json","input.mid","input.midi"))),
        key=lambda p:p.name.casefold())


def fingerprint(context):
    context.check()
    digest=sha256()
    for name,size,_ in context.stamp:
        digest.update(name.encode("utf-8")+b"\0")
        if size is None:digest.update(b"missing\0");continue
        h=sha256()
        with (context.folder/name).open("rb") as stream:
            for chunk in iter(lambda:stream.read(1024*1024),b""):h.update(chunk)
        digest.update(h.digest())
    context.check()
    return digest.hexdigest()


class SessionDraft(BaseModel):
    model_config=ConfigDict(extra="forbid")
    version: Literal[1]=1
    baseline_sha256: str
    song_id: str
    chart: TaikoChart
    overrides: SongOverrides
    source: SourceArrangementSettings


def _validate(context,payload):
    if payload.song_id!=context.analysis.song_id or payload.overrides.song_id!=payload.song_id:
        raise ValueError("Draft belongs to a different workspace.")
    original=context.chart
    if payload.chart.model_dump(exclude={"courses"})!=original.model_dump(exclude={"courses"}):
        raise ValueError("Draft chart header differs from the published baseline.")
    if [c.difficulty for c in payload.chart.courses]!=[c.difficulty for c in original.courses]:
        raise ValueError("Draft course list differs from the published baseline.")
    for old,new in zip(original.courses,payload.chart.courses):
        if [geometry(m) for m in old.measures]!=[geometry(m) for m in new.measures]:
            raise ValueError("Draft timing differs from the published grid.")
    _validate_rolls(payload.chart)
    # Only settings that the native editor can actually change may differ.
    editable={"source_arrangement","difficulty_overrides","course_sources","note_edits",
        "groove_double_density_by_course","groove_triple_density_by_course",
        "groove_quad_density_by_course","groove_stream_density_by_course",
        "groove_triple_complexity_by_course","balloon_counts_by_course"}
    if payload.overrides.model_dump(exclude=editable)!=context.overrides.model_dump(exclude=editable):
        raise ValueError("Draft changes unsupported workspace settings.")


def save_session(session,source_draft):
    if session.result is not None:raise ValueError("Accept or reject the pending preview before saving.")
    context=session.context
    payload=SessionDraft(baseline_sha256=fingerprint(context),song_id=context.analysis.song_id,
                        chart=session.chart,overrides=session.overrides,source=source_draft.build())
    _validate(context,payload)
    raw=payload.model_dump_json().encode("utf-8")
    if len(raw)>MAX_BYTES:raise ValueError("Session draft exceeds the 128 MB limit.")
    path=context.folder/DRAFT_NAME
    fd,tmp=tempfile.mkstemp(prefix=".native-session-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as stream:stream.write(raw)
        context.check();os.replace(tmp,path)
    finally:Path(tmp).unlink(missing_ok=True)
    session.mark_saved()
    return path


def read_session(context,data):
    path=context.folder/DRAFT_NAME
    if not path.is_file():raise ValueError("No saved native session for this workspace.")
    with path.open("rb") as stream:raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError("Session draft exceeds the 128 MB limit.")
    payload=SessionDraft.model_validate_json(raw)
    if payload.baseline_sha256!=fingerprint(context):
        raise ValueError("Published workspace has changed since this draft was saved. Draft left untouched.")
    _validate(context,payload)
    draft=SourceDraft(data);draft.load(payload.source);draft.build()
    context.check()
    return payload,draft
