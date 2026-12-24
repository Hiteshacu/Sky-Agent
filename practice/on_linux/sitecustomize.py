"""Lets the Windows package be imported on Linux, so that the tests can run in a cloud session of Claude.

Python loads this file by itself when its folder is in PYTHONPATH (tests.sh does that). Every call to Windows does nothing and returns 0:
good for the logic, no proof for anything that touches a real window. The workflow "Tests" runs everything on a real Windows computer."""

import ctypes
import importlib.abc
import importlib.machinery
import mimetypes  # noqa: F401  before there is a "winreg", which it would ask
import os
import subprocess
import sys
import types
from unittest.mock import MagicMock


class Function:
    restype = argtypes = None

    def __call__(self, *_, **__):
        return 0


class Library:
    def __init__(self, *_, **__):
        pass

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        setattr(self, name, Function())
        return self.__dict__[name]


class Libraries:
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        setattr(self, name, Library())
        return self.__dict__[name]


class Pretended(types.ModuleType):
    __path__: list[str] = []

    def __getattr__(self, name):
        if name.startswith("__") and name != "__file__":
            raise AttributeError(name)
        setattr(self, name, MagicMock(name=f"{self.__name__}.{name}"))
        return self.__dict__[name]


class Finder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name, path=None, target=None):
        return importlib.machinery.ModuleSpec(name, self, is_package=True) if name.split(".")[0] == "winrt" else None

    def create_module(self, spec):
        return Pretended(spec.name)

    def exec_module(self, module):
        pass


def pretend(name, **parts):
    module = sys.modules[name] = Pretended(name)
    for key, value in parts.items():
        setattr(module, key, value)
    if "." in name:
        setattr(sys.modules[name.rpartition(".")[0]], name.rpartition(".")[2], module)


def refuse(*_, **__):
    raise OSError("there is no Windows here")


if os.name != "nt":
    ctypes.WinDLL = ctypes.OleDLL = Library
    ctypes.windll, ctypes.oledll = Libraries(), Libraries()
    ctypes.WINFUNCTYPE = ctypes.CFUNCTYPE
    ctypes.get_last_error = lambda: 0
    ctypes.set_last_error = lambda _: 0
    ctypes.WinError = lambda *a: OSError(*(a or ("Windows",)))
    for name, value in {"CREATE_NO_WINDOW": 0x8000000, "DETACHED_PROCESS": 8, "STARTF_USESHOWWINDOW": 1, "CREATE_NEW_PROCESS_GROUP": 512, "SW_HIDE": 0}.items():
        setattr(subprocess, name, value)
    os.startfile = lambda *_, **__: None
    pretend("comtypes", COMError=type("COMError", (Exception,), {}), IUnknown=type("IUnknown", (ctypes.Structure,), {"_fields_": [("p", ctypes.c_void_p)]}),
            HRESULT=ctypes.c_long, GUID=type("GUID", (ctypes.Structure,), {"_fields_": [("d", ctypes.c_ubyte * 16)], "__init__": lambda *_: None}), CLSCTX_ALL=7, CLSCTX_INPROC_SERVER=1, COMMETHOD=lambda *a: a, COINIT_MULTITHREADED=0, CoInitializeEx=lambda *_: None, CoCreateInstance=refuse)  # fmt: skip
    pretend("winreg", OpenKey=refuse, QueryValueEx=refuse, HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=2, KEY_READ=1, KEY_WOW64_64KEY=256)
    for name in ("comtypes.client", "comtypes.automation", "uiautomation", "msvcrt", "winsound"):
        pretend(name)
    sys.meta_path.append(Finder())
    try:
        import tkinter  # noqa: F401
    except ImportError:
        pretend("tkinter", TclError=type("TclError", (Exception,), {}))
        for name in ("ttk", "font", "messagebox", "filedialog"):
            pretend(f"tkinter.{name}")
