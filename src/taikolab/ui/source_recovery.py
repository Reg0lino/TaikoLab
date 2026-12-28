"""Local input recovery. Never changes a chart, grid or source file."""
from pathlib import Path
import json
import os
import re
import unicodedata
from difflib import SequenceMatcher

EXTENSIONS = {
    "audio": (".flac", ".mp3", ".wav", ".ogg"),
    "midi": (".mid", ".midi"),
    "gp": (".gp", ".gpx", ".gp5", ".gp4", ".gp3"),
    "musicxml": (".musicxml", ".xml", ".mxl"),
}
LABELS = {"audio": "Audio", "midi": "MIDI", "gp": "Guitar Pro", "musicxml": "MusicXML"}


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def inside(path, folder):
    try:
        return Path(path).resolve().is_relative_to(Path(folder).resolve())
    except (OSError, ValueError, RuntimeError):
        return False


def valid(path, kind):
    try:
        return bool(path) and Path(path).suffix.lower() in EXTENSIONS[kind] and Path(path).is_file()
    except (OSError, ValueError, TypeError):
        return False


def resolve_sources(folder, analysis_audio=""):
    folder = Path(folder)
    manifest = read_json(folder / "build_manifest.json")
    provenance = read_json(folder / "source_provenance.json")
    details = {}
    for kind, extensions in EXTENSIONS.items():
        saved = provenance.get(kind, {})
        if not isinstance(saved, dict):
            saved = {}
        original = str(saved.get("original") or manifest.get(kind + "_source_path") or "")
        original_name = str(manifest.get(kind + "_source_name") or "")
        preferred_ext = Path(original or original_name).suffix.lower()
        order = sorted(extensions, key=lambda e: e != preferred_ext)
        prefix = "audio" if kind == "audio" else "input"
        staged = [folder / (prefix + ext) for ext in order]
        raw = next((p for p in staged if valid(p, kind)), None)
        expected = kind == "audio" or bool(original or original_name or raw)
        external = valid(original, kind) and not inside(original, folder.parent)
        if raw and saved.get("decoded") and external:
            path, status, message = Path(original), "original", "Original recovered; replacing decoded workspace fallback for the next full build."
        elif raw:
            path = raw
            if saved.get("decoded"):
                status, message = "decoded", "Workspace audio derived from decoded fallback; original recording should be verified."
            elif external:
                status, message = "staged", "Using exact staged workspace copy."
            else:
                status, message = "fallback", "Original unavailable or unknown; using staged workspace copy."
        elif external:
            path, status, message = Path(original), "original", "Using original source file."
        elif kind == "audio" and (folder / "audio_clean.wav").is_file():
            path, status, message = folder / "audio_clean.wav", "decoded", "Original unavailable; using workspace audio_clean.wav (decoded fallback)."
        elif kind == "audio" and analysis_audio and valid(folder / Path(analysis_audio).name, kind):
            path, status, message = folder / Path(analysis_audio).name, "decoded", "Using analysis-referenced workspace audio fallback; verify recording."
        else:
            path = None
            status = "missing" if expected else "optional"
            message = "Source missing. Browse or Find to relink." if expected else ""
        details[kind] = {"path": str(path.resolve()) if path else "", "status": status,
                         "original": original, "expected": expected, "message": message}
    return details


def carry_provenance(folder, selected):
    """Preserve external provenance only for the same source choice."""
    details = resolve_sources(folder, read_json(Path(folder) / "analysis.json").get("audio_path", ""))
    return {kind: {"original": item["original"], "decoded": item["status"] == "decoded"}
            for kind, item in details.items()
            if selected.get(kind) and item["path"]
            and Path(selected[kind]).resolve() == Path(item["path"]).resolve()}


def normalize(value):
    value = unicodedata.normalize("NFKD", str(value or "")).casefold()
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r"\s*--?auto[\s-]*v?\d+(?:[.\-]\d+)*$", "", value)
    return " ".join(re.findall(r"[^\W_]+", value))


def similarity(a, b):
    if not a or not b:
        return 0.0
    aa, bb = set(a.split()), set(b.split())
    return max(SequenceMatcher(None, a, b).ratio(), len(aa & bb) / max(len(aa), len(bb)))


def metadata(path):
    try:
        import mutagen
        file = mutagen.File(path, easy=True)
        if file is not None:
            return (str((file.get("artist") or [""])[0]), str((file.get("title") or [""])[0]),
                    float(getattr(file.info, "length", 0) or 0))
    except Exception:
        pass
    return "", "", 0.0


VERSIONS = {"live", "acoustic", "remix", "demo", "remaster", "remastered", "instrumental", "karaoke", "cover", "radio", "edit"}


def find_candidates(kind, roots, artist, title, duration=0, workspace=None):
    """Bounded local search; filename first, then tags on a limited shortlist."""
    target = normalize(f"{artist} {title}")
    song = normalize(title)
    if not song:
        return {"results": [], "scanned": 0, "limited": False}
    seen, paths, count = set(), [], 0
    limited = False
    pending = [(Path(root), 0) for root in roots if root]
    while pending and count < 4000:
        folder, depth = pending.pop(0)
        try:
            folder = folder.resolve()
            if folder in seen or (workspace and inside(folder, workspace)):
                continue
            seen.add(folder)
            with os.scandir(folder) as entries:
                for entry in entries:
                    count += 1
                    if count >= 4000:
                        limited = True
                        break
                    if entry.name.startswith((".", "_")) or entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False) and depth < 2:
                        pending.append((Path(entry.path), depth + 1))
                    elif entry.is_file(follow_symlinks=False) and Path(entry.name).suffix.lower() in EXTENSIONS[kind]:
                        name = normalize(Path(entry.name).stem)
                        score = max(similarity(target, name), 0.85 * similarity(song, name))
                        paths.append((score, Path(entry.path), name))
        except (OSError, ValueError, RuntimeError):
            continue
    paths.sort(key=lambda item: (-item[0], str(item[1]).casefold()))
    results = []
    for score, path, name in paths[:400 if kind == "audio" else 60]:
        a, t, seconds = metadata(path) if kind == "audio" else ("", "", 0)
        if t:
            tag_score = max(similarity(target, normalize(f"{a} {t}")), 0.88 * similarity(song, normalize(t)))
            score = max(score, tag_score)
            if a and artist and similarity(normalize(a), normalize(artist)) < 0.5:
                score -= 0.20
        version_difference = bool((set(normalize(f"{name} {t}").split()) & VERSIONS) - (set(target.split()) & VERSIONS))
        difference = round(seconds - duration, 1) if seconds and duration else None
        if version_difference:
            score -= 0.18
        if difference is not None and abs(difference) > max(5, duration * 0.03):
            score -= min(0.30, abs(difference) / max(1, duration))
        if score >= 0.47:
            results.append({"path": str(path), "artist": a, "title": t, "duration": round(seconds, 1),
                            "difference": difference, "version_warning": version_difference,
                            "score": round(max(0, score), 3)})
    results.sort(key=lambda item: (-item["score"], item["path"].casefold()))
    return {"results": results[:12], "scanned": count, "limited": limited or len(paths) > (400 if kind == "audio" else 60)}
