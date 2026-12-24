"""What this PC plays, sample by sample, as Windows hands it to the loudspeaker (WASAPI loopback). Needed to take it out of the
microphone. Nothing of it is kept longer than a few seconds, and nothing is written anywhere."""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import POINTER, c_int, c_longlong, c_uint, c_ulonglong, c_void_p, c_wchar_p
from typing import Any

import comtypes
from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

from .cancel import RATE, Tape

SHARED, LOOPBACK = 0, 0x20000
SILENT = 0x2  # a packet that Windows marks as silence
LONGEST = 2_000_000  # hundreds of nanoseconds: 0.2 s are kept by Windows until they are fetched
PHASES = 960  # places between two samples; enough for every usual rate
LOOK_AGAIN = 2.0  # seconds; another loudspeaker may be in use since


class _Client(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Initialize", (["in"], c_int), (["in"], c_uint), (["in"], c_longlong), (["in"], c_longlong), (["in"], c_void_p), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetBufferSize", (["out"], POINTER(c_uint))),
        COMMETHOD([], HRESULT, "GetStreamLatency", (["out"], POINTER(c_longlong))),
        COMMETHOD([], HRESULT, "GetCurrentPadding", (["out"], POINTER(c_uint))),
        COMMETHOD([], HRESULT, "IsFormatSupported", (["in"], c_int), (["in"], c_void_p), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetMixFormat", (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetDevicePeriod", (["out"], POINTER(c_longlong)), (["out"], POINTER(c_longlong))),
        COMMETHOD([], HRESULT, "Start"),
        COMMETHOD([], HRESULT, "Stop"),
        COMMETHOD([], HRESULT, "Reset"),
        COMMETHOD([], HRESULT, "SetEventHandle", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetService", (["in"], POINTER(GUID)), (["out"], POINTER(POINTER(IUnknown)))),
    ]


class _Capture(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetBuffer", (["out"], POINTER(c_void_p)), (["out"], POINTER(c_uint)), (["out"], POINTER(c_uint)), (["out"], POINTER(c_ulonglong)), (["out"], POINTER(c_ulonglong))),
        COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], c_uint)),
        COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], POINTER(c_uint))),
    ]


class _Device(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], c_uint), (["in"], c_void_p), (["out"], POINTER(POINTER(IUnknown)))),
        COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], c_uint), (["out"], POINTER(POINTER(IUnknown)))),
        COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(c_void_p))),
    ]


class _Devices(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_int), (["in"], c_uint), (["out"], POINTER(POINTER(IUnknown)))),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_int), (["in"], c_int), (["out"], POINTER(POINTER(_Device)))),
    ]


class _Format(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("tag", ctypes.c_ushort), ("channels", ctypes.c_ushort), ("rate", c_uint), ("bytes_a_second", c_uint),
        ("frame", ctypes.c_ushort), ("bits", ctypes.c_ushort), ("more", ctypes.c_ushort),
        ("valid", ctypes.c_ushort), ("mask", c_uint), ("kind", ctypes.c_ubyte * 16),
    ]


class Down:
    """From the loudspeaker's samples (often 48,000 a second, two or more channels) to 16,000 a second, one channel."""

    def __init__(self, rate: int, channels: int, bits: int, is_float: bool) -> None:
        import numpy

        self.np: Any = numpy
        self.channels, self.is_float = channels, is_float
        self.dtype = {(True, 32): "<f4", (True, 64): "<f8", (False, 16): "<i2", (False, 32): "<i4"}.get((is_float, bits))
        self.step = rate / RATE
        self.wide = max(1.0, self.step)
        self.reach = int(16 * self.wide)  # samples on each side
        self.rest = numpy.zeros(self.reach)
        self.at = float(self.reach)
        self._table: Any = None

    @property
    def possible(self) -> bool:
        return self.dtype is not None

    @property
    def behind(self) -> float:
        """Seconds by which what comes out next is older than the end of what came in."""
        return (len(self.rest) - self.at) / (self.step * RATE)

    def __call__(self, data: bytes | None, frames: int) -> Any:
        """``data``: None for silence."""
        np = self.np
        if data is None:
            sound = np.zeros(frames)
        else:
            sound = np.frombuffer(data, self.dtype).reshape(-1, self.channels).mean(1)
            if not self.is_float:
                sound = sound / float(np.iinfo(self.dtype).max)
        self.rest = np.concatenate([self.rest, sound])
        count = int((len(self.rest) - self.reach - 1 - self.at) / self.step) + 1
        if count <= 0:
            return np.zeros(0)
        spots = self.at + np.arange(count) * self.step
        whole = np.floor(spots + 1e-9).astype(int)
        near = np.arange(1 - self.reach, self.reach + 1)
        if self._table is None:
            away = np.arange(PHASES + 1)[:, None] / PHASES - near
            table = np.sinc(away / self.wide) * np.cos(np.pi * away / (2 * self.reach + 1)) ** 2
            self._table = table / table.sum(1, keepdims=True)
        got = (self.rest[whole[:, None] + near] * self._table[np.round((spots - whole) * PHASES).astype(int)]).sum(1)
        self.at += count * self.step
        old = int(self.at) - self.reach
        self.rest, self.at = self.rest[old:], self.at - old
        return got


def _default() -> Any:
    devices = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), interface=_Devices, clsctx=comtypes.CLSCTX_INPROC_SERVER)
    return devices.GetDefaultAudioEndpoint(0, 1)


def _name(device: Any) -> str:
    where = device.GetId()
    try:
        return ctypes.cast(where, c_wchar_p).value or ""
    finally:
        ctypes.windll.ole32.CoTaskMemFree(c_void_p(where))


class Played:
    """Fills a tape with what the PC plays, on its own thread, until it is stopped. Without a sound card the tape stays empty."""

    def __init__(self) -> None:
        self.tape = Tape()
        self.why = ""  # why there is nothing, if there is nothing
        self.changed = 0  # how often another loudspeaker came into use
        self._stop = threading.Event()

    def start(self) -> Played:
        self._stop.set()  # the thread of an earlier start, if there is one
        self._stop = threading.Event()
        threading.Thread(target=self._run, args=(self._stop,), name="sky-played", daemon=True).start()
        return self

    def stop(self) -> None:
        self._stop.set()

    def _run(self, stop: threading.Event) -> None:
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass
        while not stop.is_set():
            try:
                self._follow(stop)
                self.why = ""
            except Exception as error:  # noqa: BLE001 - no loudspeaker, or it was unplugged: the next one may come
                self.why = f"{type(error).__name__}: {error}"
            self.changed += 1
            stop.wait(LOOK_AGAIN)

    def _follow(self, stop: threading.Event) -> None:
        """One loudspeaker, until it is no longer the one in use."""
        device = _default()
        name = _name(device)
        client = device.Activate(ctypes.byref(_Client._iid_), comtypes.CLSCTX_ALL, None).QueryInterface(_Client)
        where = client.GetMixFormat()
        try:
            kind = ctypes.cast(where, POINTER(_Format)).contents
            is_float = kind.tag == 3 or (kind.tag == 0xFFFE and kind.kind[0] == 3)
            down = Down(kind.rate, kind.channels, kind.bits, is_float)
            frame, rate = kind.frame, kind.rate
            if not down.possible:
                raise ValueError("this kind of sound is not known")
            client.Initialize(SHARED, LOOPBACK, LONGEST, 0, where, None)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(c_void_p(where))
        capture = client.GetService(ctypes.byref(_Capture._iid_)).QueryInterface(_Capture)
        client.Start()
        looked = time.monotonic()
        try:
            while not stop.wait(0.008):
                while capture.GetNextPacketSize():
                    data, frames, flags, _, ticks = capture.GetBuffer()
                    raw = None if flags & SILENT or not data else ctypes.string_at(data, frames * frame)
                    capture.ReleaseBuffer(frames)
                    began = ticks / 1e7 - down.behind
                    sound = down(raw, frames)
                    if len(sound):
                        self.tape.put(sound, began)
                if time.monotonic() - looked > LOOK_AGAIN:
                    looked = time.monotonic()
                    if _name(_default()) != name:
                        return
        finally:
            client.Stop()
