"""Read-only archive discovery, validated recovery into a new workspace."""
from __future__ import annotations
from datetime import datetime
from hashlib import sha256
from pathlib import Path, PureWindowsPath
import json
import os
import re
import shutil
import uuid


def _link(path):
    return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())


def _json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _inside(path, root):
    return path.resolve().is_relative_to(root.resolve())


def _roots(cfg):
    workspace=cfg.song_dir("_recovery").parent.resolve()
    yield "workspace", workspace/"_backups"
    if cfg.settings.opentaiko_songs_dir:
        game=Path(cfg.settings.opentaiko_songs_dir)
        if not game.is_absolute():
            game=cfg.root_dir/game
        from taikolab.exporters.tja_writer import simulator_storage_parent
        yield "simulator", simulator_storage_parent(game)/"_TaikoLabBackups"


def _entries(cfg):
    # Limit traversal to known archive roots; never scan the user's music library.
    for kind,root in _roots(cfg):
        if not root.is_dir() or _link(root):
            continue
        pending=[(root,0)]
        while pending:
            folder,depth=pending.pop()
            if _link(folder) or not _inside(folder,root):
                continue
            try:
                children=list(folder.iterdir())
            except OSError:
                continue
            charts=sorted(p for p in children if p.suffix.lower()==".tja" and p.is_file() and not _link(p))
            has_analysis=(folder/"analysis.json").is_file()
            if folder!=root and (charts or has_analysis):
                for chart in charts or [None]:
                    rel=folder.relative_to(root).as_posix()
                    key=sha256(f"{kind}:{rel}:{chart.name if chart else ''}".encode()).hexdigest()
                    label=chart.stem if chart else folder.name
                    yield {"id":key,"kind":kind,"folder":folder,"chart":chart,
                           "archive":rel,"label":label,"potential_full":kind=="workspace" and has_analysis and (folder/"overrides.json").is_file()}
                # A song archive is a leaf; don't catalog its internal audio/backup folders.
                continue
            if depth<4:
                pending.extend((p,depth+1) for p in children if p.is_dir() and not _link(p))


def catalog(cfg):
    rows=[{k:v for k,v in item.items() if k not in ("folder","chart")}
          | {"filename":item["chart"].name if item["chart"] else "",
             "path":str(item["folder"]),
             "date":datetime.fromtimestamp(item["folder"].stat().st_mtime).isoformat(timespec="seconds"),
             "has_chart":item["chart"] is not None}
          for item in _entries(cfg)]
    return sorted(rows,key=lambda r:(r["date"],r["archive"]),reverse=True)


def _find(cfg,key):
    if not re.fullmatch(r"[a-f0-9]{64}",key):
        raise ValueError("Invalid archive selection.")
    item=next((i for i in _entries(cfg) if i["id"]==key),None)
    if item is None:
        raise ValueError("Archive no longer exists. Refresh the list.")
    return item


def _local_asset(folder,value,old_id=""):
    """Resolve only assets actually present in this archive, never a live path."""
    if not value:
        return None
    path=PureWindowsPath(str(value))
    parts=path.parts
    if path.is_absolute() or path.drive or path.root:
        indexes=[i for i,p in enumerate(parts) if p.casefold()==old_id.casefold()] if old_id else []
        if not indexes:
            return None
        parts=parts[indexes[-1]+1:]
    if not parts or any(p in ("..",".") or ":" in p for p in parts):
        return None
    rel=Path(*parts)
    candidate=folder/rel
    if not candidate.is_file() or not _inside(candidate,folder):
        return None
    if any(_link(folder.joinpath(*parts[:i])) for i in range(1,len(parts)+1)):
        return None
    return rel


def _fingerprint(item):
    folder=item["folder"]
    # Include audio, MIDI, GP, XML, stems and all other local assets, not just
    # TJA metadata. A changed source invalidates the inspection token.
    data=[]
    for root,dirs,files in os.walk(folder,followlinks=False):
        root=Path(root)
        dirs[:]=sorted(d for d in dirs if not _link(root/d))
        for name in sorted(files):
            p=root/name
            if _link(p) or not p.is_file():continue
            st=p.stat()
            data.append((p.relative_to(folder).as_posix(),st.st_size,st.st_mtime_ns))
    return sha256(repr(sorted(data)).encode()).hexdigest()

def _inspect(cfg,item,validate):
    from taikolab.schemas import SongAnalysis, SongOverrides
    from taikolab.config import load_config, apply_chart_controls_to_config
    from taikolab.ui.tja_editor import load_tja
    from taikolab.exporters.chart_snapshot import load_published_chart
    folder=item["folder"]; path=item["chart"]
    info={"id":item["id"],"token":_fingerprint(item),"archive":item["archive"],"path":str(folder),
          "full":False,"tja_only":False,"warnings":[],"courses":[]}
    warnings=info["warnings"]
    if path is None:
        warnings.append("No published TJA found. This archive cannot be restored as a playable workspace yet.")
        return info,None
    try:
        doc=load_tja(path)
        validate(doc.chart)
    except (OSError,ValueError,UnicodeError) as exc:
        warnings.append(f"TJA could not be validated: {exc}")
        return info,None
    wave=doc.chart.wave_filename
    wave_rel=_local_asset(folder,wave)
    # Refuse references escaping the copied archive. Missing local audio is explicitly disclosed.
    if wave:
        w=PureWindowsPath(wave)
        if w.drive or w.root or ".." in w.parts:
            warnings.append("TJA WAVE refers outside its archive; automatic recovery is disabled.")
            return info,None
    info.update(tja_only=True,title=doc.chart.title,artist=doc.chart.subtitle,bpm=doc.chart.base_bpm,
                wave=wave,has_audio=wave_rel is not None,
                courses=[{"difficulty":c.difficulty,"bars":len(c.measures),
                          "hits":sum(n in (1,2,3,4) for m in c.measures for n in m.notes)}
                         for c in doc.chart.courses])
    if not wave_rel:
        warnings.append("TJA audio is missing in this archive. A chart-only recovery will require Attach Audio.")
    if not item["potential_full"]:
        warnings.append("No matching workspace analysis/settings pair. Chart-only recovery cannot use Auto Builder or MIDI rebuilds.")
        return info,None
    try:
        for name in ("analysis.json","overrides.json","chart_snapshot.json","build_manifest.json"):
            if _link(folder/name):
                raise ValueError(f"Linked metadata is not safe to recover: {name}")
        analysis=SongAnalysis.model_validate(_json(folder/"analysis.json"))
        overrides=SongOverrides.model_validate(_json(folder/"overrides.json"))
        if analysis.song_id!=overrides.song_id:
            raise ValueError("Analysis and overrides belong to different songs.")
        if len(list(folder.glob("*.tja")))>1 and path.stem!=analysis.song_id:
            raise ValueError("Several TJAs exist and the selected chart does not match the workspace ID.")
        audio_rel=_local_asset(folder,analysis.audio_path,analysis.song_id)
        if audio_rel is None:
            raise ValueError("The exact analysis audio is missing from this archive.")
        if not wave_rel:
            warnings.append("Original analysis audio is available. The published WAVE is missing; inspect and re-export before playing in the simulator.")
        settings=load_config(overrides.preset)
        apply_chart_controls_to_config(settings,overrides)
        chart,source=load_published_chart(path,analysis,settings,overrides)
        validate(chart)
        if source=="legacy_tja_grid":
            warnings.append("Legacy TJA grid differs from cached source; chart can be opened, but review timing before rebuilding.")
        info.update(full=True,chart_source=source,analysis_audio=audio_rel.as_posix(),
                    has_midi=any((folder/n).is_file() for n in ("input.mid","input.midi")),
                    has_gp=any((folder/f"input{e}").is_file() for e in (".gp",".gpx",".gp5",".gp4",".gp3")),
                    has_musicxml=any((folder/f"input{e}").is_file() for e in (".musicxml",".xml",".mxl")))
        return info,(analysis,overrides,audio_rel)
    except (OSError,ValueError,TypeError,KeyError) as exc:
        warnings.append("Full recovery unavailable: "+str(exc))
        return info,None


def inspect_archive(cfg,key,validate):
    return _inspect(cfg,_find(cfg,key),validate)[0]


def _assert_tree(folder):
    for root,dirs,files in os.walk(folder,followlinks=False):
        for name in dirs+files:
            p=Path(root)/name
            if _link(p) or not _inside(p,folder) or (not p.is_dir() and not p.is_file()):
                raise ValueError(f"Archive contains a linked or unsupported file: {name}")


def _new_id(cfg,original):
    stem=re.sub(r"[^a-z0-9._-]+","-",original.lower()).strip("._-")[:100] or "song"
    base=f"{stem}-recovered"
    for i in range(1,10000):
        key=f"{base}-v{i}"
        dest=cfg.song_dir(key)
        game=Path(cfg.settings.opentaiko_songs_dir) if cfg.settings.opentaiko_songs_dir else None
        if game and not game.is_absolute():game=cfg.root_dir/game
        from taikolab.exporters.tja_writer import resolve_opentaiko_box_dir
        box=resolve_opentaiko_box_dir(str(game)) if game else None
        if not dest.exists() and (not game or not (game/key).exists()) and (not box or not (box/key).exists()):
            return key
    raise ValueError("Could not allocate a unique recovery workspace.")


def restore(cfg,key,token,mode,validate):
    if mode not in ("full","tja_only"):
        raise ValueError("Choose full workspace or TJA-only recovery.")
    item=_find(cfg,key)
    info,objects=_inspect(cfg,item,validate)
    if token!=info["token"]:
        raise ValueError("Archive changed after inspection. Refresh and inspect again.")
    if not info[mode]:
        raise ValueError("Selected recovery mode is unavailable: "+"; ".join(info["warnings"]))
    folder=item["folder"]; path=item["chart"]
    _assert_tree(folder)
    original=objects[0].song_id if mode=="full" else path.stem
    new_id=_new_id(cfg,original)
    dest=cfg.song_dir(new_id)
    dest.parent.mkdir(parents=True,exist_ok=True)
    staging=dest.parent/("_recovering-"+uuid.uuid4().hex)
    # Never publish partially-copied data. Archive and simulator export stay untouched.
    try:
        shutil.copytree(folder,staging)
        for other in staging.glob("*.tja"):
            if other.name!=path.name:other.unlink()
        (staging/path.name).rename(staging/f"{new_id}.tja")
        warnings=list(info["warnings"])
        if mode=="full":
            analysis,overrides,audio_rel=objects
            old_id=analysis.song_id
            stems={}
            for name in ("drums","vocals","bass","instruments"):
                value=getattr(analysis.stems,name)
                rel=_local_asset(folder,value,old_id)
                stems[name]=str((dest/rel).resolve()) if rel else None
                if value and not rel:warnings.append(f"{name} stem unavailable in archive; reference cleared.")
            analysis=analysis.model_copy(update={"song_id":new_id,"audio_path":audio_rel.as_posix(),
                        "stems":analysis.stems.model_copy(update=stems)})
            overrides=overrides.model_copy(update={"song_id":new_id})
            _write_json(staging/"analysis.json",analysis.model_dump(mode="json"))
            _write_json(staging/"overrides.json",overrides.model_dump(mode="json"))
            manifest_path=staging/"build_manifest.json"
            try:
                manifest=_json(manifest_path) if manifest_path.is_file() else {}
                if not isinstance(manifest,dict):manifest={}
            except (ValueError,OSError):manifest={}
            for kind,choices in {
                "audio":[f"audio{e}" for e in (".flac",".mp3",".wav",".ogg")]+[audio_rel.as_posix()],
                "midi":["input.mid","input.midi"],
                "gp":[f"input{e}" for e in (".gp",".gpx",".gp5",".gp4",".gp3")],
                "musicxml":[f"input{e}" for e in (".musicxml",".xml",".mxl")],
            }.items():
                rel=next((r for n in choices if (r:=_local_asset(folder,n))),None)
                manifest[kind+"_source_path"]=str((dest/rel).resolve()) if rel else ""
                manifest[kind+"_source_name"]=rel.name if rel else ""
            manifest.update(song_id=new_id,status="complete")
            _write_json(manifest_path,manifest)
        else:
            # Keep the copied TJA and audio as-is; never synthesize fake analysis.
            for name in ("analysis.json","overrides.json","chart_snapshot.json","build_manifest.json"):
                (staging/name).unlink(missing_ok=True)
        _write_json(staging/"recovery_provenance.json",{"original_song_id":original,"archive":str(folder),
            "recovered_at":datetime.now().isoformat(timespec="seconds"),"mode":mode,"warnings":warnings})
        if _fingerprint(item)!=token:
            raise ValueError("Archive changed during copying; restoration cancelled.")
        if dest.exists():
            raise ValueError("Destination appeared during restoration; no existing workspace was overwritten.")
        staging.rename(dest)
        return {"song_id":new_id,"filename":f"{new_id}.tja","mode":mode,"path":str(dest),"warnings":warnings}
    finally:
        if staging.exists():
            shutil.rmtree(staging,ignore_errors=True)
