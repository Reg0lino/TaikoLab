"""Run from TaikoLab root with the project's Python interpreter."""
from pathlib import Path
import datetime
import subprocess
import sys
import shutil

changes = {
  "src/taikolab/ui/server.py": [
    [
      "        return source_path\n    try:",
      "        return source_path\n    # A shared chart endpoint alone must leave the recording intact.\n    if fade_duration_sec is None:\n        return source_path\n    try:"
    ],
    [
      "    if overrides.trim_end_sec is not None and audio_file.is_file():",
      "    if audio_file.is_file() and (\n        overrides.trim_end_sec is not None or (chart.wave_filename or \"\").startswith(\".taikolab-edit-\")\n    ):"
    ]
  ],
  "src/taikolab/ui/static/app.js": [
    [
      "  return referenceTimes.slice(1, -1).filter((timeSec) =>\n    courses.every((course) => {\n      const times = getBaseBarlinesForCourse(course);\n      return times.some(\n        (candidate, idx) =>\n          idx > 0 && idx < course.measures.length && Math.abs(candidate - timeSec) <= 0.025\n      );\n    })\n  );\n}",
      "  const cutoffs = referenceTimes.slice(1, -1).filter((timeSec) =>\n    courses.every((course) => {\n      const times = getBaseBarlinesForCourse(course);\n      return times.some(\n        (candidate, idx) =>\n          idx > 0 && idx < course.measures.length && Math.abs(candidate - timeSec) <= 0.025\n      );\n    })\n  );\n  // An existing trim can change its fade without dropping one more measure.\n  const current = Number(state.data?.overrides?.trim_end_sec);\n  if (current > 0 && courses.every((course) =>\n    Math.abs(getBaseBarlinesForCourse(course).at(-1) - current) <= 0.025\n  ) && !cutoffs.some((t) => t.toFixed(3) === current.toFixed(3))) {\n    cutoffs.push(current);\n  }\n  return cutoffs;\n}"
    ],
    [
      "    option.textContent = `${barLabel} \\u00b7 remove ${info.removedMeasures} measures`;\n    select.appendChild(option);",
      "    option.textContent = info.removedMeasures === 0 ? `Current end at ${fmtTime(cutoffSec)}` : `${barLabel} \\u00b7 remove ${info.removedMeasures} measures`;\n    select.appendChild(option);"
    ],
    [
      "        \"Original section data is retained; Undo restores the previous chart and audio.\";",
      "        (fadeCheck?.checked ? \"Audio fades to silence at the chart end.\" : \"Full audio continues past the chart end.\");"
    ],
    [
      "        \"Choose a shared barline to trim every difficulty. Original section data is retained, and Undo restores the chart and audio.\";",
      "        \"Trim all difficulties together. Leave fade off to keep the full recording.\";"
    ],
    [
      "  updateUndoButtons();\n\n  finishLocalNoteEdit();",
      "  refreshEditorAudio();\n  updateUndoButtons();\n\n  finishLocalNoteEdit();"
    ],
    [
      "  if (overrides.trim_end_sec != null) {\n    params.set(\"trim_end_sec\", String(overrides.trim_end_sec));\n    params.set(\"global_offset_ms\", String(overrides.global_offset_ms || 0));\n    if (overrides.audio_fade_duration_sec != null) {\n      params.set(\"fade_duration_sec\", String(overrides.audio_fade_duration_sec));\n    }\n  }",
      "  if (overrides.trim_end_sec != null && overrides.audio_fade_duration_sec != null) {\n    params.set(\"trim_end_sec\", String(overrides.trim_end_sec));\n    params.set(\"global_offset_ms\", String(overrides.global_offset_ms || 0));\n    params.set(\"fade_duration_sec\", String(overrides.audio_fade_duration_sec));\n  }"
    ],
    [
      "  const cutoffSec = Number(document.getElementById(\"trimCutoffSelect\").value);",
      "  const selectedEnd = document.getElementById(\"trimCutoffSelect\").value;\n  const cutoffSec = getSharedTailTrimCutoffs().find((t) => t.toFixed(3) === selectedEnd);"
    ],
    [
      "    ? `\\nFade the final ${fadeDurationSec} seconds of audio to silence.`\n    : \"\\nKeep the audio volume unchanged.\";",
      "    ? `\\nShorten the audio and fade to silence over the last ${fadeDurationSec} seconds.`\n    : \"\\nKeep the full recording playing beyond the chart end.\";"
    ],
    [
      "    `Trim every difficulty after ${confirmLabel} and remove ${info.removedMeasures} measures across ${info.courseCount} courses?` +",
      "    (info.removedMeasures === 0 ? \"Update audio at the current chart end?\" :\n`Trim every difficulty after ${confirmLabel} and remove ${info.removedMeasures} measures across ${info.courseCount} courses?`) +"
    ]
  ],
  "tests/test_tail_trim.py": [
    [
      "def test_generated_rebuild_snaps_trim_and_audio_to_the_same_shared_barline(tmp_path: Path, monkeypatch):",
      "@pytest.mark.parametrize(\"fade, expected_duration\", [(None, 8.0), (0.5, 2.0)])\ndef test_generated_rebuild_snaps_trim_and_audio_to_the_same_shared_barline(tmp_path: Path, monkeypatch, fade, expected_duration):"
    ],
    [
      "    overrides = SongOverrides(song_id=song_id, trim_end_sec=4.0)",
      "    overrides = SongOverrides(song_id=song_id, trim_end_sec=4.0, audio_fade_duration_sec=fade)"
    ],
    [
      "    assert sf.info(trimmed_audio).duration == pytest.approx(2.0, abs=0.002)",
      "    assert sf.info(trimmed_audio).duration == pytest.approx(expected_duration, abs=0.002)\n    assert (trimmed_audio == source_audio) == (fade is None)\n    assert sf.info(source_audio).duration == 8.0\n    if fade is not None:\n        snapshot = TaikoChart.model_validate(payload.chart)\n        overrides.audio_fade_duration_sec = None\n        restored = _build_chart_payload(song_id, overrides=overrides, chart_snapshot=snapshot)\n        assert restored.chart[\"wave_filename\"] == source_audio.name\n        assert [len(c[\"measures\"]) for c in restored.chart[\"courses\"]] == [1, 1]"
    ],
    [
      "def test_imported_tja_api_trims_every_active_course_on_export(tmp_path: Path, monkeypatch):",
      "@pytest.mark.parametrize(\"with_audio\", [False, True])\ndef test_imported_tja_api_trims_every_active_course_on_export(tmp_path: Path, monkeypatch, with_audio):"
    ],
    [
      "    source = tmp_path / \"api-trim.tja\"",
      "    source = tmp_path / \"api-trim.tja\"\n    if with_audio:\n        sf.write(tmp_path / \"missing.wav\", np.ones(8000, dtype=np.float32) * 0.25, 1000)"
    ],
    [
      "    assert saved.json()[\"overrides\"][\"sections\"][0][\"end_sec\"] == 4.0",
      "    assert saved.json()[\"overrides\"][\"sections\"][0][\"end_sec\"] == 4.0\n    if with_audio:\n        assert \"WAVE:missing.wav\" in source.read_text(encoding=\"utf-8\").splitlines()\n        assert sf.info(tmp_path / \"missing.wav\").duration == 8.0"
    ]
  ],
  "src/taikolab/ui/static/index.html": [
    [
      "Fade audio to silence",
      "Shorten audio and fade to silence"
    ],
    [
      "Choose a barline to trim all difficulties together. Undo restores the previous chart and audio.",
      "Leave fade off to keep the full recording after the chart ends."
    ],
    [
      "app.js?v=render-cache-20261214",
      "app.js?v=chart-only-trim-1"
    ]
  ]
}

def main():
    branch = subprocess.check_output(["git","branch","--show-current"], text=True).strip()
    if branch != "fix/unified-tail-trim":
        sys.exit("Expected fix/unified-tail-trim. No files changed.")
    pending = {}
    for name, edits in changes.items():
        path = Path(name)
        original = path.read_bytes()
        newline = "\r\n" if b"\r\n" in original else "\n"
        content = original.decode("utf-8").replace("\r\n", "\n")
        before = content
        for old, new in edits:
            if new in content:
                continue
            if content.count(old) != 1:
                sys.exit(f"Unexpected code in {path} near {old[:64]!r}. No files changed.")
            content = content.replace(old, new, 1)
        if before != content:
            updated = content.replace("\n", newline).encode()
            if path.suffix == ".py":
                compile(updated, name, "exec")
            pending[path] = updated
    if pending:
        backup = Path(".taikolab_patch_backup") / datetime.datetime.now().strftime("chart-only-%Y%m%d-%H%M%S-%f")
        for path in pending:
            (backup / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup / path)
        print("Backups saved in", backup, flush=True)
        try:
            for path, data in pending.items():
                path.write_bytes(data)
            if shutil.which("node"):
                subprocess.run(["node","--check","src/taikolab/ui/static/app.js"],check=True)
        except BaseException:
            for path in pending:
                shutil.copy2(backup / path, path)
            raise
    else:
        print("Already applied.")
    for args in [["tests/test_tail_trim.py"], []]:
        code = subprocess.call([sys.executable, "-m", "pytest", "-q", *args])
        if code:
            sys.exit("Tests failed. Patch left in place for review. Do not merge.")
    subprocess.run(["git","diff","--check"],check=True)
    subprocess.run(["git","status","--short"],check=True)

if __name__ == "__main__":
    main()

