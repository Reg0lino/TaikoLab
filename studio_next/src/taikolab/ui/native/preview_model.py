"""Read-only workspace loading and native, grid-locked preview session."""
from dataclasses import dataclass
from pathlib import Path

from pydantic import Field
from taikolab.source_intent import _IntentValue, Percent, RhythmicFidelity
from taikolab.source_intent_resolver import SourceScopeRule, SourceIntentAdjustment
from taikolab.source_arrangement import SourceArrangementSettings, CourseName
from taikolab.schemas import SongAnalysis, SongOverrides, DifficultyRuleOverride, TaikoChart
from taikolab.config import load_config, apply_chart_controls_to_config, AppConfig
from taikolab.exporters.chart_snapshot import load_published_chart
from taikolab.exporters.diagnostics import analyze_course
from taikolab.arranger.chart_rebuild import rebuild_locked_chart, geometry

PATTERN_FIELDS={"doubles":"groove_double_density_by_course","triples":"groove_triple_density_by_course",
                "quads":"groove_quad_density_by_course","streams":"groove_stream_density_by_course",
                "complexity":"groove_triple_complexity_by_course"}


class CourseTuning(_IntentValue):
    density: int | None=Field(default=None,strict=True,ge=50,le=250)
    doubles: Percent | None=None
    triples: Percent | None=None
    quads: Percent | None=None
    streams: Percent | None=None
    complexity: Percent | None=None
    fidelity: RhythmicFidelity | None=None
    strength: Percent | None=None


def workspace_stamp(folder):
    paths=[folder/n for n in ("analysis.json","overrides.json","alignment.json","input.mid","input.midi",
                              f"{folder.name}.tja","chart_snapshot.json")]
    result=[]
    for path in paths:
        try:
            st=path.stat();result.append((path.name,st.st_size,st.st_mtime_ns))
        except FileNotFoundError:result.append((path.name,None,None))
    return tuple(result)


@dataclass(frozen=True)
class WorkspaceContext:
    folder: Path
    analysis: SongAnalysis
    cfg: AppConfig
    overrides: SongOverrides
    chart: TaikoChart
    chart_source: str
    stamp: tuple

    def check(self):
        if workspace_stamp(self.folder)!=self.stamp:
            raise ValueError("Workspace changed on disk; reopen it before previewing or accepting changes.")


def load_workspace_context(data):
    folder=data.path.parent
    if data.domain!="Aligned audio time":raise ValueError("Locked preview requires verified aligned MIDI reference data.")
    if data.overrides is None:raise ValueError("Workspace has no readable saved overrides.")
    stamp=workspace_stamp(folder)
    analysis=SongAnalysis.model_validate_json((folder/"analysis.json").read_text(encoding="utf-8"))
    overrides=SongOverrides.model_validate_json((folder/"overrides.json").read_text(encoding="utf-8"))
    if analysis.song_id!=folder.name or overrides.song_id!=analysis.song_id:
        raise ValueError("Workspace identity does not match its analysis and overrides.")
    if overrides!=data.overrides:raise ValueError("Workspace settings changed during scan; reopen the workspace.")
    cfg=load_config(overrides.preset).model_copy(deep=True)
    # Use exactly the workspace the user selected, never another song folder
    # with the same ID under the default configured workspace root.
    cfg.settings.workspace_dir=str(folder.parent.resolve())
    apply_chart_controls_to_config(cfg,overrides)
    path=folder/f"{folder.name}.tja"
    if not path.is_file():raise ValueError("No published chart; build this song before a locked preview.")
    chart,source=load_published_chart(path,analysis,cfg,overrides)
    if source=="legacy_tja_grid":raise ValueError("Published chart could not be matched to the source grid; resolve timing first.")
    if not chart.courses:raise ValueError("Published chart has no playable courses.")
    ctx=WorkspaceContext(folder,analysis,cfg,overrides,chart,source,stamp)
    ctx.check()
    return ctx


def _course(chart,name):
    courses=[c for c in chart.courses if c.difficulty==name]
    if len(courses)!=1:raise ValueError("Select one existing chart course.")
    return courses[0]


def apply_tuning(overrides,settings,course,tuning):
    """Change only explicitly overridden values; preserve all other controls."""
    tuning=CourseTuning.model_validate(tuning)
    ov=overrides.model_copy(deep=True)
    config=SourceArrangementSettings.model_validate(settings.model_dump())
    linked=ov.course_sources.get(course,course)
    # The existing full Ura rebuilder explicitly unlinks Ura, so its new
    # controls apply to Ura itself. Other linked courses remain linked.
    if linked!=course and course!="ura" and any(getattr(tuning,k) is not None for k in ("density",*PATTERN_FIELDS)):
        raise ValueError(f"{course.upper()} is linked to {linked.upper()}; tune its source course first.")
    for key,field in PATTERN_FIELDS.items():
        v=getattr(tuning,key)
        if v is not None:getattr(ov,field)[course]=v/100
    if tuning.density is not None:
        rule=ov.difficulty_overrides.get(course,DifficultyRuleOverride())
        rule=rule.model_copy(update={"density_scale":tuning.density/100})
        ov.difficulty_overrides[course]=rule
    payload=config.model_dump()
    if tuning.fidelity is not None:
        existing=config.course_rules.get(course)
        if existing is None and course!="ura":existing=config.course_rules.get(linked)
        if existing is not None and existing.mode=="legacy":
            raise ValueError("Legacy course shadows cannot be tuned as SourceIntent.")
        if existing is not None and existing.mode=="replace":
            replacement=SourceScopeRule(mode="replace",intent=existing.intent.model_copy(update={"fidelity":tuning.fidelity}))
        else:
            adj=(existing.adjustment.model_copy(update={"fidelity":tuning.fidelity}) if existing and existing.adjustment else
                 SourceIntentAdjustment(fidelity=tuning.fidelity))
            replacement=SourceScopeRule(mode="adjust",adjustment=adj)
        payload["course_rules"][course]=replacement.model_dump()
    if tuning.strength is not None:payload["strength_by_course"][course]=tuning.strength
    ov.source_arrangement=SourceArrangementSettings.model_validate(payload)
    return SongOverrides.model_validate(ov.model_dump())


def _validate_rolls(chart):
    for course in chart.courses:
        active=False;balloons=0
        for m in course.measures:
            for code in m.notes:
                if code in (5,6,7,9):
                    if active:raise ValueError("Overlapping roll markers in preview.")
                    active=True;balloons+=code in (7,9)
                elif code==8:
                    if not active:raise ValueError("Unmatched roll end in preview.")
                    active=False
        if active or balloons!=len(course.balloon_counts):
            raise ValueError("Incomplete roll or balloon data in preview.")


@dataclass(frozen=True)
class CoursePreview:
    course: str
    before: TaikoChart
    candidate: TaikoChart
    overrides: SongOverrides
    before_stats: dict
    after_stats: dict
    report: dict
    keep_manual_edits: bool


def build_preview(context,active_chart,active_overrides,settings,course,tuning,keep_manual_edits=True):
    context.check()
    previous=_course(active_chart,course)
    ov=apply_tuning(active_overrides,settings,course,tuning)
    cfg=context.cfg.model_copy(deep=True)
    candidate,updated=rebuild_locked_chart(context.analysis,cfg,ov,active_chart,[course],keep_manual_edits)
    current=_course(candidate,course)
    if [geometry(m) for m in previous.measures]!=[geometry(m) for m in current.measures]:
        raise ValueError("Locked preview unexpectedly changed grid geometry.")
    _validate_rolls(candidate)
    if updated.alignment_anchors:
        from taikolab.arranger.alignment_anchors import validate_anchors
        validate_anchors(context.analysis,updated,candidate)
    context.check()
    return CoursePreview(course,active_chart,candidate,updated,vars(analyze_course(previous)),
                         vars(analyze_course(current)),current.build_report or {},keep_manual_edits)


class PreviewSession:
    """Bounded in-memory history of accepted chart + override snapshots."""
    HISTORY_LIMIT=32

    def __init__(self,context):
        self.context=context
        self.chart=context.chart
        self.overrides=context.overrides
        self.result=None
        self._undo=[];self._redo=[]
        self._saved_chart=self.chart;self._saved_overrides=self.overrides

    @property
    def pending(self):return self.chart is not self.context.chart or self.overrides is not self.context.overrides
    @property
    def unsaved(self):return self.chart is not self._saved_chart or self.overrides is not self._saved_overrides
    @property
    def can_undo(self):return bool(self._undo)
    @property
    def can_redo(self):return bool(self._redo)

    def invalidate(self):self.result=None

    def _commit(self,chart,overrides):
        self._undo.append((self.chart,self.overrides))
        self._undo=self._undo[-self.HISTORY_LIMIT:]
        self._redo.clear()
        self.chart=chart;self.overrides=overrides;self.result=None

    def accept(self,result):
        self.context.check()
        if self.result is not result or result.before is not self.chart:
            raise ValueError("Preview is stale; generate it again.")
        self._commit(result.candidate,result.overrides)

    def edit(self,difficulty,index,position,code):
        from .note_edit import edit_note
        self.context.check()
        if self.result is not None:raise ValueError("Accept or reject the pending preview before editing.")
        chart,overrides=edit_note(self.chart,self.overrides,difficulty,index,position,code)
        if chart is self.chart:return False
        self._commit(chart,overrides);return True

    def undo(self):
        self.context.check()
        if self.result is not None:raise ValueError("Accept or reject the pending preview first.")
        if not self._undo:return False
        self._redo.append((self.chart,self.overrides))
        self.chart,self.overrides=self._undo.pop();return True

    def redo(self):
        self.context.check()
        if self.result is not None:raise ValueError("Accept or reject the pending preview first.")
        if not self._redo:return False
        self._undo.append((self.chart,self.overrides))
        self.chart,self.overrides=self._redo.pop();return True

    def mark_saved(self):
        self._saved_chart=self.chart;self._saved_overrides=self.overrides

    def restore_saved(self,chart,overrides):
        self.context.check()
        self.chart=chart if chart!=self.context.chart else self.context.chart
        self.overrides=overrides if overrides!=self.context.overrides else self.context.overrides
        self.result=None;self._undo.clear();self._redo.clear();self.mark_saved()

    def discard(self):
        self.chart=self.context.chart;self.overrides=self.context.overrides
        self.result=None;self._undo.clear();self._redo.clear()
