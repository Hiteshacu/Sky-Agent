"""Thin ctypes wrappers for the Win32 calls Sky Agent needs."""

from __future__ import annotations

import ctypes
import time
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any, NamedTuple

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
shcore = ctypes.WinDLL("shcore")

HWND, UINT, DWORD, BOOL, INT = wintypes.HWND, wintypes.UINT, wintypes.DWORD, wintypes.BOOL, ctypes.c_int
WNDENUMPROC = ctypes.WINFUNCTYPE(BOOL, HWND, wintypes.LPARAM)


def _declare(function: Any, restype: Any, *argtypes: Any) -> None:
    function.restype = restype
    function.argtypes = argtypes


class MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", DWORD)]


_declare(user32.GetForegroundWindow, HWND)
_declare(user32.SetForegroundWindow, BOOL, HWND)
_declare(user32.BringWindowToTop, BOOL, HWND)
_declare(user32.ShowWindow, BOOL, HWND, INT)
_declare(user32.ShowWindowAsync, BOOL, HWND, INT)
_declare(user32.IsIconic, BOOL, HWND)
_declare(user32.IsWindow, BOOL, HWND)
_declare(user32.IsWindowVisible, BOOL, HWND)
_declare(user32.GetWindowTextLengthW, INT, HWND)
_declare(user32.GetWindowTextW, INT, HWND, wintypes.LPWSTR, INT)
_declare(user32.GetClassNameW, INT, HWND, wintypes.LPWSTR, INT)
_declare(user32.GetWindowLongW, wintypes.LONG, HWND, INT)
_declare(user32.GetWindowRect, BOOL, HWND, ctypes.POINTER(wintypes.RECT))
_declare(user32.GetAncestor, HWND, HWND, UINT)
_declare(user32.GetWindowThreadProcessId, DWORD, HWND, ctypes.POINTER(DWORD))
_declare(user32.AttachThreadInput, BOOL, DWORD, DWORD, BOOL)
_declare(user32.EnumWindows, BOOL, WNDENUMPROC, wintypes.LPARAM)
_declare(user32.EnumChildWindows, BOOL, HWND, WNDENUMPROC, wintypes.LPARAM)
_declare(user32.SendMessageTimeoutW, wintypes.LPARAM, HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT, ctypes.c_void_p)
_declare(user32.GetDlgCtrlID, INT, HWND)
_declare(user32.GetDlgItem, HWND, HWND, INT)
_declare(user32.WindowFromPoint, HWND, wintypes.POINT)
_declare(user32.ScreenToClient, BOOL, HWND, ctypes.POINTER(wintypes.POINT))
_declare(user32.GetCursorPos, BOOL, ctypes.POINTER(wintypes.POINT))
_declare(user32.GetSystemMetrics, INT, INT)
_declare(user32.MonitorFromWindow, wintypes.HANDLE, HWND, DWORD)
_declare(user32.SetWindowPos, BOOL, HWND, HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
_declare(user32.MonitorFromPoint, wintypes.HANDLE, wintypes.POINT, DWORD)
_declare(user32.GetMonitorInfoW, BOOL, wintypes.HANDLE, ctypes.POINTER(MonitorInfo))
_declare(user32.SetThreadDpiAwarenessContext, ctypes.c_void_p, ctypes.c_void_p)
_declare(user32.SetProcessDpiAwarenessContext, BOOL, ctypes.c_void_p)
_declare(user32.GetDpiForWindow, UINT, HWND)
_declare(user32.GetAsyncKeyState, ctypes.c_short, INT)
_declare(user32.AllowSetForegroundWindow, BOOL, DWORD)
_declare(kernel32.GetCurrentThreadId, DWORD)
_declare(kernel32.GetCurrentProcessId, DWORD)
_declare(kernel32.OpenProcess, wintypes.HANDLE, DWORD, BOOL, DWORD)
_declare(kernel32.CloseHandle, BOOL, wintypes.HANDLE)
_declare(
    kernel32.QueryFullProcessImageNameW,
    BOOL,
    wintypes.HANDLE,
    DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(DWORD),
)
_declare(dwmapi.DwmGetWindowAttribute, ctypes.c_long, HWND, DWORD, ctypes.c_void_p, DWORD)

_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)


class Rect(NamedTuple):
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2

    def contains(self, x: float, y: float) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


@dataclass(frozen=True, slots=True)
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    process: str  # executable name, lower case, e.g. "chrome.exe"
    pid: int


def make_process_dpi_aware() -> None:
    """Call once at startup, before any window is created."""
    if not user32.SetProcessDpiAwarenessContext(_PER_MONITOR_AWARE_V2):
        try:
            shcore.SetProcessDpiAwareness(2)
        except OSError:
            pass


@contextmanager
def physical_pixels() -> Iterator[None]:
    """Make this thread per-monitor DPI aware so every API uses physical pixels."""
    previous = user32.SetThreadDpiAwarenessContext(_PER_MONITOR_AWARE_V2)
    try:
        yield
    finally:
        if previous:
            user32.SetThreadDpiAwarenessContext(previous)


def window_text(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(user32.GetWindowTextLengthW(hwnd) + 1)
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value


def class_name(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, len(buffer))
    return buffer.value


def window_pid(hwnd: int) -> int:
    pid = DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def process_name(pid: int) -> str:
    process_query_limited_information = 0x1000
    handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
    if not handle:
        return ""
    try:
        size = DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value.rsplit("\\", 1)[-1].lower()
        return ""
    finally:
        kernel32.CloseHandle(handle)


def window_info(hwnd: int) -> WindowInfo:
    pid = window_pid(hwnd)
    return WindowInfo(hwnd, window_text(hwnd), class_name(hwnd), process_name(pid), pid)


def root_window(hwnd: int) -> int:
    ga_root = 2
    return user32.GetAncestor(hwnd, ga_root) or hwnd


def foreground_window() -> int:
    return user32.GetForegroundWindow() or 0


def window_rect(hwnd: int) -> Rect:
    rect = wintypes.RECT()
    dwmwa_extended_frame_bounds = 9
    # The visible frame excludes the invisible resize borders of Windows 10/11.
    if dwmapi.DwmGetWindowAttribute(
        hwnd, dwmwa_extended_frame_bounds, ctypes.byref(rect), ctypes.sizeof(rect)
    ):
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return Rect(rect.left, rect.top, rect.right, rect.bottom)


def is_cloaked(hwnd: int) -> bool:
    cloaked = DWORD()
    dwmwa_cloaked = 14
    dwmapi.DwmGetWindowAttribute(hwnd, dwmwa_cloaked, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return bool(cloaked.value)


def is_app_window(hwnd: int) -> bool:
    """True for windows that would show in Alt+Tab."""
    gwl_exstyle, ws_ex_toolwindow = -20, 0x80
    return bool(
        user32.IsWindowVisible(hwnd)
        and user32.GetWindowTextLengthW(hwnd)
        and not user32.GetWindowLongW(hwnd, gwl_exstyle) & ws_ex_toolwindow
        and not is_cloaked(hwnd)
    )


def recording_toolbar(hwnd: int) -> bool:
    return bool(hwnd and window_text(hwnd).strip().casefold() in {"recording toolbar", "screen recording toolbar"})


def is_desktop(hwnd: int) -> bool:
    """The desktop with its icons, behind all windows."""
    return bool(hwnd) and class_name(hwnd) in ("Progman", "WorkerW")


def app_windows() -> list[WindowInfo]:
    """List application windows from front to back."""
    found: list[int] = []

    @WNDENUMPROC
    def collect(hwnd: int, _: int) -> bool:
        if is_app_window(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(collect, 0)
    return [window_info(hwnd) for hwnd in found]


def popups(hwnd: int) -> list[int]:
    """The menus and drop-down lists a window has open: small windows of their own that belong to it."""
    found: list[int] = []
    pid, gw_owner = window_pid(hwnd), 4

    @WNDENUMPROC
    def collect(other: int, _: int) -> bool:
        if other != hwnd and user32.IsWindowVisible(other) and not is_cloaked(other):
            menu = class_name(other) == "#32768"
            if (menu and window_pid(other) == pid or user32.GetWindow(other, gw_owner) == hwnd and not is_app_window(other)):
                r = window_rect(other)
                if r.width > 40 and r.height > 20:
                    found.append(other)
        return True

    user32.EnumWindows(collect, 0)
    return found[:4]


def ask_for_contents(hwnd: int) -> None:
    """Ask a browser once more to describe its page, as screen readers do. Sometimes it only tells about its buttons."""
    for child in children(hwnd):
        if class_name(child) == "Chrome_RenderWidgetHostHWND":
            user32.SendMessageTimeoutW(child, 0x003D, 0, -4, 2, 200, None)  # WM_GETOBJECT for the whole page


def children(hwnd: int) -> list[int]:
    """Every window inside a window, at any depth."""
    found: list[int] = []

    @WNDENUMPROC
    def collect(child: int, _: int) -> bool:
        found.append(child)
        return True

    user32.EnumChildWindows(hwnd, collect, 0)
    return found


def control_text(hwnd: int) -> str:
    """What stands in a box of another program, asked from the box itself. Nothing if it does not answer."""
    buffer, size = ctypes.create_unicode_buffer(4096), ctypes.c_size_t()
    user32.SendMessageTimeoutW(hwnd, 0x000D, 4096, ctypes.addressof(buffer), 2, 1000, ctypes.byref(size))  # WM_GETTEXT
    return buffer.value


def box_in(hwnd: int, control: int, name: str) -> int:
    """The box to write in that belongs to a numbered field of a window, such as "File name" in the window "Open"."""
    for child in children(hwnd):
        if class_name(child) == name and user32.GetDlgCtrlID(child) == control:
            return next((c for c in children(child) if class_name(c) == "Edit"), 0)
    return 0


def monitor_rect_for_window(hwnd: int) -> Rect:
    monitor_defaulttonearest = 2
    info = MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
    monitor = user32.MonitorFromWindow(hwnd, monitor_defaulttonearest)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return virtual_screen()  # the window has just been closed
    r = info.rcMonitor
    return Rect(r.left, r.top, r.right, r.bottom)


def cursor_pos() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def virtual_screen() -> Rect:
    left, top, width, height = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    return Rect(left, top, left + width, top + height)


def focus_window(hwnd: int, timeout: float = 2.0) -> bool:
    """Bring a window to the front, working around Windows' focus-stealing rules."""
    sw_restore, sw_show = 9, 5
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, sw_restore)
    else:
        user32.ShowWindow(hwnd, sw_show)
    current = foreground_window()
    this_thread = kernel32.GetCurrentThreadId()
    other_thread = user32.GetWindowThreadProcessId(current, None) if current else 0
    attached = bool(other_thread and other_thread != this_thread) and bool(
        user32.AttachThreadInput(this_thread, other_thread, True)
    )
    try:
        user32.BringWindowToTop(hwnd)
        if not user32.SetForegroundWindow(hwnd):
            # Windows lets the process that sent the last input take the focus,
            # so a harmless Alt tap makes the second attempt succeed.
            vk_menu, keyeventf_keyup = 0x12, 0x0002
            user32.keybd_event(vk_menu, 0, 0, 0)
            user32.keybd_event(vk_menu, 0, keyeventf_keyup, 0)
            user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(this_thread, other_thread, False)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if root_window(foreground_window()) == root_window(hwnd):
            return True
        time.sleep(0.05)
    return False


def own_process_id() -> int:
    return kernel32.GetCurrentProcessId()


# ------------------------------------------------------------- a window's app id


class _Guid(ctypes.Structure):
    _fields_ = [("a", DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]


class _Key(ctypes.Structure):
    _fields_ = [("format", _Guid), ("id", DWORD)]


class _Variant(ctypes.Structure):
    _fields_ = [("kind", wintypes.WORD), ("reserved", wintypes.WORD * 3), ("pointer", ctypes.c_void_p), ("more", ctypes.c_void_p)]


def _guid(text: str) -> _Guid:
    result = _Guid()
    ctypes.windll.ole32.CLSIDFromString(text, ctypes.byref(result))
    return result


def app_id(hwnd: int) -> str | None:
    """The window's AppUserModelID: tells which profile a browser window belongs to."""
    ctypes.windll.ole32.CoInitialize(None)
    store = ctypes.c_void_p()
    interface = _guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")  # IPropertyStore
    if ctypes.windll.shell32.SHGetPropertyStoreForWindow(HWND(hwnd), ctypes.byref(interface), ctypes.byref(store)) or not store:
        return None
    table = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0] or 0, ctypes.POINTER(ctypes.c_void_p))
    key, value = _Key(_guid("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5), _Variant()
    try:
        get = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_Key), ctypes.POINTER(_Variant))(table[5] or 0)
        if get(store, ctypes.byref(key), ctypes.byref(value)) or value.kind != 31:  # VT_LPWSTR
            return None
        return ctypes.cast(value.pointer, ctypes.c_wchar_p).value
    finally:
        ctypes.windll.ole32.PropVariantClear(ctypes.byref(value))
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2] or 0)(store)


def window_open(hwnd: int) -> bool:
    return bool(user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd))


def ask_to_close(hwnd: int) -> bool:
    """What a click on the window's own close button does. False if Windows refuses it (a program with more rights)."""
    ctypes.set_last_error(0)
    wm_close = 0x0010
    if user32.PostMessageW(hwnd, wm_close, 0, 0):
        return True
    return not user32.IsWindow(hwnd)


def is_blocked(hwnd: int) -> bool:
    """A question of its own stands before this window: it takes no input until that is answered."""
    return not user32.IsWindowEnabled(hwnd)


def show_window(hwnd: int, how: str) -> None:
    """minimize | maximize | restore | left | right (that half of its screen, above the taskbar)"""
    if how in ("left", "right"):
        info = MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
        user32.ShowWindow(hwnd, 9)
        if user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info)):
            r = info.rcWork
            half = (r.right - r.left) // 2
            user32.SetWindowPos(hwnd, 0, r.left + (half if how == "right" else 0), r.top, half, r.bottom - r.top, 0x0004 | 0x0040)  # keeps its place in the pile
        return
    user32.ShowWindow(hwnd, {"minimize": 6, "maximize": 3}.get(how, 9))


def power() -> tuple[int, bool] | None:
    """Battery percentage and whether it is charging; None without a battery."""

    class Status(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte), ("a", DWORD), ("b", DWORD)]

    status = Status()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)) or status.percent > 100:
        return None
    return int(status.percent), status.ac == 1


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", UINT), ("dwTime", DWORD)]


def idle_seconds() -> float:
    """Since the last key or movement of the mouse, whoever made it."""
    info = _LastInput(cbSize=ctypes.sizeof(_LastInput))
    user32.GetLastInputInfo(ctypes.byref(info))
    return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000
