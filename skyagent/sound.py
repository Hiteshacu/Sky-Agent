"""The sound of Windows, exactly and not by its toggle keys: how loud, muted or not, what is playing, and making the music
quiet for a moment while the user speaks. Everything works without a sound card too: then nothing is known, and nothing fails."""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from ctypes import POINTER, c_float, c_int, c_uint, c_void_p, c_wchar_p
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import comtypes
from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

HEARD = 0.004  # a peak of the sound card above this is music, and not a silent stream
LOW = 0.18  # the music plays at this share of its loudness while the user speaks


class _Device(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], c_uint), (["in"], c_void_p), (["out"], POINTER(POINTER(IUnknown))))]


class _Devices(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = [
        COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_int), (["in"], c_uint), (["out"], POINTER(POINTER(IUnknown)))),
        COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_int), (["in"], c_int), (["out"], POINTER(POINTER(_Device)))),
    ]


class _Volume(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
    _methods_ = [
        COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(c_uint))),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], c_float), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], c_uint), (["in"], c_float), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], c_uint), (["in"], c_float), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], c_uint), (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], c_uint), (["out"], POINTER(c_float))),
        COMMETHOD([], HRESULT, "SetMute", (["in"], c_int), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(c_int))),
    ]


class _Meter(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
    _methods_ = [COMMETHOD([], HRESULT, "GetPeakValue", (["out"], POINTER(c_float)))]


class _Session(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_int))),
        COMMETHOD([], HRESULT, "GetDisplayName", (["out"], POINTER(c_wchar_p))),
        COMMETHOD([], HRESULT, "SetDisplayName", (["in"], c_wchar_p), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetIconPath", (["out"], POINTER(c_wchar_p))),
        COMMETHOD([], HRESULT, "SetIconPath", (["in"], c_wchar_p), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetGroupingParam", (["out"], POINTER(GUID))),
        COMMETHOD([], HRESULT, "SetGroupingParam", (["in"], POINTER(GUID)), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "RegisterAudioSessionNotification", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "UnregisterAudioSessionNotification", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetSessionIdentifier", (["out"], POINTER(c_wchar_p))),
        COMMETHOD([], HRESULT, "GetSessionInstanceIdentifier", (["out"], POINTER(c_wchar_p))),
        COMMETHOD([], HRESULT, "GetProcessId", (["out"], POINTER(c_uint))),
    ]


class _SessionVolume(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")
    _methods_ = [
        COMMETHOD([], HRESULT, "SetMasterVolume", (["in"], c_float), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetMasterVolume", (["out"], POINTER(c_float))),
    ]


class _SessionList(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_int))),
        COMMETHOD([], HRESULT, "GetSession", (["in"], c_int), (["out"], POINTER(POINTER(IUnknown)))),
    ]


class _Sessions(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetAudioSessionControl", (["in"], c_void_p), (["in"], c_uint), (["out"], POINTER(POINTER(IUnknown)))),
        COMMETHOD([], HRESULT, "GetSimpleAudioVolume", (["in"], c_void_p), (["in"], c_uint), (["out"], POINTER(POINTER(IUnknown)))),
        COMMETHOD([], HRESULT, "GetSessionEnumerator", (["out"], POINTER(POINTER(_SessionList)))),
    ]


_FAILS = (OSError, ValueError, AttributeError, TypeError, RuntimeError)  # COMError is no OSError: see _quietly
_here = threading.local()


def _quietly(work: Callable[[], Any], otherwise: Any = None) -> Any:
    try:
        return work()
    except (comtypes.COMError, *_FAILS):
        return otherwise


def _part(kind: Any) -> Any:
    """One service of the sound card that is in use now."""
    if not getattr(_here, "ready", False):
        with contextlib.suppress(OSError):  # this thread has its own way with Windows already
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        _here.ready = True
    devices = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), interface=_Devices, clsctx=comtypes.CLSCTX_INPROC_SERVER)
    return devices.GetDefaultAudioEndpoint(0, 1).Activate(ctypes.byref(kind._iid_), comtypes.CLSCTX_ALL, None).QueryInterface(kind)


def volume() -> int | None:
    """0 to 100; None if this PC has no sound."""
    return _quietly(lambda: round(100 * float(_part(_Volume).GetMasterVolumeLevelScalar())))  # type: ignore[no-any-return]


def set_volume(percent: int) -> int | None:
    """Sets it and looks what it is now."""

    def work() -> int:
        card = _part(_Volume)
        card.SetMasterVolumeLevelScalar(min(max(percent, 0), 100) / 100, None)
        return round(100 * float(card.GetMasterVolumeLevelScalar()))

    return _quietly(work)  # type: ignore[no-any-return]


def mute(on: bool | None = None) -> bool | None:
    """Mute or unmute, and what it is now. The key of the keyboard only turns it round: "unmute" could mute."""

    def work() -> bool:
        card = _part(_Volume)
        if on is not None and bool(card.GetMute()) != on:
            card.SetMute(int(on), None)
        return bool(card.GetMute())

    return _quietly(work)  # type: ignore[no-any-return]


def level() -> float:
    """How loud the PC plays right now, 0 to 1. Cheap: it is asked 20 times a second while Sky listens."""
    now = time.monotonic()
    if getattr(_here, "meter", None) is None or now - _here.meter_at > 5:  # another loudspeaker may be in use since
        if getattr(_here, "meter", None) is None and now - getattr(_here, "meter_at", -9.0) < 5:
            return 0.0  # there was none a moment ago
        _here.meter, _here.meter_at = _quietly(lambda: _part(_Meter)), now
    if _here.meter is None:
        return 0.0
    found = _quietly(lambda: float(_here.meter.GetPeakValue()), -1.0)
    if found < 0:
        _here.meter = None
    return max(0.0, float(found))


def _programs() -> Iterator[tuple[str, int, Any]]:
    """(its name for Windows, process, loudness control) of every other program that can make sound."""
    every = _part(_Sessions).GetSessionEnumerator()
    for i in range(every.GetCount()):
        found = _quietly(lambda i=i: every.GetSession(i).QueryInterface(_Session))  # type: ignore[misc]
        if found is None or (pid := _quietly(found.GetProcessId, 0)) in (0, os.getpid()) or _quietly(found.GetState, 2) == 2:
            continue
        control = _quietly(lambda f=found: f.QueryInterface(_SessionVolume))  # type: ignore[misc]
        if control is not None:
            yield str(_quietly(found.GetSessionInstanceIdentifier, "")), int(pid), control


class Hush:
    """The other programs a little quieter while the user speaks, and then exactly as loud as before."""

    def __init__(self, note: Path | None = None) -> None:
        self.note = note  # what was changed, so that a crash in between leaves nobody with a quiet player
        self._was: dict[str, float] = {}
        self._lock = threading.Lock()

    @property
    def on(self) -> bool:
        return bool(self._was)

    def quiet(self) -> None:
        with self._lock:
            if not self._was:
                self._was = _quietly(self._lower, {}) or {}
                self._write()

    def _lower(self) -> dict[str, float]:
        was: dict[str, float] = {}
        for name, _, control in _programs():
            loud = _quietly(control.GetMasterVolume, 0.0)
            if name and loud > 0.02 and _quietly(lambda c=control, v=loud: c.SetMasterVolume(v * LOW, None), 1) != 1:  # type: ignore[misc]
                was[name] = loud
        return was

    def back(self) -> None:
        with self._lock:
            if self._was:
                was, self._was = self._was, {}
                _quietly(lambda: self._raise(was))
                self._write()

    @staticmethod
    def _raise(was: dict[str, float]) -> None:
        for name, _, control in _programs():
            if name in was and abs(_quietly(control.GetMasterVolume, -1.0) - was[name] * LOW) < 0.02:  # the user has not moved it since
                _quietly(lambda c=control, v=was[name]: c.SetMasterVolume(v, None))  # type: ignore[misc]

    def _write(self) -> None:
        if self.note is None:
            return
        with contextlib.suppress(OSError):
            if self._was:
                self.note.parent.mkdir(parents=True, exist_ok=True)
                self.note.write_text(json.dumps(self._was), encoding="utf-8")
            else:
                self.note.unlink(missing_ok=True)

    def after_a_crash(self) -> None:
        if self.note is not None and self.note.exists():
            with contextlib.suppress(OSError, ValueError):
                self._was = {str(k): float(v) for k, v in json.loads(self.note.read_text(encoding="utf-8")).items()}
            self.back()
            with contextlib.suppress(OSError):
                self.note.unlink(missing_ok=True)


# ---------------------------------------------------------------- what is playing


@dataclass(frozen=True)
class Playing:
    """A player that Windows knows: a browser with a video, Spotify, the media player."""

    title: str
    by: str
    program: str
    plays: bool
    can_next: bool = True
    can_previous: bool = True


_players = ThreadPoolExecutor(1, "sky-players")  # Windows lets only a thread without windows wait for an answer


def _asked(work: Callable[[], Any], otherwise: Any) -> Any:
    try:
        return _players.submit(work).result(timeout=4)
    except (ImportError, TimeoutError, *_FAILS):
        return otherwise


def _sessions() -> list[Any]:
    """The players, the one that plays first, and then the one that Windows would choose."""
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

    manager = Manager.request_async().get()
    current = manager.get_current_session()
    first = current.source_app_user_model_id if current else ""
    return sorted(manager.get_sessions(), key=lambda s: (not _plays(s), s.source_app_user_model_id != first))


def _plays(session: Any) -> bool:
    return int(session.get_playback_info().playback_status) == 4


def _told(session: Any) -> Playing:
    title = by = ""
    with contextlib.suppress(*_FAILS):
        words = session.try_get_media_properties_async().get()
        title, by = str(words.title or ""), str(words.artist or "")
    can = session.get_playback_info().controls
    return Playing(title, by, str(session.source_app_user_model_id or ""), _plays(session), bool(can.is_next_enabled), bool(can.is_previous_enabled))


def players() -> list[Playing] | None:
    """None: this Windows cannot tell."""
    return _asked(lambda: [_told(s) for s in _sessions()], None)  # type: ignore[no-any-return]


_WISH = {"pause": "try_pause_async", "play": "try_play_async", "next": "try_skip_next_async", "previous": "try_skip_previous_async"}


def media(do: str) -> bool:
    """Tell the player that plays (for "play": the one that was paused). True if it took it."""

    def work() -> bool:
        every = _sessions()
        fits = [s for s in every if _plays(s)] if do != "play" else [s for s in every if not _plays(s)]
        chosen = fits or (every if do in ("next", "previous") else [])
        return bool(chosen) and bool(getattr(chosen[0], _WISH[do])().get())

    return bool(_asked(work, False))


def pause_all() -> int:
    """Before something new is played: two songs at once are no music."""

    def work() -> int:
        return sum(bool(s.try_pause_async().get()) for s in _sessions() if _plays(s))

    return int(_asked(work, 0))


def is_playing(seconds: float = 0.4) -> bool:
    """Does the PC make sound now? Asked for a short time, because every song has pauses."""
    ends = time.monotonic() + seconds
    while level() < HEARD:
        if time.monotonic() > ends:
            return False
        time.sleep(0.05)
    return True


# ------------------------------------------------------------------- the screen


def brightness(change: int = 0, to: int | None = None) -> int | None:
    """Of the screen of a laptop, or of a monitor that can be told by its cable. None: it cannot be changed from here."""
    return _of_laptop(change, to) if (now := _of_monitors(change, to)) is None else now


def _of_monitors(change: int, to: int | None) -> int | None:
    class Monitor(ctypes.Structure):
        _fields_ = [("handle", c_void_p), ("name", ctypes.c_wchar * 128)]

    def work() -> int | None:
        screens, found = ctypes.WinDLL("dxva2"), None  # type: ignore[attr-defined,unused-ignore]
        user32 = ctypes.WinDLL("user32")  # type: ignore[attr-defined,unused-ignore]
        user32.MonitorFromWindow.restype = c_void_p
        user32.MonitorFromWindow.argtypes = (c_void_p, c_uint)
        for name in ("GetNumberOfPhysicalMonitorsFromHMONITOR", "GetPhysicalMonitorsFromHMONITOR", "GetMonitorBrightness", "SetMonitorBrightness", "DestroyPhysicalMonitor"):
            getattr(screens, name).argtypes = None
        where, count = c_void_p(user32.MonitorFromWindow(user32.GetForegroundWindow(), 1)), c_uint()
        if not screens.GetNumberOfPhysicalMonitorsFromHMONITOR(where, ctypes.byref(count)) or not count.value:
            return None
        every = (Monitor * count.value)()
        if not screens.GetPhysicalMonitorsFromHMONITOR(where, count, every):
            return None
        for one in every:
            handle, low, now, high = c_void_p(one.handle), c_uint(), c_uint(), c_uint()
            if screens.GetMonitorBrightness(handle, ctypes.byref(low), ctypes.byref(now), ctypes.byref(high)) and high.value > low.value:
                span = high.value - low.value
                share = to if to is not None else round(100 * (now.value - low.value) / span) + change
                share = min(max(share, 5), 100)
                if screens.SetMonitorBrightness(handle, c_uint(low.value + round(span * share / 100))):
                    found = share
            screens.DestroyPhysicalMonitor(handle)
        return found

    return _quietly(work)  # type: ignore[no-any-return]


def _of_laptop(change: int, to: int | None) -> int | None:
    import subprocess

    want = f"{int(to)}" if to is not None else f"($b.CurrentBrightness + ({int(change)}))"
    script = (
        "$b = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop | Select-Object -First 1; "
        f"$n = [Math]::Max(5, [Math]::Min(100, {want})); "
        "Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout=[uint32]1; Brightness=[byte]$n} | Out-Null; $n"
    )

    def work() -> int | None:
        run = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=12, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        said = run.stdout.strip()
        return int(float(said)) if run.returncode == 0 and said else None

    try:
        return _quietly(work)  # type: ignore[no-any-return]
    except subprocess.TimeoutExpired:
        return None
