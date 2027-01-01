"""Only the isolated Studio server exposes reference copy operations."""
from fastapi import HTTPException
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
