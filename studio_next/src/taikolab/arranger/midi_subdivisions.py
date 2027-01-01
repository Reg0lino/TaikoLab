"""Beat-relative MIDI subdivision evidence, independent of tempo and meter changes."""
from bisect import bisect_left
from math import lcm


def mixed_midi_grid(slot, straight_grid: int, times: list[float]) -> int | None:
    """Return a grid preserving both straight and ternary timings, or no change.

    Require two distinct, well-supported ternary positions, not two voices in
    one chord. Compare in quarter-note units, including the finer binary
    lattice so fast straight fills cannot masquerade as triplets.
    """
    duration = slot.end_sec - slot.start_sec
    quarters = slot.numerator * 4 / slot.denominator
    if duration <= 0 or quarters <= 0:
        return None
    # Six subdivisions per quarter: includes eighth and sixteenth triplets.
    ternary = quarters * 6
    binary = quarters * 8
    if not ternary.is_integer() or not binary.is_integer():
        return None
    ternary, binary = int(ternary), int(binary)
    if min(ternary, binary, straight_grid) < 1:
        return None

    def error(relative, grid):
        return abs(relative - round(relative * grid) / grid) * quarters

    triplet_positions = set()
    fine_binary_positions = set()
    for time in times:
        relative = (time - slot.start_sec) / duration
        if not 0 <= relative < 1:
            continue
        tri_error = error(relative, ternary)
        straight_error = error(relative, straight_grid)
        binary_error = error(relative, binary)
        competing_error = min(straight_error, binary_error)
        if (tri_error <= .022 and competing_error >= .026
                and tri_error <= .45 * competing_error):
            pos = round(relative * ternary)
            if 0 < pos < ternary:
                triplet_positions.add(pos)
        if (binary_error <= .018 and straight_error >= .035
                and tri_error >= .026):
            fine_binary_positions.add(round(relative * binary))

    if len(triplet_positions) < 2:
        return None
    # Retain baseline straight precision; optionally retain evidenced 32nds.
    grid = lcm(straight_grid, ternary)
    if fine_binary_positions:
        grid = lcm(grid, binary)
    return grid if grid <= 192 else None


def apply_midi_subdivisions(slots, analysis, straight_grids):
    """Only authored, already aligned MIDI drums vote; audio noise does not."""
    times = sorted(h.time_sec for h in analysis.drum_hits
                   if h.source == "tab" and h.drum_class != "unknown")
    for slot, straight in zip(slots, straight_grids):
        left = bisect_left(times, slot.start_sec)
        right = bisect_left(times, slot.end_sec, lo=left)
        grid = mixed_midi_grid(slot, straight, times[left:right])
        if grid is not None:
            slot.grid_size = grid
            slot.midi_triplet_evidence = True
