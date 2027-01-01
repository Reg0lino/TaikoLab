"""Studio-only relocation and copy-on-import. Never mutate the reference app."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import uuid

import yaml

def linked(path: Path) -> bool:
    return path.is_symlink() or bool(getattr(path.lstat(), "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))

def plain_tree(path: Path):
    if linked(path):
        raise ValueError(f"Linked directory is not safe to copy: {path}")
    for entry in path.iterdir():
        if linked(entry):
            raise ValueError(f"Linked workspace entry is not safe to copy: {entry}")
        if entry.is_dir():
            plain_tree(entry)
        elif not entry.is_file():
            raise ValueError(f"Unsupported workspace entry: {entry}")

def real_child(parent: Path, name: str) -> Path:
    if not name or name in (".", "..") or name.startswith("_") or "/" in name or "\\" in name or ":" in name:
        raise ValueError("Invalid workspace identifier.")
    candidate = parent / name
    if candidate.exists() and linked(candidate):
        raise ValueError("Linked workspace directory is not supported.")
    if candidate.resolve().parent != parent.resolve():
        raise ValueError("Workspace must be a direct child of its configured root.")
    return candidate

def legacy_workspace(root: Path) -> Path:
    old = root.parent
    data = yaml.safe_load((old / "configs/default_settings.yaml").read_text(encoding="utf-8")) or {}
    path = Path(data.get("workspace_dir", "workspace"))
    return (path if path.is_absolute() else old / path).resolve()

def list_reference_workspaces(root: Path):
    source = legacy_workspace(root)
    if source == (root / "workspace").resolve():
        raise ValueError("Reference workspace overlaps Studio workspace.")
    if not source.is_dir():
        return []
    items = []
    for folder in sorted(source.iterdir(), key=lambda p: p.name.casefold()):
        if folder.name.startswith(("_", ".")) or not folder.is_dir() or linked(folder):
            continue
        if not (folder / "analysis.json").is_file() or not (folder / f"{folder.name}.tja").is_file():
            continue
        title = folder.name
        try:
            meta = json.loads((folder / "overrides.json").read_text(encoding="utf-8-sig"))
            title = " — ".join(filter(None, (meta.get("artist"), meta.get("title")))) or title
        except (OSError, ValueError, TypeError):
            pass
        items.append({"song_id": folder.name, "label": title,
                      "copied": (root / "workspace" / folder.name).is_dir()})
    return items

def _relocate_analysis(source: Path, temp: Path, final: Path, legacy_root: Path):
    path = temp / "analysis.json"
    raw = path.read_bytes()
    analysis = json.loads(raw)
    before = json.dumps(analysis, sort_keys=True)
    def locate(value):
        p = Path(value)
        if p.is_absolute():
            return p.resolve()
        for candidate in (source / p, legacy_root / p):
            if candidate.is_file():
                return candidate.resolve()
        return (source / p).resolve()
    def stage(value, prefix):
        origin = locate(value)
        if not origin.is_file():
            return None
        if origin.is_relative_to(source.resolve()):
            relative = origin.relative_to(source.resolve())
            if (temp / relative).is_file():
                return relative
        relative = Path("_studio_media") / (prefix + "-" + origin.name)
        if not (temp / relative).exists():
            (temp / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin, temp / relative)
        return relative
    audio = stage(analysis["audio_path"], "mix")
    if audio is None:
        raise ValueError("Original workspace audio is missing; nothing copied.")
    # Alignment artifacts require the mix filename to be at the workspace root.
    if len(audio.parts) != 1:
        target = Path("studio-mix-" + audio.name)
        shutil.copy2(temp / audio, temp / target)
        audio = target
    analysis["audio_path"] = audio.as_posix()
    for key, value in (analysis.get("stems") or {}).items():
        if value:
            relative = stage(value, key)
            analysis["stems"][key] = str(final / relative) if relative is not None else None
    if before == json.dumps(analysis, sort_keys=True):
        return
    updated = json.dumps(analysis, ensure_ascii=False, indent=2).encode("utf-8")
    sidecar = temp / "alignment.json"
    if sidecar.is_file():
        artifact = json.loads(sidecar.read_bytes())
        if (artifact.get("alignment_id") == analysis.get("alignment_id")
                and artifact.get("analysis_sha256") == hashlib.sha256(raw).hexdigest()):
            # Only path fields changed. Retain all timing and media digests.
            artifact["analysis_sha256"] = hashlib.sha256(updated).hexdigest()
            sidecar.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    path.write_bytes(updated)

def copy_reference_workspace(root: Path, name: str):
    source = real_child(legacy_workspace(root), name)
    workspace = root / "workspace"
    if linked(workspace):
        raise ValueError("Studio workspace root may not be linked.")
    final = real_child(workspace, name)
    if final.exists():
        if not (final / "analysis.json").is_file() or not (final / f"{name}.tja").is_file():
            raise ValueError("An incomplete Studio workspace already exists. No files overwritten.")
        return {"song_id": name, "copied": False}
    if not (source / "analysis.json").is_file() or not (source / f"{name}.tja").is_file():
        raise ValueError("Choose an existing published reference workspace.")
    plain_tree(source)
    with tempfile.TemporaryDirectory(prefix="_studio-copy-", dir=workspace) as staging:
        temp = Path(staging) / name
        shutil.copytree(source, temp)
        _relocate_analysis(source, temp, final, root.parent)
        if final.exists():
            raise ValueError("Studio workspace was created while copying; no overwrite.")
        temp.rename(final)
    return {"song_id": name, "copied": True}

def isolated_tja(path: Path, root: Path):
    """Direct TJA imports work on a private copy, including adjacent audio."""
    from taikolab.ui.tja_editor import load_tja
    path = path.expanduser().resolve()
    if path.is_relative_to(root.resolve()):
        return path
    document = load_tja(path)
    base = root / "workspace" / "_studio_imports"
    base.mkdir(parents=True, exist_ok=True)
    dest = base / uuid.uuid4().hex
    dest.mkdir()
    try:
        target = dest / path.name
        shutil.copy2(path, target)
        for audio in set(document.candidate_audio_paths + ([document.audio_path] if document.audio_path else [])):
            shutil.copy2(audio, dest / audio.name)
        if document.audio_path and document.wave_line is not None:
            lines = list(document.lines)
            lines[document.wave_line] = "WAVE:" + document.audio_path.name
            target.write_bytes((document.newline.join(lines) + (document.newline if document.trailing_newline else "")).encode(document.encoding))
        return target
    except BaseException:
        shutil.rmtree(dest)
        raise
