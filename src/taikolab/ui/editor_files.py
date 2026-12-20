"""Exact storage identities, backups and conflict checks for the chart editor."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import uuid

from fastapi import HTTPException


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
    if scope not in {"both", "game", "workspace"}:
        raise HTTPException(422, "Select a valid backup destination.")
    paths = [ws] if ws.is_dir() and scope != "game" else []
    game = None
    if box and scope != "workspace":
        songs = Path(cfg.settings.opentaiko_songs_dir)
        current = box / key
        legacy = songs / key
        candidates = [current] if current.exists() else []
        # Only consider an older direct export while the matching workspace exists.
        if ws.is_dir() and legacy != current and (legacy / f"{key}.tja").is_file():
            candidates.append(legacy)
        if len(candidates) > 1:
            raise HTTPException(422, "Both old and current game folders match. No files moved.")
        if candidates:
            game = candidates[0]
            charts = [p for p in game.iterdir() if p.suffix.lower() == ".tja"] if game.is_dir() else []
            match = game / f"{key}.tja"
            if (game.is_symlink() or game.resolve().parent != game.parent.resolve()
                    or charts != [match] or not match.is_file() or match.is_symlink()
                    or game.resolve() == ws.resolve() or game.resolve() in ws.resolve().parents
                    or ws.resolve() in game.resolve().parents):
                raise HTTPException(422, "The game folder does not uniquely match this song. No files moved.")
            paths.append(game)
    if not paths:
        raise HTTPException(404, "No matching chart was found at the selected location.")
    linked = []
    for path in projects.glob("*.taikolab.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError):
            continue
        if isinstance(data, dict) and str(data.get("song_id")).casefold() == key.casefold():
            linked.append(path.name)
    if linked and ws in paths:
        raise HTTPException(422, "These drafts need this workspace. Save separate copies or remove the drafts first: " + ", ".join(linked))
    confirm_files(paths, token, f"Move selected folders to backup ({scope})?",
                  "All files inside these folders will move. Other songs and drafts stay in place.")
    stamp = uuid.uuid4().hex
    destinations = {}
    if ws in paths:
        destinations[ws] = ws.parent / "_backups" / f"{key}_deleted_{stamp}"
    if game is not None:
        destinations[game] = songs.parent / "_TaikoLabBackups" / key / f"deleted_{stamp}"
    moved = []
    try:
        for src, dst in destinations.items():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            moved.append((src, dst))
    except OSError as exc:
        for src, dst in reversed(moved):
            if not src.exists():
                shutil.move(str(dst), str(src))
        raise HTTPException(500, f"Could not archive chart: {exc}") from exc
    return {"deleted": key, "backup": str(next(iter(destinations.values()))),
            "workspace_backup": str(destinations[ws]) if ws in destinations else None,
            "simulator_removed": str(game) if game else None,
            "simulator_backup": str(destinations[game]) if game else None}
