"""Global keyboard and mouse hooks: the hotkey, Esc Esc to stop, and pausing when the user moves the mouse."""

from __future__ import annotations

import ctypes
import threading
import time
from collections.abc import Callable
from ctypes import wintypes

from . import winapi
from .inputs import SKY_SIGNATURE, VK

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class _KeyboardEvent(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MouseEvent(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


_user32.SetWindowsHookExW.restype = wintypes.HHOOK
_user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
_user32.CallNextHookEx.restype = LRESULT
_user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
_user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
_user32.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE
_kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)

_WM_KEYDOWN, _WM_KEYUP, _WM_SYSKEYDOWN, _WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
_WM_MOUSEMOVE, _WM_MOUSEWHEEL, _WM_QUIT = 0x0200, 0x020A, 0x0012
_AGAIN = 0x8001  # a message of our own: set the hooks anew
RENEW = 30.0  # seconds between two tries
_WM_BUTTONS = (0x0201, 0x0204, 0x0207)
_INJECTED_KEY, _INJECTED_MOUSE = 0x10, 0x01
_MODIFIER_VKS = {0x10: "shift", 0xA0: "shift", 0xA1: "shift", 0x11: "ctrl", 0xA2: "ctrl",
                 0xA3: "ctrl", 0x12: "alt", 0xA4: "alt", 0xA5: "alt", 0x5B: "win", 0x5C: "win"}  # fmt: skip


def parse_hotkey(combo: str) -> tuple[frozenset[str], int]:
    names = [p.strip().lower() for p in combo.split("+") if p.strip()]
    modifiers = frozenset({"control": "ctrl", "windows": "win"}.get(n, n) for n in names[:-1])
    if not names or names[-1] not in VK:
        raise ValueError(f"Unknown hotkey {combo!r}")
    return modifiers, VK[names[-1]]


class GlobalHooks:
    """Runs low-level hooks on their own thread. Callbacks must return quickly.

    on_hotkey: the summon hotkey was pressed (it is swallowed).
    on_double_escape: Esc was pressed twice within a second.
    on_user_mouse: the user (not Sky Agent) moves the mouse to a point; on_user_click, on_user_scroll: likewise.
    on_user_key: the user pressed a key (not Esc and not the hotkey).
    """

    def __init__(
        self,
        hotkey: str,
        on_hotkey: Callable[[], object],
        on_double_escape: Callable[[], object],
        on_user_mouse: Callable[[int, int], object],
        on_user_key: Callable[[], object],
        on_user_scroll: Callable[[], object] = lambda: None,
        on_user_click: Callable[[], object] = lambda: None,
    ) -> None:
        self.hotkey = parse_hotkey(hotkey)
        self.on_hotkey = on_hotkey
        self.on_double_escape = on_double_escape
        self.on_user_mouse = on_user_mouse
        self.on_user_key = on_user_key
        self.on_user_scroll = on_user_scroll
        self.on_user_click = on_user_click
        self._held: set[str] = set()
        self._last_escape = 0.0
        self._thread_id = 0
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._seen = self._renewed = time.monotonic()  # when Windows last told us of a key or the mouse; when the hooks were set
        # Keep references so the callbacks are not garbage collected.
        self._keyboard_proc = HOOKPROC(self._keyboard)
        self._mouse_proc = HOOKPROC(self._mouse)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="sky-hooks", daemon=True)
        self._thread.start()
        self._ready.wait(3)

    def stop(self) -> None:
        if self._thread_id:
            _user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)

    def check(self) -> None:
        """Windows takes hooks away without a word if this PC was too busy once, or slept. Then Esc Esc would do nothing:
        if there was input that we were not told of, they are set anew."""
        now = time.monotonic()
        if self._thread is None or not self._thread.is_alive():
            self._ready.clear()
            self.start()
        elif now - winapi.idle_seconds() > self._seen + 2 and now - self._renewed > RENEW:
            self._renewed = now
            _user32.PostThreadMessageW(self._thread_id, _AGAIN, 0, 0)

    def _loop(self) -> None:
        self._thread_id = _kernel32.GetCurrentThreadId()
        module = _kernel32.GetModuleHandleW(None)

        def both() -> tuple[int, int]:
            self._held.clear()
            return _user32.SetWindowsHookExW(13, self._keyboard_proc, module, 0), _user32.SetWindowsHookExW(14, self._mouse_proc, module, 0)

        keyboard, mouse = both()
        self._ready.set()
        message = wintypes.MSG()
        try:
            while _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == _AGAIN:
                    for hook in (keyboard, mouse):
                        if hook:
                            _user32.UnhookWindowsHookEx(hook)
                    keyboard, mouse = both()
                    continue
                _user32.TranslateMessage(ctypes.byref(message))
                _user32.DispatchMessageW(ctypes.byref(message))
        finally:
            for hook in (keyboard, mouse):
                if hook:
                    _user32.UnhookWindowsHookEx(hook)

    def _keyboard(self, code: int, wparam: int, lparam: int) -> int:
        self._seen = time.monotonic()
        try:
            if code == 0:
                event = ctypes.cast(lparam, ctypes.POINTER(_KeyboardEvent)).contents
                ours = event.dwExtraInfo == SKY_SIGNATURE
                down = wparam in (_WM_KEYDOWN, _WM_SYSKEYDOWN)
                up = wparam in (_WM_KEYUP, _WM_SYSKEYUP)
                modifier = _MODIFIER_VKS.get(event.vkCode)
                if not ours and modifier:
                    if down:
                        self._held.add(modifier)
                    elif up:
                        self._held.discard(modifier)
                elif not ours and down:
                    modifiers, vk = self.hotkey
                    if event.vkCode == vk and self._held == set(modifiers):
                        threading.Thread(target=self.on_hotkey, daemon=True).start()
                        return 1  # Swallow it so the app in front does not see it.
                    if event.vkCode == 0x1B:
                        now = time.monotonic()
                        if now - self._last_escape < 1.0:
                            self._last_escape = 0.0
                            threading.Thread(target=self.on_double_escape, daemon=True).start()
                        else:
                            self._last_escape = now
                    elif not event.flags & _INJECTED_KEY:
                        self.on_user_key()
        except Exception:  # noqa: BLE001 - a hook must never raise into Windows.
            pass
        return _user32.CallNextHookEx(None, code, wparam, lparam)

    def _mouse(self, code: int, wparam: int, lparam: int) -> int:
        self._seen = time.monotonic()
        try:
            if code == 0:
                event = ctypes.cast(lparam, ctypes.POINTER(_MouseEvent)).contents
                if event.dwExtraInfo != SKY_SIGNATURE and not event.flags & _INJECTED_MOUSE:
                    if wparam == _WM_MOUSEMOVE:
                        self.on_user_mouse(event.pt.x, event.pt.y)
                    elif wparam == _WM_MOUSEWHEEL:
                        self.on_user_scroll()
                    elif wparam in _WM_BUTTONS:
                        self.on_user_click()
        except Exception:  # noqa: BLE001
            pass
        return _user32.CallNextHookEx(None, code, wparam, lparam)
