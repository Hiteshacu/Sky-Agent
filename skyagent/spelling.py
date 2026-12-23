"""Is it a word? Asked of the spelling checker that is part of Windows (offline)."""

from __future__ import annotations

import ctypes
import functools
import threading
from ctypes import wintypes
from typing import Any

import comtypes
from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

_state = threading.local()


class _Error(IUnknown):
    _iid_ = GUID("{B7C82D61-FBE8-4B47-9B27-6C0D2E0DE0A3}")


class _Errors(IUnknown):
    _iid_ = GUID("{803E3BD4-2828-4410-8290-418D1D73C762}")
    _methods_ = [COMMETHOD([], HRESULT, "Next", (["out"], ctypes.POINTER(ctypes.POINTER(_Error)), "value"))]


class _Checker(IUnknown):
    _iid_ = GUID("{B6FD0B71-E2BC-4653-8D05-F197E412770B}")
    _methods_ = [
        COMMETHOD([], HRESULT, "get_LanguageTag", (["out"], ctypes.POINTER(wintypes.LPWSTR), "value")),
        COMMETHOD([], HRESULT, "Check", (["in"], wintypes.LPCWSTR, "text"), (["out"], ctypes.POINTER(ctypes.POINTER(_Errors)), "value")),
    ]


class _Factory(IUnknown):
    _iid_ = GUID("{8E018A9D-2415-4677-BF08-794EA61F94BB}")
    _methods_ = [
        COMMETHOD([], HRESULT, "get_SupportedLanguages", (["out"], ctypes.POINTER(ctypes.POINTER(IUnknown)), "value")),
        COMMETHOD([], HRESULT, "IsSupported", (["in"], wintypes.LPCWSTR, "language"), (["out"], ctypes.POINTER(wintypes.BOOL), "value")),
        COMMETHOD([], HRESULT, "CreateSpellChecker", (["in"], wintypes.LPCWSTR, "language"), (["out"], ctypes.POINTER(ctypes.POINTER(_Checker)), "value")),
    ]


def _checkers() -> list[Any]:
    if not hasattr(_state, "checkers"):
        _state.checkers = []
        try:
            try:
                comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            except OSError:
                pass  # this thread already joined a COM apartment
            factory: Any = comtypes.CoCreateInstance(GUID("{7AB36653-1796-484B-BDFA-E74F1DB7C1DC}"), interface=_Factory)
            _state.checkers = [factory.CreateSpellChecker(tag) for tag in ("en-US", "en-IN", "en-GB") if factory.IsSupported(tag)]
        except (OSError, comtypes.COMError, AttributeError):
            pass
    return list(_state.checkers)


def available() -> bool:
    return bool(_checkers())


@functools.lru_cache(20_000)
def known(word: str) -> bool:
    """True for English words and well-known names, also when these are written small ("nile")."""
    for form in dict.fromkeys((word, word.lower(), word.capitalize())):
        for checker in _checkers():
            try:
                if not checker.Check(form).Next():
                    return True
            except (OSError, comtypes.COMError, ValueError):
                return True
    return False
