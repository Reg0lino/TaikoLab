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


def resolve_sources(folder, analysis_audio="", *, root=None, legacy=None):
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
        verified = None
        if not external and root is not None and raw and not saved.get("decoded"):
            verified = verified_relink(raw, kind, search_roots(root, folder.parent, kind, legacy, original),
                                       folder.parent, original or original_name)
        if external:
            path, status, message = Path(original), "original", "Using original external source. Staged copy retained for the accepted chart."
        elif verified:
            path, status, message = verified, "original", "Original source recovered by exact file hash. Staged copy retained."
            original = str(verified.resolve())
        elif raw:
            path = raw
            if saved.get("decoded"):
                status, message = "decoded", "Workspace audio derived from decoded fallback; verify original recording."
            else:
                status, message = "fallback", "Original unavailable or unknown; using staged workspace copy. Find can search configured libraries."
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
            and (Path(selected[kind]).resolve() == Path(item["path"]).resolve()
                 or inside(selected[kind], folder))}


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
                    if entry.is_dir(follow_symlinks=False) and depth < 5:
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

# Machine-local, opt-in library roots. Never change last Browse directories.
def library_roots(root):
    return read_json(Path(root)/"configs"/"source_library_roots.json")

def save_library_roots(root,workspace,values):
    import tempfile
    data={}
    for key in ("music","scores"):
        value=values.get(key,"")
        if not isinstance(value,str):raise ValueError("Library path must be text.")
        p=Path(value.strip()).expanduser() if value.strip() else None
        if p is not None and (not p.is_dir() or inside(p,workspace)):
            raise ValueError(key+" library must be an existing external folder.")
        data[key]=str(p.resolve()) if p is not None else ""
    path=Path(root)/"configs"/"source_library_roots.json"
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,suffix=".tmp")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:json.dump(data,f,indent=2)
        os.replace(tmp,path)
    finally:Path(tmp).unlink(missing_ok=True)
    _ROOT_CACHE.clear()
    return data

def search_roots(root,workspace,kind,legacy=None,original=""):
    from .source_folders import remembered_folder
    data=library_roots(root)
    possible=[str(Path(original).parent) if original else "",
        remembered_folder(root,workspace,kind,legacy),
        data.get("music" if kind=="audio" else "scores","")]
    result=[]
    for item in possible:
        if item and item not in result and Path(item).is_dir() and not inside(item,workspace):result.append(item)
    return result

_ROOT_CACHE={}
def _indexed(root,workspace):
    import time
    key=str(Path(root).resolve())
    cached=_ROOT_CACHE.get(key)
    if cached and time.monotonic()-cached[0]<60:return cached[1]
    items=[];pending=[(Path(root),0)];count=0
    exts={e for values in EXTENSIONS.values() for e in values}
    while pending and count<12000:
        folder,depth=pending.pop(0)
        if inside(folder,workspace):continue
        try:
            with os.scandir(folder) as entries:
                for e in entries:
                    count+=1
                    if count>=12000:break
                    if e.is_symlink() or e.name.startswith("."):continue
                    if e.is_dir(follow_symlinks=False) and depth<5:pending.append((Path(e.path),depth+1))
                    elif e.is_file(follow_symlinks=False) and Path(e.name).suffix.lower() in exts:
                        items.append((Path(e.path),e.stat(follow_symlinks=False).st_size))
        except OSError:continue
    if len(_ROOT_CACHE)>=12:_ROOT_CACHE.clear()
    _ROOT_CACHE[key]=(time.monotonic(),items)
    return items

def _sha(path):
    import hashlib
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.digest()

def verified_relink(raw,kind,roots,workspace,original_name=""):
    # Only automatically relink a byte-identical copy. Metadata suggestions
    # remain in Find; a different recording/score requires explicit consent.
    if not raw:return None
    try:
        size=raw.stat().st_size
        candidates={}
        for root in roots:
            for p,n in _indexed(root,workspace):
                if p.suffix.lower() in EXTENSIONS[kind] and n==size:candidates[str(p)]=p
        paths=sorted(candidates.values(),key=lambda p:(p.name.casefold()!=Path(original_name).name.casefold(),str(p).casefold()))
        if not paths:return None
        digest=_sha(raw)
        for p in paths[:48]:
            try:
                if _sha(p)==digest:return p
            except OSError:continue
    except (OSError,ValueError):pass
    return None
