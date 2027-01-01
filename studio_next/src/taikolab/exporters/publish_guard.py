"""Small-file publication guard. Never copies or alters original source audio."""
from contextlib import contextmanager
from pathlib import Path
from threading import RLock
import os
import shutil
import tempfile

_LOCK = RLock()


def _linked(path):
    return path.is_symlink() or bool(getattr(path, "is_junction", lambda: False)())


def atomic_write_bytes(path, data):
    path=Path(path)
    if _linked(path):
        raise ValueError(f"Refusing to replace linked file: {path}")
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".taikolab-write-")
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextmanager
def workspace_publish_guard(paths, *, enabled=True):
    """Rollback the published chart, snapshot and overrides together on errors.

    A process crash or failed rollback leaves the originals in the existing
    backup tree. Only this publication path is serialized, not all app I/O.
    """
    if not enabled:
        yield
        return
    paths=tuple(Path(p) for p in paths)
    if not paths or len({p.parent for p in paths})!=1:
        raise ValueError("Workspace publication requires one directory.")
    parent=paths[0].parent
    if _linked(parent):
        raise ValueError("Refusing to publish into linked workspace.")
    with _LOCK:
        for p in paths:
            if _linked(p) or (p.exists() and not p.is_file()):
                raise ValueError(f"Invalid workspace publication target: {p}")
        backup_root=parent.parent/"_backups"/"export-transactions"
        backup_root.mkdir(parents=True,exist_ok=True)
        backup=Path(tempfile.mkdtemp(dir=backup_root,prefix=parent.name+"-"))
        previous={}
        keep=False
        try:
            for p in paths:
                if p.exists():
                    old=backup/p.name
                    shutil.copy2(p,old)
                    previous[p]=old
                else:
                    previous[p]=None
            try:
                yield
            except BaseException as exc:
                failures=[]
                for p,old in previous.items():
                    try:
                        if _linked(p):
                            raise ValueError("Target became a link")
                        if old is None:
                            p.unlink(missing_ok=True)
                        elif not p.is_file() or p.read_bytes()!=old.read_bytes():
                            atomic_write_bytes(p,old.read_bytes())
                    except (OSError,ValueError) as err:
                        failures.append(f"{p.name}: {err}")
                if failures:
                    keep=True
                    raise OSError(f"Publication failed and rollback was incomplete. Originals retained at {backup}: "
                                  +"; ".join(failures)) from exc
                print("[TaikoLab Publish] Previous workspace files restored after publication failure.")
                raise
        finally:
            if not keep:
                shutil.rmtree(backup,ignore_errors=True)
