"""TaikoLab Sprint A.2a: tracking mixer, alphabetical groups and background retention on overwrite."""
import datetime
from pathlib import Path
import shutil
import subprocess
import sys

CHANGES = {'src/taikolab/exporters/tja_writer.py': [('def _write_tja_wave_filename(tja_path: Path, wave_filename: str) -> None:',
                                           "# Background metadata is owned by the chart's destination (e.g. edited by "
                                           'TJAScener).\n'
                                           '_BACKGROUND_KEYS = frozenset({"BGMOVIE", "BGVIDEO", "BGIMAGE", '
                                           '"MOVIEOFFSET", "VIDEOOFFSET", "BGMOVIEOFFSET", "BGVIDEOOFFSET", '
                                           '"BGOFFSET"})\n'
                                           '\n'
                                           '\n'
                                           'def _decode_tja(raw: bytes) -> tuple[str, str]:\n'
                                           '    for encoding in ("utf-8-sig" if raw.startswith(b"\\xef\\xbb\\xbf") '
                                           'else "utf-8", "cp932"):\n'
                                           '        try:\n'
                                           '            return raw.decode(encoding), encoding\n'
                                           '        except UnicodeDecodeError:\n'
                                           '            continue\n'
                                           '    raise ValueError("Could not decode the existing TJA safely.")\n'
                                           '\n'
                                           '\n'
                                           'def _header_end(lines: list[str]) -> int:\n'
                                           '    for i, line in enumerate(lines):\n'
                                           '        if line.partition(":")[0].strip().upper() == "COURSE" or '
                                           'line.strip().upper().startswith("#START"):\n'
                                           '            return i\n'
                                           '    return len(lines)\n'
                                           '\n'
                                           '\n'
                                           'def merge_background_headers(new: bytes, existing: bytes) -> bytes:\n'
                                           '    """Preserve exact destination-global video/image references and '
                                           'offsets, including blank values."""\n'
                                           '    old_text, _ = _decode_tja(existing)\n'
                                           '    old_lines = old_text.splitlines()\n'
                                           '    def key(line: str) -> str:\n'
                                           '        return line.partition(":")[0].strip().upper() if ":" in line else '
                                           '""\n'
                                           '    inherited = [line for line in old_lines[:_header_end(old_lines)] if '
                                           'key(line) in _BACKGROUND_KEYS]\n'
                                           '    if not inherited:\n'
                                           '        return new\n'
                                           '    text, encoding = _decode_tja(new)\n'
                                           '    newline = "\\r\\n" if "\\r\\n" in text else "\\n"\n'
                                           '    lines = text.splitlines()\n'
                                           '    end = _header_end(lines)\n'
                                           '    inherited_keys = {key(line) for line in inherited}\n'
                                           '    # Destination values win over stale workspace/draft values of the same '
                                           'key.\n'
                                           '    header = [line for line in lines[:end] if key(line) not in '
                                           'inherited_keys]\n'
                                           '    merged = newline.join(header + inherited + lines[end:]) + (newline if '
                                           'text.endswith(("\\n", "\\r")) else "")\n'
                                           '    try:\n'
                                           '        return merged.encode(encoding)\n'
                                           '    except UnicodeEncodeError:\n'
                                           '        return merged.encode("utf-8-sig")\n'
                                           '\n'
                                           '\n'
                                           'def _write_tja_wave_filename(tja_path: Path, wave_filename: str) -> None:'),
                                          ('    lines = tja_path.read_text(encoding="utf-8-sig").splitlines()\n'
                                           '    wave_index = next(',
                                           '    text, encoding = _decode_tja(tja_path.read_bytes())\n'
                                           '    lines = text.splitlines()\n'
                                           '    wave_index = next('),
                                          ('    tja_path.write_text("\\n".join(lines) + "\\n", encoding="utf-8")',
                                           '    updated = "\\n".join(lines) + "\\n"\n'
                                           '    try:\n'
                                           '        tja_path.write_bytes(updated.encode(encoding))\n'
                                           '    except UnicodeEncodeError:\n'
                                           '        tja_path.write_bytes(updated.encode("utf-8-sig"))'),
                                          ('    for line in tja_path.read_text(encoding="utf-8-sig").splitlines():',
                                           '    text, _ = _decode_tja(tja_path.read_bytes())\n'
                                           '    lines = text.splitlines()\n'
                                           '    for line in lines[:_header_end(lines)]:'),
                                          ('    shutil.copy2(tja_path, dest_tja)\n'
                                           '    if audio_path and audio_path.exists():',
                                           '    previous = dest_tja.read_bytes() if dest_tja.is_file() else None\n'
                                           '    incoming = tja_path.read_bytes()\n'
                                           '    if previous is not None:\n'
                                           '        incoming = merge_background_headers(incoming, previous)\n'
                                           '    if dest_tja.is_symlink():\n'
                                           '        raise ValueError("Refusing to replace a linked TJA.")\n'
                                           '    dest_tja.write_bytes(incoming)\n'
                                           '    if audio_path and audio_path.exists():')],
 'src/taikolab/ui/tja_editor.py': [('from taikolab.exporters.tja_writer import render_course_tja',
                                    'from taikolab.exporters.tja_writer import merge_background_headers, '
                                    'render_course_tja'),
                                   ('        temporary_path.write_bytes(render_tja_edits(document, chart, '
                                    'overrides=overrides))',
                                    '        rendered = render_tja_edits(document, chart, overrides=overrides)\n'
                                    '        if document.path.is_file():\n'
                                    '            rendered = merge_background_headers(rendered, '
                                    'document.path.read_bytes())\n'
                                    '        temporary_path.write_bytes(rendered)')],
 'src/taikolab/ui/static/index.html': [('id="musicVol" min="0" max="1" step="0.05" value="0.55" /> <span '
                                        'id="lblMusicVol">55%',
                                        'id="musicVol" min="0" max="1" step="0.05" value="0.30" /> <span '
                                        'id="lblMusicVol">30%'),
                                       ('id="hitVol" min="0" max="5" step="0.05" value="1.35" /> <span '
                                        'id="lblHitVol">135%',
                                        'id="hitVol" min="0" max="5" step="0.05" value="2.00" /> <span '
                                        'id="lblHitVol">200%')],
 'src/taikolab/ui/static/app.js': [('document.getElementById("hitVol").value || "1.35"',
                                    'document.getElementById("hitVol").value || "2.00"'),
                                   ('document.getElementById("musicVol").value || "0.55"',
                                    'document.getElementById("musicVol").value || "0.30"'),
                                   ('// Volume sliders\ndocument.getElementById("musicVol")',
                                    '// Remember the tracking mixer independently of songs and drafts.\n'
                                    'function rememberMixerLevel(id, value) {\n'
                                    '  try { localStorage.setItem(`taikolab-mixer-${id}`, String(value)); } catch (_) '
                                    '{}\n'
                                    '}\n'
                                    'function restoreMixerLevels() {\n'
                                    '  for (const [id, label] of [["musicVol", "lblMusicVol"], ["hitVol", '
                                    '"lblHitVol"], ["referenceVol", "lblReferenceVol"]]) {\n'
                                    '    try {\n'
                                    '      const el = document.getElementById(id);\n'
                                    '      const stored = localStorage.getItem(`taikolab-mixer-${id}`);\n'
                                    '      if (stored !== null && Number.isFinite(Number(stored))) {\n'
                                    '        el.value = String(Math.max(Number(el.min), Math.min(Number(el.max), '
                                    'Number(stored))));\n'
                                    '      }\n'
                                    '      document.getElementById(label).textContent = `${Math.round(Number(el.value) '
                                    '* 100)}%`;\n'
                                    '    } catch (_) {}\n'
                                    '  }\n'
                                    '}\n'
                                    '// Volume sliders\n'
                                    'restoreMixerLevels();\n'
                                    'document.getElementById("musicVol")'),
                                   ('  document.getElementById("lblMusicVol").textContent = `${Math.round(v * 100)}%`;',
                                    '  rememberMixerLevel("musicVol", v);\n'
                                    '  document.getElementById("lblMusicVol").textContent = `${Math.round(v * '
                                    '100)}%`;'),
                                   ('  document.getElementById("lblHitVol").textContent = `${Math.round(v * 100)}%`;',
                                    '  rememberMixerLevel("hitVol", v);\n'
                                    '  document.getElementById("lblHitVol").textContent = `${Math.round(v * 100)}%`;'),
                                   ('  document.getElementById("lblReferenceVol").textContent = `${Math.round(value * '
                                    '100)}%`;',
                                    '  rememberMixerLevel("referenceVol", value);\n'
                                    '  document.getElementById("lblReferenceVol").textContent = `${Math.round(value * '
                                    '100)}%`;'),
                                   ('  const songs = songsJson.songs || [];\n'
                                    '  const tjaCharts = songsJson.tja_charts || [];\n'
                                    '  const projects = (projJson.projects || []).filter((p) => p.mode === "song");',
                                    '  const compare = (a, b) => String(a ?? "").localeCompare(String(b ?? ""), '
                                    'undefined, { sensitivity: "base", numeric: true });\n'
                                    '  const songs = [...(songsJson.songs || [])].sort((a, b) => compare(a.label || '
                                    'a.song_id, b.label || b.song_id) || compare(a.song_id, b.song_id));\n'
                                    '  const tjaCharts = [...(songsJson.tja_charts || [])].sort((a, b) => '
                                    'compare(`${a.song_id} / ${a.filename}`, `${b.song_id} / ${b.filename}`));\n'
                                    '  const projects = (projJson.projects || []).filter((p) => p.mode === '
                                    '"song").sort((a, b) => compare(a.project_name, b.project_name) || '
                                    'compare(a.project_id, b.project_id));')],
 'tests/test_sprint_a2_tracking.py': 'import tempfile\n'
                                     'import unittest\n'
                                     'import wave\n'
                                     'from pathlib import Path\n'
                                     '\n'
                                     'from taikolab.exporters.tja_writer import export_to_opentaiko, '
                                     'merge_background_headers\n'
                                     'from taikolab.ui.tja_editor import load_tja, save_tja_edits\n'
                                     '\n'
                                     '\n'
                                     'class TestTrackingDefaultsAndBackground(unittest.TestCase):\n'
                                     '    def test_background_and_scene_are_independent(self):\n'
                                     '        with tempfile.TemporaryDirectory() as tmp:\n'
                                     '            root = Path(tmp)\n'
                                     '            source = root / "chart-id.tja"\n'
                                     '            audio = root / "audio_clean.wav"\n'
                                     '            with wave.open(str(audio), "wb") as out:\n'
                                     '                out.setparams((1, 2, 8000, 0, "NONE", ""))\n'
                                     '                out.writeframes(bytes(16000))\n'
                                     '            source.write_text("TITLE:Song '
                                     'v2\\nSUBTITLE:--Band\\nBPM:120\\nWAVE:audio_clean.wav\\nSCENEPRESET:MARIO\\nCOURSE:Oni\\nLEVEL:4\\n#START\\n1000,\\n#END\\n", '
                                     'encoding="utf-8")\n'
                                     '            dest = export_to_opentaiko(source, audio, str(root / "Songs"), '
                                     '"chart-id")\n'
                                     '            text = dest.read_text(encoding="utf-8")\n'
                                     '            dest.write_text(text.replace("COURSE:Oni", '
                                     '"BGMOVIE:../../VideoLibrary/clip.mp4\\nMOVIEOFFSET:1.25\\nBGIMAGE:art.png\\nCOURSE:Oni"), '
                                     'encoding="utf-8")\n'
                                     '            source.write_text(source.read_text().replace("MARIO", "Clouds"), '
                                     'encoding="utf-8")\n'
                                     '            export_to_opentaiko(source, audio, str(root / "Songs"), "chart-id")\n'
                                     '            text = dest.read_text(encoding="utf-8")\n'
                                     '            for value in ("BGMOVIE:../../VideoLibrary/clip.mp4", '
                                     '"MOVIEOFFSET:1.25", "BGIMAGE:art.png", "SCENEPRESET:Clouds", "WAVE:Band_Song '
                                     'v2.wav"):\n'
                                     '                self.assertIn(value, text)\n'
                                     '            self.assertEqual(text.count("BGMOVIE:"), 1)\n'
                                     '            self.assertEqual(audio.read_bytes(), (dest.parent / "Band_Song '
                                     'v2.wav").read_bytes())\n'
                                     '            # External video edit after opening the chart must win at imported '
                                     'save.\n'
                                     '            document = load_tja(dest)\n'
                                     '            dest.write_text(text.replace("clip.mp4", "new.mp4"), '
                                     'encoding="utf-8")\n'
                                     '            save_tja_edits(document, document.chart)\n'
                                     '            self.assertIn("BGMOVIE:../../VideoLibrary/new.mp4", '
                                     'dest.read_text(encoding="utf-8"))\n'
                                     '\n'
                                     '    def test_shift_jis_background_preservation(self):\n'
                                     '        old = '
                                     '"TITLE:曲\\r\\nBGMOVIE:日本語.mp4\\r\\nMOVIEOFFSET:0.3\\r\\nCOURSE:Oni\\r\\n".encode("cp932")\n'
                                     '        new = '
                                     'b"TITLE:New\\nBGMOVIE:stale.mp4\\nCOURSE:Oni\\n#START\\n0,\\n#END\\n"\n'
                                     '        merged = merge_background_headers(new, old).decode("utf-8")\n'
                                     '        self.assertIn("BGMOVIE:日本語.mp4", merged)\n'
                                     '        self.assertNotIn("stale.mp4", merged)\n'
                                     '        self.assertIn("MOVIEOFFSET:0.3", merged)\n'
                                     '\n'
                                     '    def test_tracking_ui_contract(self):\n'
                                     '        static = Path(__file__).resolve().parents[1] / "src/taikolab/ui/static"\n'
                                     '        html = (static / "index.html").read_text(encoding="utf-8")\n'
                                     '        js = (static / "app.js").read_text(encoding="utf-8")\n'
                                     '        self.assertIn(\'id="lblMusicVol">30%\', html)\n'
                                     '        self.assertIn(\'id="lblHitVol">200%\', html)\n'
                                     "        self.assertIn('restoreMixerLevels();', js)\n"
                                     "        self.assertIn('localeCompare', js)\n"
                                     "        self.assertIn('Draft Projects (★ Unexported)', js)\n"}

def apply_changes():
    branch = subprocess.check_output(["git", "branch", "--show-current"], text=True).strip()
    if branch != "fix/unified-tail-trim":
        sys.exit(f"Current branch {branch!r}. Expected fix/unified-tail-trim. No changes made.")
    if not Path("src/taikolab/ui/static/editor-dialogs.js").is_file():
        sys.exit("Run and validate Sprint A first. No changes made.")
    pending = {}
    for name, edits in CHANGES.items():
        path = Path(name)
        if path.is_symlink() or not path.resolve().is_relative_to(Path.cwd().resolve()):
            sys.exit(f"Unexpected path: {path}")
        original = path.read_bytes() if path.exists() else None
        old = (original or b"").decode("utf-8-sig").replace("\r\n", "\n")
        if isinstance(edits, str):
            if original is not None and old != edits:
                sys.exit(f"Existing custom file: {name}. No changes made.")
            new = edits
        else:
            new = old
            for a,b in edits:
                if b in new:
                    continue
                if new.count(a) != 1:
                    sys.exit(f"Unexpected source in {name} near {a[:100]!r}. No changes made.")
                new = new.replace(a,b,1)
        if new == old:
            continue
        if path.suffix == ".py":
            compile(new, name, "exec")
        if original and b"\r\n" in original:
            new = new.replace("\n", "\r\n")
        encoding = "utf-8-sig" if original and original.startswith(b"\xef\xbb\xbf") else "utf-8"
        pending[path] = (original,new.encode(encoding))
    if not pending:
        print("Already applied.")
        return
    folder = Path(".taikolab_patch_backup") / datetime.datetime.now().strftime("sprint-a2-tracking-%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    for path,(original,data) in pending.items():
        if original is not None:
            (folder/path).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,folder/path)
    (folder/"added_files.txt").write_text("\n".join(str(p) for p,(o,_) in pending.items() if o is None),encoding="utf-8")
    print("Backup:", folder, flush=True)
    written = []
    try:
        for path,(original,data) in pending.items():
            if (path.read_bytes() if path.exists() else None) != original:
                sys.exit(f"Changed while patching: {path}")
            written.append(path)
            path.write_bytes(data)
        if shutil.which("node"):
            for script in ["app.js"]:
                subprocess.run(["node","--check","src/taikolab/ui/static/"+script],check=True)
    except BaseException:
        for path in written:
            if pending[path][0] is None:
                path.unlink(missing_ok=True)
            else:
                shutil.copy2(folder/path,path)
        raise
    print("Applied changes to",len(pending),"files.",flush=True)

if __name__ == "__main__":
    apply_changes()
    for args in [["tests/test_sprint_a2_tracking.py", "tests/test_sprint_a_customizer.py", "tests/test_artist_title_audio_export.py", "tests/test_tail_trim.py"], []]:
        if subprocess.call([sys.executable, "-m", "pytest", "-q", *args]):
            sys.exit("Tests failed. Changes retained for review. Do not merge.")
    subprocess.run(["git", "diff", "--check"], check=True)
    subprocess.run(["git", "status", "--short"], check=True)
    print("Tests passed. Restart TaikoLab to check tracking mixer and background retention.")
