"""Single-note edits and refined grids, on immutable session snapshots."""
from fractions import Fraction
from math import floor,lcm
from bisect import bisect_right
from taikolab.arranger.rhythm_print import MAX_GRID,_parse_ledger,_ledger_key


def snap_grid(measure,cells_per_quarter):
    if cells_per_quarter is None:return len(measure.notes)
    if type(cells_per_quarter) is not int or not 1<=cells_per_quarter<=64:
        raise ValueError("Subdivision must be 1–64 cells per quarter note.")
    cells=Fraction(measure.numerator*4*cells_per_quarter,measure.denominator)
    if cells.denominator!=1:raise ValueError("Subdivision does not fit this meter.")
    if lcm(int(cells),len(measure.notes))>MAX_GRID:raise ValueError("Subdivision exceeds the editor grid limit.")
    return int(cells)


def snap_position(course,time,cells_per_quarter=None):
    """Nearest cell of the clicked bar; never cross the next barline."""
    index=bisect_right([m.start_sec for m in course.measures],time)-1
    if index<0 or time>=course.measures[index].end_sec:return None
    m=course.measures[index];grid=snap_grid(m,cells_per_quarter)
    j=min(grid-1,max(0,floor((time-m.start_sec)/(m.end_sec-m.start_sec)*grid+.5)))
    return index,Fraction(j,grid)


def _protect_rolls(course,index,position):
    target=(index,position);active=None;balloons=0
    for i,m in enumerate(course.measures):
        for j,code in enumerate(m.notes):
            if code in (5,6,7,9):
                if active is not None:raise ValueError("Existing overlapping rolls; repair before editing.")
                active=(i,Fraction(j,len(m.notes)));balloons+=code in (7,9)
            elif code==8:
                if active is None:raise ValueError("Existing unmatched roll end; repair before editing.")
                if active<=target<=(i,Fraction(j,len(m.notes))):
                    raise ValueError("Cannot edit inside a roll or balloon. Remove the roll with the existing editor first.")
                active=None
    if active is not None or balloons!=len(course.balloon_counts):raise ValueError("Existing incomplete roll data; repair before editing.")


def edit_note(chart,overrides,difficulty,index,position,code):
    """Set one ordinary hit or erase. Preserve other positions and metadata."""
    if code not in (0,1,2,3,4):raise ValueError("Only ordinary hits can be edited here.")
    position=Fraction(position)
    matches=[c for c in chart.courses if c.difficulty==difficulty]
    if len(matches)!=1 or not 0<=index<len(matches[0].measures) or not 0<=position<1:
        raise ValueError("Select a valid note position.")
    course=matches[0];m=course.measures[index]
    if m.measure_idx!=index:raise ValueError("Unmatched measure index; reopen workspace.")
    old_index=position*len(m.notes)
    old=m.notes[int(old_index)] if old_index.denominator==1 else 0
    if old==code:return chart,overrides
    _protect_rolls(course,index,position)
    grid=lcm(len(m.notes),position.denominator)
    if grid>MAX_GRID:raise ValueError("Requested note exceeds the editor grid limit.")
    ledger=dict(overrides.note_edits)
    for key in list(ledger):
        parsed=_parse_ledger(key,difficulty)
        if parsed is None or parsed[0]!=index:continue
        if parsed[1] is None:raise ValueError("This bar contains legacy slot edits; migrate them in the existing editor first.")
        if parsed[1]==position:del ledger[key]
    ledger[_ledger_key(difficulty,index,position)]=code
    notes=[0]*grid
    for j,n in enumerate(m.notes):notes[j*grid//len(m.notes)]=n
    notes[int(position*grid)]=code
    measures=list(course.measures);measures[index]=m.model_copy(update={"notes":notes})
    new_course=course.model_copy(update={"measures":measures,"build_report":None})
    new_chart=chart.model_copy(update={"courses":[new_course if c is course else c for c in chart.courses]})
    return new_chart,overrides.model_copy(update={"note_edits":ledger})
