"""Run from TaikoLab root with the project's Python interpreter."""
from pathlib import Path
import datetime
import subprocess
import sys
import shutil

changes = {
  "src/taikolab/schemas.py": [
    [
      "    trim_end_sec: float | None = Field(default=None, gt=0.0)",
      "    trim_end_sec: float | None = Field(default=None, gt=0.0)\n    outro_bars: int = Field(default=0, ge=0, le=8)"
    ]
  ],
  "src/taikolab/ui/static/index.html": [
    [
      "chart-only-trim-1",
      "outro-bars-2"
    ],
    [
      "            <label class=\"inline-check tail-trim-fade\">",
      "            <label id=\"outroWrap\">Chart only &middot; keep full audio\n              <select id=\"outroBars\" title=\"Extra empty measures give the game more time before results. No new hits.\">\n                <option value=\"0\">No extra bars</option>\n                <option value=\"2\">2 empty bars</option>\n                <option value=\"4\">4 empty bars</option>\n                <option value=\"8\">8 empty bars</option>\n              </select>\n            </label>\n            <label class=\"inline-check tail-trim-fade\">"
    ],
    [
      "Trim Tail&hellip;",
      "Apply Tail&hellip;"
    ],
    [
      "Leave fade off to keep the full recording after the chart ends.",
      "Leave fade off for the full recording. Extra empty bars delay the game ending."
    ]
  ],
  "src/taikolab/ui/static/app.js": [
    [
      "    fadeWrap?.classList.toggle(\"hidden\", !fadeCheck.checked);",
      "    fadeWrap?.classList.toggle(\"hidden\", !fadeCheck.checked);\n    document.getElementById(\"outroWrap\").classList.toggle(\"hidden\", fadeCheck.checked);\n    document.getElementById(\"outroBars\").value = String(state.data?.overrides?.outro_bars ?? 0);"
    ],
    [
      "\"Full audio continues past the chart end.\"",
      "`Full audio. Extra empty bars in TJA: ${state.data.overrides.outro_bars || 0}.`"
    ],
    [
      "  document.getElementById(\"trimFadeDurationWrap\").classList.toggle(\"hidden\", !event.target.checked);",
      "  document.getElementById(\"trimFadeDurationWrap\").classList.toggle(\"hidden\", !event.target.checked);\n  document.getElementById(\"outroWrap\").classList.toggle(\"hidden\", event.target.checked);"
    ],
    [
      "  const fadeText = fadeDurationSec",
      "  const outroBars = fadeDurationSec ? 0 : Number(document.getElementById(\"outroBars\").value);\n  const fadeText = fadeDurationSec"
    ],
    [
      "\"\\nKeep the full recording playing beyond the chart end.\"",
      "`\\nKeep the full recording. Add ${outroBars} empty bars in the TJA. No extra hits.`"
    ],
    [
      "  state.data.overrides.trim_end_sec = cutoffSec;",
      "  state.data.overrides.trim_end_sec = cutoffSec;\n  state.data.overrides.outro_bars = outroBars;"
    ],
    [
      "  delete state.data.overrides.trim_end_sec;",
      "  delete state.data.overrides.trim_end_sec;\n  state.data.overrides.outro_bars = 0;"
    ]
  ],
  "src/taikolab/ui/server.py": [
    [
      "        tja_path,\n        bpm_deadzone=",
      "        tja_path,\n        outro_bars=overrides.outro_bars if overrides.trim_end_sec and not overrides.audio_fade_duration_sec else 0,\n        bpm_deadzone="
    ],
    [
      "                        draft_path,\n                        bpm_deadzone=",
      "                        draft_path,\n                        outro_bars=saved.overrides.outro_bars if saved.overrides.trim_end_sec and not saved.overrides.audio_fade_duration_sec else 0,\n                        bpm_deadzone="
    ]
  ],
  "src/taikolab/exporters/tja_writer.py": [
    [
      "        body.append(\"\")",
      "        bars = kwargs.get(\"outro_bars\", 0)\n        if bars and body[-1].strip() == \"#END\":\n            body[-1:-1] = [\"#BARLINEOFF\", *([\"0,\"] * bars)]\n        body.append(\"\")"
    ],
    [
      "        target_highway_speed=target_highway_speed,\n    )\n    output_path.write_text",
      "        target_highway_speed=target_highway_speed,\n        outro_bars=kwargs.get(\"outro_bars\", 0),\n    )\n    output_path.write_text"
    ]
  ],
  "src/taikolab/ui/tja_editor.py": [
    [
      "    text = document.newline.join(out_lines)",
      "    if overrides and overrides.trim_end_sec and overrides.outro_bars and not overrides.audio_fade_duration_sec:\n        for idx in range(len(out_lines) - 1, -1, -1):\n            if out_lines[idx].strip().upper() == \"#END\":\n                out_lines[idx:idx] = [\"#BARLINEOFF\", *([\"0,\"] * overrides.outro_bars)]\n    text = document.newline.join(out_lines)"
    ]
  ],
  "tests/test_tail_trim.py": [
    [
      "        assert [len(c[\"measures\"]) for c in restored.chart[\"courses\"]] == [1, 1]",
      "        assert [len(c[\"measures\"]) for c in restored.chart[\"courses\"]] == [1, 1]\n\n        # Overwrite a real simulator export, including its normalized WAVE filename.\n        cfg.settings.opentaiko_songs_dir = str(tmp_path / \"Songs\")\n        overrides.audio_fade_duration_sec = 0.5\n        faded = _build_chart_payload(song_id, overrides=overrides, export_sim=True, chart_snapshot=snapshot)\n        path = Path(faded.exported_path)\n        def exported_wave():\n            header = next(row for row in path.read_text(encoding=\"utf-8\").splitlines() if row.startswith(\"WAVE:\"))\n            return path.parent / header.partition(\":\")[2].strip()\n\n        assert sf.info(exported_wave()).duration == pytest.approx(2.0, abs=0.002)\n        overrides.audio_fade_duration_sec = None\n        overrides.outro_bars = 4\n        full = _build_chart_payload(song_id, overrides=overrides, export_sim=True, chart_snapshot=snapshot)\n        assert Path(full.exported_path) == path\n        assert exported_wave().read_bytes() == source_audio.read_bytes()\n        assert path.read_text(encoding=\"utf-8\").count(\"#BARLINEOFF\\n\" + \"0,\\n\" * 4 + \"#END\") == 2\n        assert [len(c[\"measures\"]) for c in full.chart[\"courses\"]] == [1, 1]\n        overrides.outro_bars = 0\n        _build_chart_payload(song_id, overrides=overrides, export_sim=True, chart_snapshot=snapshot)\n        assert \"#BARLINEOFF\\n0,\\n0,\\n0,\\n0,\\n#END\" not in path.read_text(encoding=\"utf-8\")"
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
        backup = Path(".taikolab_patch_backup") / datetime.datetime.now().strftime("outro-%Y%m%d-%H%M%S-%f")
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


def inspect_export(target):
    import json
    import soundfile as sf
    from taikolab.config import load_config
    from taikolab.exporters.tja_writer import resolve_opentaiko_box_dir
    cfg = load_config()
    if target:
        path = Path(target)
    else:
        root = resolve_opentaiko_box_dir(cfg.settings.opentaiko_songs_dir)
        if root is None or not root.is_dir():
            sys.exit("Pass a TJA path after --check.")
        path = max(root.glob("*/*.tja"), key=lambda p: p.stat().st_mtime, default=None)
        if path is None:
            sys.exit("No auto exports found. Pass a TJA path after --check.")
    print("Checking", path)
    data = path.read_bytes()
    try:
        rows = data.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        rows = data.decode("cp932").splitlines()
    name = next((l.partition(":")[2].strip() for l in rows if l.strip().upper().startswith("WAVE:")), "")
    wave = path.parent / name
    if not name or not wave.is_file():
        sys.exit("Missing audio reference: " + str(wave))
    print("Game WAVE", wave)
    info = sf.info(wave)
    print("Game audio seconds", round(info.duration, 3))
    print("Courses with hidden ending bars", len(__import__("re").findall(r"(?m)^#BARLINEOFF\n(?:0,\n)+#END", "\n".join(rows))))
    folder = cfg.song_dir(path.stem)
    analysis = folder / "analysis.json"
    if analysis.exists():
        source = folder / json.loads(analysis.read_text(encoding="utf-8-sig"))["audio_path"]
        if source.is_file():
            original = sf.info(source)
            print("Workspace audio seconds", round(original.duration, 3))
            print("Duration difference (game minus workspace)", round(info.duration-original.duration, 3))
            if source.suffix.lower()==".wav":
                import filecmp
                print("Identical WAV bytes", filecmp.cmp(wave, source, shallow=False))
        overrides = folder / "overrides.json"
        if overrides.exists():
            state = json.loads(overrides.read_text(encoding="utf-8-sig"))
            print("Workspace settings", {k:state.get(k) for k in ("trim_end_sec","audio_fade_duration_sec","outro_bars")})
    else:
        print("No matching workspace analysis. Verify the recording manually.")

if __name__ == "__main__":
    if sys.argv[1:2] == ["--check"]:
        inspect_export(sys.argv[2] if len(sys.argv)>2 else None)
    else:
        main()

