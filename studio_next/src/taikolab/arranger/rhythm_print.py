"""Transactional, selection-only MIDI rhythm printing on a locked chart clock.

The actual reference events come from the staged, aligned user MIDI.
No arranger, source quota, audio analysis, or file writes occur here.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from math import floor, isclose, isfinite, lcm
import json
from typing import Literal

from pydantic import Field, model_validator

from taikolab.source_intent import MidiSelection, _IntentValue
from taikolab.schemas import DifficultyLevel
from .midi_routing import DRUM_CLASSES, references
from .quantizer import build_base_and_warped_slots

HITS={1,2,3,4}
STARTS={5,6,7,9}
MAX_GRID=4096
EPS=1e-8


class RhythmPrintRequest(_IntentValue):
    difficulty: DifficultyLevel
    midi: MidiSelection
    start_sec: float = Field(ge=0,allow_inf_nan=False)
    end_sec: float = Field(gt=0,allow_inf_nan=False)
    mode: Literal["merge","replace"]="merge"
    color: Literal["source","don","ka","alternate"]="source"
    # None snaps to the existing grid. Otherwise, cells per quarter note,
    # not cells per bar, so compound/odd meters remain meaningful.
    cells_per_quarter: int | None = Field(default=None,strict=True,ge=1,le=64)

    @model_validator(mode="after")
    def valid_range(self):
        if self.end_sec<=self.start_sec:
            raise ValueError("Rhythm print selection must have positive length.")
        return self


@dataclass(frozen=True)
class PrintBarChange:
    bar: int
    before: tuple[int,...]
    after: tuple[int,...]


@dataclass(frozen=True)
class RhythmPrintPreview:
    token: str
    changes: tuple[PrintBarChange,...]
    report: dict


def _digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def _inside(t,request):
    return request.start_sec-EPS<=t<request.end_sec-EPS


def _time(m,j,grid):
    return m.start_sec+(m.end_sec-m.start_sec)*j/grid


def _course(snapshot,request):
    courses=[c for c in snapshot.courses if c.difficulty==request.difficulty]
    if len(courses)!=1 or not courses[0].measures:
        raise ValueError("Select one existing chart course.")
    return courses[0]


def _source_grid(analysis,overrides,course):
    base,warped=build_base_and_warped_slots(analysis,overrides)
    measures=course.measures
    if len(base)!=len(warped) or len(measures)>len(base) or (len(measures)!=len(base) and overrides.trim_end_sec is None):
        raise ValueError("Cached source bars do not match the locked chart.")
    if overrides.trim_end_sec is not None and not isclose(measures[-1].end_sec,overrides.trim_end_sec,abs_tol=.025,rel_tol=0):
        raise ValueError("Chart end and saved trim differ; resolve trim first.")
    for i,(src,m) in enumerate(zip(base,measures)):
        if (src.measure_idx,m.measure_idx)!=(i,i) or (src.numerator,src.denominator)!=(m.numerator,m.denominator):
            raise ValueError(f"Source bar {i+1} cannot be matched safely.")
        if i and (not isclose(measures[i-1].end_sec,m.start_sec,abs_tol=1e-6,rel_tol=0)
                  or not isclose(base[i-1].end_sec,src.start_sec,abs_tol=1e-6,rel_tol=0)):
            raise ValueError("Noncontiguous source or output bars; rhythm print cancelled.")
    return base[:len(measures)]


def _check_rolls(course,request):
    active=None
    rolls=0
    for m in course.measures:
        for j,n in enumerate(m.notes):
            if n in STARTS:
                if active is not None:raise ValueError("Existing overlapping rolls; repair before printing.")
                active=_time(m,j,len(m.notes))
                rolls+=n in (7,9)
            elif n==8:
                if active is None:raise ValueError("Existing unmatched roll end; repair before printing.")
                t=_time(m,j,len(m.notes))
                if active<request.end_sec-EPS and t>=request.start_sec-EPS:
                    raise ValueError("Selection intersects a roll or balloon; remove it or change selection first.")
                active=None
    if active is not None or rolls!=len(course.balloon_counts):
        raise ValueError("Existing incomplete roll or balloon data; repair before printing.")


def _snap_grid(m,request):
    if request.cells_per_quarter is None:return len(m.notes),len(m.notes)
    cells=Fraction(m.numerator*4*request.cells_per_quarter,m.denominator)
    if cells.denominator!=1:
        raise ValueError(f"Bar {m.measure_idx+1}: subdivision does not fit this meter.")
    snap=int(cells)
    expanded=lcm(snap,len(m.notes))
    if expanded>MAX_GRID:
        raise ValueError(f"Bar {m.measure_idx+1}: requested subdivision exceeds the editor grid limit.")
    return snap,expanded


def _source_color(role,pitch,j,snap,m):
    if role in ("drums","percussion"):
        return 1 if DRUM_CLASSES.get(pitch) in ("kick","tom") else 2
    if role=="bass":return 1
    return 1 if (Fraction(j,snap)*Fraction(m.numerator*4,m.denominator)).denominator==1 else 2


def _ledger_key(difficulty,bar,fraction):
    return f"{difficulty}:{bar}:p{fraction.numerator}/{fraction.denominator}"


def _parse_ledger(key,difficulty):
    parts=key.split(":")
    if len(parts)!=3 or parts[0]!=difficulty:return None
    try:bar=int(parts[1])
    except ValueError:return None
    try:
        position=Fraction(parts[2][1:]) if parts[2].startswith("p") else None
        if position is not None and not 0<=position<1:position=None
    except (ValueError,ZeroDivisionError):position=None
    return bar,position


def _ledger_patch(overrides,course,request,changes):
    changes_by_bar={c.bar:c for c in changes}
    ledger=dict(overrides.note_edits)
    removed=0
    for key in list(ledger):
        parsed=_parse_ledger(key,request.difficulty)
        if parsed is None or parsed[0] not in changes_by_bar:continue
        i,pos=parsed
        if pos is None:
            raise ValueError(f"Bar {i+1} contains legacy slot edits; migrate them before rhythm printing.")
        m=course.measures[i]
        if request.mode=="replace" and _inside(_time(m,pos.numerator,pos.denominator),request):
            del ledger[key];removed+=1
    aliases=defaultdict(list)
    for key in ledger:
        parsed=_parse_ledger(key,request.difficulty)
        if parsed is not None:aliases[parsed].append(key)
    for change in changes:
        before={Fraction(j,len(change.before)):n for j,n in enumerate(change.before) if n}
        after={Fraction(j,len(change.after)):n for j,n in enumerate(change.after) if n}
        for pos in sorted(before.keys()|after.keys()):
            old,new=before.get(pos,0),after.get(pos,0)
            # Replace records every printed ordinary hit; merge only records
            # changed positions. Equal-fraction aliases must not conflict.
            if old==new and not (request.mode=="replace" and new in HITS
                and _inside(_time(course.measures[change.bar],pos.numerator,pos.denominator),request)):continue
            for key in aliases.get((change.bar,pos),[]):ledger.pop(key,None)
            ledger[_ledger_key(request.difficulty,change.bar,pos)]=new
    return ledger,removed


def _playability_warnings(course,changes,cfg):
    changes_by_bar={x.bar:x for x in changes}
    new_positions=set()
    times=[]
    for i,m in enumerate(course.measures):
        c=changes_by_bar.get(i)
        notes=c.after if c else m.notes
        old={Fraction(j,len(m.notes)) for j,n in enumerate(m.notes) if n in HITS}
        for j,n in enumerate(notes):
            if n not in HITS:continue
            t=_time(m,j,len(notes))
            times.append(t)
            if c and Fraction(j,len(notes)) not in old:new_positions.add(t)
    times.sort()
    min_gap=cfg.hori.min_gap_ms_for(course.difficulty)/1000
    max_nps=cfg.hori.max_nps_for(course.difficulty)
    close=0;dense=0
    for t in sorted(new_positions):
        i=bisect_left(times,t)
        if (i and t-times[i-1]<min_gap-EPS) or (i+1<len(times) and times[i+1]-t<min_gap-EPS):close+=1
        # Check every one-second window containing this new attack.
        left=bisect_right(times,t-1+EPS)
        if any(bisect_right(times,start+1-EPS)-k>max_nps for k,start in enumerate(times[left:i+1],left)):dense+=1
    return {"new_hits_below_course_gap":close,"new_hits_in_overfull_nps_window":dense,
            "minimum_gap_ms":round(min_gap*1000,3),"maximum_nps":max_nps}


def preview_midi_rhythm_print(analysis,cfg,overrides,snapshot,request):
    request=RhythmPrintRequest.model_validate(request)
    course=_course(snapshot,request)
    measures=course.measures
    if request.start_sec<measures[0].start_sec-EPS or request.end_sec>measures[-1].end_sec+EPS:
        raise ValueError("Rhythm print selection is outside the chart.")
    _check_rolls(course,request)
    base=_source_grid(analysis,overrides,course)
    settings=getattr(overrides,"source_arrangement",None)
    if settings is not None and settings.track_role_overrides:
        from .midi_routing import arrangement_references
        data=arrangement_references(cfg.song_dir(analysis.song_id),settings)
    else:
        data=references(cfg.song_dir(analysis.song_id))
    if data["sha256"]!=request.midi.sha256:
        raise ValueError("Selected tracks belong to a different MIDI fingerprint; rescan first.")
    inventory={r["id"]:r for r in data["tracks"]}
    if len(inventory)!=len(data["tracks"]) or not set(request.midi.track_ids)<=inventory.keys():
        raise ValueError("Selected MIDI track identities are unavailable or ambiguous.")
    grids={i:_snap_grid(m,request) for i,m in enumerate(measures)
           if m.start_sec<request.end_sec-EPS and m.end_sec>request.start_sec+EPS}
    starts=[s.start_sec for s in base]
    cells=defaultdict(list)
    attack_count=0;boundary_rejections=0;errors=[]
    selected_evidence=[]
    by_track=Counter()
    for tid in request.midi.track_ids:
        row=inventory[tid]
        for event in row["events"]:
            t=float(event["time_sec"])
            if not isfinite(t):raise ValueError("Invalid aligned MIDI onset.")
            i=bisect_right(starts,t)-1
            if i not in grids or not base[i].start_sec<=t<base[i].end_sec:continue
            m=measures[i];src=base[i]
            f=(t-src.start_sec)/(src.end_sec-src.start_sec)
            mapped=m.start_sec+f*(m.end_sec-m.start_sec)
            if not _inside(mapped,request):continue
            attack_count+=1;by_track[tid]+=1
            snap,expanded=grids[i]
            j=floor(f*snap+.5)
            selected_evidence.append((tid,t,event["pitch"],event["velocity"],i,mapped))
            # Never snap outside the selected passage or into the next bar.
            if not 0<=j<snap or not _inside(_time(m,j,snap),request):
                boundary_rejections+=1;continue
            error=abs(_time(m,j,snap)-mapped)*1000
            errors.append(error)
            cells[i,j*expanded//snap].append((tid,row["role"],event,error,j,snap,mapped))
    if request.mode=="replace" and not cells:
        raise ValueError("No selected MIDI attacks fit this region; empty replacement refused.")
    # Only materialize grids where a printed attack exists or an ordinary
    # note is actually removed. Never re-grid an untouched bar.
    work={}
    inserted=0;removed=0;recolored=0;existing_collisions=0
    for i,(snap,expanded) in grids.items():
        m=measures[i]
        notes=[0]*expanded
        for j,n in enumerate(m.notes):notes[j*expanded//len(m.notes)]=n
        if request.mode=="replace":
            for j,n in enumerate(notes):
                if n in HITS and _inside(_time(m,j,expanded),request):
                    notes[j]=0
        work[i]=notes
    applied_cells=0
    for (i,j),options in sorted(cells.items()):
        notes=work[i];m=measures[i]
        if request.mode=="merge" and notes[j]:
            existing_collisions+=1;continue
        # Strongest attack, then closest onset and stable track/pitch tie-break.
        _,role,event,_,source_j,snap,_=min(options,key=lambda o:(-o[2]["velocity"],o[3],o[0],o[2]["pitch"]))
        color={"don":1,"ka":2,"alternate":1+applied_cells%2}.get(request.color)
        if color is None:color=_source_color(role,event["pitch"],source_j,snap,m)
        notes[j]=color
        applied_cells+=1
    changes=[]
    for i,notes in work.items():
        old=measures[i].notes
        a={Fraction(j,len(old)):n for j,n in enumerate(old) if n}
        b={Fraction(j,len(notes)):n for j,n in enumerate(notes) if n}
        if a==b:continue
        # Keep the original subdivision unless a printed position actually
        # requires refinement. Never shrink an existing grid.
        actual_grid=len(old)
        for position in b:actual_grid=lcm(actual_grid,position.denominator)
        if actual_grid!=len(notes):
            compact=[0]*actual_grid
            for position,n in b.items():compact[int(position*actual_grid)]=n
            notes=compact
        inserted+=len(b.keys()-a.keys());removed+=len(a.keys()-b.keys())
        recolored+=sum(a[k]!=b[k] for k in a.keys()&b.keys())
        changes.append(PrintBarChange(i,tuple(old),tuple(notes)))
    ledger,ledger_removed=_ledger_patch(overrides,course,request,changes)
    warnings=_playability_warnings(course,changes,cfg)
    report={"attacks":attack_count,"attacks_by_track":dict(by_track),
            "printed_cells":applied_cells,"quantized_unique_cells":len(cells),
            "same_cell_collisions":sum(len(v)-1 for v in cells.values()),
            "distinct_onset_collisions":sum(len({round(o[6],6) for o in v})-1 for v in cells.values()),
            "boundary_rejections":boundary_rejections,"existing_hit_collisions":existing_collisions,
            "max_snap_error_ms":round(max(errors,default=0),3),
            "mean_snap_error_ms":round(sum(errors)/len(errors),3) if errors else 0,
            "inserted":inserted,"removed":removed,"recolored":recolored,
            "changed_bars":[c.bar+1 for c in changes],"replaced_manual_entries":ledger_removed,
            "playability":warnings}
    token=_digest({"chart":snapshot.model_dump(mode="json"),"overrides":overrides.model_dump(mode="json"),
                   "request":request.model_dump(mode="json"),"evidence":sorted(selected_evidence),
                   "source_grid":[(s.start_sec,s.end_sec,s.numerator,s.denominator) for s in base],
                   "changes":[(c.bar,c.after) for c in changes],"report":report,"ledger":ledger})
    return RhythmPrintPreview(token,tuple(changes),report)


def apply_midi_rhythm_print(analysis,cfg,overrides,snapshot,request,expected_preview_token):
    """Re-derive the preview; reject stale inputs and return new snapshots."""
    request=RhythmPrintRequest.model_validate(request)
    preview=preview_midi_rhythm_print(analysis,cfg,overrides,snapshot,request)
    if expected_preview_token!=preview.token:
        raise ValueError("Rhythm print preview is stale; preview the current chart and MIDI again.")
    chart=snapshot.model_copy(deep=True)
    ov=overrides.model_copy(deep=True)
    target=_course(chart,request)
    ledger,_=_ledger_patch(ov,target,request,preview.changes)
    for change in preview.changes:
        target.measures[change.bar].notes=list(change.after)
    ov.note_edits=ledger
    if preview.changes:target.build_report=None  # prior automatic report no longer describes the chart
    return chart,ov,preview.report
