"""Real mouse and keyboard input through SendInput.

Every function takes a ``Control`` so a run can be stopped (Esc Esc) or paused
(the user grabs the mouse) between any two input events.
"""

from __future__ import annotations

import contextlib
import ctypes
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from ctypes import wintypes

from . import winapi

MOVE_SECONDS = 0.18
SPEEDS = {"deliberate": 3.0, "balanced": 1.0, "fast": 0.35}  # how long pointer moves and pauses take
_pace = [1.0]


def set_speed(name: str) -> None:
    _pace[0] = SPEEDS.get(name, 1.0)


def pace() -> float:
    return _pace[0]


MOVE_STEPS = 14
KEY_INTERVAL = 0.008
KEY_HOLD = 0.004
UNICODE_INTERVAL = 0.03


class Stopped(Exception):
    """The user stopped the run."""


class Interrupted(RuntimeError):
    """The user had the mouse or keyboard in the middle of a click or while typing: look again, then repeat it."""


class Control:
    """Shared stop and pause state for one run."""

    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.resume_event = threading.Event()
        self.resume_event.set()
        self.by_user = False  # paused because the user took over; it goes on by itself
        self.takeovers = 0  # how often the user took the mouse or keyboard
        self.on_resume: Callable[[], object] = lambda: None
        self._whole = 0
        self._held = 0  # something short is done on the screen meanwhile; see together.py
        self._was_held = False
        self._resting = 0  # it waits, or thinks: nothing is touched on the screen
        self._wondering = 0
        self.replaced = False  # the user said something else while it was only thinking: no word about it
        self.waited = 0.0  # seconds spent waiting for the user or for an errand
        # A task that goes on until the user says something else, such as slow scrolling.
        self.easy = threading.Event()
        self.enough = threading.Event()
        self._messages: list[str] = []
        self._lock = threading.Lock()

    def tell(self, instruction: str) -> None:
        """Give the running task a new instruction from the user."""
        with self._lock:
            self._messages.append(instruction)

    @property
    def has_messages(self) -> bool:
        return bool(self._messages)

    def take_messages(self) -> list[str]:
        with self._lock:
            messages, self._messages = self._messages, []
        return messages

    @property
    def stopped(self) -> bool:
        return self.stop_event.is_set()

    @property
    def paused(self) -> bool:
        return not self.resume_event.is_set()

    def stop(self) -> None:
        self.stop_event.set()
        self.resume_event.set()

    def pause(self, by_user: bool = False) -> None:
        """``by_user``: the user is using the mouse or keyboard, so the screen may be a different one later."""
        self.takeovers += by_user
        self.by_user = by_user
        self.resume_event.clear()

    @contextlib.contextmanager
    def whole(self) -> Iterator[None]:
        """What happens inside must not be cut in two by the user: it is given up instead (``Interrupted``)."""
        self._whole += 1
        try:
            yield
        finally:
            self._whole -= 1

    def resume(self) -> None:
        self.by_user = False
        self.resume_event.set()

    def hold(self) -> None:
        """Another piece of work needs the screen for a moment: wait at the next safe place, never in the middle of a word."""
        with self._lock:
            self._held += 1
            self._was_held = True
            self.takeovers += 1  # the screen may be another one afterwards

    def release(self) -> None:
        with self._lock:
            self._held = max(0, self._held - 1)

    @property
    def at_rest(self) -> bool:
        return self._resting > 0

    @contextlib.contextmanager
    def thinking(self) -> Iterator[None]:
        """In here nothing on the screen is touched: the AI is asked. An errand can be done meanwhile."""
        self._resting += 1
        try:
            yield
        finally:
            self._resting -= 1
        self.checkpoint()

    @contextlib.contextmanager
    def wondering(self) -> Iterator[None]:
        """In here it is only worked out what was meant, or looked for: whoever says something new takes its place."""
        self._wondering += 1
        try:
            yield
        finally:
            self._wondering -= 1

    def replace(self) -> bool:
        """Give this up for new words of the user, if nothing was done yet but thinking and looking."""
        if not self._wondering:
            return False
        self.replaced = True
        self.stop()
        return True

    def checkpoint(self) -> None:
        """Raise if stopped; block while paused."""
        began = time.monotonic()
        paused = waited = False
        while not self.stop_event.is_set() and (not self.resume_event.is_set() or self._held and not self._whole):
            if not waited:
                waited, self._resting = True, self._resting + 1
            if self.resume_event.is_set():
                self.stop_event.wait(0.03)
            else:
                paused = True
                self.resume_event.wait(0.1)
        if waited:
            self._resting -= 1
            self.waited += time.monotonic() - began
        if self.stop_event.is_set():
            raise Stopped
        if waited or self._was_held and not self._held and not self._whole:
            self._was_held = self._held > 0
            self.on_resume()
            if paused and self._whole:
                raise Interrupted("You used the mouse or keyboard just then")

    def sleep(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while True:
            self.checkpoint()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            if self.stop_event.wait(min(remaining, 0.05)):
                raise Stopped


# ------------------------------------------------------------------- structures


class _MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KeyboardInput(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _InputUnion(ctypes.Union):
    _fields_ = [("mi", _MouseInput), ("ki", _KeyboardInput)]


class _Input(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _InputUnion)]


winapi.user32.SendInput.restype = wintypes.UINT
winapi.user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int)
winapi.user32.MapVirtualKeyW.restype = wintypes.UINT
winapi.user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
winapi.user32.VkKeyScanExW.restype = ctypes.c_short
winapi.user32.VkKeyScanExW.argtypes = (ctypes.c_wchar, ctypes.c_void_p)
winapi.user32.GetKeyboardLayout.restype = ctypes.c_void_p
winapi.user32.GetKeyboardLayout.argtypes = (wintypes.DWORD,)
winapi.user32.GetKeyState.restype = ctypes.c_short
winapi.user32.GetKeyState.argtypes = (ctypes.c_int,)

# Marks our own events so the low-level hooks can tell them from the user's.
SKY_SIGNATURE = 0x5359_4B59

_MOVE, _LEFT_DOWN, _LEFT_UP, _RIGHT_DOWN, _RIGHT_UP = 0x0001, 0x0002, 0x0004, 0x0008, 0x0010
_MIDDLE_DOWN, _MIDDLE_UP, _WHEEL, _HWHEEL = 0x0020, 0x0040, 0x0800, 0x1000
_VIRTUALDESK, _ABSOLUTE = 0x4000, 0x8000
_KEY_EXTENDED, _KEY_UP, _KEY_UNICODE = 0x0001, 0x0002, 0x0004


sent = [0]  # how often something was pressed, moved or typed: what was seen before that is old


def _send(*inputs: _Input) -> None:
    sent[0] += 1
    array = (_Input * len(inputs))(*inputs)
    if winapi.user32.SendInput(len(inputs), array, ctypes.sizeof(_Input)) != len(inputs):
        raise OSError(
            "Windows blocked the input. The window in front may be running as administrator; "
            "run Sky Agent as administrator to control it."
        )


def _mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> _Input:
    event = _MouseInput(dx, dy, data & 0xFFFFFFFF, flags, 0, SKY_SIGNATURE)
    return _Input(type=0, mi=event)


def _key(vk: int, scan: int, flags: int) -> _Input:
    return _Input(type=1, ki=_KeyboardInput(vk, scan, flags, 0, SKY_SIGNATURE))


def to_absolute(x: int, y: int) -> tuple[int, int]:
    """Map a physical pixel to SendInput's 0..65535 virtual-desktop range."""
    screen = winapi.virtual_screen()
    ax = ((x - screen.left) * 2 + 1) * 32768 // screen.width
    ay = ((y - screen.top) * 2 + 1) * 32768 // screen.height
    return min(max(ax, 0), 65535), min(max(ay, 0), 65535)


# ------------------------------------------------------------------------ mouse


def move_to(x: int, y: int, control: Control, smooth: bool = True) -> None:
    with winapi.physical_pixels():
        sx, sy = winapi.cursor_pos()
        near = max(abs(x - sx), abs(y - sy))
        steps = 1 if not smooth or near < 3 else MOVE_STEPS
        smooth = steps > 1
        for step in range(1, steps + 1):
            control.checkpoint()
            t = step / steps
            eased = t * t * (3 - 2 * t)
            px, py = round(sx + (x - sx) * eased), round(sy + (y - sy) * eased)
            _send(_mouse(_MOVE | _ABSOLUTE | _VIRTUALDESK, *to_absolute(px, py)))
            if smooth:
                time.sleep(MOVE_SECONDS * _pace[0] / steps)


_BUTTONS = {
    "left": (_LEFT_DOWN, _LEFT_UP),
    "right": (_RIGHT_DOWN, _RIGHT_UP),
    "middle": (_MIDDLE_DOWN, _MIDDLE_UP),
}


def click(x: int, y: int, control: Control, button: str = "left", count: int = 1, ready: Callable[[], None] | None = None) -> None:
    """``ready`` is called when the pointer is there, just before the button goes down."""
    from . import touch

    down, up = _BUTTONS[button]
    with control.whole(), touch.way_free(x, y):
        move_to(x, y, control)
        if ready:
            ready()
        for index in range(count):
            control.checkpoint()
            _send(_mouse(down))
            try:
                time.sleep(0.02)
            finally:
                _send(_mouse(up))
            if index + 1 < count:
                time.sleep(0.06)


def click_as_well(x: int, y: int, control: Control) -> None:
    """A click with Ctrl held: one more in a list, and what is selected stays so."""
    move_to(x, y, control)
    with control.whole():
        _send(_vk_event(0x11, False))
        try:
            time.sleep(0.05)
            click(x, y, control)
        finally:
            _send(_vk_event(0x11, True))


def drag(x1: int, y1: int, x2: int, y2: int, control: Control) -> None:
    with control.whole():
        move_to(x1, y1, control)
        _send(_mouse(_LEFT_DOWN))
        try:
            time.sleep(0.08)
            move_to(x2, y2, control)
            time.sleep(0.08)
        finally:
            _send(_mouse(_LEFT_UP))


def draw(points: Sequence[tuple[int, int]], control: Control) -> None:
    """Hold the button and go along these places in small steps, as a hand draws."""
    with control.whole():
        move_to(points[0][0], points[0][1], control)
        _send(_mouse(_LEFT_DOWN))
        try:
            time.sleep(0.04)
            for (x1, y1), (x2, y2) in zip(points, points[1:], strict=False):
                steps = max(1, round(max(abs(x2 - x1), abs(y2 - y1)) / 6))
                for i in range(1, steps + 1):
                    control.checkpoint()
                    _send(_mouse(_MOVE | _ABSOLUTE | _VIRTUALDESK, *to_absolute(round(x1 + (x2 - x1) * i / steps), round(y1 + (y2 - y1) * i / steps))))
                    time.sleep(0.004 * _pace[0])
            time.sleep(0.04)
        finally:
            _send(_mouse(_LEFT_UP))


def scroll(x: int, y: int, notches: int, control: Control, horizontal: bool = False) -> None:
    """Scroll at a point; positive notches scroll down (or right)."""
    move_to(x, y, control)
    flag = _HWHEEL if horizontal else _WHEEL
    sign = 1 if horizontal else -1
    for _ in range(abs(notches)):
        control.checkpoint()
        _send(_mouse(flag, data=sign * 120 * (1 if notches > 0 else -1)))
        time.sleep(0.03)


# --------------------------------------------------------------------- keyboard

VK: dict[str, int] = {
    "backspace": 0x08, "tab": 0x09, "enter": 0x0D, "return": 0x0D, "shift": 0x10,
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "pause": 0x13, "capslock": 0x14,
    "esc": 0x1B, "escape": 0x1B, "space": 0x20, "pageup": 0x21, "pagedown": 0x22,
    "end": 0x23, "home": 0x24, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "printscreen": 0x2C, "insert": 0x2D, "delete": 0x2E, "del": 0x2E, "win": 0x5B,
    "windows": 0x5B, "cmd": 0x5B, "apps": 0x5D, "menu": 0x5D, "numlock": 0x90,
    "volumemute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF, "nexttrack": 0xB0,
    "prevtrack": 0xB1, "playpause": 0xB3, "browserback": 0xA6, "browserforward": 0xA7,
    ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0,
    "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE, "plus": 0xBB, "minus": 0xBD,
}  # fmt: skip
VK.update({f"f{n}": 0x6F + n for n in range(1, 25)})
VK.update({chr(c): c for c in range(ord("0"), ord("9") + 1)})
VK.update({chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)})
_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5D}
MODIFIERS = {"ctrl", "control", "alt", "shift", "win", "windows", "cmd"}


def parse_keys(combo: str) -> list[int]:
    """Turn "ctrl+shift+t" or "Enter" into virtual-key codes; raise ValueError if unknown."""
    names = [part.strip().lower() for part in combo.replace(" ", "").split("+") if part.strip()]
    if not names:
        raise ValueError("No keys given")
    codes = []
    for name in names:
        if name not in VK:
            raise ValueError(f"Unknown key {name!r}")
        codes.append(VK[name])
    return codes


def _vk_event(vk: int, up: bool) -> _Input:
    scan = winapi.user32.MapVirtualKeyW(vk, 0)
    flags = (_KEY_UP if up else 0) | (_KEY_EXTENDED if vk in _EXTENDED else 0)
    return _key(vk, scan, flags)


def user_holds_something() -> bool:
    """A mouse button, Shift, Ctrl, Alt or Win is down."""
    return any(winapi.user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02, 0x04, 0x10, 0x11, 0x12, 0x5B, 0x5C))


def wait_for_free_keys(control: Control, seconds: float = 2.0) -> None:
    """Our keys would combine with a Shift, Ctrl, Alt or Win key the user is holding."""
    deadline = time.monotonic() + seconds
    while any(winapi.user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C)):
        if time.monotonic() > deadline:
            raise RuntimeError("Release Shift, Ctrl, Alt and Win first; nothing was typed")
        control.sleep(0.05)


def press(combo: str, control: Control, repeat: int = 1) -> None:
    codes = parse_keys(combo)
    wait_for_free_keys(control)
    for _ in range(max(1, repeat)):
        control.checkpoint()
        _send(*(_vk_event(vk, False) for vk in codes))
        try:
            time.sleep(0.02)
        finally:
            _send(*(_vk_event(vk, True) for vk in reversed(codes)))
        time.sleep(0.04)


def tap(key: str, times: int, control: Control) -> None:
    """The same key many times, as fast as Windows takes it (for the volume)."""
    code = parse_keys(key)[0]
    wait_for_free_keys(control)
    for _ in range(times):
        control.checkpoint()
        _send(_vk_event(code, False), _vk_event(code, True))
        time.sleep(0.004)


def _layout_key(character: str, layout: int) -> tuple[int, bool] | None:
    """The virtual key and Shift state that type ``character`` on this keyboard layout."""
    if ord(character) > 0xFFFF:
        return None
    result = winapi.user32.VkKeyScanExW(character, layout or None)
    if result == -1:
        return None
    vk, shift_state = result & 0xFF, (result >> 8) & 0xFF
    if shift_state & 0b110:  # needs Ctrl or Alt (AltGr): use Unicode input instead
        return None
    return vk, bool(shift_state & 1)


def _foreground_layout() -> int:
    thread = winapi.user32.GetWindowThreadProcessId(winapi.user32.GetForegroundWindow(), None)
    return int(winapi.user32.GetKeyboardLayout(thread) or 0)


def type_text(text: str, control: Control, soft_breaks: bool = False, left: Callable[[], bool] | None = None) -> int:
    """Type text; line breaks become Enter (Shift+Enter with ``soft_breaks``, for chat boxes).

    Typing stops with an error if another app's window comes to the front meanwhile, or when ``left``
    says that the cursor has gone to another box.

    Characters on the keyboard layout are typed as real key presses. Unicode "packet"
    input is only used for the rest, because a busy app (e.g. Windows 11 Notepad) can
    turn a burst of queued packets into copies of the last character.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(c for c in text if c in "\n\t" or (c >= " " and not "\x7f" <= c <= "\x9f"))
    wait_for_free_keys(control)
    layout = _foreground_layout()
    caps_lock = bool(winapi.user32.GetKeyState(0x14) & 1)
    window = winapi.foreground_window()
    for index, character in enumerate(text):
        control.checkpoint()
        front = winapi.foreground_window()
        if front != window:
            if front and winapi.window_pid(front) != winapi.window_pid(window):
                raise RuntimeError(
                    f"Another window came to the front, so typing stopped after {index} of {len(text)} characters"
                )
            window = front or window  # a popup of the same app
        if left is not None and index % 12 == 0 and left():
            raise RuntimeError(f"The cursor went to another box, so typing stopped after {index} of {len(text)} characters")
        if character == "\n":
            if soft_breaks:
                press("shift+enter", control)
            else:
                _send(_vk_event(0x0D, False), _vk_event(0x0D, True))
            time.sleep(KEY_INTERVAL * 3)
            continue
        key = _layout_key(character, layout)
        if key is not None:
            vk, shift = key
            if caps_lock and character.isalpha():
                shift = not shift
            # Separate calls with short gaps: some apps (WinUI, browsers) read the Shift
            # state when they handle the key, so it must still be down by then.
            if shift:
                _send(_vk_event(0x10, False))
                time.sleep(KEY_INTERVAL)
            _send(_vk_event(vk, False))
            time.sleep(KEY_HOLD)
            _send(_vk_event(vk, True))
            if shift:
                time.sleep(KEY_INTERVAL)
                _send(_vk_event(0x10, True))
            time.sleep(KEY_INTERVAL)
        else:
            data = character.encode("utf-16-le", "surrogatepass")
            for i in range(0, len(data), 2):
                unit = int.from_bytes(data[i : i + 2], "little")
                _send(_key(0, unit, _KEY_UNICODE), _key(0, unit, _KEY_UNICODE | _KEY_UP))
            time.sleep(UNICODE_INTERVAL)
    return len(text)


_kernel32 = winapi.kernel32
for _name, _restype, _argtypes in (
    ("GlobalAlloc", ctypes.c_void_p, (wintypes.UINT, ctypes.c_size_t)),
    ("GlobalLock", ctypes.c_void_p, (ctypes.c_void_p,)),
    ("GlobalUnlock", wintypes.BOOL, (ctypes.c_void_p,)),
    ("GlobalFree", ctypes.c_void_p, (ctypes.c_void_p,)),
    ("GlobalSize", ctypes.c_size_t, (ctypes.c_void_p,)),
):
    getattr(_kernel32, _name).restype = _restype
    getattr(_kernel32, _name).argtypes = _argtypes
winapi.user32.OpenClipboard.argtypes = (wintypes.HWND,)
winapi.user32.GetClipboardData.restype = ctypes.c_void_p
winapi.user32.GetClipboardData.argtypes = (wintypes.UINT,)
winapi.user32.SetClipboardData.restype = ctypes.c_void_p
winapi.user32.SetClipboardData.argtypes = (wintypes.UINT, ctypes.c_void_p)
_CF_UNICODETEXT = 13
_PLAIN_TEXT_FORMATS = {1, 7, 13, 16}  # text, OEM text, Unicode text, locale


def _open_clipboard() -> bool:
    for _ in range(20):
        if winapi.user32.OpenClipboard(None):
            return True
        time.sleep(0.02)
    return False


def _plain_clipboard() -> str | None:
    """The clipboard if it is empty or plain text; None if it holds anything richer."""
    if not _open_clipboard():
        return None
    try:
        formats, current = set(), 0
        while current := winapi.user32.EnumClipboardFormats(current):
            formats.add(current)
        if not formats:
            return ""
        if not formats <= _PLAIN_TEXT_FORMATS or _CF_UNICODETEXT not in formats:
            return None
        handle = winapi.user32.GetClipboardData(_CF_UNICODETEXT)
        pointer = _kernel32.GlobalLock(handle) if handle else None
        if not pointer:
            return None
        try:
            return ctypes.wstring_at(pointer)
        finally:
            _kernel32.GlobalUnlock(handle)
    finally:
        winapi.user32.CloseClipboard()


def _set_clipboard(text: str) -> bool:
    data = text.encode("utf-16-le") + b"\0\0"
    if not _open_clipboard():
        return False
    try:
        winapi.user32.EmptyClipboard()
        if not text:
            return True
        handle = _kernel32.GlobalAlloc(0x0002, len(data))
        pointer = _kernel32.GlobalLock(handle) if handle else None
        if not pointer:
            return False
        ctypes.memmove(pointer, data, len(data))
        _kernel32.GlobalUnlock(handle)
        if not winapi.user32.SetClipboardData(_CF_UNICODETEXT, handle):
            _kernel32.GlobalFree(handle)
            return False
        return True  # Windows owns the memory now.
    finally:
        winapi.user32.CloseClipboard()


def clipboard_text() -> str | None:
    """The text on the clipboard, also if it is there with colours and pictures; None if there is none."""
    if not _open_clipboard():
        return None
    try:
        handle = winapi.user32.GetClipboardData(_CF_UNICODETEXT)
        pointer = _kernel32.GlobalLock(handle) if handle else None
        if not pointer:
            return None
        try:
            return ctypes.wstring_at(pointer).replace("\r\n", "\n").replace("\r", "\n")
        finally:
            _kernel32.GlobalUnlock(handle)
    finally:
        winapi.user32.CloseClipboard()


def to_clipboard(text: str) -> bool:
    return _set_clipboard(text.replace("\r\n", "\n").replace("\n", "\r\n"))


def clipboard_count() -> int:
    """A number that Windows changes each time something is copied, in any program."""
    return int(winapi.user32.GetClipboardSequenceNumber())


# Kept as they are when the clipboard is needed for a moment: everything that is plain memory. Pictures on the clipboard have
# a copy of that kind (8, 17), from which Windows makes the others again.
_NO_MEMORY = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}
_MOST_KEPT = 200_000_000


def _whole_clipboard() -> list[tuple[int, bytes]] | None:
    """Everything on the clipboard; None if it cannot be kept."""
    if not _open_clipboard():
        return None
    kept: list[tuple[int, bytes]] = []
    try:
        formats, current = [], 0
        while current := winapi.user32.EnumClipboardFormats(current):
            formats.append(current)
        for one in formats:
            if one in _NO_MEMORY or 0x200 <= one <= 0x3FF:
                continue
            handle = winapi.user32.GetClipboardData(one)
            pointer = _kernel32.GlobalLock(handle) if handle else None
            if not pointer:
                continue
            try:
                kept.append((one, ctypes.string_at(pointer, _kernel32.GlobalSize(handle))))
            finally:
                _kernel32.GlobalUnlock(handle)
            if sum(len(data) for _, data in kept) > _MOST_KEPT:
                return None
        return kept if kept or not formats else None
    finally:
        winapi.user32.CloseClipboard()


def _put_back(kept: list[tuple[int, bytes]]) -> bool:
    if not _open_clipboard():
        return False
    try:
        winapi.user32.EmptyClipboard()
        for one, data in kept:
            handle = _kernel32.GlobalAlloc(0x0002, len(data) or 1)
            pointer = _kernel32.GlobalLock(handle) if handle else None
            if not pointer:
                continue
            ctypes.memmove(pointer, data, len(data))
            _kernel32.GlobalUnlock(handle)
            if not winapi.user32.SetClipboardData(one, handle):
                _kernel32.GlobalFree(handle)
        return True
    finally:
        winapi.user32.CloseClipboard()


@contextlib.contextmanager
def kept_clipboard() -> Iterator[None]:
    """In here the clipboard may be used; afterwards the user has back what was on it, also a picture or files."""
    kept = _whole_clipboard()
    if kept is None:
        raise RuntimeError("what is on the clipboard now is too large or in use, so I cannot borrow it. Copy a word, then say it again")
    try:
        yield
    finally:
        _put_back(kept)


def paste(text: str, control: Control) -> None:
    """Put the text in at once, letter for letter. Only inside ``kept_clipboard``."""
    if not to_clipboard(text):
        raise RuntimeError("another program is using the clipboard. Please say it once more")
    press("ctrl+v", control)
    time.sleep(0.35)  # the program reads the clipboard after the key press


def copied(control: Control) -> str | None:
    """What is selected, by copying it; None if nothing was copied. Only inside ``kept_clipboard``."""
    count = clipboard_count()
    press("ctrl+c", control)
    for _ in range(16):
        if clipboard_count() != count:
            control.sleep(0.04)  # some programs write it in two steps
            return clipboard_text()
        control.sleep(0.05)
    return None


def enter_long_text(text: str, control: Control, soft_breaks: bool = False) -> None:
    """Paste long text, then put the user's clipboard back.

    If the clipboard holds something that could not be restored, the text is typed instead.
    """
    kept = _whole_clipboard()
    if kept is None or not to_clipboard(text):
        if kept is not None:
            _put_back(kept)
        type_text(text, control, soft_breaks)
        return
    try:
        press("ctrl+v", control)
        time.sleep(0.6)  # the app reads the clipboard after the key press
    finally:
        _put_back(kept)


def release_modifiers() -> None:
    """Release modifier keys in case a stop interrupted a shortcut."""
    _send(*(_vk_event(vk, True) for vk in (0x10, 0x11, 0x12, 0x5B)))
