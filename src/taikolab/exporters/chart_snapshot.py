"""Exact workspace chart snapshots. Loading never invokes note generation."""
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

from taikolab.schemas import TaikoChart

SNAPSHOT = "chart_snapshot.json"


def write_workspace_snapshot(chart, tja_path):
    """Only published workspace charts, not arbitrary exports or draft TJAs."""
    tja_path = Path(tja_path)
    if (tja_path.name != f"{tja_path.parent.name}.tja"
            or not (tja_path.parent / "analysis.json").is_file()):
        return
    payload = {"version": 1, "tja_sha256": sha256(tja_path.read_bytes()).hexdigest(),
               "chart": chart.model_dump(mode="json")}
    fd, temporary = tempfile.mkstemp(dir=tja_path.parent, prefix=".chart-snapshot-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
        os.replace(temporary, tja_path.parent / SNAPSHOT)
    finally:
        Path(temporary).unlink(missing_ok=True)


def read_workspace_snapshot(tja_path):
    """Ignore stale/corrupt snapshots rather than overwriting edited TJA notes."""
    tja_path = Path(tja_path)
    try:
        data = json.loads((tja_path.parent / SNAPSHOT).read_text(encoding="utf-8"))
        if data["version"] == 1 and data["tja_sha256"] == sha256(tja_path.read_bytes()).hexdigest():
            return TaikoChart.model_validate(data["chart"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def restore_legacy_chart(chart, slots, overrides, settings):
    """Map published TJA note rows back to exact source geometry when safe.

    The TJA serializer approximates timing and stores absolute scroll instead
    of the editor's multiplier. Never reconstruct notes or silently realign
    unrelated grids. A nonmatching legacy file keeps its parsed geometry.
    """
    result = chart.model_copy(deep=True)
    trim = overrides.trim_end_sec
    outro = overrides.outro_bars if trim and not overrides.audio_fade_duration_sec else 0
    for course in result.courses:
        if outro and len(course.measures)>outro and all(
            all(n==0 for n in m.notes) for m in course.measures[-outro:]
        ):
            course.measures = course.measures[:-outro]
    targets = [(s.start_sec, min(s.end_sec, trim) if trim is not None else s.end_sec,
                s.numerator,s.denominator,s.bpm)
               for s in slots if trim is None or s.start_sec < trim-1e-6]
    compatible = bool(targets and result.courses)
    # Compare relative times: the TJA's initial OFFSET includes the user
    # audio offset, while the editor's measure times are raw grid geometry.
    for course in result.courses:
        if not course.measures or len(course.measures)!=len(targets):
            compatible=False
            break
        delta=course.measures[0].start_sec-targets[0][0]
        if any((m.numerator,m.denominator)!=(n,d) or
               abs(m.start_sec-delta-start)>.15 or abs(m.end_sec-delta-end)>.15
               for m,(start,end,n,d,bpm) in zip(course.measures,targets)):
            compatible=False
            break
    for course in result.courses:
        for i,m in enumerate(course.measures):
            # Invert the serializer's absolute highway scroll.
            multiplier=(m.scroll*m.bpm/max(.01,settings.target_highway_speed)
                        if settings.normalize_scroll_on_bpm_change else m.scroll/.5)
            m.scroll=max(.05,min(10.,round(multiplier,3)))
            if compatible:
                start,end,n,d,bpm=targets[i]
                m.start_sec=start
                m.end_sec=end
                # Trim is permitted only on a valid measure boundary.
                m.bpm=bpm if abs(end-slots[i].end_sec)<1e-6 else max(20.501,min(499.9,240*n/(d*(end-start))))
    return result, compatible


def load_published_chart(tja_path, analysis, cfg, overrides):
    """Read exact snapshot, or migrate legacy published notes without arranging."""
    exact=read_workspace_snapshot(tja_path)
    if exact is not None:
        return exact,"snapshot"
    from taikolab.ui.tja_editor import load_tja
    from taikolab.arranger.quantizer import build_base_and_warped_slots
    parsed=load_tja(tja_path).chart
    _,slots=build_base_and_warped_slots(analysis,overrides)
    chart,matched=restore_legacy_chart(parsed,slots,overrides,cfg.settings)
    return chart,"legacy_grid_matched" if matched else "legacy_tja_grid"
