"""Refine only colliding authored subdivisions in strict drum courses.

Never change measure timing/meter, mutate shared slots, or split simultaneous
limbs. Keep existing non-colliding core placements exactly on their old cells.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from fractions import Fraction
from math import lcm

from taikolab.arranger.drum_fidelity import CORE, MIN_AUTHORED_GAP, strict_drums_at
from taikolab.arranger.quantizer import time_to_measure_slot

MAX_GRID = 192


def _local(slot, t, grid):
    """Use the same rounding convention as the quantizer, no next-bar wrap."""
    dur = slot.end_sec-slot.start_sec
    if dur <= 0 or not slot.start_sec <= t < slot.end_sec:
        return None
    index = round((t-slot.start_sec)/dur*grid)
    return index if 0 <= index < grid else None


def _on_lattice(slot,t,grid):
    index = _local(slot,t,grid)
    if index is None:
        return False
    step = (slot.end_sec-slot.start_sec)/grid
    return abs(slot.start_sec+index*step-t) <= min(.010,.20*step)+1e-8


def _separated(slot,group,grid,lattice):
    """Count supported separated attacks, not every duplicated limb."""
    eligible = sorted({h.time_sec for h in group
                       if _on_lattice(slot,h.time_sec,slot.grid_size)
                       or _on_lattice(slot,h.time_sec,lattice)})
    step = (slot.end_sec-slot.start_sec)/grid
    for i,a in enumerate(eligible):
        x = _local(slot,a,grid)
        if x is None:
            continue
        for b in eligible[i+1:]:
            y = _local(slot,b,grid)
            if y is None:
                continue
            if (b-a >= MIN_AUTHORED_GAP-1e-8 and
                    (y-x)*step >= MIN_AUTHORED_GAP-1e-8 and
                    _on_lattice(slot,a,grid) and _on_lattice(slot,b,grid)):
                return True
    return False


def refine_collision_slots(slots, plans, drum_hits, overrides, difficulty):
    """Return course-local slots and diagnostic changes, opt-in by strict policy."""
    if overrides is None or difficulty not in ("oni","ura"):
        return slots, []
    manual_bars = set()
    for key in overrides.note_edits:
        parts = key.split(":")
        if len(parts)==3 and parts[0]==difficulty and parts[1].isdigit():
            manual_bars.add(int(parts[1]))

    groups_by_bar=defaultdict(lambda: defaultdict(list))
    cross_bar=set()
    for hit in drum_hits:
        if hit.source != "tab" or hit.drum_class not in CORE:
            continue
        loc=time_to_measure_slot(hit.time_sec,slots)
        if loc is None:
            continue
        m, s=loc
        if not slots[m].start_sec <= hit.time_sec < slots[m].end_sec:
            # Avoid changing assignment of events close to a measure boundary.
            cross_bar.add(m)
            if m>0:
                cross_bar.add(m-1)
            continue
        groups_by_bar[m][s].append(hit)

    result=list(slots)
    changes=[]
    for m,groups in groups_by_bar.items():
        slot=slots[m]
        plan=plans[m]
        if m in manual_bars or m in cross_bar or plan.free_timing or slot.grid_size>=MAX_GRID:
            continue
        if not strict_drums_at((slot.start_sec+slot.end_sec)/2,plan,overrides):
            continue
        if any(slot.start_sec < t < slot.end_sec for sec in overrides.sections
               for t in (sec.start_sec,sec.end_sec)):
            continue
        collisions={s for s,hits in groups.items()
                    if max(h.time_sec for h in hits)-min(h.time_sec for h in hits)
                    >= MIN_AUTHORED_GAP-1e-8}
        if not collisions:
            continue
        quarters=Fraction(slot.numerator*4,slot.denominator)
        options=[]
        for divisions in (4,6,8,12):
            lattice=quarters*divisions
            if lattice.denominator!=1:
                continue
            lattice=int(lattice)
            if lattice<1:
                continue
            grid=lcm(slot.grid_size,lattice)
            if not slot.grid_size<grid<=MAX_GRID:
                continue
            supported={s for s in collisions if _separated(slot,groups[s],grid,lattice)}
            if not supported:
                continue
            destinations=defaultdict(set)
            valid=True
            for old,hits in groups.items():
                new_positions={_local(slot,h.time_sec,grid) for h in hits}
                if None in new_positions:
                    valid=False
                    break
                # All non-resolved groups remain in their exact old grid cell.
                if old not in supported and new_positions != {old*(grid//slot.grid_size)}:
                    valid=False
                    break
                # If a group is split, all moved core events must be supported
                # on a genuine musical lattice (not only the composite grid).
                if old in supported and any(not (
                    _on_lattice(slot,h.time_sec,slot.grid_size) or
                    _on_lattice(slot,h.time_sec,lattice)) for h in hits):
                    valid=False
                    break
                if old in supported:
                    # Every newly separated neighboring cell must be far
                    # enough apart in both the score and rendered grid.
                    ordered=sorted((h.time_sec,_local(slot,h.time_sec,grid)) for h in hits)
                    step=(slot.end_sec-slot.start_sec)/grid
                    if any(x!=y and (b-a < MIN_AUTHORED_GAP-1e-8 or
                                     (y-x)*step < MIN_AUTHORED_GAP-1e-8)
                           for (a,x),(b,y) in zip(ordered,ordered[1:])):
                        valid=False
                        break
                for dest in new_positions:
                    destinations[dest].add(old)
            if not valid or any(len(old)>1 for old in destinations.values()):
                continue
            options.append((len(supported),-grid,grid,supported))
        if not options:
            continue
        _,_,grid,supported=max(options,key=lambda x:(x[0],x[1]))
        result[m]=replace(slot,grid_size=grid)
        changes.append({"bar":m+1,"old_grid":slot.grid_size,"new_grid":grid,
                        "split_collision_cells":len(supported)})
    return result,changes
