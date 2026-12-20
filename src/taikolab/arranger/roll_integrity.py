"""Keep generated roll markers paired without deleting playable hits."""
from __future__ import annotations

from fractions import Fraction

from taikolab.schemas import ChartMeasure, TaikoNote

_BALLOONS = (TaikoNote.BALLOON.value, TaikoNote.KUSUDAMA.value)
_STARTS = (TaikoNote.DRUMROLL.value, TaikoNote.BIG_DRUMROLL.value, *_BALLOONS)
_END = TaikoNote.END.value
_REST = TaikoNote.REST.value


def balloon_positions(measures: list[ChartMeasure]):
    """Identify starts by their exact bar fraction, even after grid expansion."""
    return [(m.measure_idx, Fraction(i, len(m.notes)), n)
            for m in measures for i, n in enumerate(m.notes) if n in _BALLOONS]


def prune_invalid_rolls(measures: list[ChartMeasure]) -> None:
    """Drop incomplete/conflicting roll markers; never erase regular notes.

    Valid rolls, including manual cross-bar rolls, remain unchanged.
    A new start or a playable hit interrupts the previous incomplete roll.
    """
    active: tuple[ChartMeasure, int] | None = None

    def cancel_active():
        nonlocal active
        if active is not None:
            measure, index = active
            measure.notes[index] = _REST
            active = None

    for measure in measures:
        for i, note in enumerate(measure.notes):
            if note in _STARTS:
                cancel_active()
                active = (measure, i)
            elif note == _END:
                if active is None:
                    measure.notes[i] = _REST
                else:
                    active = None
            elif note != _REST:
                cancel_active()
    cancel_active()
