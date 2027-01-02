"""OpenTaiko (.tja) serializer with drift correction and normalized highway speed."""

from __future__ import annotations

import math
import shutil
import tempfile
from pathlib import Path

from taikolab.exporters.audio_preroll import export_preroll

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
                target_highway_speed=(kwargs.get("target_highway_speed_by_course") or {}).get(course.difficulty, target_highway_speed),
            )
        )
        bars = kwargs.get("outro_bars", 0)
        if body[-1].strip() == "#END":
            # A fade is audio-only: it must never extend gameplay.
            if bars and not kwargs.get("fade_tail_sec", 0):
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
        target_highway_speed_by_course=kwargs.get("target_highway_speed_by_course"),
        outro_bars=kwargs.get("outro_bars", 0),
        fade_tail_sec=kwargs.get("fade_tail_sec", 0),
    )
    # Keep the workspace TJA playable against its original audio. Persist an
    # explicit setting comment before the workspace snapshot is hashed.
    if kwargs.get("startup_preroll_sec") is not None:
        text = f"// TaikoLab startup preroll setting: {kwargs['startup_preroll_sec']}s (simulator export only)\n" + text
    if kwargs.get("create_only"):
        try:
            with output_path.open("x", encoding="utf-8") as target:
                target.write(text)
        except FileExistsError:
            return output_path  # Another process owns the chart/snapshot.
    else:
        from taikolab.exporters.publish_guard import atomic_write_bytes
        atomic_write_bytes(output_path,text.encode("utf-8"))
    from taikolab.exporters.chart_snapshot import write_workspace_snapshot
    write_workspace_snapshot(chart, output_path)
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
    return Path(opentaiko_songs_dir.strip()).expanduser()


def simulator_storage_parent(destination: Path) -> Path:
    """Keep recovery folders outside the simulator's Songs tree."""
    for parent in (destination, *destination.parents):
        if parent.name.casefold() == "songs":
            return parent.parent
    return destination.parent


def box_metadata(folder: Path) -> dict:
    enabled = folder.name.casefold() != "songs"
    path = folder / "box.def"
    title, subtitle = folder.name, []
    if enabled and path.is_file():
        content, _ = _decode_tja(path.read_bytes())
        fields = {k.strip().upper(): v.strip() for line in content.splitlines()
                  for k, sep, v in [line.partition(":")] if sep}
        title = fields.get("#TITLE", title)
        subtitle = [fields.get(f"#BOXEXPLANATION{i}", "") for i in range(1, 4)]
    return {"enabled": enabled, "title": title, "subtitle": "\n".join(subtitle).rstrip()}


def ensure_export_box(folder: Path, *, title=None, subtitle=None) -> None:
    """Never create or modify a box.def in Songs itself. Preserve existing metadata."""
    if folder.name.casefold() == "songs":
        return
    path = folder / "box.def"
    if path.is_symlink():
        raise ValueError("Refusing to overwrite a linked box.def.")
    if path.exists() and title is None and subtitle is None:
        return
    existing = path.exists()
    if existing:
        content, encoding = _decode_tja(path.read_bytes())
    else:
        content, encoding = "#TITLE:" + folder.name + "\n#GENRE:" + folder.name + "\n", "utf-8"
    if title is not None and (not isinstance(title, str) or not title.strip() or any(c in title for c in "\r\n\x00")):
        raise ValueError("Box title must be one nonempty line.")
    if subtitle is not None and (not isinstance(subtitle, str) or "\x00" in subtitle or len(subtitle.splitlines()) > 3):
        raise ValueError("Box subtitle may contain up to three lines.")
    updates = {}
    if title is not None:
        updates["#TITLE"] = title.strip()
        if not existing:
            updates["#GENRE"] = title.strip()
    if subtitle is not None:
        lines = subtitle.splitlines()
        updates.update({f"#BOXEXPLANATION{i+1}": lines[i].strip() if i < len(lines) else "" for i in range(3)})
    seen = set()
    output = []
    for line in content.splitlines():
        key = line.partition(":")[0].strip().upper()
        if key in updates:
            if key not in seen and updates[key]:
                output.append(key + ":" + updates[key])
            seen.add(key)
        else:
            output.append(line)
    output.extend(k + ":" + v for k, v in updates.items() if k not in seen and v)
    from taikolab.exporters.publish_guard import atomic_write_bytes
    try:
        raw = ("\n".join(output) + "\n").encode(encoding)
    except UnicodeEncodeError as exc:
        raise ValueError("Box text is incompatible with the existing file encoding.") from exc
    atomic_write_bytes(path, raw)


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


def game_tja_paths(songs_dir: str, song_id: str) -> list[Path]:
    """Find the actual chart in exact-ID generated or legacy folders, never by fuzzy title."""
    box = resolve_opentaiko_box_dir(songs_dir)
    if box is None:
        return []
    if not song_id or song_id in (".", "..") or "/" in song_id or "\\" in song_id:
        raise ValueError("Invalid export identifier.")
    songs = Path(songs_dir)
    paths = []
    for root in dict.fromkeys((box, songs)):
        folder = root / song_id
        if not folder.exists() and not folder.is_symlink():
            continue
        if folder.is_symlink() or not folder.is_dir() or folder.resolve().parent != root.resolve():
            raise ValueError("Linked or invalid game folder: " + str(folder))
        charts = sorted(p for p in folder.iterdir() if p.suffix.casefold() == ".tja")
        if len(charts) > 1 or any(p.is_symlink() or not p.is_file() for p in charts):
            raise ValueError("Multiple or invalid TJA files in " + str(folder))
        paths.extend(charts)
    if len(paths) > 1:
        raise ValueError("Multiple matching export folders. No files changed.")
    return paths


def export_target_tja(songs_dir: str, song_id: str, filename: str) -> Path | None:
    box = resolve_opentaiko_box_dir(songs_dir)
    if box is None:
        return None
    paths = game_tja_paths(songs_dir, song_id)
    return paths[0] if paths else box / song_id / filename


def capture_background(path: Path) -> dict:
    text, _ = _decode_tja(path.read_bytes())
    lines = text.splitlines()
    rows = [line for line in lines[:_header_end(lines)]
            if ":" in line and line.partition(":")[0].strip().upper() in _BACKGROUND_KEYS]
    return {"source_tja": str(path.absolute()), "rows": rows}


def inherited_background(song_dir: Path) -> dict | None:
    hint = song_dir / "background-inheritance.json"
    if not hint.is_file():
        return None
    import json
    value = json.loads(hint.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("source_tja"), str) or not isinstance(value.get("rows"), list):
        raise ValueError("Invalid saved background metadata.")
    return value


def _asset_path(parent: Path, value: str) -> Path:
    # TJA accepts forward slashes; Windows backslashes are also common.
    return (parent / value.replace("\\", "/")).resolve()


def rebased_background(snapshot: dict, target: Path) -> bytes:
    import os
    import ntpath
    parent = Path(snapshot["source_tja"]).parent
    rows = []
    for row in snapshot["rows"]:
        if not isinstance(row, str) or "\n" in row or "\r" in row:
            raise ValueError("Invalid background header.")
        key, sep, value = row.partition(":")
        if not sep or key.strip().upper() not in _BACKGROUND_KEYS:
            raise ValueError("Unexpected background header.")
        if key.strip().upper() in {"BGMOVIE", "BGVIDEO", "BGIMAGE"} and value.strip():
            raw = value.strip()
            if not ntpath.isabs(raw) and not Path(raw).is_absolute():
                resolved = _asset_path(parent, raw)
                try:
                    value = os.path.relpath(resolved, target.parent.resolve()).replace("\\", "/")
                except ValueError:  # Different Windows drives.
                    value = str(resolved).replace("\\", "/")
        rows.append(key + ":" + value)
    return ("\n".join(rows) + "\n").encode("utf-8")


def background_summary(path: Path | None = None, snapshot: dict | None = None) -> dict:
    try:
        info = capture_background(path) if path is not None else snapshot
        if not info:
            return {"status": "not_exported", "assets": []}
        parent = Path(info["source_tja"]).parent
        assets = []
        for row in info["rows"]:
            key, _, value = row.partition(":")
            if key.strip().upper() in {"BGMOVIE", "BGVIDEO", "BGIMAGE"} and value.strip():
                resolved = _asset_path(parent, value.strip())
                assets.append({"key": key.strip().upper(), "reference": value.strip(),
                               "resolved": str(resolved), "exists": resolved.is_file()})
        return {"status": "found" if assets else "none", "source_tja": info["source_tja"],
                "inherited": path is None, "assets": assets}
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return {"status": "error", "message": str(exc), "assets": []}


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

def _remove_legacy_generated_tails(text: str) -> tuple[str, int]:
    import re
    pattern = (
        r"(?m)^// TaikoLab (?:explicit post-chart fade|playback tail: full recording protection)[ \t]*\r?\n"
        r"#BARLINEOFF[ \t]*\r?\n"
        r"#BPMCHANGE 120(?:\.0+)?[ \t]*\r?\n"
        r"(?:(?:#MEASURE (?:4/4|1/4)|0,)[ \t]*\r?\n)+"
        r"(?=#END[ \t]*(?:\r?\n|$))"
    )
    return re.subn(pattern, "", text)


def _log_generated_chart_end(text: str, exported_audio_sec: float) -> None:
    """Read-only diagnostic for linear generated TJAs, no notes printed."""
    import re
    if "// TaikoLab startup preroll setting:" not in text:
        return
    header_bpm = None
    offset = 0.0
    course = "unknown"
    active = False
    clock = 0.0
    last_bar = None
    meter = (4, 4)
    for raw in text.splitlines():
        line = raw.split("//", 1)[0].strip()
        if not active:
            if line.startswith("BPM:"):
                header_bpm = float(line.split(":", 1)[1])
            elif line.startswith("OFFSET:"):
                offset = float(line.split(":", 1)[1])
            elif line.startswith("COURSE:"):
                course = line.split(":", 1)[1]
            elif line == "#START" and header_bpm:
                active = True
                bpm = header_bpm
                clock = -offset
                meter = (4, 4)
                last_bar = None
            continue
        if line.startswith("#BPMCHANGE "):
            bpm = float(line.split()[1])
        elif line.startswith("#MEASURE "):
            meter = tuple(map(int, line.split()[1].split("/")))
        elif line.startswith("#DELAY "):
            clock += float(line.split()[1])
        elif re.fullmatch(r"[0-9]+,", line):
            last_bar = clock
            clock += 240.0 * meter[0] / (meter[1] * bpm)
        elif line == "#END":
            print(f"[TaikoLab Ending] {course}: last barline={last_bar}s; #END={clock:.3f}s; WAV={exported_audio_sec:.3f}s; audio after #END={exported_audio_sec-clock:.3f}s")
            active = False
        elif line and not line.startswith(("#SCROLL ", "#GOGO", "#BARLINE")):
            print("[TaikoLab Ending] Endpoint diagnostic skipped: non-linear or unsupported TJA.")
            return


def export_to_opentaiko(
    tja_path: Path,
    audio_path: Path | None,
    opentaiko_songs_dir: str,
    folder_name: str | None = None,
    *,
    startup_preroll_sec: int = 2,
    protect_audio_tail: bool = False,
    duration_report: dict | None = None,
) -> Path | None:
    if startup_preroll_sec not in (0, 2):
        raise ValueError("Startup preroll must be 0 or 2 seconds.")
    box_root = resolve_opentaiko_box_dir(opentaiko_songs_dir)
    if box_root is None:
        return None
    if audio_path is not None and not audio_path.is_file():
        raise ValueError(f"Simulator export requires the source audio: {audio_path}")
    box_root.mkdir(parents=True, exist_ok=True)
    ensure_export_box(box_root)
    dest_tja = export_target_tja(opentaiko_songs_dir, folder_name or tja_path.stem, tja_path.name)
    assert dest_tja is not None
    dest_dir = dest_tja.parent
    dest_dir.mkdir(parents=True, exist_ok=True)
    previous = dest_tja.read_bytes() if dest_tja.is_file() else None
    incoming = tja_path.read_bytes()
    if previous is not None:
        incoming = merge_background_headers(incoming, previous)
    else:
        inherited = inherited_background(tja_path.parent)
        if inherited:
            incoming = merge_background_headers(incoming, rebased_background(inherited, dest_tja))
        elif audio_path is None:
            incoming = merge_background_headers(incoming, rebased_background(capture_background(tja_path), dest_tja))
    if dest_tja.is_symlink():
        raise ValueError("Refusing to replace a linked TJA.")
    if audio_path and audio_path.exists():
        # Stage both assets before publication, while preserving the name and
        # leaving workspace audio, chart offset and grid untouched.
        with tempfile.TemporaryDirectory(prefix=".taikolab-export-", dir=dest_dir) as tmp:
            stage = Path(tmp)
            staged_tja = stage / dest_tja.name
            staged_tja.write_bytes(incoming)
            dest_audio = dest_dir / _artist_title_audio_filename(staged_tja)
            if dest_audio.is_symlink():
                raise ValueError("Refusing to replace a linked simulator audio file.")
            staged_audio = stage / dest_audio.name
            _export_full_mix_as_wav(audio_path, staged_audio)
            _write_tja_wave_filename(staged_tja, dest_audio.name)
            if startup_preroll_sec:
                export_preroll(staged_tja, staged_audio, strict=True)
            else:
                print("[TaikoLab Audio] Startup preroll disabled for this workspace.")
            # Verify the real staged output before replacing anything in the simulator.
            from taikolab.exporters.audio_duration_guard import verify_export_duration
            export_seconds = verify_export_duration(audio_path, staged_audio, startup_preroll_sec)
            text, encoding = _decode_tja(staged_tja.read_bytes())
            cleaned, removed = _remove_legacy_generated_tails(text)
            if removed:
                staged_tja.write_bytes(cleaned.encode(encoding))
                print(f"[TaikoLab Ending] Removed {removed} previously generated empty playback tails.")
            try:
                _log_generated_chart_end(cleaned, export_seconds)
            except (ValueError, ZeroDivisionError, IndexError, TypeError):
                print("[TaikoLab Ending] Endpoint diagnostic unavailable; export unchanged.")
            if duration_report is not None:
                duration_report["exported_audio_sec"] = round(export_seconds,3)
                duration_report["preroll_sec"] = startup_preroll_sec
            if duration_report is not None:
                duration_report["tail_protection"] = "disabled; explicit chart endpoint retained"
            print("[TaikoLab Playback Tail] No automatic playback padding; exported chart endpoint retained.")
            # If the TJA cannot be committed, restore the previous WAV.
            rollback_dir = Path(tempfile.mkdtemp(prefix=".taikolab-export-rollback-",dir=dest_dir))
            old_audio = rollback_dir / dest_audio.name
            keep_rollback = False
            try:
                if dest_audio.exists():
                    shutil.copy2(dest_audio, old_audio)
                staged_audio.replace(dest_audio)
                try:
                    staged_tja.replace(dest_tja)
                except OSError as exc:
                    try:
                        if old_audio.exists():
                            old_audio.replace(dest_audio)
                        else:
                            dest_audio.unlink(missing_ok=True)
                    except OSError as rollback_exc:
                        keep_rollback = True
                        raise OSError(f"Simulator export rollback failed. Backup retained at {rollback_dir}: {rollback_exc}") from exc
                    raise
            finally:
                if not keep_rollback:
                    shutil.rmtree(rollback_dir,ignore_errors=True)
        # Keep earlier audio names: another asset may reference them. An
        # optional cleanup must never turn a completed export into a failure.
    else:
        from taikolab.exporters.publish_guard import atomic_write_bytes
        atomic_write_bytes(dest_tja,incoming)
    return dest_tja