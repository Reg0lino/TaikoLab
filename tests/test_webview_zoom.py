import ctypes

import pytest

from taikolab.ui.webview_zoom import set_webview_zoom_factor, validate_webview_zoom_factor


@pytest.mark.parametrize("factor", [0.25, 1.0, 5.0])
def test_validate_webview_zoom_factor_accepts_supported_range(factor):
    assert validate_webview_zoom_factor(factor) == factor


@pytest.mark.parametrize("factor", [0.0, 5.01, float("inf"), float("nan")])
def test_validate_webview_zoom_factor_rejects_invalid_values(factor):
    with pytest.raises(ValueError):
        validate_webview_zoom_factor(factor)


def test_native_setter_calls_webview2_zoom_factor_method():
    callback_type = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
    applied_zoom = []

    @callback_type(ctypes.c_long, ctypes.c_void_p, ctypes.c_double)
    def put_zoom_factor(_controller, zoom):
        applied_zoom.append(zoom)
        return 0

    vtable = (ctypes.c_void_p * 10)()
    vtable[8] = ctypes.cast(put_zoom_factor, ctypes.c_void_p).value
    controller = (ctypes.c_void_p * 1)(ctypes.cast(vtable, ctypes.c_void_p).value)
    controller_handle = ctypes.cast(controller, ctypes.c_void_p)

    class FakeWebview:
        def get_native_handle(self, _kind):
            return controller_handle

    set_webview_zoom_factor(FakeWebview(), 1.4)

    assert applied_zoom == [1.4]
