"""Native Windows desktop launcher for TaikoLab using WebView2."""

from __future__ import annotations

import os
import sys
import tkinter as tk
from pathlib import Path

from PIL import Image
from tkwebview import TkWebview

from taikolab.ui.embedded_server import EmbeddedEditorServer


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
    root.title("TaikoLab")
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
    webview.navigate(base_url)

    def on_closing() -> None:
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