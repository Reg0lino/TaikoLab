"""One-time migration: audio_clean.wav -> the current TaikoLab export filename.

Dry run by default. Scope is the configured TaikoLab AutoCharts export box,
not the workspace, drafts, original recordings or the whole game library.
Close TaikoLab, YataiDON and other TJA utilities before --apply.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import sys
import tempfile
import unittest
import wave
from datetime import datetime
from pathlib import Path

WAVE_LINES=re.compile(r"^[ \t]*WAVE[ \t]*:[^\r\n]*", re.I|re.M)
LEGACY_WAVE=re.compile(r"^([ \t]*WAVE[ \t]*:[ \t]*)(audio_clean\.wav)([ \t]*)$", re.I)


def linked(p):
    return p.is_symlink() or getattr(p,"is_junction",lambda:False)()


def fingerprint(p):
    st=p.stat()
    return st.st_size,st.st_mtime_ns,st.st_ino


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def decode(raw):
    for enc in ("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8","cp932"):
        try:
            text=raw.decode(enc)
            if text.encode(enc)==raw:
                return text,enc
        except UnicodeError:
            continue
    raise ValueError("TJA encoding cannot be round-tripped")


def patch_wave(raw,filename):
    text,enc=decode(raw)
    matches=list(WAVE_LINES.finditer(text))
    if len(matches)!=1:
        raise ValueError("expected exactly one WAVE header")
    m=matches[0]
    course=re.search(r"^[ \t]*(?:COURSE[ \t]*:|#START\b)",text,re.I|re.M)
    if course and m.start()>=course.start():
        raise ValueError("WAVE is not in global header")
    match=LEGACY_WAVE.fullmatch(m.group())
    if not match:
        raise ValueError("WAVE does not point exactly to audio_clean.wav")
    return (text[:m.start()]+match.group(1)+filename+match.group(3)+text[m.end():]).encode(enc)


def exclusive_copy(src,dst):
    with src.open("rb") as inp, dst.open("xb") as out:
        try:
            shutil.copyfileobj(inp,out,1024*1024)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            dst.unlink(missing_ok=True)
            raise
    try:
        shutil.copystat(src,dst)
    except OSError:
        # The bytes are what matter; metadata preservation is best effort.
        pass


def atomic_write(path,data):
    fd,tmp=tempfile.mkstemp(prefix=".taikolab-name-",dir=path.parent)
    temp=Path(tmp)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)


def plan_song(folder,naming):
    if linked(folder) or not folder.is_dir():
        raise ValueError("linked or non-directory folder")
    entries=list(folder.iterdir())
    audios=[p for p in entries if p.name.casefold()=="audio_clean.wav"]
    if not audios:
        return None
    audio=audios[0]
    if len(audios)!=1 or linked(audio) or not audio.is_file():
        raise ValueError("ambiguous or linked legacy audio")
    charts=[p for p in entries if p.suffix.casefold()==".tja"]
    if len(charts)!=1 or linked(charts[0]) or not charts[0].is_file():
        raise ValueError("expected exactly one active TJA; manual review required")
    if any(p.is_dir() for p in entries):
        raise ValueError("nested folder; manual review required")
    chart=charts[0]
    old=chart.read_bytes()
    text,_=decode(old)
    if not re.search(r"^[ \t]*TITLE[ \t]*:\s*[^\s\r\n]",text,re.I|re.M):
        raise ValueError("missing TITLE; manual review required")
    filename=naming(chart)
    if Path(filename).name!=filename or filename.casefold()==audio.name.casefold():
        raise ValueError("unexpected target filename")
    if any(p.name.casefold()==filename.casefold() for p in entries):
        raise ValueError("target already exists; no overwrite")
    new=patch_wave(old,filename)
    with audio.open("rb") as f:
        header=f.read(12)
    if len(header)!=12 or header[:4] not in (b"RIFF",b"RF64") or header[8:]!=b"WAVE":
        raise ValueError("legacy file does not look like WAV")
    return chart,audio,folder/filename,old,new,fingerprint(audio)


def scan_references(box):
    """Find WAVE references to legacy audio across the managed box.

    Don't traverse linked folders. If a chart can't be read, refuse apply:
    it might be sharing one of the files being renamed.
    """
    refs={}
    issues=[]
    def onerror(exc):
        issues.append(str(exc))
    for directory,dirs,files in os.walk(box,followlinks=False,onerror=onerror):
        root=Path(directory)
        for name in dirs[:]:
            if linked(root/name):
                dirs.remove(name)
                issues.append(f"Linked folder not inspected: {root/name}")
        for name in files:
            p=root/name
            if p.suffix.casefold()!=".tja":
                continue
            try:
                if linked(p):
                    raise ValueError("linked chart")
                text,_=decode(p.read_bytes())
                for m in WAVE_LINES.finditer(text):
                    val=m.group().partition(":")[2].strip().strip('"').replace("\\","/")
                    if Path(val).name.casefold()=="audio_clean.wav":
                        target=(root/val).resolve()
                        refs.setdefault(str(target).casefold(),set()).add(str(p.resolve()).casefold())
            except (OSError,ValueError) as exc:
                issues.append(f"{p}: {exc}")
    return refs,issues


def apply_plan(plan,backup):
    chart,audio,target,old,new,fp=plan
    if linked(chart) or linked(audio) or linked(chart.parent) or fingerprint(audio)!=fp or chart.read_bytes()!=old:
        raise RuntimeError("source changed since scan")
    backup.mkdir(parents=True,exist_ok=False)
    exclusive_copy(chart,backup/chart.name)
    if (backup/chart.name).read_bytes()!=old:
        raise RuntimeError("chart backup verification failed")
    before=digest(audio)
    archive=backup/audio.name
    exclusive_copy(audio,archive)
    if digest(archive)!=before:
        raise RuntimeError("audio backup verification failed")
    changed=copied=False
    try:
        exclusive_copy(audio,target)
        copied=True
        if fingerprint(audio)!=fp or digest(target)!=before or digest(audio)!=before or chart.read_bytes()!=old:
            raise RuntimeError("source changed or copy verification failed")
        i=0
        while True:
            suffix=".bak" if i==0 else f".bak.{i:03d}"
            try:
                exclusive_copy(chart,chart.with_name(chart.name+suffix))
                break
            except FileExistsError:
                i+=1
        atomic_write(chart,new)
        changed=True
        if chart.read_bytes()!=new or digest(target)!=before or fingerprint(audio)!=fp:
            raise RuntimeError("final verification failed")
        audio.unlink()
    except BaseException:
        # If rollback fails, leave both copies in place. Never remove the
        # only audio file that the live chart might reference.
        if changed:
            atomic_write(chart,old)
        if copied and audio.exists():
            target.unlink(missing_ok=True)
        raise


def run(args):
    repo=Path.cwd()
    if not (repo/"src/taikolab").is_dir():
        raise SystemExit("Run from the TaikoLab repository root.")
    sys.path.insert(0,str(repo/"src"))
    from taikolab.config import load_config
    from taikolab.exporters.tja_writer import _artist_title_audio_filename,resolve_opentaiko_box_dir
    songs=args.songs_dir or load_config(root_dir=repo).settings.opentaiko_songs_dir
    box=resolve_opentaiko_box_dir(str(songs))
    if box is None or not box.is_dir() or any(linked(p) for p in (box,*box.parents)):
        raise SystemExit("Configured TaikoLab export box is missing or uses a linked path.")
    box=box.resolve()
    backup_root=box.parent.parent/"_TaikoLabBackups"/datetime.now().strftime("legacy-audio-%Y%m%d-%H%M%S-%f")
    if backup_root.is_relative_to(box.parent) or any(linked(p) for p in backup_root.parents):
        raise SystemExit("Unsafe backup location.")
    print("Export box:",box)
    print("Mode:","APPLY" if args.apply else "DRY RUN (no writes)")
    refs,issues=scan_references(box)
    plans=[]
    eligible=skipped=0
    for folder in sorted(box.iterdir(),key=lambda p:p.name.casefold()):
        if not folder.is_dir():
            continue
        try:
            plan=plan_song(folder,_artist_title_audio_filename)
            if plan is None:
                continue
            chart,audio,target,*_=plan
            if refs.get(str(audio.resolve()).casefold(),set())!={str(chart.resolve()).casefold()}:
                raise ValueError("shared or unresolved WAVE reference; manual review required")
            plans.append(plan)
            eligible+=1
            print(f"  {folder.name}: {audio.name} -> {target.name}")
        except Exception as exc:
            skipped+=1
            print(f"  SKIP {folder.name}: {exc}")
    for issue in issues:
        print("SCAN WARNING:",issue)
    print(f"Eligible: {eligible}; skipped: {skipped}")
    if not args.apply:
        print("Review the list. --apply performs the rename and creates backups.")
        return
    if issues:
        raise SystemExit("Refusing apply because some references could not be inspected.")
    if not plans:
        return
    print("Recovery location:",backup_root,flush=True)
    for plan in plans:
        try:
            apply_plan(plan,backup_root/plan[0].parent.name)
            print("MIGRATED",plan[0].parent.name,flush=True)
        except Exception as exc:
            print("FAILED",plan[0].parent.name,exc,flush=True)
            raise SystemExit("Stopped. Check recovery files before retrying.") from exc
    print(f"Migrated {len(plans)} song(s). Recovery files retained at {backup_root}.")


class Tests(unittest.TestCase):
    def fixture(self,folder):
        folder.mkdir()
        audio=folder/"audio_clean.wav"
        with wave.open(str(audio),"wb") as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(1000); f.writeframes(b"\x00"*200)
        chart=folder/"song.tja"
        old=b"\xef\xbb\xbfTITLE:Test\r\nSUBTITLE:--Artist\r\nWAVE:audio_clean.wav\r\nBGMOVIE:../../../VideoLibrary/Test.mp4\r\nCOURSE:Oni\r\n#START\r\n1000,\r\n#END\r\n"
        chart.write_bytes(old)
        return chart,audio,old
    def test_wave_only(self):
        raw=b"TITLE:Test\r\nWAVE:audio_clean.wav\r\nBGMOVIE:audio_clean.wav\r\n"
        self.assertEqual(patch_wave(raw,"new.wav"),raw.replace(b"WAVE:audio_clean.wav",b"WAVE:new.wav"))
        with self.assertRaises(ValueError): patch_wave(b"WAVE:audio_clean.wav\nWAVE:other.wav\n","new.wav")
    def test_migration(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root); song=root/"song"
            chart,audio,old=self.fixture(song)
            original=audio.read_bytes()
            plan=plan_song(song,lambda _: "Artist_Test.wav")
            apply_plan(plan,root/"backup")
            self.assertFalse(audio.exists())
            self.assertEqual((song/"Artist_Test.wav").read_bytes(),original)
            self.assertEqual((root/"backup"/audio.name).read_bytes(),original)
            self.assertEqual(chart.read_bytes(),old.replace(b"audio_clean.wav",b"Artist_Test.wav"))
            self.assertEqual((song/"song.tja.bak").read_bytes(),old)
            self.assertIsNone(plan_song(song,lambda _: "Artist_Test.wav"))
    def test_collision(self):
        with tempfile.TemporaryDirectory() as root:
            song=Path(root)/"song"
            self.fixture(song)
            (song/"artist_test.WAV").write_bytes(b"unchanged")
            with self.assertRaises(ValueError): plan_song(song,lambda _: "Artist_Test.wav")
    def test_shared_reference(self):
        with tempfile.TemporaryDirectory() as root:
            box=Path(root)
            chart,audio,_=self.fixture(box/"song")
            other=box/"other"; other.mkdir()
            (other/"other.tja").write_text("TITLE:Other\nWAVE:../song/audio_clean.wav\n")
            refs,issues=scan_references(box)
            self.assertFalse(issues)
            self.assertEqual(len(refs[str(audio.resolve()).casefold()]),2)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--songs-dir",type=Path,help="Override configured Songs directory or TaikoLab box")
    p.add_argument("--apply",action="store_true",help="Perform migration; default dry run")
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    if args.self_test:
        unittest.main(argv=[sys.argv[0]])
    run(args)
