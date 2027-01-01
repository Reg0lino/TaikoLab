"""Pure timing helpers for read-only audition of a locked chart."""
from bisect import bisect_right
from pathlib import Path


def audio_path(context):
    # Same original workspace audio used by the existing editor, not an
    # independently exported TJA with preroll or a different offset.
    path=(context.folder/context.analysis.audio_path).resolve()
    if not path.is_file():
        raise ValueError("Workspace analysis audio is missing.")
    return path


def audio_offset(chart,course):
    """Raw measure times exclude the effective chart OFFSET."""
    return chart.offset_sec-course.measures[0].start_sec if course.measures else 0.


def bar_at(starts,ends,grid_time):
    index=bisect_right(starts,grid_time)-1
    return index if index>=0 and grid_time<ends[index] else None


def grid_at_fraction(start,end,fraction):
    return start+(end-start)*max(0.,min(1.,fraction))
