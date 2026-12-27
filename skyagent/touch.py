"""One click or key press, done as a careful person does it: is the way free, press, and see that something happens.

The order - look what is really under the point, press, wait for the first change of the picture - is the one of NVIDIA's NOCA
(Apache-2.0, https://github.com/NVIDIA/NOCA, "preflight" and "repaint watch"). The code is our own."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Iterator
from typing import Any

from PIL import Image, ImageChops, ImageDraw

from . import screen, winapi
from .winapi import Rect

SEEN_SOON = 1.0  # seconds in which a click shows something, if only the button that goes down
CARET = 8  # the blinking line in a text box is thinner than this: no change


def root_at(x: int, y: int) -> int:
    with winapi.physical_pixels():
        return int(winapi.root_window(winapi.user32.WindowFromPoint(winapi.wintypes.POINT(x, y)) or 0) or 0)


def _ours(hwnd: int) -> bool:
    return bool(hwnd) and winapi.window_pid(hwnd) == winapi.own_process_id()


def covered(x: int, y: int, window: int) -> str:
    """The title of a strange window that lies over this place of ``window``; "" if the way is free. Our own steps aside by itself."""
    if not window or not winapi.user32.IsWindow(window):
        return ""  # it closed itself: nothing can lie over it
    top = root_at(x, y)
    if not top or top == window or _ours(top) or winapi.window_pid(top) == winapi.window_pid(window):
        return ""  # a menu or a list that dropped down belongs to the same program
    if winapi.user32.GetAncestor(top, 3) == window:  # its owner is that window
        return ""
    # Some programs lay an unseen window over everything: only a real one is in the way.
    return winapi.window_text(top) or "another window" if winapi.is_app_window(top) else ""


def lies_over(target: screen.Element) -> str:
    """The name of something of the same page that lies over the middle of ``target``, such as a bar that stays at the top while the
    question is scrolled under it. "" if the way is free, or if nobody can tell."""
    r = target.rect
    chain = screen.at(*r.center)
    if not chain:
        return ""
    near = lambda a: abs(a.left - r.left) <= 4 and abs(a.top - r.top) <= 4 and abs(a.right - r.right) <= 4 and abs(a.bottom - r.bottom) <= 4  # noqa: E731
    if any(near(a) or name and name == target.name for a, name in chain):
        return ""
    if target.name and any(name and (name in target.name or name.endswith(target.name)) for _, name in chain[:1]):
        return ""  # the words in it
    return next((name for _, name in chain if name), "something")


@contextlib.contextmanager
def way_free(x: int, y: int) -> Iterator[None]:
    """Our own small window always lies on top. Where it covers the place, it is gone for the moment of the click."""
    aside: list[int] = []
    try:
        for _ in range(4):  # the panel, its bubble and their frames
            top = root_at(x, y)
            if not _ours(top) or top in aside:
                break
            aside.append(top)
            winapi.user32.ShowWindowAsync(top, 0)
            ends = time.monotonic() + 0.4
            while root_at(x, y) == top and time.monotonic() < ends:
                time.sleep(0.01)
        yield
    finally:
        for hwnd in reversed(aside):
            winapi.user32.ShowWindowAsync(hwnd, 4)  # there again, without taking the focus


def _picture(area: Rect) -> Image.Image | None:
    try:
        shot = screen.grab(area)
        if not isinstance(shot, Image.Image):
            return None
        pen = ImageDraw.Draw(shot := shot.copy())
        for r in own_places():  # our panel moves while it listens: that is no answer of the program
            pen.rectangle((r.left - area.left, r.top - area.top, r.right - area.left, r.bottom - area.top), fill=0)
        return shot
    except Exception:  # noqa: BLE001 - no picture, no opinion
        return None


def own_places() -> list[Rect]:
    found: list[Rect] = []

    @winapi.WNDENUMPROC
    def collect(hwnd: int, _: int) -> bool:
        if winapi.user32.IsWindowVisible(hwnd) and _ours(hwnd):
            found.append(winapi.window_rect(hwnd))
        return True

    with winapi.physical_pixels():
        winapi.user32.EnumWindows(collect, 0)
    return found


def differs(before: Image.Image, now: Image.Image) -> bool:
    if before.size != now.size:
        return True
    box = ImageChops.difference(before, now).getbbox()
    return box is not None and box[2] - box[0] >= CARET and box[3] - box[1] >= CARET


class Watch:
    """Remembers how the window looks, and tells as soon as it looks different."""

    def __init__(self, window: int) -> None:
        self.window, self.title = window, ""
        self.area = Rect(0, 0, 0, 0)
        self.before: Image.Image | None = None

    def look(self) -> None:
        """Just before the click, when the pointer is there already: what only lights up under it is no answer to the click."""
        if not self.window:
            return
        time.sleep(0.03)
        with contextlib.suppress(OSError, ValueError), winapi.physical_pixels():
            self.title, self.area = winapi.window_text(self.window), winapi.window_rect(self.window)
        self.before = _picture(self.area) if self.area.width > 0 and self.area.height > 0 else None

    def changed(self, control: Any, seconds: float = SEEN_SOON) -> bool:
        """True also if nobody can tell. A page that moves by itself always counts as changed."""
        if self.before is None:
            return True
        ends = time.monotonic() + seconds
        while True:
            control.sleep(0.04)
            if winapi.root_window(winapi.foreground_window()) != self.window or winapi.window_text(self.window) != self.title:
                return True
            now = _picture(self.area)
            if now is None or differs(self.before, now):
                return True
            if time.monotonic() >= ends:
                return False
