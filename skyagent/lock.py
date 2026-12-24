"""Locks a key to this Windows account (DPAPI), so that it does not lie readable in the settings file."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes

MARK = "locked:"
_NO_WINDOW = 0x1


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _call(name: str, data: bytes) -> bytes | None:
    crypt, kernel = ctypes.WinDLL("crypt32"), ctypes.WinDLL("kernel32")
    work = getattr(crypt, name)
    work.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    work.restype = wintypes.BOOL
    kernel.LocalFree.argtypes, kernel.LocalFree.restype = [ctypes.c_void_p], ctypes.c_void_p
    into, out = _Blob(len(data), (ctypes.c_ubyte * len(data)).from_buffer_copy(data)), _Blob()
    if not work(ctypes.byref(into), None, None, None, None, _NO_WINDOW, ctypes.byref(out)):
        return None
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel.LocalFree(ctypes.cast(out.data, ctypes.c_void_p))


def close(text: str) -> str:
    """The text locked, or as it is if Windows cannot do that: a key that is lost would be worse."""
    try:
        done = _call("CryptProtectData", text.encode())
    except (OSError, AttributeError):
        done = None
    return MARK + base64.b64encode(done).decode() if done else text


def open_(text: str) -> str:
    """"" if it was locked by another account or on another PC: the user has to type the key again."""
    if not text.startswith(MARK):
        return text  # from before the version 0.15
    try:
        done = _call("CryptUnprotectData", base64.b64decode(text.removeprefix(MARK)))
    except (OSError, AttributeError, ValueError):
        done = None
    return done.decode(errors="replace") if done else ""
