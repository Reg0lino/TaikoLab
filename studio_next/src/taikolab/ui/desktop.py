"""Native Windows desktop launcher for TaikoLab using WebView2."""

from __future__ import annotations

import logging
import tkinter as tk
from tkinter import messagebox
from collections.abc import Callable
from pathlib import Path

from PIL import Image
from tkwebview import TkWebview

from taikolab.ui.embedded_server import EmbeddedEditorServer
from taikolab.ui.webview_zoom import set_webview_zoom_factor, validate_webview_zoom_factor

logger = logging.getLogger(__name__)


def ensure_ico_exists(assets_dir: Path) -> Path | None:
    png_path = assets_dir / "icon.png"
    ico_path = assets_dir / "icon.ico"
    if ico_path.is_file():
        return ico_path
    if png_path.is_file():
        try:
            img = Image.open(png_path)
            img.save(ico_path, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
            return ico_path
        except Exception:
            return None
    return None


def main() -> None:
    server = EmbeddedEditorServer()
    base_url = server.start()

    root = tk.Tk()
    root.title("TaikoLab Studio — Isolated Customizer")
    root.geometry("1480x880")
    root.minsize(1080, 680)

    assets_dir = Path(__file__).resolve().parent / "static" / "assets"
    ico_file = ensure_ico_exists(assets_dir)
    if ico_file and ico_file.is_file():
        try:
            root.iconbitmap(str(ico_file))
        except Exception:
            pass

    webview = TkWebview(root)
    webview.pack(fill="both", expand=True)

    def set_zoom_from_page(resolve: Callable[..., None], factor: float) -> None:
        try:
            zoom_factor = validate_webview_zoom_factor(factor)
        except (TypeError, ValueError) as exc:
            resolve({"ok": False, "error": str(exc)})
            return

        def apply_zoom() -> None:
            try:
                set_webview_zoom_factor(webview.webview, zoom_factor)
            except (OSError, RuntimeError, ValueError) as exc:
                logger.exception("Could not apply native WebView zoom.")
                resolve({"ok": False, "error": str(exc)})
                return
            resolve({"ok": True, "zoom": zoom_factor})

        webview.dispatch(apply_zoom)

    webview.bindjs("taikolabSetZoomFactor", set_zoom_from_page, is_async_return=True)
    matrix_open = False

    def set_matrix_open_from_page(resolve: Callable[..., None], is_open: bool) -> None:
        nonlocal matrix_open
        matrix_open = is_open is True
        resolve({"ok": True})

    webview.bindjs("taikolabSetMatrixOpen", set_matrix_open_from_page, is_async_return=True)
    webview.navigate(base_url + "/console?empty=1")

    def on_closing() -> None:
        # Destroying WebView directly bypasses its JavaScript beforeunload handler.
        # Do not depend on a browser dirty-state notification arriving in time.
        message = "Close the entire program? Unsaved edits or in-progress builds may be lost."
        if matrix_open:
            message += "\n\nTo close only the Section Matrix, choose No and use the red Close Matrix button."
        if not messagebox.askyesno(
            "Exit TaikoLab?",
            message,
            parent=root,
            default=messagebox.NO,
            icon=messagebox.WARNING,
        ):
            return
        try:
            webview.destroy_webview()
            server.stop()
        except Exception:
            pass
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_closing)
    root.mainloop()


if __name__ == "__main__":
    main()