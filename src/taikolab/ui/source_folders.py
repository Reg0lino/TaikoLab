"""Browse-only directory history, isolated from rebuild and profile settings."""
from pathlib import Path
import json
import os
import tempfile
from threading import RLock
from .source_recovery import EXTENSIONS, inside, read_json

_LOCK = RLock()


def _location(root):
    return Path(root) / "configs" / "source_browse_folders.json"


def _external(value, workspace):
    try:
        if not value:
            return ""
        path = Path(value).expanduser().resolve()
        return str(path) if path.is_dir() and not inside(path, workspace) else ""
    except (TypeError, OSError, ValueError, RuntimeError):
        return ""


def remembered_folder(root, workspace, kind, legacy=None):
    if kind not in EXTENSIONS:
        return ""
    with _LOCK:
        data = read_json(_location(root))
    # An unavailable dedicated directory must never be replaced by stale legacy data.
    value = data.get(kind) if kind in data else (legacy or {}).get(f"last_{kind}_directory")
    return _external(value, workspace)


def initial_folder(root, workspace, kind, legacy=None, client=""):
    return (remembered_folder(root, workspace, kind, legacy)
            or _external(client, workspace)
            or _external(Path.home() / "Documents", workspace)
            or _external(Path.home(), workspace)
            or str(Path(workspace).resolve().parent))


def remember_folder(root, workspace, kind, filename):
    if kind not in EXTENSIONS or not filename:
        return ""
    directory = _external(Path(filename).parent, workspace)
    if not directory:
        return ""
    with _LOCK:
        location = _location(root)
        location.parent.mkdir(parents=True, exist_ok=True)
        data = read_json(location)
        data[kind] = directory
        fd, temp = tempfile.mkstemp(prefix="source_browse_", suffix=".tmp", dir=location.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(data, file, indent=2)
            os.replace(temp, location)
        finally:
            Path(temp).unlink(missing_ok=True)
    return directory
