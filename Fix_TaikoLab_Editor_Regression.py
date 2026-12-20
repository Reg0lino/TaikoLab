"""TaikoLab Editor Naming & Safety. Run from the repository root in the project venv."""
import datetime
from pathlib import Path
import shutil
import subprocess
import sys

CHANGES = {
 "src/taikolab/ui/server.py": [
  [
   "                raise HTTPException(422, \"Invalid simulator destination.\")\n            targets += [dest / tja_path.name, dest / export_audio_name(chart.subtitle or \"\", chart.title, song_id),\n                        dest / \"audio.wav\", dest / \"audio_clean.wav\"]\n        backup_files(confirm_files(targets, confirmation, note=f\"Export {chart.title} \u2014 {chart.subtitle or ''}. Backups will be kept.\"))\n    if not preview_only:\n        if persist_overrides and overrides is not None:\n            overrides_path.write_text(overrides.model_dump_json(indent=2), encoding=\"utf-8\")\n        write_tja_file(\n            chart,\n            tja_path,\n            outro_bars=overrides.outro_bars if overrides.trim_end_sec and not overrides.audio_fade_duration_sec else 0,\n            bpm_deadzone=cfg.settings.smooth_bpm_deadzone,\n            normalize_scroll=cfg.settings.normalize_scroll_on_bpm_change,\n            target_highway_speed=cfg.settings.target_highway_speed,\n",
   "                raise HTTPException(422, \"Invalid simulator destination.\")\n            targets += [dest / tja_path.name, dest / export_audio_name(chart.subtitle or \"\", chart.title, song_id),\n                        dest / \"audio.wav\", dest / \"audio_clean.wav\"]\n        backup_files(confirm_files(targets, confirmation, note=f\"Export {chart.title} \u2014 {chart.subtitle or ''}. Backups will be kept.\"))\n    # Only a first open can create a missing workspace TJA. Draft previews never publish.\n    first_open = preview_only and not persist_overrides and not tja_path.exists()\n    if not preview_only or first_open:\n        if persist_overrides and overrides is not None:\n            overrides_path.write_text(overrides.model_dump_json(indent=2), encoding=\"utf-8\")\n        write_tja_file(\n            chart,\n            tja_path,\n            create_only=first_open,\n            outro_bars=overrides.outro_bars if overrides.trim_end_sec and not overrides.audio_fade_duration_sec else 0,\n            bpm_deadzone=cfg.settings.smooth_bpm_deadzone,\n            normalize_scroll=cfg.settings.normalize_scroll_on_bpm_change,\n            target_highway_speed=cfg.settings.target_highway_speed,\n"
  ]
 ],
 "src/taikolab/ui/editor_files.py": [
  [
   "        raise HTTPException(422, \"Refusing a linked workspace.\")\n    if ws.exists() and not (ws / \"analysis.json\").is_file():\n        raise HTTPException(422, \"This folder is not an analyzed workspace song.\")\n    paths = [ws] if ws.is_dir() else []\n    if box:\n        game = box / key\n        if game.exists():\n            charts = list(game.glob(\"*.tja\"))\n            if (game.is_symlink() or game.resolve().parent != box.resolve()\n                    or charts != [game / f\"{key}.tja\"] or game.resolve() == ws.resolve()):\n                raise HTTPException(422, \"The game folder does not uniquely match this song. No files moved.\")\n            paths.append(game)\n    if not paths:\n        raise HTTPException(404, \"This workspace song and its AutoCharts export are already absent.\")\n",
   "        raise HTTPException(422, \"Refusing a linked workspace.\")\n    if ws.exists() and not (ws / \"analysis.json\").is_file():\n        raise HTTPException(422, \"This folder is not an analyzed workspace song.\")\n    paths = [ws] if ws.is_dir() else []\n    game = None\n    if box:\n        songs = Path(cfg.settings.opentaiko_songs_dir)\n        current = box / key\n        legacy = songs / key\n        candidates = [current] if current.exists() else []\n        # Only consider an older direct export while the matching workspace exists.\n        if ws.is_dir() and legacy != current and (legacy / f\"{key}.tja\").is_file():\n            candidates.append(legacy)\n        if len(candidates) > 1:\n            raise HTTPException(422, \"Both old and current game folders match. No files moved.\")\n        if candidates:\n            game = candidates[0]\n            charts = [p for p in game.iterdir() if p.suffix.lower() == \".tja\"] if game.is_dir() else []\n            match = game / f\"{key}.tja\"\n            if (game.is_symlink() or game.resolve().parent != game.parent.resolve()\n                    or charts != [match] or not match.is_file() or match.is_symlink()\n                    or game.resolve() == ws.resolve() or game.resolve() in ws.resolve().parents\n                    or ws.resolve() in game.resolve().parents):\n                raise HTTPException(422, \"The game folder does not uniquely match this song. No files moved.\")\n            paths.append(game)\n    if not paths:\n        raise HTTPException(404, \"This workspace song and its AutoCharts export are already absent.\")\n"
  ],
  [
   "    if linked and ws.exists():\n        raise HTTPException(422, \"These drafts need this workspace. Save separate copies or remove the drafts first: \" + \", \".join(linked))\n    confirm_files(paths, token, \"Move these exact chart folders to backup?\",\n                  \"All files inside these folders will move. Other songs and drafts stay in place.\")\n    return {\"deleted\": key, \"backup\": archive(paths, ws.parent / \"_backups\")}\n",
   "    if linked and ws.exists():\n        raise HTTPException(422, \"These drafts need this workspace. Save separate copies or remove the drafts first: \" + \", \".join(linked))\n    confirm_files(paths, token, \"Move these exact chart folders to backup?\",\n                  \"All files inside these folders will move. Other songs and drafts stay in place.\")\n    stamp = uuid.uuid4().hex\n    destinations = {}\n    if ws in paths:\n        destinations[ws] = ws.parent / \"_backups\" / f\"{key}_deleted_{stamp}\"\n    if game is not None:\n        destinations[game] = songs.parent / \"_TaikoLabBackups\" / key / f\"deleted_{stamp}\"\n    moved = []\n    try:\n        for src, dst in destinations.items():\n            dst.parent.mkdir(parents=True, exist_ok=True)\n            shutil.move(str(src), str(dst))\n            moved.append((src, dst))\n    except OSError as exc:\n        for src, dst in reversed(moved):\n            if not src.exists():\n                shutil.move(str(dst), str(src))\n        raise HTTPException(500, f\"Could not archive chart: {exc}\") from exc\n    return {\"deleted\": key, \"backup\": str(next(iter(destinations.values()))),\n            \"workspace_backup\": str(destinations[ws]) if ws in destinations else None,\n            \"simulator_removed\": str(game) if game else None,\n            \"simulator_backup\": str(destinations[game]) if game else None}\n"
  ]
 ],
 "src/taikolab/exporters/tja_writer.py": [
  [
   "        normalize_scroll=normalize_scroll,\n        target_highway_speed=target_highway_speed,\n        outro_bars=kwargs.get(\"outro_bars\", 0),\n    )\n    output_path.write_text(text, encoding=\"utf-8\")\n    return output_path\n\n\nAUTOCONTAINER_FOLDER = \"00 _TaikoLab AutoCharts\"\n",
   "        normalize_scroll=normalize_scroll,\n        target_highway_speed=target_highway_speed,\n        outro_bars=kwargs.get(\"outro_bars\", 0),\n    )\n    if kwargs.get(\"create_only\"):\n        try:\n            with output_path.open(\"x\", encoding=\"utf-8\") as target:\n                target.write(text)\n        except FileExistsError:\n            pass  # Another process created the chart during rendering.\n    else:\n        output_path.write_text(text, encoding=\"utf-8\")\n    return output_path\n\n\nAUTOCONTAINER_FOLDER = \"00 _TaikoLab AutoCharts\"\n"
  ]
 ],
 "tests/test_sprint1b_fixes.py": [
  [
   "    base_cfg.settings.opentaiko_songs_dir = str(sim)\n    monkeypatch.setattr(\"taikolab.ui.server.load_config\", lambda *_a, **_kw: base_cfg.model_copy(deep=True))\n\n    client = TestClient(create_app())\n    res = client.delete(\"/api/songs/bad-song\")\n    assert res.status_code == 200\n    assert not (ws / \"bad-song\").exists()\n    assert not (sim / \"bad-song\").exists()\n    assert list((ws / \"_backups\").glob(\"bad-song_deleted_*\"))\n",
   "    base_cfg.settings.opentaiko_songs_dir = str(sim)\n    monkeypatch.setattr(\"taikolab.ui.server.load_config\", lambda *_a, **_kw: base_cfg.model_copy(deep=True))\n\n    client = TestClient(create_app())\n    review = client.delete(\"/api/songs/bad-song\")\n    assert review.status_code == 409\n    details = review.json()[\"detail\"]\n    assert set(details[\"paths\"]) == {str(ws / \"bad-song\"), str(sim / \"bad-song\")}\n    assert (ws / \"bad-song\" / \"analysis.json\").is_file()\n    assert (sim / \"bad-song\" / \"bad-song.tja\").is_file()\n    res = client.delete(\"/api/songs/bad-song\", params={\"confirmation\": details[\"token\"]})\n    assert res.status_code == 200\n    assert not (ws / \"bad-song\").exists()\n    assert not (sim / \"bad-song\").exists()\n    assert list((ws / \"_backups\").glob(\"bad-song_deleted_*\"))\n"
  ]
 ],
 "tests/test_editor_naming_safety.py": [
  [
   "        self.assertEqual(res.status_code, 404)\n        self.assertTrue(self.folder.exists())\n        self.assertEqual(self.client.delete(\"/api/songs/saved_projects\").status_code, 422)\n        self.assertEqual(len(self.client.get(\"/api/projects\").json()[\"projects\"]), 1)\n",
   "        self.assertEqual(res.status_code, 404)\n        self.assertTrue(self.folder.exists())\n        self.assertEqual(self.client.delete(\"/api/songs/saved_projects\").status_code, 422)\n        self.assertEqual(len(self.client.get(\"/api/projects\").json()[\"projects\"]), 1)\n\n    def test_first_open_creates_once_and_draft_preview_does_not(self):\n        url = \"/api/songs/\" + self.key\n        target = self.folder / (self.key + \".tja\")\n        r = self.client.post(url + \"/arrange?preview_only=true\", json=self.ov.model_dump())\n        self.assertEqual(r.status_code, 200)\n        self.assertFalse(target.exists())\n        self.assertEqual(self.client.get(url).status_code, 200)\n        self.assertIn(\"TITLE:\" + self.title, target.read_text(encoding=\"utf-8\"))\n        target.write_bytes(b\"custom edits\")\n        self.assertEqual(self.client.get(url).status_code, 200)\n        self.assertEqual(target.read_bytes(), b\"custom edits\")\n\n    def test_two_matching_simulator_folders_stop_deletion(self):\n        for root in [self.box, self.box.parent]:\n            folder = root / self.key\n            folder.mkdir(parents=True)\n            (folder / (self.key + \".tja\")).touch()\n        self.assertEqual(self.client.delete(\"/api/songs/\" + self.key).status_code, 422)\n        for folder in [self.folder, self.box / self.key, self.box.parent / self.key]:\n            self.assertTrue(folder.exists())\n"
  ]
 ]
}

def apply_changes():
    branch = subprocess.check_output(["git", "branch", "--show-current"], text=True).strip()
    if branch != "fix/unified-tail-trim":
        sys.exit(f"Current branch {branch!r}. Expected fix/unified-tail-trim. No changes made.")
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
    folder = Path(".taikolab_patch_backup") / datetime.datetime.now().strftime("editor-regression-%Y%m%d-%H%M%S-%f")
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
    for args in [["tests/test_editor_naming_safety.py","tests/test_sprint1b_fixes.py::test_delete_song_endpoint_archives_workspace_and_simulator","tests/test_ui_and_overrides.py::test_wizard_overrides_populate_default_sections_and_apply_chart_controls"],[]]:
        if subprocess.call([sys.executable,"-m","pytest","-q",*args]):
            sys.exit("Tests failed. Changes retained for review. Do not merge.")
    subprocess.run(["git","diff","--check"],check=True)
    subprocess.run(["git","status","--short"],check=True)
    print("Tests passed. Restart TaikoLab for the UI check.")
