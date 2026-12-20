"""Import and preserve existing TJA files while applying note, timing, level, and course edits."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from math import lcm
from pathlib import Path

from taikolab.exporters.tja_writer import merge_background_headers, render_course_tja
from taikolab.schemas import (
    ChartDifficulty,
    ChartMeasure,
    DifficultyLevel,
    SongOverrides,
    TaikoChart,
    TaikoNote,
)

_COURSES: dict[str, DifficultyLevel] = {
    "easy": "easy",
    "normal": "normal",
    "hard": "hard",
    "oni": "oni",
    "edit": "ura",
    "0": "easy",
    "1": "normal",
    "2": "hard",
    "3": "oni",
    "4": "ura",
}
_COURSE_ORDER: tuple[DifficultyLevel, ...] = ("easy", "normal", "hard", "oni", "ura")
_NOTE_ROW = re.compile(r"^(\s*)([0-9]*)(\s*,.*)$")
_BALLOON_ROW = re.compile(r"^(\s*BALLOON\s*:\s*).*$", re.IGNORECASE)
_WAVE_ROW = re.compile(r"^(\s*WAVE\s*:\s*).*$", re.IGNORECASE)
_OFFSET_ROW = re.compile(r"^(\s*OFFSET\s*:\s*).*$", re.IGNORECASE)
_LEVEL_ROW = re.compile(r"^(\s*LEVEL\s*:\s*).*$", re.IGNORECASE)
_SCENE_ROW = re.compile(r"^(\s*SCENEPRESET\s*:\s*).*$", re.IGNORECASE)


@dataclass
class TjaDocument:
    path: Path
    chart: TaikoChart
    lines: list[str]
    newline: str
    trailing_newline: bool
    encoding: str
    rows: dict[tuple[str, int], tuple[int, str, str]]
    original_notes: dict[tuple[str, int], list[int]]
    balloon_rows: dict[str, tuple[int | None, int, list[int]]]
    course_starts: dict[str, int]
    course_spans: dict[str, tuple[int, int]]
    level_lines: dict[str, int]
    offset_line: int | None
    wave_line: int | None
    first_course_line: int
    audio_path: Path | None
    candidate_audio_paths: list[Path] = field(default_factory=list)
    wave_matched: bool = False
    scene_preset_line: int | None = None


def load_tja(path: Path) -> TjaDocument:
    path = path.expanduser().resolve()
    if path.suffix.lower() != ".tja" or not path.is_file():
        raise ValueError("Choose an existing .tja chart file.")

    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        encoding = "utf-8-sig"
        text = raw.decode(encoding)
    else:
        try:
            text = raw.decode("utf-8")
            encoding = "utf-8"
        except UnicodeDecodeError:
            text = raw.decode("cp932")
            encoding = "cp932"

    newline = "\r\n" if "\r\n" in text else "\n"
    trailing_newline = text.endswith(("\n", "\r"))
    lines = text.splitlines()
    header: dict[str, str] = {}
    offset_line: int | None = None
    wave_line: int | None = None
    scene_preset_line: int | None = None
    first_course_line = len(lines)
    for line_idx, line in enumerate(lines):
        match = re.match(r"^\s*([A-Za-z_]+)\s*:(.*)$", line)
        if match:
            key = match.group(1).upper()
            if key == "COURSE":
                first_course_line = line_idx
                break
            if key == "OFFSET":
                offset_line = line_idx
            elif key == "WAVE":
                wave_line = line_idx
            elif key == "SCENEPRESET":
                scene_preset_line = line_idx
            header[key] = match.group(2).strip()

    try:
        base_bpm = float(header["BPM"])
    except (KeyError, ValueError) as exc:
        raise ValueError("The TJA file needs a valid BPM header.") from exc
    if not 20.0 < base_bpm < 500.0:
        raise ValueError("The TJA base BPM must be between 20 and 500.")

    try:
        offset_sec = -float(header.get("OFFSET", "0"))
        demo_start = float(header.get("DEMOSTART", "0"))
    except ValueError as exc:
        raise ValueError("The TJA OFFSET or DEMOSTART value is invalid.") from exc
    start_sec = max(0.0, offset_sec)

    rows: dict[tuple[str, int], tuple[int, str, str]] = {}
    original_notes: dict[tuple[str, int], list[int]] = {}
    balloon_rows: dict[str, tuple[int | None, int, list[int]]] = {}
    course_starts: dict[str, int] = {}
    course_spans: dict[str, tuple[int, int]] = {}
    level_lines: dict[str, int] = {}
    courses: list[ChartDifficulty] = []
    current_name: str | None = None
    current_diff: DifficultyLevel | None = None
    current_level = 5
    current_balloons: list[int] = []
    balloon_line: int | None = None
    course_header_line: int | None = None
    start_line: int | None = None
    measures: list[ChartMeasure] = []
    bpm = base_bpm
    numerator = 4
    denominator = 4
    scroll = 0.5
    gogo = False
    barline_off = False
    clock = start_sec
    in_chart = False
    pending_digits = ""

    def _normalize_tja_note(ch: str) -> int:
        return int(ch)

    for line_index, line in enumerate(lines):
        no_comment = line.split("//", 1)[0]
        stripped = no_comment.strip()
        if not stripped:
            continue

        header_match = re.match(r"^\s*([A-Za-z_]+)\s*:(.*)$", no_comment)
        if not in_chart and header_match:
            key = header_match.group(1).upper()
            value = header_match.group(2).strip()
            if key == "COURSE":
                current_name = value
                current_diff = _COURSES.get(value.lower())
                if current_diff is None:
                    raise ValueError(f"Unsupported TJA course: {value}")
                current_level = 5
                current_balloons = []
                balloon_line = None
                course_header_line = line_index
            elif key == "LEVEL" and current_diff:
                level_lines[current_diff] = line_index
                clean_lvl = value.strip().lstrip("★☆").rstrip("+").strip()
                if not clean_lvl:
                    current_level = 5
                else:
                    try:
                        parsed_lvl = int(round(float(clean_lvl)))
                    except ValueError as exc:
                        raise ValueError(f"Invalid LEVEL value for {current_name}: {value!r}") from exc
                    current_level = max(1, min(12, parsed_lvl))
            elif key == "BALLOON" and current_diff:
                balloon_line = line_index
                try:
                    current_balloons = [
                        max(1, min(1000, int(float(item.strip()))))
                        for item in value.split(",")
                        if item.strip()
                    ]
                except ValueError as exc:
                    raise ValueError(f"Invalid BALLOON values for {current_name}.") from exc
            continue

        if stripped.upper().startswith("#START"):
            if in_chart:
                raise ValueError("Nested #START commands are not supported.")
            if current_diff is None or any(c.difficulty == current_diff for c in courses):
                raise ValueError(f"Missing or duplicate COURSE before line {line_index + 1}.")
            in_chart = True
            pending_digits = ""
            start_line = line_index
            course_starts[current_diff] = line_index
            measures = []
            bpm = base_bpm
            numerator = denominator = 4
            scroll = 0.5
            gogo = False
            barline_off = False
            clock = start_sec
            continue

        if not in_chart:
            continue

        if stripped.upper() == "#END":
            assert current_diff is not None
            courses.append(
                ChartDifficulty(
                    difficulty=current_diff,
                    level_stars=current_level,
                    measures=measures,
                    balloon_counts=current_balloons,
                )
            )
            balloon_rows[current_diff] = (balloon_line, start_line or line_index, list(current_balloons))
            course_spans[current_diff] = (
                course_header_line if course_header_line is not None else (start_line or line_index),
                line_index,
            )
            in_chart = False
            pending_digits = ""
            current_diff = None
            current_name = None
            course_header_line = None
            continue

        if stripped.startswith("#"):
            command, _, value = stripped[1:].partition(" ")
            command = command.upper()
            value = value.strip()
            if command in {"BRANCHSTART", "BRANCHEND", "N", "E", "M"}:
                raise ValueError("Branching TJA charts are not supported by the manual editor.")
            try:
                if command == "BPMCHANGE":
                    bpm = float(value)
                    if not 20.0 < bpm < 500.0:
                        raise ValueError
                elif command == "MEASURE":
                    numerator, denominator = map(int, value.split("/", 1))
                    if not 1 <= numerator <= 32 or not 1 <= denominator <= 32:
                        raise ValueError
                elif command == "SCROLL":
                    # Support complex SCROLL like "1+0.5i" by grabbing real part
                    real_part = re.split(r"[+-]\s*[0-9.]+i", value, maxsplit=1)[0].strip()
                    scroll = abs(float(real_part)) if real_part else 1.0
                    if not 0.0 < scroll <= 10.0:
                        scroll = max(0.05, min(10.0, scroll or 0.5))
                elif command == "DELAY":
                    clock = max(0.0, clock + float(value))
                elif command == "GOGOSTART":
                    gogo = True
                elif command == "GOGOEND":
                    gogo = False
                elif command == "BARLINEOFF":
                    barline_off = True
                elif command == "BARLINEON":
                    barline_off = False
            except ValueError as exc:
                raise ValueError(f"Invalid #{command} value on line {line_index + 1}.") from exc
            continue

        if "," not in no_comment:
            # Multi-line measure continuation (digits before comma)
            if re.fullmatch(r"[0-9A-Za-z\s]+", no_comment):
                digits_only = "".join(ch if ch.isdigit() else "0" for ch in stripped if ch.isdigit() or ch in "ABF")
                pending_digits += digits_only
                continue
            raise ValueError(f"Unsupported TJA chart data on line {line_index + 1}.")

        before_comma, comma_and_after = no_comment.split(",", 1)
        clean_before = before_comma.strip()
        if clean_before and not re.fullmatch(r"[0-9ABF\s]+", clean_before):
            raise ValueError(f"Unsupported TJA chart data on line {line_index + 1}.")

        line_digits = "".join(ch if ch.isdigit() else "0" for ch in clean_before if ch.isdigit() or ch in "ABF")
        combined_digits = pending_digits + line_digits
        had_multiline = bool(pending_digits)
        pending_digits = ""

        assert current_diff is not None
        notes = [_normalize_tja_note(ch) for ch in combined_digits] if combined_digits else [0] * 16
        measure_idx = len(measures)
        duration = 240.0 * numerator / (denominator * bpm)
        measure = ChartMeasure(
            measure_idx=measure_idx,
            start_sec=clock,
            end_sec=clock + duration,
            bpm=bpm,
            numerator=numerator,
            denominator=denominator,
            scroll=scroll,
            gogo=gogo,
            barline_off=barline_off,
            notes=notes,
        )
        measures.append(measure)
        key = (current_diff, measure_idx)
        if not had_multiline:
            lead_ws = line[: len(line) - len(line.lstrip())]
            trailing_comment = line[len(no_comment):]
            rows[key] = (line_index, lead_ws, "," + comma_and_after + trailing_comment)
        original_notes[key] = list(notes)
        clock += duration

    if in_chart:
        raise ValueError("The TJA chart has a #START without a matching #END.")
    if not courses:
        raise ValueError("No supported TJA courses were found.")

    wave_filename = header.get("WAVE", "")
    audio_path = None
    wave_matched = False
    audio_cands = sorted(
        [p.resolve() for p in path.parent.iterdir() if p.is_file() and p.suffix.lower() in (".ogg", ".wav", ".mp3", ".flac")]
    )
    if wave_filename:
        candidate = (path.parent / wave_filename).resolve()
        if candidate.is_relative_to(path.parent) and candidate.is_file():
            audio_path = candidate
            wave_matched = True
        else:
            wave_stem = Path(wave_filename).stem.lower()
            for ext in (".ogg", ".wav", ".mp3", ".flac"):
                alt = next((p for p in audio_cands if p.suffix.lower() == ext and p.stem.lower() == wave_stem), None)
                if alt is not None:
                    audio_path = alt
                    break
    if audio_path is None and len(audio_cands) == 1:
        audio_path = audio_cands[0]

    chart = TaikoChart(
        title=header.get("TITLE", path.stem),
        subtitle=header.get("SUBTITLE", "").removeprefix("--"),
        wave_filename=wave_filename,
        offset_sec=offset_sec,
        demo_start_sec=demo_start,
        base_bpm=base_bpm,
        genre=header.get("GENRE", ""),
        scene_preset=header.get("SCENEPRESET", ""),
        courses=courses,
    )
    return TjaDocument(
        path=path,
        chart=chart,
        lines=lines,
        newline=newline,
        trailing_newline=trailing_newline,
        encoding=encoding,
        rows=rows,
        original_notes=original_notes,
        balloon_rows=balloon_rows,
        course_starts=course_starts,
        course_spans=course_spans,
        level_lines=level_lines,
        offset_line=offset_line,
        wave_line=wave_line,
        scene_preset_line=scene_preset_line,
        first_course_line=first_course_line,
        audio_path=audio_path,
        candidate_audio_paths=audio_cands,
        wave_matched=wave_matched,
    )


def apply_tja_edits(document: TjaDocument, overrides: SongOverrides) -> TaikoChart:
    chart = document.chart.model_copy(deep=True)
    valid_codes = {note.value for note in TaikoNote}

    if overrides.barline_times:
        times = overrides.barline_times
        for course in chart.courses:
            if len(times) != len(course.measures) + 1:
                continue
            for idx, measure in enumerate(course.measures):
                start = float(times[idx])
                end = float(times[idx + 1])
                dur = end - start
                if dur < 0.12:
                    raise ValueError(f"Measure {idx} duration is too short after barline edit.")
                bpm = 240.0 * measure.numerator / (measure.denominator * dur)
                if not 20.0 < bpm < 500.0:
                    raise ValueError(f"Measure {idx} BPM ({bpm:.1f}) must stay between 20 and 500.")
                measure.start_sec = start
                measure.end_sec = end
                measure.bpm = bpm
        if chart.courses and chart.courses[0].measures:
            chart.offset_sec = max(0.0, chart.courses[0].measures[0].start_sec)

    delta_sec = (overrides.global_offset_ms or 0.0) / 1000.0
    actual_delta_sec = 0.0
    if abs(delta_sec) > 1e-6:
        new_offset = max(0.0, chart.offset_sec + delta_sec)
        actual_delta = new_offset - chart.offset_sec
        actual_delta_sec = actual_delta
        chart.offset_sec = new_offset
        for course in chart.courses:
            for measure in course.measures:
                measure.start_sec = max(0.0, measure.start_sec + actual_delta)
                measure.end_sec = max(measure.start_sec + 0.12, measure.end_sec + actual_delta)

    if overrides.course_sources:
        by_diff = {c.difficulty: c for c in chart.courses}
        for target_diff, source_diff in overrides.course_sources.items():
            if target_diff == source_diff:
                continue
            src_course = by_diff.get(source_diff)
            if src_course is None:
                raise ValueError(f"Source course '{source_diff}' is not present in this TJA.")
            cloned = src_course.model_copy(deep=True)
            cloned.difficulty = target_diff
            by_diff[target_diff] = cloned
        chart.courses = [by_diff[d] for d in _COURSE_ORDER if d in by_diff]

    if overrides.disabled_courses:
        disabled = set(overrides.disabled_courses)
        chart.courses = [c for c in chart.courses if c.difficulty not in disabled]
        if not chart.courses:
            raise ValueError("At least one course must remain in the TJA chart.")

    for course in chart.courses:
        prefix = f"{course.difficulty}:"
        base_lengths = [len(measure.notes) for measure in course.measures]
        positioned: list[tuple[int, int, int, int]] = []
        direct: list[tuple[int, int, int]] = []
        for key, code in overrides.note_edits.items():
            if not key.startswith(prefix):
                continue
            if code not in valid_codes:
                raise ValueError(f"Invalid Taiko note code in edit '{key}'.")
            parts = key.split(":")
            if len(parts) != 3:
                raise ValueError(f"Invalid note edit key: {key}")
            try:
                measure_idx = int(parts[1])
            except ValueError as exc:
                raise ValueError(f"Invalid measure in note edit key: {key}") from exc
            if not 0 <= measure_idx < len(course.measures):
                raise ValueError(f"Note edit refers to missing measure: {key}")
            position = parts[2]
            if position.startswith("p"):
                try:
                    numerator, denominator = map(int, position[1:].split("/", 1))
                except ValueError as exc:
                    raise ValueError(f"Invalid fractional note edit key: {key}") from exc
                if denominator < 1 or denominator > 256 or not 0 <= numerator < denominator:
                    raise ValueError(f"Invalid fractional note position: {key}")
                positioned.append((measure_idx, numerator, denominator, code))
            else:
                try:
                    slot_idx = int(position)
                except ValueError as exc:
                    raise ValueError(f"Invalid note slot in edit key: {key}") from exc
                if not 0 <= slot_idx < base_lengths[measure_idx]:
                    raise ValueError(f"Note edit refers to missing slot: {key}")
                direct.append((measure_idx, slot_idx, code))

        denominators: dict[int, list[int]] = {}
        for measure_idx, _, denominator, _ in positioned:
            denominators.setdefault(measure_idx, []).append(denominator)
        for measure_idx, fractions in denominators.items():
            measure = course.measures[measure_idx]
            base_length = base_lengths[measure_idx]
            expanded_length = lcm(base_length, *fractions)
            if expanded_length > 4096:
                if all(960 % d == 0 for d in fractions):
                    expanded_length = 960
                else:
                    raise ValueError(f"Manual edit grid for measure {measure_idx} exceeds 4096 slots.")
            if expanded_length != base_length:
                expanded = [TaikoNote.REST.value] * expanded_length
                for slot_idx, note in enumerate(measure.notes):
                    if note == TaikoNote.REST.value:
                        continue
                    target_slot = (
                        slot_idx * (expanded_length // base_length)
                        if expanded_length % base_length == 0
                        else min(expanded_length - 1, round((slot_idx / base_length) * expanded_length))
                    )
                    expanded[target_slot] = note
                measure.notes = expanded

        for measure_idx, slot_idx, code in direct:
            cur_len = len(course.measures[measure_idx].notes)
            base_len = base_lengths[measure_idx]
            target_slot = (
                slot_idx * (cur_len // base_len)
                if cur_len % base_len == 0
                else min(cur_len - 1, round((slot_idx / base_len) * cur_len))
            )
            course.measures[measure_idx].notes[target_slot] = code
        for measure_idx, numerator, denominator, code in positioned:
            measure = course.measures[measure_idx]
            cur_len = len(measure.notes)
            if cur_len % denominator == 0:
                measure.notes[numerator * (cur_len // denominator)] = code
            elif 960 % denominator == 0 or cur_len == 960:
                target_slot = min(cur_len - 1, round((numerator / denominator) * cur_len))
                measure.notes[target_slot] = code
            else:
                raise ValueError(f"Manual edit grid cannot represent note position in measure {measure_idx}.")

        if course.difficulty in overrides.balloon_counts_by_course:
            course.balloon_counts = list(overrides.balloon_counts_by_course[course.difficulty])

        diff_ov = overrides.difficulty_overrides.get(course.difficulty)
        if diff_ov and diff_ov.star_rating is not None:
            course.level_stars = diff_ov.star_rating
    if overrides.scene_preset is not None:
        raw_sc = overrides.scene_preset.strip()
        chart.scene_preset = "" if raw_sc.lower() in ("", "none", "auto", "(auto / none)") else raw_sc
    if overrides.trim_end_sec is not None:
        effective_cutoff_sec = trim_chart_tail(chart, overrides.trim_end_sec + actual_delta_sec)
        effective_base_cutoff_sec = effective_cutoff_sec - actual_delta_sec
        if effective_base_cutoff_sec <= 0.0:
            raise ValueError("The shared trim barline falls before the usable audio start.")
        overrides.trim_end_sec = effective_base_cutoff_sec
    return chart


def trim_chart_tail(chart: TaikoChart, cutoff_sec: float) -> float:
    """Trim every course at the latest shared internal barline not after the cutoff.

    Regenerated charts can have slightly different measure boundaries from the preview.
    Snapping backward to one common boundary keeps all difficulties and the audio unified.
    """
    if cutoff_sec <= 0.0:
        raise ValueError("The chart cutoff must be after the start of the song.")
    if not chart.courses or not chart.courses[0].measures:
        raise ValueError("The chart has no measures available for tail trimming.")

    tolerance_sec = 0.025
    reference_course = chart.courses[0]
    shared_boundaries: list[tuple[float, dict[str, int]]] = []

    # Exclude each course's final endpoint: trimming there would remove no measures.
    for reference_measure in reference_course.measures[:-1]:
        boundary_sec = reference_measure.end_sec
        kept_counts: dict[str, int] = {}
        for course in chart.courses:
            kept_count = next(
                (
                    idx + 1
                    for idx, measure in enumerate(course.measures[:-1])
                    if abs(measure.end_sec - boundary_sec) <= tolerance_sec
                ),
                0,
            )
            if kept_count == 0:
                break
            kept_counts[course.difficulty] = kept_count
        else:
            shared_boundaries.append((boundary_sec, kept_counts))

    eligible = [
        item for item in shared_boundaries
        if item[0] <= cutoff_sec + tolerance_sec
    ]
    if not eligible:
        raise ValueError(
            f"No internal barline shared by every difficulty exists at or before "
            f"the requested cutoff ({cutoff_sec:.3f}s)."
        )

    effective_cutoff_sec, kept_measure_counts = max(eligible, key=lambda item: item[0])

    from taikolab.exporters.tja_writer import _sanitize_measures_rolls

    for course in chart.courses:
        course.measures = course.measures[: kept_measure_counts[course.difficulty]]
        if not course.measures:
            raise ValueError(f"The cutoff would remove every {course.difficulty.title()} measure.")
        clean_grids = _sanitize_measures_rolls(course.measures)
        for measure, notes in zip(course.measures, clean_grids):
            measure.notes = notes
        balloon_total = sum(
            note in (TaikoNote.BALLOON.value, TaikoNote.KUSUDAMA.value)
            for measure in course.measures
            for note in measure.notes
        )
        course.balloon_counts = course.balloon_counts[:balloon_total]
        course.balloon_counts.extend([10] * (balloon_total - len(course.balloon_counts)))

    return effective_cutoff_sec


def _course_normalizes_scroll(measures: list[ChartMeasure]) -> float | None:
    if not measures:
        return None
    products = [m.bpm * m.scroll for m in measures]
    unique_scrolls = {round(m.scroll, 3) for m in measures}
    if (len(unique_scrolls) > 1 and max(products) - min(products) < 2.0) or all(
        abs(p - 101.343) < 2.0 for p in products
    ):
        return sum(products) / len(products)
    return None


def _render_new_or_cloned_course_lines(course: ChartDifficulty, chart: TaikoChart) -> list[str]:
    norm_speed = _course_normalizes_scroll(course.measures)
    base_scroll = course.measures[0].scroll if course.measures else 0.5
    return render_course_tja(
        course=course,
        initial_bpm=chart.base_bpm,
        base_scroll=base_scroll,
        bpm_deadzone=0.001,
        normalize_scroll=norm_speed is not None,
        target_highway_speed=norm_speed if norm_speed is not None else 101.343,
    )


def render_tja_edits(
    document: TjaDocument,
    chart: TaikoChart,
    overrides: SongOverrides | None = None,
) -> bytes:
    replacements: dict[int, str] = {}
    deletions: set[int] = set()
    before_inserts: dict[int, list[str]] = {}
    appends: list[str] = []

    if abs(chart.offset_sec - document.chart.offset_sec) >= 0.0005:
        tja_offset = -float(chart.offset_sec)
        if round(tja_offset, 3) == 0.0:
            tja_offset = 0.0
        if document.offset_line is not None:
            match = _OFFSET_ROW.match(document.lines[document.offset_line])
            prefix = match.group(1) if match else "OFFSET:"
            replacements[document.offset_line] = f"{prefix}{tja_offset:.3f}"
        else:
            before_inserts.setdefault(document.first_course_line, []).append(f"OFFSET:{tja_offset:.3f}")

    if chart.wave_filename != document.chart.wave_filename:
        if document.wave_line is not None:
            match = _WAVE_ROW.match(document.lines[document.wave_line])
            prefix = match.group(1) if match else "WAVE:"
            replacements[document.wave_line] = f"{prefix}{chart.wave_filename}"
        else:
            before_inserts.setdefault(document.first_course_line, []).append(
                f"WAVE:{chart.wave_filename}"
            )

    if chart.scene_preset != document.chart.scene_preset:
        if chart.scene_preset:
            if document.scene_preset_line is not None:
                m_sc = _SCENE_ROW.match(document.lines[document.scene_preset_line])
                p_sc = m_sc.group(1) if m_sc else "SCENEPRESET:"
                replacements[document.scene_preset_line] = f"{p_sc}{chart.scene_preset}"
            else:
                before_inserts.setdefault(document.first_course_line, []).append(f"SCENEPRESET:{chart.scene_preset}")
        elif document.scene_preset_line is not None:
            deletions.add(document.scene_preset_line)

    orig_courses = {c.difficulty: c for c in document.chart.courses}
    active_courses = {c.difficulty: c for c in chart.courses}
    cloned_targets = {
        dst
        for dst, src in (overrides.course_sources.items() if overrides else ())
        if dst != src
    }

    for diff, (span_start, span_end) in document.course_spans.items():
        if diff not in active_courses:
            for idx in range(span_start, span_end + 1):
                deletions.add(idx)
            if span_end + 1 < len(document.lines) and not document.lines[span_end + 1].strip():
                deletions.add(span_end + 1)

    for course in chart.courses:
        diff = course.difficulty
        orig_course = orig_courses.get(diff)
        is_new_or_cloned = (diff not in document.course_spans) or (diff in cloned_targets)

        if is_new_or_cloned:
            block_lines = _render_new_or_cloned_course_lines(course, chart)
            if diff in document.course_spans:
                span_start, span_end = document.course_spans[diff]
                for idx in range(span_start, span_end + 1):
                    deletions.add(idx)
                before_inserts.setdefault(span_start, []).extend(block_lines)
            else:
                if appends or (document.lines and document.lines[-1].strip()):
                    appends.append("")
                appends.extend(block_lines)
            continue

        if orig_course and len(course.measures) < len(orig_course.measures):
            if not course.measures:
                raise ValueError(f"Cannot export a TJA with no {diff.title()} measures.")
            span_end = document.course_spans[diff][1]
            last_kept_line = document.rows.get((diff, course.measures[-1].measure_idx))
            end_line = next(
                (
                    idx
                    for idx in range((last_kept_line[0] + 1) if last_kept_line else span_end, span_end + 1)
                    if document.lines[idx].strip().upper().startswith("#END")
                ),
                None,
            )
            if last_kept_line is None or end_line is None:
                raise ValueError(f"Could not locate the trimmed {diff.title()} TJA tail.")
            deletions.update(range(last_kept_line[0] + 1, end_line))

        if orig_course and course.level_stars != orig_course.level_stars:
            lvl_idx = document.level_lines.get(diff)
            if lvl_idx is not None:
                match = _LEVEL_ROW.match(document.lines[lvl_idx])
                prefix = match.group(1) if match else "LEVEL:"
                replacements[lvl_idx] = f"{prefix}{course.level_stars}"
            else:
                span_start = document.course_spans[diff][0]
                before_inserts.setdefault(span_start + 1, []).append(f"LEVEL:{course.level_stars}")

        for measure in course.measures:
            key = (diff, measure.measure_idx)
            if key not in document.rows or measure.notes == document.original_notes[key]:
                continue
            line_index, prefix, suffix = document.rows[key]
            replacements[line_index] = f"{prefix}{''.join(str(note) for note in measure.notes)}{suffix}"

        original_balloon = document.balloon_rows.get(diff, (None, -1, []))
        line_index, start_line, original_counts = original_balloon
        if course.balloon_counts != original_counts:
            value = ",".join(str(count) for count in course.balloon_counts)
            if line_index is not None:
                match = _BALLOON_ROW.match(document.lines[line_index])
                prefix = match.group(1) if match else "BALLOON:"
                replacements[line_index] = prefix + value
            elif course.balloon_counts:
                before_inserts.setdefault(start_line, []).append("BALLOON:" + value)

        if orig_course and len(orig_course.measures) == len(course.measures):
            timing_changed = any(
                abs(m.bpm - om.bpm) >= 0.002
                for m, om in zip(course.measures, orig_course.measures)
            )
            if timing_changed:
                target_speed = _course_normalizes_scroll(orig_course.measures)
                active_bpm = chart.base_bpm
                active_scroll = orig_course.measures[0].scroll if orig_course.measures else 0.5
                prev_boundary = document.course_starts.get(diff, -1) + 1

                for measure in course.measures:
                    key = (diff, measure.measure_idx)
                    if key not in document.rows:
                        continue
                    row_line = document.rows[key][0]
                    slice_bpm_lines = [
                        idx for idx in range(prev_boundary, row_line)
                        if document.lines[idx].strip().upper().startswith("#BPMCHANGE")
                    ]
                    slice_scroll_lines = [
                        idx for idx in range(prev_boundary, row_line)
                        if document.lines[idx].strip().upper().startswith("#SCROLL")
                    ]
                    prev_boundary = row_line + 1

                    desired_bpm = round(measure.bpm, 3)
                    if abs(desired_bpm - active_bpm) >= 0.002:
                        if slice_bpm_lines:
                            for idx in slice_bpm_lines[:-1]:
                                deletions.add(idx)
                            replacements[slice_bpm_lines[-1]] = f"#BPMCHANGE {desired_bpm:.3f}"
                        else:
                            before_inserts.setdefault(row_line, []).append(f"#BPMCHANGE {desired_bpm:.3f}")
                        active_bpm = desired_bpm
                    elif slice_bpm_lines:
                        for idx in slice_bpm_lines:
                            deletions.add(idx)

                    if target_speed is not None:
                        desired_scroll = max(0.05, min(10.0, round(target_speed / active_bpm, 3)))
                        if abs(desired_scroll - active_scroll) >= 0.001:
                            if slice_scroll_lines:
                                for idx in slice_scroll_lines[:-1]:
                                    deletions.add(idx)
                                replacements[slice_scroll_lines[-1]] = f"#SCROLL {desired_scroll:.3f}"
                            else:
                                before_inserts.setdefault(row_line, []).append(f"#SCROLL {desired_scroll:.3f}")
                            active_scroll = desired_scroll
                        elif slice_scroll_lines and measure.measure_idx > 0:
                            for idx in slice_scroll_lines:
                                deletions.add(idx)

    out_lines: list[str] = []
    for line_idx, orig_line in enumerate(document.lines):
        if line_idx in before_inserts:
            out_lines.extend(before_inserts[line_idx])
        if line_idx in deletions:
            continue
        out_lines.append(replacements.get(line_idx, orig_line))
    if appends:
        out_lines.extend(appends)

    if overrides and overrides.trim_end_sec and overrides.outro_bars and not overrides.audio_fade_duration_sec:
        for idx in range(len(out_lines) - 1, -1, -1):
            if out_lines[idx].strip().upper() == "#END":
                out_lines[idx:idx] = ["#BARLINEOFF", *(["0,"] * overrides.outro_bars)]
    text = document.newline.join(out_lines)
    if document.trailing_newline or appends:
        text += document.newline
    return text.encode(document.encoding)


def save_tja_edits(
    document: TjaDocument,
    chart: TaikoChart,
    overrides: SongOverrides | None = None,
) -> Path:
    backup_path = document.path.with_suffix(document.path.suffix + ".bak")
    if not backup_path.exists():
        shutil.copy2(document.path, backup_path)

    temporary_path = document.path.with_name(document.path.name + ".tmp")
    try:
        rendered = render_tja_edits(document, chart, overrides=overrides)
        if document.path.is_file():
            rendered = merge_background_headers(rendered, document.path.read_bytes())
        temporary_path.write_bytes(rendered)
        os.replace(temporary_path, document.path)
    except OSError:
        temporary_path.unlink(missing_ok=True)
        raise
    return document.path
