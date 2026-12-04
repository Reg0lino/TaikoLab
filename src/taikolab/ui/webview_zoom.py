"""Native WebView2 zoom controls for the embedded Windows editor."""

from __future__ import annotations

import ctypes
import math
from typing import Protocol

MIN_WEBVIEW_ZOOM = 0.25
MAX_WEBVIEW_ZOOM = 5.0
WEBVIEW2_CONTROLLER_PUT_ZOOM_FACTOR_VTABLE_INDEX = 8


class NativeWebview(Protocol):
    def get_native_handle(self, kind: object) -> object: ...


def validate_webview_zoom_factor(factor: float) -> float:
    zoom = float(factor)
    if not math.isfinite(zoom) or not MIN_WEBVIEW_ZOOM <= zoom <= MAX_WEBVIEW_ZOOM:
        raise ValueError(
            f"WebView zoom must be between {MIN_WEBVIEW_ZOOM:.2f} and {MAX_WEBVIEW_ZOOM:.2f}."
        )
    return zoom


def set_webview_zoom_factor(webview: NativeWebview, factor: float) -> None:
    """Set ICoreWebView2Controller.ZoomFactor through tkwebview's native handle."""
    zoom = validate_webview_zoom_factor(factor)
    from tkwebview.core import webview_native_handle_kind_t

    controller = webview.get_native_handle(
        webview_native_handle_kind_t.WEBVIEW_NATIVE_HANDLE_KIND_BROWSER_CONTROLLER
    )
    controller_address = getattr(controller, "value", controller)
    invalid_pointer = ctypes.c_void_p(-1).value
    if controller_address in (None, 0, -1, invalid_pointer):
        raise RuntimeError("The embedded WebView2 controller is not initialized.")

    controller_pointer = ctypes.c_void_p(controller_address)
    vtable = ctypes.cast(
        controller_pointer,
        ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
    ).contents
    call = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
    put_zoom_factor = call(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.c_double,
    )(vtable[WEBVIEW2_CONTROLLER_PUT_ZOOM_FACTOR_VTABLE_INDEX])
    result = put_zoom_factor(controller_pointer, zoom)
    if result < 0:
        raise OSError(f"WebView2 rejected zoom factor {zoom:.2f} (HRESULT {result:#x}).")
