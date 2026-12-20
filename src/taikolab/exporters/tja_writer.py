"""OpenTaiko (.tja) serializer with drift correction and normalized highway speed."""

from __future__ import annotations

import shutil
from pathlib import Path

from taikolab.schemas import ChartDifficulty, ChartMeasure, DifficultyLevel, TaikoChart, TaikoNote

_COURSE_MAP: dict[DifficultyLevel, str] = {
    "easy": "Easy",
    "normal": "Normal",
    "hard": "Hard",
    "oni": "Oni",
    "ura": "Edit",
}
_MAX_MEASURE_TIMING_DRIFT_SEC = 0.100
_MAX_SIMULATED_DRIFT_BEFORE_BPM_CHANGE_SEC = 0.018
_MIN_TJA_BPM = 20.5
_MAX_TJA_BPM = 495.0


def measure_duration_sec(numerator: int, denominator: int, bpm: float) -> float:
    return 240.0 * float(numerator) / (float(denominator) * float(bpm))


def _sanitize_measures_rolls(measures: list[ChartMeasure]) -> list[list[int]]:
    grids = [list(m.notes) for m in measures]
    in_roll = False

    for grid in grids:
        for s_idx, val in enumerate(grid):
            if val in (TaikoNote.DRUMROLL, TaikoNote.BIG_DRUMROLL, TaikoNote.BALLOON, TaikoNote.KUSUDAMA):
                if in_roll:
                    grid[s_idx] = TaikoNote.REST
                else:
                    in_roll = True
            elif val == TaikoNote.END:
                if in_roll:
                    in_roll = False
                else:
                    grid[s_idx] = TaikoNote.REST
            elif in_roll and val != TaikoNote.REST:
                grid[s_idx] = TaikoNote.REST

    if in_roll and grids:
        last_grid = grids[-1]
        closed = False
        for idx in range(len(last_grid) - 1, -1, -1):
            if last_grid[idx] == TaikoNote.REST:
                last_grid[idx] = TaikoNote.END
                closed = True
                break
        if not closed:
            last_grid[-1] = TaikoNote.END

    return grids


def render_course_tja(
    course: ChartDifficulty,
    initial_bpm: float,
    base_scroll: float = 0.500,
    bpm_deadzone: float = 1.8,
    normalize_scroll: bool = False,
    target_highway_speed: float = 101.343,
) -> list[str]:
    """Render course with gentle fractional drift nudge (no spikes, no cumulative drift)."""
    lines: list[str] = []
    course_name = _COURSE_MAP.get(course.difficulty, "Oni")
    lines.append(f"COURSE:{course_name}")
    lines.append(f"LEVEL:{course.level_stars}")
    if course.balloon_counts:
        lines.append("BALLOON:" + ",".join(str(x) for x in course.balloon_counts))
    else:
        lines.append("BALLOON:")
    lines.append("SCOREINIT:1000")
    lines.append("SCOREDIFF:250")
    lines.append("")
    lines.append("#START")

    if not course.measures:
        lines.append("#END")
        return lines

    clean_grids = _sanitize_measures_rolls(course.measures)

    first_mult = course.measures[0].scroll if course.measures else 1.0
    active_scroll = (
        round(max(0.05, min(10.0, (target_highway_speed * first_mult) / initial_bpm)), 3)
        if normalize_scroll
        else round(max(0.05, min(10.0, base_scroll * first_mult)), 3)
    )
    lines.append(f"#SCROLL {active_scroll:.3f}")

    active_num = course.measures[0].numerator
    active_den = course.measures[0].denominator
    lines.append(f"#MEASURE {active_num}/{active_den}")

    active_bpm = round(max(_MIN_TJA_BPM, min(_MAX_TJA_BPM, initial_bpm)), 3)
    active_gogo = False
    active_barline_off = False
    sim_clock = course.measures[0].start_sec
    max_drift_sec = 0.0

    for idx, (m, grid) in enumerate(zip(course.measures, clean_grids)):
        meter_changed = (m.numerator != active_num or m.denominator != active_den)
        if meter_changed:
            active_num = m.numerator
            active_den = m.denominator
            lines.append(f"#MEASURE {active_num}/{active_den}")

        dur = max(0.10, m.end_sec - m.start_sec)
        drift = sim_clock - m.start_sec
        max_drift_sec = max(max_drift_sec, abs(drift))
        # Positive drift means the chart is late, so shorten this measure to catch up.
        nudge = max(-0.025, min(0.025, drift * 0.25))
        effective_dur = max(0.10, dur - nudge)
        raw_bpm = 240.0 * active_num / (active_den * effective_dur)
        bar_bpm = max(_MIN_TJA_BPM, min(_MAX_TJA_BPM, raw_bpm))
        min_bpm_dur = measure_duration_sec(active_num, active_den, _MIN_TJA_BPM)
        extra_delay = 0.0
        if raw_bpm < _MIN_TJA_BPM and effective_dur > min_bpm_dur + 0.005:
            extra_delay = round(effective_dur - min_bpm_dur, 3)

        projected_end_drift = (
            sim_clock + measure_duration_sec(active_num, active_den, active_bpm) + extra_delay - m.end_sec
        )

        if (
            idx == 0
            or meter_changed
            or extra_delay > 0.0
            or abs(bar_bpm - active_bpm) >= bpm_deadzone
            or abs(projected_end_drift) > _MAX_SIMULATED_DRIFT_BEFORE_BPM_CHANGE_SEC
        ):
            active_bpm = round(bar_bpm, 3)
            lines.append(f"#BPMCHANGE {active_bpm:.3f}")

        desired_scroll = (
            round(max(0.05, min(10.0, (target_highway_speed * m.scroll) / active_bpm)), 3)
            if normalize_scroll
            else round(max(0.05, min(10.0, base_scroll * m.scroll)), 3)
        )
        if desired_scroll != round(active_scroll, 3):
            active_scroll = desired_scroll
            lines.append(f"#SCROLL {active_scroll:.3f}")

        if m.gogo and not active_gogo:
            lines.append("#GOGOSTART")
            active_gogo = True
        elif not m.gogo and active_gogo:
            lines.append("#GOGOEND")
            active_gogo = False

        if m.barline_off and not active_barline_off:
            lines.append("#BARLINEOFF")
            active_barline_off = True
        elif not m.barline_off and active_barline_off:
            lines.append("#BARLINEON")
            active_barline_off = False

        has_downbeat_note = bool(grid and grid[0] != TaikoNote.REST.value)
        if extra_delay > 0.0 and not has_downbeat_note:
            lines.append(f"#DELAY {extra_delay:.3f}")
            sim_clock += extra_delay

        sim_clock += measure_duration_sec(active_num, active_den, active_bpm)

        row_str = "".join(str(int(n)) for n in grid)
        lines.append(f"{row_str},")

        if extra_delay > 0.0 and has_downbeat_note:
            lines.append(f"#DELAY {extra_delay:.3f}")
            sim_clock += extra_delay

    if active_gogo:
        lines.append("#GOGOEND")
    if active_barline_off:
        lines.append("#BARLINEON")

    max_drift_sec = max(max_drift_sec, abs(sim_clock - course.measures[-1].end_sec))
    if max_drift_sec > _MAX_MEASURE_TIMING_DRIFT_SEC:
        raise ValueError(
            f"{course_name} TJA tempo map drifts {max_drift_sec:.3f}s from the intended grid "
            f"(limit {_MAX_MEASURE_TIMING_DRIFT_SEC:.3f}s)."
        )

    lines.append("#END")
    return lines


def render_tja_text(
    chart: TaikoChart,
    base_scroll: float = 0.500,
    bpm_deadzone: float = 1.8,
    normalize_scroll: bool = False,
    target_highway_speed: float = 101.343,
    **kwargs,
) -> str:
    tja_offset = -float(chart.offset_sec)
    if round(tja_offset, 3) == 0.0:
        tja_offset = 0.0

    header = [
        f"TITLE:{chart.title}",
        f"SUBTITLE:--{chart.subtitle}" if chart.subtitle else "SUBTITLE:--",
        f"BPM:{chart.base_bpm:.3f}",
        f"WAVE:{chart.wave_filename}",
        f"OFFSET:{tja_offset:.3f}",
        f"DEMOSTART:{chart.demo_start_sec:.3f}",
        f"GENRE:{chart.genre}",
        *([f"SCENEPRESET:{chart.scene_preset.strip()}"] if chart.scene_preset and chart.scene_preset.strip().lower() not in ("none", "auto") else []),
        "",
    ]

    body: list[str] = []
    for course in chart.courses:
        body.extend(
            render_course_tja(
                course=course,
                initial_bpm=chart.base_bpm,
                base_scroll=base_scroll,
                bpm_deadzone=bpm_deadzone,
                normalize_scroll=normalize_scroll,
                target_highway_speed=target_highway_speed,
            )
        )
        bars = kwargs.get("outro_bars", 0)
        if bars and body[-1].strip() == "#END":
            body[-1:-1] = ["#BARLINEOFF", *(["0,"] * bars)]
        body.append("")

    return "\n".join(header + body).rstrip() + "\n"


def write_tja_file(
    chart: TaikoChart,
    output_path: Path,
    base_scroll: float = 0.500,
    bpm_deadzone: float = 1.8,
    normalize_scroll: bool = False,
    target_highway_speed: float = 101.343,
    **kwargs,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    text = render_tja_text(
        chart,
        base_scroll=base_scroll,
        bpm_deadzone=bpm_deadzone,
        normalize_scroll=normalize_scroll,
        target_highway_speed=target_highway_speed,
        outro_bars=kwargs.get("outro_bars", 0),
    )
    if kwargs.get("create_only"):
        try:
            with output_path.open("x", encoding="utf-8") as target:
                target.write(text)
        except FileExistsError:
            pass  # Another process created the chart during rendering.
    else:
        output_path.write_text(text, encoding="utf-8")
    return output_path


AUTOCONTAINER_FOLDER = "00 _TaikoLab AutoCharts"
DEFAULT_BOX_DEF = """#TITLE:TaikoLab AutoCharts
#GENRE:TaikoLab AutoCharts

#BOXEXPLANATION1:Automatically generated
#BOXEXPLANATION2:and custom-edited charts
#BOXEXPLANATION3:created with TaikoLab!

#BOXTYPE:16
#BGTYPE:6
#BOXCOLOR:#a9ffa6
#BACKCOLOR:#074700
#DEFAULTPREIMAGE:default.png
#SCENEPRESET:Clouds
"""


def resolve_opentaiko_box_dir(opentaiko_songs_dir: str) -> Path | None:
    if not opentaiko_songs_dir.strip():
        return None
    dest_root = Path(opentaiko_songs_dir)
    if dest_root.name.casefold() == AUTOCONTAINER_FOLDER.casefold():
        return dest_root
    return dest_root / AUTOCONTAINER_FOLDER


# Background metadata is owned by the chart's destination (e.g. edited by TJAScener).
_BACKGROUND_KEYS = frozenset({"BGMOVIE", "BGVIDEO", "BGIMAGE", "MOVIEOFFSET", "VIDEOOFFSET", "BGMOVIEOFFSET", "BGVIDEOOFFSET", "BGOFFSET"})


def _decode_tja(raw: bytes) -> tuple[str, str]:
    for encoding in ("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8", "cp932"):
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise ValueError("Could not decode the existing TJA safely.")


def _header_end(lines: list[str]) -> int:
    for i, line in enumerate(lines):
        if line.partition(":")[0].strip().upper() == "COURSE" or line.strip().upper().startswith("#START"):
            return i
    return len(lines)


def merge_background_headers(new: bytes, existing: bytes) -> bytes:
    """Preserve exact destination-global video/image references and offsets, including blank values."""
    old_text, _ = _decode_tja(existing)
    old_lines = old_text.splitlines()
    def key(line: str) -> str:
        return line.partition(":")[0].strip().upper() if ":" in line else ""
    inherited = [line for line in old_lines[:_header_end(old_lines)] if key(line) in _BACKGROUND_KEYS]
    if not inherited:
        return new
    text, encoding = _decode_tja(new)
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    end = _header_end(lines)
    inherited_keys = {key(line) for line in inherited}
    # Destination values win over stale workspace/draft values of the same key.
    header = [line for line in lines[:end] if key(line) not in inherited_keys]
    merged = newline.join(header + inherited + lines[end:]) + (newline if text.endswith(("\n", "\r")) else "")
    try:
        return merged.encode(encoding)
    except UnicodeEncodeError:
        return merged.encode("utf-8-sig")


def _write_tja_wave_filename(tja_path: Path, wave_filename: str) -> None:
    """Make the exported TJA reference the normalized simulator audio filename."""
    text, encoding = _decode_tja(tja_path.read_bytes())
    lines = text.splitlines()
    wave_index = next(
        (index for index, line in enumerate(lines) if line.partition(":")[0].strip().casefold() == "wave"),
        None,
    )
    if wave_index is not None:
        lines[wave_index] = f"WAVE:{wave_filename}"
    else:
        title_index = next(
            (index for index, line in enumerate(lines) if line.partition(":")[0].strip().casefold() == "title"),
            None,
        )
        lines.insert(title_index + 1 if title_index is not None else 0, f"WAVE:{wave_filename}")
    updated = "\n".join(lines) + "\n"
    try:
        tja_path.write_bytes(updated.encode(encoding))
    except UnicodeEncodeError:
        tja_path.write_bytes(updated.encode("utf-8-sig"))


def _export_full_mix_as_wav(audio_path: Path, destination: Path) -> None:
    """Copy WAV audio or decode another supported format into a standard PCM WAV."""
    if audio_path.suffix.lower() == ".wav":
        shutil.copy2(audio_path, destination)
        return

    try:
        import librosa
        import soundfile as sf

        samples, sample_rate = librosa.load(str(audio_path), sr=None, mono=False)
        if getattr(samples, "ndim", 1) == 2:
            samples = samples.T
        sf.write(str(destination), samples, sample_rate, subtype="PCM_16")
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise RuntimeError(
            f"Could not convert simulator audio '{audio_path.name}' to audio.wav: {exc}"
        ) from exc


def _artist_title_audio_filename(tja_path: Path) -> str:
    """Build a simulator audio filename from the chart's TITLE and SUBTITLE metadata."""
    import re

    title = ""
    artist = ""
    text, _ = _decode_tja(tja_path.read_bytes())
    lines = text.splitlines()
    for line in lines[:_header_end(lines)]:
        key, separator, value = line.partition(":")
        if not separator:
            continue
        if key.strip().upper() == "TITLE":
            title = value.strip()
        elif key.strip().upper() == "SUBTITLE":
            artist = value.strip().lstrip("-").strip()

    return export_audio_name(artist, title, tja_path.stem)


def export_audio_name(artist: str, title: str, fallback: str = "Untitled") -> str:
    import re

    def safe_part(value: str, fallback: str) -> str:
        value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", value)
        value = re.sub(r"\s+", " ", value).strip(" .")
        value = value[:90].rstrip(" .")
        if not value:
            value = fallback
        if value.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
            value = f"_{value}"
        return value

    safe_artist = safe_part(artist.strip().lstrip("-").strip(), "Unknown Artist")
    safe_title = safe_part(title, fallback)
    return f"{safe_artist}_{safe_title}.wav"

def export_to_opentaiko(
    tja_path: Path,
    audio_path: Path | None,
    opentaiko_songs_dir: str,
    folder_name: str | None = None,
) -> Path | None:
    box_root = resolve_opentaiko_box_dir(opentaiko_songs_dir)
    if box_root is None:
        return None
    box_root.mkdir(parents=True, exist_ok=True)
    box_def = box_root / "box.def"
    if not box_def.exists():
        box_def.write_text(DEFAULT_BOX_DEF, encoding="utf-8")
    dest_dir = box_root / (folder_name or tja_path.stem)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_tja = dest_dir / tja_path.name
    previous = dest_tja.read_bytes() if dest_tja.is_file() else None
    incoming = tja_path.read_bytes()
    if previous is not None:
        incoming = merge_background_headers(incoming, previous)
    if dest_tja.is_symlink():
        raise ValueError("Refusing to replace a linked TJA.")
    dest_tja.write_bytes(incoming)
    if audio_path and audio_path.exists():
        dest_audio = dest_dir / _artist_title_audio_filename(dest_tja)
        _export_full_mix_as_wav(audio_path, dest_audio)
        _write_tja_wave_filename(dest_tja, dest_audio.name)
        # Remove legacy simulator filenames from folders exported by earlier builds.
        legacy_audio = dest_dir / "audio.wav"
        if legacy_audio != dest_audio:
            legacy_audio.unlink(missing_ok=True)
        legacy_clean_audio = dest_dir / "audio_clean.wav"
        if legacy_clean_audio != dest_audio:
            legacy_clean_audio.unlink(missing_ok=True)
    return dest_tja