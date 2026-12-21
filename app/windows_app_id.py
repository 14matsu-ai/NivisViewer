from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Callable
from uuid import UUID

from .version import APP_USER_MODEL_ID, PRODUCT_NAME


# Some Windows icon extractors interpret -1 as a request for the icon count.
TASKBAR_ICON_RESOURCE_ID = 101


def set_windows_app_user_model_id(
    app_id: str = APP_USER_MODEL_ID,
    *,
    platform_name: str | None = None,
    setter: Callable[[str], int] | None = None,
) -> bool:
    if (platform_name or sys.platform) != "win32":
        return False
    try:
        function = setter
        if function is None:
            function = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID
        return int(function(app_id)) == 0
    except (AttributeError, OSError, TypeError, ValueError):
        return False


_GUID = ctypes.c_ubyte * 16
_APP_MODEL = _GUID.from_buffer_copy(UUID("9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3").bytes_le)
_IID_PROPERTY_STORE = _GUID.from_buffer_copy(UUID("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99").bytes_le)


class _PropertyKey(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_uint32)]


class _PropVariant(ctypes.Structure):
    # Only VT_EMPTY and VT_LPWSTR are used. Reserve the full PROPVARIANT
    # payload (two pointer widths) and borrow the string through SetValue.
    _fields_ = [
        ("vt", ctypes.c_uint16), ("reserved", ctypes.c_uint16 * 3),
        ("text", ctypes.c_wchar_p), ("padding", ctypes.c_void_p),
    ]


def _write_properties(set_value, executable: str | None) -> bool:
    # AppUserModel.ID triggers regrouping, so publish it last. Do not replay
    # the original command line, which may contain private document paths.
    properties = (
        (2, f'"{executable}"'),      # RelaunchCommand
        (4, PRODUCT_NAME),          # RelaunchDisplayNameResource
        (3, f"{executable},-{TASKBAR_ICON_RESOURCE_ID}"),  # RelaunchIconResource
        (5, APP_USER_MODEL_ID),
    )
    if executable is None:
        # Attempt every removal even if an earlier one fails.
        return all([set_value(pid, None) for pid, _ in reversed(properties)])
    written = []
    for pid, text in properties:
        if not set_value(pid, text):
            for previous in reversed(written):
                set_value(previous, None)
            return False
        written.append(pid)
    return True


def set_taskbar_identity(hwnd: int, executable: str | None) -> bool:
    """Publish relaunch details for one HWND, or remove them before destruction."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        ole = ctypes.WinDLL("ole32")
        get_store = ctypes.WinDLL("shell32").SHGetPropertyStoreForWindow
        get_store.argtypes = [wintypes.HWND, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
        get_store.restype = ctypes.c_long
        ole.CoInitializeEx.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        ole.CoInitializeEx.restype = ctypes.c_long
        ole.CoUninitialize.argtypes = []
        ole.CoUninitialize.restype = None
        initialized = ole.CoInitializeEx(None, 2)
        if initialized < 0 and initialized != -2147417850:  # RPC_E_CHANGED_MODE
            return False
        try:
            store = ctypes.c_void_p()
            if get_store(hwnd, _IID_PROPERTY_STORE, ctypes.byref(store)) < 0 or not store:
                return False
            table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            release = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(table[2])
            try:
                # Window property stores apply SetValue immediately, without Commit.
                write = ctypes.WINFUNCTYPE(
                    ctypes.c_long, ctypes.c_void_p,
                    ctypes.POINTER(_PropertyKey), ctypes.POINTER(_PropVariant),
                )(table[6])

                def set_value(pid: int, text: str | None) -> bool:
                    key = _PropertyKey(_APP_MODEL, pid)
                    value = _PropVariant()
                    if text is not None:
                        value.vt = 31  # VT_LPWSTR
                        value.text = text
                    return write(store, ctypes.byref(key), ctypes.byref(value)) >= 0

                return _write_properties(set_value, executable)
            finally:
                release(store)
        finally:
            if initialized >= 0:
                ole.CoUninitialize()
    except (AttributeError, OSError, ctypes.ArgumentError):
        return False
