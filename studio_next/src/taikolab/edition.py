"""Resolve whether this installation has the optional ML/GPU feature set."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def get_install_edition(root_dir: Path | str | None = None) -> str:
    """Return ``Standard`` or ``ML`` for this installation.

    Installed deployments use the marker written by setup_deployment.ps1.
    Unmarked developer checkouts infer the edition from the optional Demucs
    dependency, which keeps a CPU-only local environment in Standard mode.
    """
    root = Path(root_dir) if root_dir is not None else Path(__file__).resolve().parents[2]
    marker = root / ".taikolab-edition"
    try:
        value = marker.read_text(encoding="utf-8").strip().lower()
    except OSError:
        value = ""

    if value in {"standard", "ml"}:
        return "ML" if value == "ml" else "Standard"

    try:
        return "ML" if importlib.util.find_spec("demucs") is not None else "Standard"
    except (ImportError, ValueError):
        return "Standard"