"""Act on a window without the user's mouse, keyboard or focus.

Buttons and fields are operated through UI Automation, and simple keys are posted to the
window. What cannot be done this way raises, so that nothing lands in the wrong window.
"""

from __future__ import annotations

import contextlib
import ctypes
import threading
import time
from collections.abc import Iterator
from ctypes import wintypes
from typing import Any

import comtypes

from . import inputs, screen, winapi
from .inputs import MODIFIERS, VK, Control
from .winapi import user32

_INVOKE, _VALUE, _SCROLL, _EXPAND, _SELECT, _TOGGLE, _LEGACY = 10000, 10002, 10004, 10005, 10010, 10015, 10018
_WM_GETTEXTLENGTH, _WM_KEYDOWN, _WM_KEYUP, _WM_CHAR, _WM_MOUSEWHEEL, _WM_MOUSEHWHEEL = (
    0x000E, 0x0100, 0x0101, 0x0102, 0x020A, 0x020E,
)  # fmt: skip
_EM_SETSEL, _EM_REPLACESEL = 0x00B1, 0x00C2
_HAND_OVER = " Switch to Drive mode for this."


class NotPossible(RuntimeError):
    """This needs the real mouse or keyboard."""


class _GuiThreadInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT),
    ]  # fmt: skip


winapi._declare(user32.GetGUIThreadInfo, wintypes.BOOL, wintypes.DWORD, ctypes.POINTER(_GuiThreadInfo))
winapi._declare(user32.PostMessageW, wintypes.BOOL, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
winapi._declare(
    user32.SendMessageTimeoutW, ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
    ctypes.c_void_p, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
)  # fmt: skip


def _pattern(element: Any, pattern_id: int, name: str) -> Any:
    try:
        unknown = element.GetCurrentPattern(pattern_id)
        return unknown.QueryInterface(getattr(screen.uia_core(), name)) if unknown else None
    except (comtypes.COMError, ValueError, AttributeError):
        return None


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def _seconds_since_input() -> float:
    info = _LastInput(cbSize=ctypes.sizeof(_LastInput))
    user32.GetLastInputInfo(ctypes.byref(info))
    return ((winapi.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def _give_back(hwnd: int) -> None:
    """Return the focus at once, without the Alt tap that would open a menu in the user's app."""
    # Windows only lets the program that sent the latest input change the front window; a mouse
    # event of zero distance gives us that right and does not move the pointer.
    inputs._send(inputs._mouse(0x0001, 0, 0))
    front = winapi.foreground_window()
    this, other = winapi.kernel32.GetCurrentThreadId(), user32.GetWindowThreadProcessId(front, None)
    attached = bool(other and other != this and user32.AttachThreadInput(this, other, True))
    try:
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(this, other, False)


@contextlib.contextmanager
def keeping_focus(target: int, control: Control) -> Iterator[None]:
    """Act on ``target`` while the user works elsewhere.

    Browsers bring themselves to the front about 25 ms after a control in them is used.
    So: wait for a gap in the user's typing, and hand the focus back the moment it is taken.
    """
    user_window = winapi.root_window(winapi.foreground_window())
    if not user_window or user_window == winapi.root_window(target):
        yield
        return
    deadline = time.monotonic() + 5
    while _seconds_since_input() < 0.4 and time.monotonic() < deadline:
        control.sleep(0.05)
    finished = threading.Event()
    pid = winapi.window_pid(target)

    def watch() -> None:
        end = None
        while end is None or time.monotonic() < end:
            front = winapi.root_window(winapi.foreground_window())
            if front and front != user_window and winapi.window_pid(front) == pid:
                _give_back(user_window)
            if end is None and finished.is_set():
                end = time.monotonic() + 0.3  # the window may react a little later
            time.sleep(0.002)

    watcher = threading.Thread(target=watch, name="sky-focus", daemon=True)
    watcher.start()
    try:
        yield
    finally:
        finished.set()
        watcher.join(1)


def click(hwnd: int, element: screen.Element, control: Control, double: bool = False) -> str:
    """Press, tick, select or open ``element``. Returns how it was done."""
    control.checkpoint()
    live = screen.live(hwnd, element)
    invoke = (_INVOKE, "IUIAutomationInvokePattern", lambda p: p.Invoke(), "pressed")
    select = (_SELECT, "IUIAutomationSelectionItemPattern", lambda p: p.Select(), "selected")
    toggle = (_TOGGLE, "IUIAutomationTogglePattern", lambda p: p.Toggle(), "switched")
    # A single click on a file, row or tab selects it; Invoke would open it.
    rows = element.kind in ("listitem", "treeitem", "dataitem", "tab", "radio") and not double
    for pattern_id, name, act, done in (select, invoke, toggle) if rows else (invoke, toggle, select):
        if pattern := _pattern(live, pattern_id, name):
            act(pattern)
            return done
    if pattern := _pattern(live, _EXPAND, "IUIAutomationExpandCollapsePattern"):
        if pattern.CurrentExpandCollapseState == 1:
            pattern.Collapse()
            return "closed"
        pattern.Expand()
        return "opened"
    if element.editable or element.kind in ("edit", "document"):
        raise NotPossible("In Background mode, fill a field with type_text and its id instead of clicking it.")
    pattern = _pattern(live, _LEGACY, "IUIAutomationLegacyIAccessiblePattern")
    if pattern and pattern.CurrentDefaultAction:
        pattern.DoDefaultAction()
        return "pressed"
    raise NotPossible(f"{element.label()} cannot be pressed in the background." + _HAND_OVER)


def set_text(hwnd: int, element: screen.Element, text: str, replace: bool, control: Control) -> None:
    """Add ``text`` to a field (or replace its contents) without focusing it."""
    control.checkpoint()
    if element.password:
        raise NotPossible("Password fields are never filled in.")
    live = screen.live(hwnd, element)
    native = live.CurrentNativeWindowHandle or 0
    kind = (winapi.class_name(native) if native else "").lower()
    if native and ("richedit" in kind or kind == "edit"):  # Notepad and classic Windows fields
        end = _send(native, _WM_GETTEXTLENGTH, 0, None)
        _send(native, _EM_SETSEL, 0 if replace else end, ctypes.c_void_p(end))
        buffer = ctypes.create_unicode_buffer(text.replace("\r\n", "\n").replace("\n", "\r\n"))
        _send(native, _EM_REPLACESEL, 1, ctypes.cast(buffer, ctypes.c_void_p))
        return
    pattern = _pattern(live, _VALUE, "IUIAutomationValuePattern")
    if pattern is None or pattern.CurrentIsReadOnly:
        raise NotPossible(f"{element.label()} cannot be filled in the background." + _HAND_OVER)
    before = "" if replace else str(pattern.CurrentValue or "")
    if before.strip() == element.name.strip() or not before.strip(" \n\ufeff\u200b"):
        before = ""  # editors that report their placeholder as the text
    wanted = before + text
    pattern.SetValue(wanted)
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        if "".join(str(pattern.CurrentValue or "").split()) == "".join(wanted.split()):
            return
        time.sleep(0.05)
    raise NotPossible(f"{element.label()} did not accept the text in the background." + _HAND_OVER)


def _send(hwnd: int, message: int, wparam: int, lparam: Any) -> int:
    result = ctypes.c_size_t()
    if not user32.SendMessageTimeoutW(hwnd, message, wparam, lparam, 0x0002, 3000, ctypes.byref(result)):
        raise NotPossible("The window does not respond.")
    return result.value


def _focused_child(hwnd: int) -> int:
    """The control inside ``hwnd`` that has that window's keyboard focus."""
    info = _GuiThreadInfo(cbSize=ctypes.sizeof(_GuiThreadInfo))
    thread = user32.GetWindowThreadProcessId(hwnd, None)
    if user32.GetGUIThreadInfo(thread, ctypes.byref(info)) and info.hwndFocus:
        if winapi.root_window(info.hwndFocus) == winapi.root_window(hwnd):
            return int(info.hwndFocus)
    return hwnd


def press(hwnd: int, keys: str, control: Control, times: int = 1) -> None:
    """Post a single key to the window. Shortcuts need the real keyboard."""
    parts = [p for p in keys.lower().replace(" ", "").split("+") if p]
    if len(parts) != 1 or parts[0] in MODIFIERS or VK.get(parts[0], 0) >= 0xA6 and VK.get(parts[0], 0) <= 0xB7:
        raise NotPossible(f"{keys} cannot be sent in the background." + _HAND_OVER)
    if _is_browser(hwnd):
        raise NotPossible("Browsers ignore keys while they are in the background: use the page's buttons." + _HAND_OVER)
    vk = VK[parts[0]]
    target = _focused_child(hwnd)
    scan = user32.MapVirtualKeyW(vk, 0)
    extended = 0x01000000 if vk in (0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E) else 0
    down = 1 | scan << 16 | extended
    for _ in range(times):
        control.checkpoint()
        user32.PostMessageW(target, _WM_KEYDOWN, vk, down)
        time.sleep(0.02)
        user32.PostMessageW(target, _WM_KEYUP, vk, ctypes.c_ssize_t(down | 0xC0000000).value)
        time.sleep(0.03)


def scroll(hwnd: int, x: int, y: int, notches: int, control: Control, horizontal: bool = False) -> None:
    """Scroll at a point of the window; positive notches scroll down (or right)."""
    target = _child_at(hwnd, x, y)
    sign = 1 if horizontal else -1
    step = sign * 120 * (1 if notches > 0 else -1)
    position = (y & 0xFFFF) << 16 | (x & 0xFFFF)
    message = _WM_MOUSEHWHEEL if horizontal else _WM_MOUSEWHEEL
    for _ in range(abs(notches)):
        control.checkpoint()
        user32.PostMessageW(target, message, (step & 0xFFFF) << 16, ctypes.c_int32(position).value)
        time.sleep(0.03)


winapi._declare(user32.ScreenToClient, wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.POINT))
winapi._declare(user32.RealChildWindowFromPoint, wintypes.HWND, wintypes.HWND, wintypes.POINT)


def _child_at(hwnd: int, x: int, y: int) -> int:
    """The innermost visible child window at a screen point, even if another window covers it."""
    current = hwnd
    for _ in range(12):
        point = wintypes.POINT(x, y)
        user32.ScreenToClient(current, ctypes.byref(point))
        child = user32.RealChildWindowFromPoint(current, point)
        if not child or child == current:
            break
        current = child
    return current


winapi._declare(
    user32.SetWindowPos, wintypes.BOOL, wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, wintypes.UINT,
)  # fmt: skip


def _is_browser(hwnd: int) -> bool:
    return winapi.class_name(hwnd).startswith(("Chrome_WidgetWin", "MozillaWindow"))


def covered(hwnd: int) -> bool:
    """True if no part of the window can be seen (checked at a grid of points)."""
    r = winapi.window_rect(hwnd)
    for row in range(1, 16):
        for column in range(1, 16):
            point = wintypes.POINT(r.left + r.width * column // 16, r.top + r.height * row // 16)
            if winapi.root_window(user32.WindowFromPoint(point) or 0) == hwnd:
                return False
    return True


@contextlib.contextmanager
def visible(hwnd: int) -> Iterator[None]:
    """Browsers stop updating a page that is completely covered by other windows.

    Such a window is shown for a moment, without the focus, and then put back behind the
    user's window. Nothing happens if any part of it can be seen.
    """
    user_window = winapi.root_window(winapi.foreground_window())
    if user_window == hwnd or not _is_browser(hwnd) or not covered(hwnd):
        yield
        return
    keep = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
    user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, keep)
    try:
        time.sleep(0.35)  # the page needs this long to notice and catch up
        yield
    finally:
        user32.SetWindowPos(hwnd, wintypes.HWND(-2), 0, 0, 0, 0, keep)
        user32.SetWindowPos(hwnd, user_window, 0, 0, 0, 0, keep)


def read_page(hwnd: int) -> screen.Observation:
    """Read the window; if its web page has never been read, bring it to the front once for that.

    Browsers only make a page readable when it is first asked for while in front. From then
    on it can be read behind other windows too.
    """
    show_without_focus(hwnd)
    with visible(hwnd):
        seen = screen.observe(hwnd, settle_browser=False)
    if not _is_browser(hwnd) or any(e.kind == "document" for e in seen.elements):
        return seen
    user_window = winapi.root_window(winapi.foreground_window())
    winapi.focus_window(hwnd, timeout=1)
    try:
        return screen.observe(hwnd)
    finally:
        if user_window and user_window != hwnd:
            _give_back(user_window)


def show_without_focus(hwnd: int) -> None:
    """A minimized window has no controls to read: restore it behind the others."""
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
        time.sleep(0.3)
