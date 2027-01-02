"""Only the isolated Studio server exposes reference copy operations."""
from fastapi import HTTPException
from pathlib import Path
import os, tempfile
from taikolab.config import load_config
from taikolab.ui.studio_isolation import list_reference_workspaces, copy_reference_workspace

def install_routes(app):
    @app.get("/api/studio/reference-workspaces")
    def catalog():
        try:
            return {"workspaces": list_reference_workspaces(load_config().root_dir)}
        except (OSError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/studio/reference-workspaces/copy")
    def copy(payload: dict):
        try:
            name = payload.get("song_id")
            if not isinstance(name, str):
                raise ValueError("Choose a reference workspace.")
            return copy_reference_workspace(load_config().root_dir, name)
        except (OSError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/studio/view-working-tja")
    def view_working_tja(payload: dict):
        try:
            return open_working_tja(load_config(),payload.get("song_id"))
        except FileNotFoundError as exc:
            raise HTTPException(404,str(exc)) from exc
        except (OSError,ValueError) as exc:
            raise HTTPException(422,str(exc)) from exc

def open_working_tja(cfg,song_id,opener=None):
    """Open a separate text snapshot, never the mutable workspace TJA."""
    if (not isinstance(song_id,str) or not song_id or song_id in (".","..")
            or Path(song_id).name!=song_id or any(c in song_id for c in "/\\:")):
        raise ValueError("Choose an open generated workspace.")
    root=Path(cfg.settings.workspace_dir)
    if not root.is_absolute():root=Path(cfg.root_dir)/root
    root=root.resolve()
    folder=(root/song_id).resolve()
    path=(folder/(song_id+".tja")).resolve()
    if folder.parent!=root or path.parent!=folder or not path.is_file():
        raise FileNotFoundError("No saved working TJA for this workspace. Save/export first.")
    if opener is None:
        opener=getattr(os,"startfile",None)
        if opener is None:raise ValueError("Default text viewer is available in Windows Studio.")
    # Unique snapshot avoids coupling to an editor that already has a copy open.
    with tempfile.NamedTemporaryFile(prefix="TaikoLab-",suffix=".txt",delete=False) as handle:
        handle.write(path.read_bytes())
        snapshot=Path(handle.name)
    try:opener(str(snapshot))
    except Exception:
        snapshot.unlink(missing_ok=True)
        raise
    return {"opened":True}
