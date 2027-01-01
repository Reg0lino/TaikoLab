"""Exact storage identities, backups and conflict checks for the chart editor."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import uuid

from fastapi import HTTPException
from taikolab.exporters.tja_writer import game_tja_paths


def storage_id(value):
    if (not value or value in {".", "..", "saved_projects", "_backups"}
            or value.startswith((".", "_")) or value.endswith((" ", "."))
            or re.search(r'[\\/:*?"<>|\x00-\x1f]', value)
            or value.casefold() in {"saved_projects", "00 _taikolab autocharts"}
            or Path(value).is_reserved()):
        raise HTTPException(422, "Invalid workspace identifier.")
    return value


def display_name(value):
    if not value or not value.strip() or any(c in value for c in "\r\n\x00"):
        raise HTTPException(422, "Enter a single-line song title.")
    return value.strip()


def confirm_files(paths, token, action="Overwrite existing files?", note=""):
    existing = list(dict.fromkeys(p for p in paths if p.exists()))
    if not existing:
        return []
    records = [(str(p.absolute()), p.stat().st_mtime_ns, p.stat().st_size) for p in existing]
    current = hashlib.sha256(json.dumps([action, note, records]).encode()).hexdigest()
    if current != token:
        raise HTTPException(409, detail={"action": action, "paths": [r[0] for r in records],
                                         "token": current, "note": note})
    return existing


def backup_files(paths):
    for path in paths:
        if not path.is_file():
            raise HTTPException(422, f"Expected a file at {path}")
        index = 0
        while True:
            suffix = ".bak" if not index else f".bak.{index:03d}"
            dest = path.with_name(path.name + suffix)
            try:
                with dest.open("xb") as out, path.open("rb") as src:
                    shutil.copyfileobj(src, out)
                break
            except FileExistsError:
                index += 1


def archive(paths, root):
    folder = root / uuid.uuid4().hex
    folder.mkdir(parents=True, exist_ok=False)
    moved = []
    try:
        for i, source in enumerate(paths):
            target = folder / str(i) / source.name
            target.parent.mkdir()
            shutil.move(str(source), str(target))
            moved.append((source, target))
    except OSError:
        for source, target in reversed(moved):
            if not source.exists():
                shutil.move(str(target), str(source))
        raise
    return str(folder)


def delete_live(cfg, song_id, box, projects, token, scope="both"):
    key = storage_id(song_id)
    ws = cfg.song_dir(key)
    if ws.is_symlink() or ws.resolve().parent != ws.parent.resolve():
        raise HTTPException(422, "Refusing a linked workspace.")
    if ws.exists() and not (ws / "analysis.json").is_file():
        raise HTTPException(422, "This folder is not an analyzed workspace song.")
    if scope not in {"both", "game", "workspace", "all"}:
        raise HTTPException(422, "Select a valid backup destination.")
    paths = [ws] if ws.is_dir() and scope != "game" else []
    game = None
    if box and scope != "workspace":
        songs = Path(cfg.settings.opentaiko_songs_dir)
        try:
            charts = game_tja_paths(str(songs), key)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if charts:
            game = charts[0].parent
            if (game.resolve() == ws.resolve() or game.resolve() in ws.resolve().parents
                    or ws.resolve() in game.resolve().parents):
                raise HTTPException(422, "The game folder overlaps the workspace.")
            paths.append(game)
    linked = []
    for path in projects.glob("*.taikolab.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError):
            continue
        if isinstance(data, dict) and str(data.get("song_id")).casefold() == key.casefold():
            linked.append(path.name)
    draft_paths = []
    if scope == "all":
        for name in linked:
            project_path = projects / name
            companion = projects / (name.removesuffix(".taikolab.json") + ".draft.tja")
            for path in (project_path, companion):
                if path.is_symlink():
                    raise HTTPException(422, "Refusing a linked draft.")
                if path.is_file():
                    draft_paths.append(path)
        paths.extend(draft_paths)
    elif linked and ws in paths:
        raise HTTPException(422, "These drafts need this workspace. Select Archive entire project or remove the drafts first: " + ", ".join(linked))
    if not paths:
        raise HTTPException(404, "No matching chart was found at the selected location.")
    confirm_files(paths, token, f"Move selected files to backup ({scope})?",
                  "The listed items will move. Other songs, external media and unrelated drafts stay in place.")
    stamp = uuid.uuid4().hex
    destinations = {}
    if ws in paths:
        destinations[ws] = ws.parent / "_backups" / f"{key}_deleted_{stamp}"
    if game is not None:
        destinations[game] = songs.parent / "_TaikoLabBackups" / key / f"deleted_{stamp}"
    for path in draft_paths:
        destinations[path] = ws.parent / "_backups" / f"{key}_drafts_{stamp}" / path.name
    moved = []
    try:
        for src, dst in destinations.items():
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dst)
            moved.append((src, dst))
    except OSError as exc:
        recovery_errors = []
        for src, dst in reversed(moved):
            try:
                if not src.exists():
                    dst.rename(src)
            except OSError as rollback_exc:
                recovery_errors.append(f"{dst} -> {src}: {rollback_exc}")
        message = f"Could not archive chart: {exc}"
        if recovery_errors:
            message += "; restore manually: " + "; ".join(recovery_errors)
        raise HTTPException(500, message) from exc
    return {"deleted": key, "backup": str(next(iter(destinations.values()))),
            "workspace_backup": str(destinations[ws]) if ws in destinations else None,
            "simulator_removed": str(game) if game else None,
            "simulator_backup": str(destinations[game]) if game else None,
            "draft_backups": [str(destinations[p]) for p in draft_paths]}
