"""Diagnostic summary & playability report for generated TaikoCharts."""

from __future__ import annotations

from dataclasses import dataclass

from taikolab.schemas import ChartDifficulty, TaikoChart, TaikoNote


@dataclass
class CourseStats:
    difficulty: str
    stars: int
    measures: int
    total_notes: int
    don_count: int
    kat_count: int
    big_count: int
    roll_count: int
    avg_nps: float
    peak_nps: float
    min_bpm: float
    max_bpm: float
    meters: list[str]
    balloon_count: int = 0
    kusudama_count: int = 0


def analyze_course(course: ChartDifficulty) -> CourseStats:
    if not course.measures:
        return CourseStats(
            difficulty=course.difficulty,
            stars=course.level_stars,
            measures=0,
            total_notes=0,
            don_count=0,
            kat_count=0,
            big_count=0,
            roll_count=0,
            avg_nps=0.0,
            peak_nps=0.0,
            min_bpm=0.0,
            max_bpm=0.0,
            meters=[],
        )

    don = kat = big = rolls = balloons = kusudamas = 0
    peak_nps = 0.0
    bpms: list[float] = []
    meters_seen: list[str] = []

    total_start = course.measures[0].start_sec
    total_end = course.measures[-1].end_sec
    total_dur = max(0.1, total_end - total_start)

    for m in course.measures:
        bpms.append(m.bpm)
        meter = f"{m.numerator}/{m.denominator}"
        if meter not in meters_seen:
            meters_seen.append(meter)

        bar_notes = 0
        for n in m.notes:
            if n == TaikoNote.DON:
                don += 1
                bar_notes += 1
            elif n == TaikoNote.KAT:
                kat += 1
                bar_notes += 1
            elif n == TaikoNote.BIG_DON:
                don += 1
                big += 1
                bar_notes += 1
            elif n == TaikoNote.BIG_KAT:
                kat += 1
                big += 1
                bar_notes += 1
            elif n in (TaikoNote.DRUMROLL, TaikoNote.BIG_DRUMROLL):
                rolls += 1
            elif n == TaikoNote.BALLOON:
                balloons += 1
            elif n == TaikoNote.KUSUDAMA:
                kusudamas += 1

        bar_dur = max(0.05, m.end_sec - m.start_sec)
        peak_nps = max(peak_nps, bar_notes / bar_dur)

    total_notes = don + kat
    return CourseStats(
        difficulty=course.difficulty,
        stars=course.level_stars,
        measures=len(course.measures),
        total_notes=total_notes,
        don_count=don,
        kat_count=kat,
        big_count=big,
        roll_count=rolls,
        avg_nps=round(total_notes / total_dur, 2),
        peak_nps=round(peak_nps, 2),
        min_bpm=round(min(bpms), 1),
        max_bpm=round(max(bpms), 1),
        meters=meters_seen,
        balloon_count=balloons,
        kusudama_count=kusudamas,
    )


def _same_note_layout(left, right) -> bool:
    # Compare non-rest positions on the same bar clock, independent of
    # redundant grid subdivisions; big notes and roll markers count as codes.
    from fractions import Fraction
    if len(left.measures) != len(right.measures):
        return False
    for a, b in zip(left.measures, right.measures):
        if abs(a.start_sec-b.start_sec) > 1e-6 or abs(a.end_sec-b.end_sec) > 1e-6:
            return False
        def hits(m):
            return [(Fraction(i, len(m.notes)), int(n)) for i,n in enumerate(m.notes) if int(n) != 0]
        if hits(a) != hits(b):
            return False
    return left.balloon_counts == right.balloon_counts


def format_chart_report(chart: TaikoChart) -> str:
    lines = [
        f"=== TaikoLab Report: {chart.title} ({chart.subtitle}) ===",
        f"Base BPM: {chart.base_bpm:.1f} | Offset: {chart.offset_sec:.3f}s | Audio: {chart.wave_filename}",
    ]
    for course in chart.courses:
        s = analyze_course(course)
        lines.append(
            f"  [{s.difficulty.upper():6s} {s.stars}*] "
            f"Notes={s.total_notes} (Don={s.don_count}, Kat={s.kat_count}, Big={s.big_count}, Rolls={s.roll_count}) | "
            f"NPS avg={s.avg_nps:.1f} peak={s.peak_nps:.1f} | "
            f"BPM={s.min_bpm:.0f}-{s.max_bpm:.0f} | Meters={','.join(s.meters)}"
        )
        effective = (course.build_report or {}).get("effective_limits")
        if effective:
            lines.append(f"    [Arrangement limits] {effective}")
    courses = {course.difficulty: course for course in chart.courses}
    if "oni" in courses and "ura" in courses:
        same = _same_note_layout(courses["oni"], courses["ura"])
        from fractions import Fraction
        oni,ura=courses["oni"],courses["ura"]
        def positions(m):
            return {Fraction(i,len(m.notes)):int(n) for i,n in enumerate(m.notes) if 1<=int(n)<=4}
        total_bars=max(len(oni.measures),len(ura.measures))
        timing_bars=color_bars=added=removed=recolored=0
        for a,b in zip(oni.measures,ura.measures):
            x,y=positions(a),positions(b)
            plus=y.keys()-x.keys()
            minus=x.keys()-y.keys()
            colors=sum(x[k]!=y[k] for k in x.keys()&y.keys())
            timing_bars+=bool(plus or minus or abs(a.start_sec-b.start_sec)>1e-6
                              or abs(a.end_sec-b.end_sec)>1e-6)
            color_bars+=bool(colors)
            added+=len(plus);removed+=len(minus);recolored+=colors
        lines.append(f"[TaikoLab Arrangement] Oni/Ura differences: timing/placement bars={timing_bars}/{total_bars},"
                     f" color/size bars={color_bars}/{total_bars}, Ura-only hits={added},"
                     f" Oni-only hits={removed}, recolored/resized={recolored}")
        lines.append("[TaikoLab Arrangement] Oni/Ura note layout: " + (
            "IDENTICAL — source/layout may legitimately match; inspect rule_course and limits above."
            if same else "DISTINCT"))
    return "\n".join(lines)