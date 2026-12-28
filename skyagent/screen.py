"""See the screen: the front window's controls (UI Automation) and an annotated screenshot."""

from __future__ import annotations

import base64
import contextlib
import ctypes
import io
import re
import threading
import time
from collections.abc import Sequence
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Any

import comtypes
import comtypes.client
import mss
import uiautomation
from PIL import Image, ImageDraw, ImageFont

from . import sight, winapi
from .winapi import Rect

# UI Automation control type ids and the short names the model sees.
KINDS: dict[int, str] = {
    50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "edit", 50005: "link",
    50006: "image", 50007: "listitem", 50011: "menuitem", 50013: "radio", 50015: "slider",
    50016: "spinner", 50019: "tab", 50020: "text", 50024: "treeitem", 50025: "custom",
    50026: "group", 50029: "dataitem", 50030: "document", 50031: "splitbutton",
    50035: "headeritem",
}  # fmt: skip
_BOUNDS, _TYPE, _NAME, _FOCUSED, _FOCUSABLE, _ENABLED = 30001, 30003, 30005, 30008, 30009, 30010
_AUTOMATION_ID, _CLASS, _PASSWORD, _OFFSCREEN = 30011, 30012, 30019, 30022
_HAS_INVOKE, _HAS_SELECTION_ITEM, _HAS_TOGGLE, _HAS_VALUE = 30031, 30036, 30041, 30043
_VALUE, _READ_ONLY, _SELECTED, _TOGGLE = 30045, 30046, 30079, 30086
_PROPERTIES = (
    _TYPE, _NAME, _FOCUSED, _FOCUSABLE, _AUTOMATION_ID, _CLASS, _PASSWORD, _HAS_INVOKE,
    _HAS_SELECTION_ITEM, _HAS_TOGGLE, _HAS_VALUE, _VALUE, _READ_ONLY, _SELECTED, _TOGGLE,
)  # fmt: skip
BROWSER_PROCESSES = frozenset(
    {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe", "comet.exe"}
)
MAX_FIELD_TEXT = 1500
MAX_ELEMENTS = 90
MAX_PAGE_TEXT = 2500

VALUE_LIMIT, FOCUS_LIMIT = 300, 4000  # characters read of any box, and of the one with the cursor


@dataclass(slots=True)
class Element:
    id: int
    kind: str
    name: str
    rect: Rect  # physical screen pixels
    value: str | None = None
    selected: bool | None = None
    focused: bool = False
    password: bool = False
    editable: bool = False
    automation_id: str = ""
    near: str = ""  # what the words beside a box say (sight.py)
    class_name: str = ""

    @property
    def center(self) -> tuple[int, int]:
        return self.rect.center

    def label(self) -> str:
        return f"{self.kind} {self.name or self.near!r}" if self.name or self.near else f"unnamed {self.kind}"


@dataclass(slots=True)
class Observation:
    window: winapi.WindowInfo
    window_rect: Rect
    monitor: Rect
    elements: list[Element]
    page_text: str
    focused_text: str | None = None  # contents of the focused text box / document
    texts: list[tuple[Rect, str]] = field(default_factory=list)  # every piece of plain text and where it is
    blocks: dict[str, str] = field(default_factory=dict)  # texts of several lines as they are written, such as code; see _blocks
    menu: list[Element] = field(default_factory=list)  # the entries of a menu that is open
    flow: list[Element] = field(default_factory=list)  # controls and texts in the order in which the page is written; only of a whole page
    _screenshot: Image.Image | None = None

    @property
    def focused(self) -> Element | None:
        return next((e for e in self.elements if e.focused), None)

    def element(self, element_id: int) -> Element | None:
        return next((e for e in self.elements if e.id == element_id), None)

    def screenshot(self) -> Image.Image:
        """Capture the window area (lazily: most steps never need pixels)."""
        if self._screenshot is None:
            self._screenshot = grab(self.window_rect)
        return self._screenshot

    def describe(self, max_elements: int = MAX_ELEMENTS) -> str:
        """The compact text form the model reads."""
        r = self.window_rect
        lines = [
            f'WINDOW: "{self.window.title}" ({self.window.process or "unknown app"})',
        ]
        focus = self.focused
        if focus:
            lines.append(f"FOCUSED: #{focus.id} {focus.label()}")
        lines.append("ELEMENTS (#id kind \"name\" @x,y as % of the window; act by #id):")
        for element in _prioritized(self.elements, max_elements):
            cx, cy = element.center
            x = round((cx - r.left) * 100 / max(1, r.width))
            y = round((cy - r.top) * 100 / max(1, r.height))
            line = f"#{element.id} {element.kind} {_quote(element.name, 70)} @{x},{y}"
            if element.selected is not None:
                line += " [on]" if element.selected else " [off]"
            if element.password:
                line += " [password field]"
            elif element.value and not (element.focused and self.focused_text is not None):
                line += f" value={_quote(element.value, 60)}"
            if element.focused:
                line += " [focused]"
            lines.append(line)
        if self.focused_text is not None:
            text = self.focused_text
            if len(text) > MAX_FIELD_TEXT:
                text = text[: MAX_FIELD_TEXT // 2] + "\n…\n" + text[-MAX_FIELD_TEXT // 2 :]
            lines.append(f"TEXT IN THE FOCUSED FIELD ({len(self.focused_text)} characters):")
            lines.append(text if text.strip() else "(empty)")
        if self.page_text:
            lines.append("VISIBLE TEXT:")
            lines.append(self.page_text[:MAX_PAGE_TEXT])
        return "\n".join(lines)


def _quote(text: str, limit: int) -> str:
    text = text if len(text) <= limit else text[: limit - 1] + "…"
    return '"' + text.replace('"', "'") + '"'


def _prioritized(elements: Sequence[Element], limit: int) -> list[Element]:
    """Keep inputs and named controls when there are too many; preserve order."""
    if len(elements) <= limit:
        return list(elements)

    def rank(element: Element) -> int:
        if element.focused or element.editable or element.kind in ("radio", "checkbox"):
            return 0
        return 1 if element.name else 2

    keep = sorted(range(len(elements)), key=lambda i: (rank(elements[i]), i))[:limit]
    return [elements[i] for i in sorted(keep)]


# -------------------------------------------------------------------- capture


class _ThreadState(threading.local):
    capturer: object | None = None
    uia: _Uia | None = None


_state = _ThreadState()


def grab(area: Rect) -> Image.Image:
    with winapi.physical_pixels():
        if _state.capturer is None:
            _state.capturer = (getattr(mss, "MSS", None) or mss.mss)()
        screen = winapi.virtual_screen()
        left, top = max(area.left, screen.left), max(area.top, screen.top)
        right, bottom = min(area.right, screen.right), min(area.bottom, screen.bottom)
        box = {"left": left, "top": top, "width": max(1, right - left), "height": max(1, bottom - top)}
        shot = _state.capturer.grab(box)  # type: ignore[attr-defined,union-attr]
    return Image.frombuffer("RGB", shot.size, shot.raw, "raw", "BGRX", 0, 1)


# ------------------------------------------------------------- UI Automation


SLOWEST = 8000  # ms that a program may take to answer what is in its window


class _Uia:
    def __init__(self) -> None:
        core = uiautomation.uiautomation._AutomationClient.instance().UIAutomationCore
        self.core = core
        try:  # Windows waits 20 seconds for a window that is just closing, several times over; with this class the time can be set
            client = comtypes.client.CreateObject("{e22ad333-b25f-460c-83d0-0581107395c9}", interface=core.IUIAutomation2)
            client.ConnectionTimeout, client.TransactionTimeout = 2000, SLOWEST
        except (AttributeError, OSError, ValueError, comtypes.COMError):
            client = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=core.IUIAutomation)
        self.client = client
        kinds = list(KINDS)
        any_kind = client.CreatePropertyCondition(_TYPE, kinds[0])
        for kind in kinds[1:]:
            any_kind = client.CreateOrCondition(any_kind, client.CreatePropertyCondition(_TYPE, kind))
        usable = client.CreateAndCondition(
            client.CreatePropertyCondition(_ENABLED, True),
            client.CreatePropertyCondition(_OFFSCREEN, False),
        )
        self.condition = client.CreateAndCondition(usable, any_kind)
        self.everywhere = client.CreateAndCondition(client.CreatePropertyCondition(_ENABLED, True), any_kind)  # also what is scrolled away
        self.cache = client.CreateCacheRequest()
        self.cache.AutomationElementMode = 0
        for prop in (_BOUNDS, *_PROPERTIES):
            self.cache.AddProperty(prop)

    def snapshot(self, hwnd: int) -> list[tuple[Rect, dict[int, object]]]:
        return self._read(self.client.ElementFromHandle(hwnd), self.condition)

    def _read(self, root: Any, condition: Any) -> list[tuple[Rect, dict[int, object]]]:
        found = root.FindAllBuildCache(4, condition, self.cache)
        nodes: list[tuple[Rect, dict[int, object]]] = []
        for index in range(found.Length):
            try:
                element = found.GetElement(index)
                r = element.CachedBoundingRectangle
                props = {p: element.GetCachedPropertyValue(p) for p in _PROPERTIES}
            except comtypes.COMError:
                continue  # The element vanished during the query.
            nodes.append((Rect(r.left, r.top, r.right, r.bottom), props))
        return nodes


def _uia() -> _Uia:
    if _state.uia is None:
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # This thread already joined a COM apartment, which works too.
        _state.uia = _Uia()
    return _state.uia


def at(x: int, y: int) -> list[tuple[Rect, str]]:
    """What a click on this place would reach, and what that is part of, from the inside to the outside. Empty if nobody tells."""
    uia = _uia()
    found: list[tuple[Rect, str]] = []
    try:
        element, walker = uia.client.ElementFromPoint(winapi.wintypes.POINT(x, y)), uia.client.RawViewWalker
        for _ in range(8):
            if not element or element.CurrentControlType == 50030:  # the page itself
                break
            r = element.CurrentBoundingRectangle
            found.append((Rect(r.left, r.top, r.right, r.bottom), _clean(element.CurrentName or "")[:150]))
            element = walker.GetParentElement(element)
    except (comtypes.COMError, AttributeError, ValueError, TypeError, ctypes.ArgumentError):
        return []
    return found


def uia_core() -> object:
    return _uia().core


_KIND_IDS = {name: type_id for type_id, name in KINDS.items()}


def live(hwnd: int, element: Element) -> Any:
    """The control behind ``element`` as it is now, to act on it directly."""
    uia = _uia()
    cache = uia.client.CreateCacheRequest()
    for prop in (_BOUNDS, _NAME):
        cache.AddProperty(prop)
    found = uia.client.ElementFromHandle(hwnd).FindAllBuildCache(
        4, uia.client.CreatePropertyCondition(_TYPE, _KIND_IDS[element.kind]), cache
    )
    matches = []
    for index in range(found.Length):
        try:
            candidate = found.GetElement(index)
            name, r = _clean(candidate.CachedName)[:150], candidate.CachedBoundingRectangle
        except comtypes.COMError:
            continue
        if name == element.name:
            # Compare top-left corners: element.rect is cut off at the window's edges.
            matches.append((abs(r.left - element.rect.left) + abs(r.top - element.rect.top), index))
    if not matches or min(matches)[0] > 400:
        raise LookupError(f"{element.label()} is no longer there")
    return found.GetElement(min(matches)[1])


# ------------------------------------------------- scrolling and whole web pages


@dataclass(slots=True)
class ScrollArea:
    """A part of a window that can be scrolled."""

    rect: Rect  # the part of it that can be seen
    name: str
    pattern: Any

    def percent(self, horizontal: bool = False) -> float | None:
        """How far it is scrolled, 0 to 100; None if it does not say."""
        try:
            value = self.pattern.CurrentHorizontalScrollPercent if horizontal else self.pattern.CurrentVerticalScrollPercent
        except comtypes.COMError:
            return None
        return float(value) if value >= 0 else None

    def jump(self, percent: float) -> bool:
        try:
            self.pattern.SetScrollPercent(-1.0, percent)
        except (comtypes.COMError, OSError):
            return False
        return True


def _visible_part(r: Any, clip: Rect) -> Rect:
    return Rect(max(r.left, clip.left), max(r.top, clip.top), min(r.right, clip.right), min(r.bottom, clip.bottom))


def scroll_areas(hwnd: int, horizontal: bool = False) -> list[ScrollArea]:
    """The scrollable parts of a window, largest first. Empty if the app does not report them."""
    uia = _uia()
    window, monitor = winapi.window_rect(hwnd), winapi.monitor_rect_for_window(hwnd)
    clip = _visible_part(window, monitor)
    areas: list[ScrollArea] = []
    try:
        found = uia.client.ElementFromHandle(hwnd).FindAll(4, uia.client.CreatePropertyCondition(30034, True))
        for index in range(found.Length):
            try:
                element = found.GetElement(index)
                rect = _visible_part(element.CurrentBoundingRectangle, clip)
                if rect.right - rect.left < 90 or rect.bottom - rect.top < 90:
                    continue
                pattern = element.GetCurrentPattern(10004).QueryInterface(uia.core.IUIAutomationScrollPattern)
                can = pattern.CurrentHorizontallyScrollable if horizontal else pattern.CurrentVerticallyScrollable
                shown = pattern.CurrentHorizontalViewSize if horizontal else pattern.CurrentVerticalViewSize
                if can and shown < 99:
                    areas.append(ScrollArea(rect, _clean(element.CurrentName)[:80], pattern))
            except (comtypes.COMError, ValueError, AttributeError):
                continue
    except comtypes.COMError:
        return []
    return sorted(areas, key=lambda a: -a.rect.width * a.rect.height)


@dataclass(slots=True)
class WebPage:
    url: str
    text: str
    element: Any


@dataclass(slots=True)
class Link:
    name: str
    url: str
    element: Any


def web_page(hwnd: int, limit: int = 120_000) -> WebPage | None:
    """The whole text of the web page in a browser window, also what is scrolled out of view."""
    uia = _uia()
    best: tuple[int, Any] | None = None
    try:
        found = uia.client.ElementFromHandle(hwnd).FindAll(4, uia.client.CreatePropertyCondition(_TYPE, 50030))
        for index in range(found.Length):
            element = found.GetElement(index)
            r = element.CurrentBoundingRectangle
            size = max(0, r.right - r.left) * max(0, r.bottom - r.top)
            if size and not element.CurrentIsOffscreen and (best is None or size > best[0]):
                best = (size, element)
        if best is None:
            return None
        element = best[1]
        url = str(element.GetCurrentPropertyValue(_VALUE) or "")
        pattern = element.GetCurrentPattern(10014)
        text = ""
        if pattern:
            text = pattern.QueryInterface(uia.core.IUIAutomationTextPattern).DocumentRange.GetText(limit) or ""
        return WebPage(url, text.replace("\ufffc", " "), element)
    except (comtypes.COMError, ValueError):
        return None


def whole(hwnd: int) -> tuple[Observation, Rect] | None:
    """A web page with everything that is scrolled out of view, each thing at the place where it would be, and the part of the
    screen where the page shows. So the way to a thing is known, and nobody has to scroll to and fro to look for it."""
    with winapi.physical_pixels():
        hwnd = winapi.root_window(hwnd)
        info = winapi.window_info(hwnd)
        page = web_page(hwnd, 0) if info.process in BROWSER_PROCESSES else None
        if page is None:
            return None
        window = winapi.window_rect(hwnd)
        try:
            r = page.element.CurrentBoundingRectangle
            seen = Rect(max(r.left, window.left), max(r.top, window.top), min(r.right, window.right), min(r.bottom, window.bottom))
            nodes = _uia()._read(page.element, _uia().everywhere)
        except comtypes.COMError:
            return None
        if seen.width < 50 or seen.height < 50 or not nodes:
            return None
        return as_whole(info, winapi.monitor_rect_for_window(hwnd), nodes, seen, page.url), seen


def as_whole(info: winapi.WindowInfo, monitor: Rect, nodes: list[tuple[Rect, dict[int, object]]], seen: Rect, url: str = "") -> Observation:
    nodes = [(r, p) for r, p in nodes if p.get(_TYPE) != 50030 and seen.left <= r.center[0] <= seen.right]  # beside the page: a drawer that is shut
    area = Rect(seen.left, min([seen.top, *(r.top for r, _ in nodes)]), seen.right, max([seen.bottom, *(r.bottom for r, _ in nodes)]))
    flow: list[Element] = []
    elements, text, texts = _build(nodes, area, flow)
    elements.append(Element(len(elements) + 1, "document", _page_name(info.title), area, value=url or None))
    return Observation(info, area, monitor, elements, text, texts=texts, blocks=_blocks(nodes), flow=flow)


def links(page: WebPage) -> list[Link]:
    """Every link of the page with its address, in reading order."""
    uia = _uia()
    cache = uia.client.CreateCacheRequest()
    for prop in (_NAME, _VALUE):
        cache.AddProperty(prop)
    result = []
    try:
        found = page.element.FindAllBuildCache(4, uia.client.CreatePropertyCondition(_TYPE, _KIND_IDS["link"]), cache)
        for index in range(found.Length):
            element = found.GetElement(index)
            url = str(element.GetCachedPropertyValue(_VALUE) or "")
            if url.startswith("http"):
                result.append(Link(_clean(element.CachedName)[:200], url, element))
    except comtypes.COMError:
        pass
    return result


def out_of_view(hwnd: int, limit: int = 500) -> list[tuple[str, Link]]:
    """What can be used in a window but is scrolled out of sight: (kind, thing)."""
    uia = _uia()
    kinds = [_KIND_IDS[k] for k in ("button", "link", "checkbox", "radio", "edit", "combobox", "listitem", "tab", "treeitem", "dataitem", "splitbutton")]
    any_kind = uia.client.CreatePropertyCondition(_TYPE, kinds[0])
    for kind in kinds[1:]:
        any_kind = uia.client.CreateOrCondition(any_kind, uia.client.CreatePropertyCondition(_TYPE, kind))
    wanted = uia.client.CreateAndCondition(uia.client.CreatePropertyCondition(_OFFSCREEN, True), any_kind)
    cache = uia.client.CreateCacheRequest()
    for prop in (_NAME, _TYPE, _BOUNDS):
        cache.AddProperty(prop)
    result: list[tuple[str, Link]] = []
    try:
        found = uia.client.ElementFromHandle(hwnd).FindAllBuildCache(4, wanted, cache)
        for index in range(min(found.Length, limit)):
            element = found.GetElement(index)
            name, r = _clean(element.CachedName)[:150], element.CachedBoundingRectangle
            if name and r.right - r.left > 2 and r.bottom - r.top > 2:  # closed menus have no size: they cannot be scrolled to
                # A dynamic page can recycle a node between the query and the cache read.
                kind_id = element.GetCachedPropertyValue(_TYPE)
                if kind_id in kinds:
                    result.append((KINDS[kind_id], Link(name, "", element)))
    except comtypes.COMError:
        pass
    return result


def bring_into_view(link: Link) -> Rect | None:
    """Scroll the link into view; returns where it is now."""
    try:
        pattern = link.element.GetCurrentPattern(10017)
        if pattern:
            pattern.QueryInterface(_uia().core.IUIAutomationScrollItemPattern).ScrollIntoView()
            time.sleep(0.35)
        r = link.element.CurrentBoundingRectangle
    except (comtypes.COMError, ValueError):
        return None
    return Rect(r.left, r.top, r.right, r.bottom) if r.right - r.left > 2 and r.bottom - r.top > 2 else None


def _focused_text(limit: int = FOCUS_LIMIT) -> str | None:
    try:
        uia = _uia()
        pattern = uia.client.GetFocusedElement().GetCurrentPattern(10014)  # TextPattern
        if not pattern:
            return None
        text = pattern.QueryInterface(uia.core.IUIAutomationTextPattern)
        raw = str(text.DocumentRange.GetText(limit) or "").replace("\r\n", "\n").replace("\r", "\n")
        return _PRIVATE_USE.sub("", raw)
    except (OSError, AttributeError, ValueError):
        return None


def whole_text(hwnd: int, element: Element) -> str | None:
    """Everything that stands in a box, however long it is."""
    try:
        if element.focused and (text := _focused_text(200_000)) is not None:
            return text
        uia = _uia()
        found = uia.client.GetFocusedElement() if element.focused else live(hwnd, element)
        if pattern := found.GetCurrentPattern(10014):  # TextPattern
            return str(pattern.QueryInterface(uia.core.IUIAutomationTextPattern).DocumentRange.GetText(200_000) or "")
        pattern = found.GetCurrentPattern(10002)  # ValuePattern
        return str(pattern.QueryInterface(uia.core.IUIAutomationValuePattern).CurrentValue or "") if pattern else None
    except (OSError, AttributeError, ValueError, LookupError, RuntimeError):
        return None


def _lines(raw: object) -> str:
    """A text with one sign for each line end, letter for letter as long as the original counts them."""
    return str(raw or "").replace("\r\n", "\n").replace("\r", "\n").replace("\v", "\n").replace("\ufffc", " ").replace("\xa0", " ")


class Passage:
    """The text of one box or page, with ways to select a part of it. Every selection is read back."""

    def __init__(self, pattern: Any, limit: int = 400_000) -> None:
        self._pattern, self._all = pattern, pattern.DocumentRange
        self.text = _lines(self._all.GetText(limit))

    def _offset(self, place: Any, end: int = 0) -> int:
        """How many letters stand before a place."""
        before = self._all.Clone()
        before.MoveEndpointByRange(1, place, end)
        return len(_lines(before.GetText(-1)))

    def selection(self) -> tuple[int, int] | None:
        """What is selected; twice the same number is only the cursor."""
        try:
            chosen = self._pattern.GetSelection()
            if not chosen or not chosen.Length:
                return None
            one = chosen.GetElement(0)
            return self._offset(one), self._offset(one, 1)
        except (OSError, AttributeError, ValueError):
            return None

    def at(self, x: int, y: int) -> int | None:
        """The place of the text under a point of the screen."""
        try:
            return self._offset(self._pattern.RangeFromPoint(wintypes.POINT(x, y)))
        except (OSError, AttributeError, ValueError, TypeError, ctypes.ArgumentError):
            return None

    def _nth(self, piece: str, at: int) -> Any:
        """The place of ``piece`` that begins at this letter, found by the program's own search."""
        count, begin = 0, self.text.find(piece)
        while 0 <= begin < at:
            count, begin = count + 1, self.text.find(piece, begin + len(piece))
        if begin != at or count > 60:
            return None
        rest = self._all.Clone()
        for _ in range(count + 1):
            found = rest.FindText(piece, False, False)
            if not found:
                return None
            rest.MoveEndpointByRange(0, found, 1)
        return found

    def _by_search(self, start: int, end: int) -> Any:
        want = self.text[start:end]
        head = want.split("\n")[0][:60]
        tail = want.split("\n")[-1][-60:]
        if not head.strip() or not tail.strip():
            return None
        first, last = self._nth(head, start), self._nth(tail, end - len(tail))
        if not first or not last:
            return None
        both = first.Clone()
        both.MoveEndpointByRange(1, last, 1)
        return both

    def _by_steps(self, start: int, end: int) -> Any:
        there = self._all.Clone()
        there.MoveEndpointByRange(1, self._all, 0)
        there.MoveEndpointByUnit(1, 0, end)
        there.MoveEndpointByUnit(0, 0, start)
        return there

    def select(self, start: int, end: int) -> bool:
        """Select these letters. True only if exactly these words are selected afterwards."""
        want = " ".join(self.text[start:end].split())
        for way in (self._by_steps, self._by_search):
            try:
                there = way(start, end)
                if there is None or " ".join(_lines(there.GetText(-1)).split()) != want:
                    continue
                there.Select()
                with contextlib.suppress(OSError):
                    there.ScrollIntoView(True)
                for _ in range(4):
                    now = self.selection()
                    if now and " ".join(self.text[slice(*now)].split()) == want:
                        return True
                    time.sleep(0.06)
            except (OSError, AttributeError, ValueError):
                continue
        return False


class EditControl:
    """The same for the plain text box of Windows (class "Edit": the older Notepad and many small programs), which tells
    its words but offers no ranges. It takes and gives the selection by messages of its own."""

    def __init__(self, hwnd: int) -> None:
        self._hwnd = hwnd
        size = self._tell(0x0E, 0, 0)  # WM_GETTEXTLENGTH
        buffer = ctypes.create_unicode_buffer(size + 1)
        self._tell(0x0D, size + 1, ctypes.addressof(buffer))  # WM_GETTEXT
        self._raw = buffer.value
        self.text = _lines(self._raw)

    def _tell(self, message: int, first: int, second: int) -> int:
        answer = ctypes.c_size_t()
        if not winapi.user32.SendMessageTimeoutW(self._hwnd, message, first, second, 2, 2000, ctypes.byref(answer)):  # not if it hangs
            raise RuntimeError("the program does not answer")
        return answer.value

    def selection(self) -> tuple[int, int] | None:
        start, end = wintypes.DWORD(), wintypes.DWORD()
        self._tell(0xB0, ctypes.addressof(start), ctypes.addressof(end))  # EM_GETSEL
        return len(_lines(self._raw[: start.value])), len(_lines(self._raw[: end.value]))

    def at(self, x: int, y: int) -> int | None:
        point = wintypes.POINT(x, y)
        winapi.user32.ScreenToClient(self._hwnd, ctypes.byref(point))
        if len(self._raw) > 0xFFFF:  # the answer has room for no more
            return None
        place = self._tell(0xD7, 0, (point.y & 0xFFFF) << 16 | point.x & 0xFFFF) & 0xFFFF  # EM_CHARFROMPOS
        return len(_lines(self._raw[:place]))

    def _counted(self, place: int) -> int:
        """Where it is for Windows, which counts two signs for each end of a line."""
        seen = 0
        for index in range(len(self._raw)):
            if seen == place:
                return index
            seen += self._raw[index : index + 2] != "\r\n"
        return len(self._raw)

    def select(self, start: int, end: int) -> bool:
        self._tell(0xB1, self._counted(start), self._counted(end))  # EM_SETSEL
        self._tell(0xB7, 0, 0)  # EM_SCROLLCARET
        return self.selection() == (start, end)


def passage(hwnd: int, element: Element | None) -> Passage | EditControl | None:
    """The text of a box, or of the web page or document in this window; None if the program does not give it."""
    try:
        uia = _uia()
        if element is None:
            page = web_page(hwnd, 10)
            found = page.element if page else None
        else:
            found = uia.client.GetFocusedElement() if element.focused else live(hwnd, element)
        pattern = found.GetCurrentPattern(10014) if found else None  # TextPattern
        if pattern:
            return Passage(pattern.QueryInterface(uia.core.IUIAutomationTextPattern))
        box = int(found.CurrentNativeWindowHandle or 0) if found and element is not None and not element.password else 0
        return EditControl(box) if box and winapi.window_info(box).class_name == "Edit" else None
    except (OSError, AttributeError, ValueError, LookupError, RuntimeError):
        return None


_CODE_INPUT = re.compile(r"\b(?:inputarea|native-edit-context|ace_text-input|cm-content|codemirror\S*|monaco\S*)|editor content|^cursor at row \d+", re.IGNORECASE)


def hidden_inputs(hwnd: int) -> list[Element]:
    """The inputs of code editors that have no size of their own: the editor draws the code, and the input is only a point
    where its cursor is. They are left out of what is seen, because nobody could click them; the place is still right."""
    found: list[Element] = []
    try:
        uia = _uia()
        edits = uia.client.ElementFromHandle(hwnd).FindAll(4, uia.client.CreatePropertyCondition(_TYPE, 50004))
        walker = uia.client.RawViewWalker
        for index in range(min(edits.Length, 60)):
            e = edits.GetElement(index)
            name, sort = _clean(e.CurrentName)[:150], _clean(e.CurrentClassName)[:80]
            if e.CurrentIsPassword or not _CODE_INPUT.search(name) and not _CODE_INPUT.search(sort):
                continue
            r = e.CurrentBoundingRectangle
            area = Rect(r.left, r.top, r.right, r.bottom)
            if area.height < 2 or not (area.left or area.top):  # not even a place: the part of the page around it
                around = walker.GetParentElement(e)
                for _ in range(4):
                    if around is None:
                        break
                    r = around.CurrentBoundingRectangle
                    if r.right - r.left > 60 and r.bottom - r.top > 20:
                        break
                    around = walker.GetParentElement(around)
                if around is None or around.CurrentControlType == 50030 and not (area.left or area.top):
                    continue
                if around.CurrentControlType != 50030:
                    area = Rect(r.left, r.top, r.right, r.bottom)
            found.append(Element(20_000 + index, "edit", name, area, None, None, bool(e.CurrentHasKeyboardFocus), False, True, _clean(e.CurrentAutomationId)[:80], "", sort))
    except (OSError, AttributeError, ValueError):
        pass
    return found


def cursor_in_box() -> bool:
    """Is the cursor in something that takes words, however small it says it is?"""
    try:
        focused = _uia().client.GetFocusedElement()
        return focused.CurrentControlType in (50004, 50030) and not focused.CurrentIsPassword and not (
            focused.CurrentControlType == 50030 and winapi.window_info(winapi.root_window(winapi.foreground_window())).process in BROWSER_PROCESSES)  # there it is the page
    except (OSError, AttributeError, ValueError):
        return False


def focused_name() -> str:
    """The name of what has the cursor, "" if it is not known. Also of inputs that have no size."""
    try:
        return _clean(_uia().client.GetFocusedElement().CurrentName)[:200]
    except (OSError, AttributeError, ValueError):
        return ""


def _cursor_box(hwnd: int) -> Any:
    """The box of this window that has the cursor. After a list was open, editors go on for a while to tell its last row as the focus,
    so the boxes themselves are asked."""
    uia = _uia()
    edits = uia.client.ElementFromHandle(hwnd).FindAll(4, uia.client.CreatePropertyCondition(_TYPE, 50004))
    for index in range(min(edits.Length, 80)):
        if (e := edits.GetElement(index)).CurrentHasKeyboardFocus and not e.CurrentIsPassword:
            return e
    return None


def box_with_cursor(hwnd: int) -> str:
    """The name of the box of this window that has the cursor, "" if none."""
    try:
        if (e := _cursor_box(hwnd)) is not None:
            return _clean(e.CurrentName)[:200]
    except (OSError, AttributeError, ValueError):
        return ""
    return focused_name() if cursor_in_box() else ""


def around_cursor(hwnd: int) -> str:
    """The names that the program itself gives to the parts around that box, from the inside out: "monaco-editor chat-input-container ...".
    An editor for code and the box of a chat may both be called the same for people who cannot see them."""
    found = []
    try:
        walker, e = _uia().client.RawViewWalker, _cursor_box(hwnd)
        for _ in range(40):
            if e is None:
                break
            found.append(f"{_clean(e.CurrentClassName)[:120]} {_clean(e.CurrentAutomationId)[:60]}".strip())
            e = walker.GetParentElement(e)
    except (OSError, AttributeError, ValueError):
        pass
    return " | ".join(f for f in found if f)


def focus_left(box: Element | None) -> bool:
    """Has the cursor gone from this box to somewhere else? A quick look for while something is typed."""
    try:
        focused = _uia().client.GetFocusedElement()
        if focused.CurrentIsPassword:
            return True
        if box is None or _clean(focused.CurrentName)[:150] == box.name:
            return False
        r = focused.CurrentBoundingRectangle
        return not (r.left < box.rect.right and box.rect.left < r.right and r.top < box.rect.bottom and box.rect.top < r.bottom)
    except (OSError, AttributeError, ValueError):
        return False


def selected_text_length() -> int:
    """How many characters are selected in the focused text control (0 if unknown)."""
    try:
        uia = _uia()
        focused = uia.client.GetFocusedElement()
        pattern = focused.GetCurrentPattern(10014)  # TextPattern
        if not pattern:
            return 0
        text = pattern.QueryInterface(uia.core.IUIAutomationTextPattern)
        ranges = text.GetSelection()
        return sum(len(ranges.GetElement(i).GetText(-1) or "") for i in range(ranges.Length))
    except (OSError, AttributeError, ValueError):
        return 0


_PRIVATE_USE = re.compile(r"[\ue000-\uf8ff\u200b-\u200f\ufeff\ufffc]")


def _clean(text: object) -> str:
    return " ".join(_PRIVATE_USE.sub(" ", str(text or "")).split())


# What a browser itself writes behind the title of a tab: "Inbox - High memory usage - 814 MB", "Lofi - Audio playing"
_TAB_NOTE = re.compile(r"(?: [-–—] (?:(?:high )?memory usage(?: [-–—] [\d.,]+ ?[kmg]b)?|audio (?:playing|muted)|inactive tab(?: [-–—] [\d.,]+ ?[kmg]b freed up)?))+$", re.IGNORECASE)


def _build(nodes: list[tuple[Rect, dict[int, object]]], clip: Rect, flow: list[Element] | None = None) -> tuple[list[Element], str, list[tuple[Rect, str]]]:
    elements: list[Element] = []
    texts: list[tuple[Rect, str]] = []
    for rect, p in nodes:
        left, top = max(rect.left, clip.left), max(rect.top, clip.top)
        right, bottom = min(rect.right, clip.right), min(rect.bottom, clip.bottom)
        if (right - left < 2 or bottom - top < 2) and not (
            right > left and bottom > top and p.get(_FOCUSED) and p.get(_TYPE) == 50004
        ):  # integrated terminals sometimes focus a one-pixel input
            continue
        visible = Rect(left, top, right, bottom)
        type_id = p.get(_TYPE)
        if not isinstance(type_id, int) or type_id not in KINDS:
            continue  # e.g. a table (50036) returned alongside its editable children
        name = _clean(p[_NAME])
        if type_id == 50019:
            name = _TAB_NOTE.sub("", name)
        if type_id == 50020:
            if name:
                texts.append((visible, name))
                if flow is not None:
                    flow.append(Element(-len(texts), "text", name, visible))
            continue
        if type_id in (50025, 50026, 50006) and not (p[_HAS_INVOKE] or p[_FOCUSABLE]):
            continue  # Layout containers and decorative images.
        if type_id == 50006 and not name:
            continue
        selected: bool | None = None
        if p[_HAS_SELECTION_ITEM] and type_id in (50013, 50007, 50019, 50024, 50029):
            selected = bool(p[_SELECTED])
        elif p[_HAS_TOGGLE]:
            selected = {0: False, 1: True}.get(int(p[_TOGGLE]))  # type: ignore[call-overload]
        password = bool(p[_PASSWORD])
        value: str | None = None
        editable = False
        if p[_HAS_VALUE] and not password:
            value = _clean(p[_VALUE])[:VALUE_LIMIT] or None
            editable = not p[_READ_ONLY] and type_id in (50004, 50030, 50003)
        if type_id == 50004:
            editable = editable or not p[_READ_ONLY]
        elements.append(
            Element(
                id=len(elements) + 1,
                kind=KINDS[type_id],
                name=name[:150],
                rect=visible,
                value=value,
                selected=selected,
                focused=bool(p[_FOCUSED]),
                password=password,
                editable=editable,
                automation_id=_clean(p[_AUTOMATION_ID])[:80],
                class_name=_clean(p[_CLASS])[:80],
            )
        )
        if flow is not None:
            flow.append(elements[-1])
    return elements, _join_text(texts, elements), texts


def _blocks(nodes: list[tuple[Rect, dict[int, object]]]) -> dict[str, str]:
    """Text of several lines, such as a piece of code, with its lines and their beginnings; the key is the same text in one line."""
    raw = (str(p.get(_NAME) or "") for _, p in nodes if p.get(_TYPE) == 50020)
    return {_clean(t): "\n".join(line.rstrip() for line in t.replace("\r\n", "\n").strip("\r\n").split("\n")) for t in raw if "\n" in t.strip()}


def _join_text(texts: list[tuple[Rect, str]], elements: list[Element]) -> str:
    """Join text fragments into lines, dropping text that only repeats a control's label."""
    owners = [(e.rect, e.name) for e in elements if e.kind not in ("document", "group", "custom")]
    lines: list[str] = []
    previous: Rect | None = None
    for rect, text in texts:
        cx, cy = rect.center
        if any(r.contains(cx, cy) and text in name for r, name in owners):
            continue
        if previous is not None:
            shared = min(previous.bottom, rect.bottom) - max(previous.top, rect.top)
            shorter = min(previous.height, rect.height)
            gap = rect.left - previous.right
            if shared >= shorter / 2 and -2 <= gap <= shorter:
                lines[-1] += " " + text
                previous = rect
                continue
        if not lines or lines[-1] != text:
            lines.append(text)
        previous = rect
    return "\n".join(lines)


_settled: set[tuple[int, str]] = set()  # pages already waited for (window, title)


def _page_items(nodes: list[tuple[Rect, dict[int, object]]]) -> int:
    """How many controls lie inside the web page, not counting the browser's own buttons."""
    pages = [r for r, p in nodes if p[_TYPE] == 50030 and r.right > r.left and r.bottom > r.top]
    if not pages:
        return 0
    page = max(pages, key=lambda r: (r.right - r.left) * (r.bottom - r.top))
    return sum(
        1 for r, p in nodes
        if p[_TYPE] != 50030 and page.left <= r.center[0] <= page.right and page.top <= r.center[1] <= page.bottom
    )  # fmt: skip


def _steady(count: int, before: int) -> bool:
    """Is the page there? On a page with films or advertisements a few things come and go for ever: that is not waited for."""
    return count >= 3 and (count == before or before >= 40 and abs(count - before) <= 0.06 * before)


def _page_name(title: str) -> str:
    """"(3) Clip Tube" is the same page as "(2) Clip Tube"."""
    return re.sub(r"^\(\d+\+?\)\s*", "", title)


def _popups(uia: _Uia, hwnd: int, monitor: Rect, count: int) -> list[Element]:
    """What the open menus of a window hold. Many programs show each menu in a small window of its own."""
    result: list[Element] = []
    for popup in winapi.popups(hwnd):
        try:
            found = _build(uia.snapshot(popup), monitor)[0]
        except (comtypes.COMError, OSError, ValueError):
            continue  # it has just been closed
        for e in found:
            if e.kind != "document":
                count += 1
                e.id = count
                result.append(e)
    return result


def open_menu(elements: Sequence[Element], popped: Sequence[Element] = ()) -> list[Element]:
    """The entries of an open menu: they stand below each other, those of a menu bar side by side."""
    entries = [e for e in elements if e.kind == "menuitem" and e.name and e.rect.height < 90]
    columns: list[list[Element]] = []
    for e in entries:
        column = next((c for c in columns if abs(c[0].rect.left - e.rect.left) < 8), None)
        if column is None:
            columns.append([e])
        elif all(abs(o.rect.top - e.rect.top) > 8 for o in column):
            column.append(e)
    return [e for c in columns if len(c) > 1 for e in c] + [e for e in popped if e.name and e.kind in ("menuitem", "listitem")]


def glance(hwnd: int) -> Observation:
    """Which window it is and where, without anything that is in it."""
    with winapi.physical_pixels():
        hwnd = winapi.root_window(hwnd)
        if not hwnd:
            raise RuntimeError("No window is in front")
        rect, monitor = winapi.window_rect(hwnd), winapi.monitor_rect_for_window(hwnd)
        clip = Rect(max(rect.left, monitor.left), max(rect.top, monitor.top), min(rect.right, monitor.right), min(rect.bottom, monitor.bottom))
        return Observation(winapi.window_info(hwnd), clip, monitor, [], "")


def observe(hwnd: int | None = None, settle_browser: bool = True) -> Observation:
    """Read the front window (or ``hwnd``)."""
    with winapi.physical_pixels():
        asked_for, troubles = hwnd, 0
        hwnd = winapi.root_window(hwnd or winapi.foreground_window())
        if not hwnd:
            raise RuntimeError("No window is in front")
        info = winapi.window_info(hwnd)
        window_rect = winapi.window_rect(hwnd)
        monitor = winapi.monitor_rect_for_window(hwnd)
        clip = Rect(
            max(window_rect.left, monitor.left),
            max(window_rect.top, monitor.top),
            min(window_rect.right, monitor.right),
            min(window_rect.bottom, monitor.bottom),
        )
        uia = _uia()
        browser = info.process in BROWSER_PROCESSES
        page = (hwnd, _page_name(info.title))
        if page in _settled or not settle_browser:
            patience = 0.0
        else:
            patience = 3.0 if browser else 0.8
        deadline = time.monotonic() + patience
        previous = -1
        asked = False
        while True:
            try:
                nodes = uia.snapshot(hwnd)
            except comtypes.COMError as error:
                # Happens for a moment while a window opens or closes: look again.
                troubles += 1
                time.sleep(0.25)
                if not winapi.user32.IsWindow(hwnd) and asked_for is None:
                    return observe(None, settle_browser)
                if troubles < 4:
                    continue
                raise RuntimeError("This window cannot be read right now. Please try again.") from error
            # Browsers and Electron apps build their tree only after the first request, and a
            # page may still be loading: until then only the toolbar is there.
            if browser:
                count = _page_items(nodes)
                warming = not _steady(count, previous)
                previous = count
                if count < 3 and not asked:
                    asked = True
                    winapi.ask_for_contents(hwnd)
            else:
                warming = any(p[_TYPE] == 50030 for _, p in nodes) and len(nodes) < 12
            if not warming or time.monotonic() >= deadline:
                break
            time.sleep(0.2 if browser else 0.12)
        if settle_browser:
            if len(_settled) > 300:
                _settled.clear()
            if not browser or previous >= 3:  # a page that showed nothing is waited for again
                _settled.add(page)
    elements, page_text, texts = _build(nodes, clip)
    sight.label_boxes(elements, texts)
    popped = _popups(uia, hwnd, monitor, len(elements))
    observation = Observation(info, clip, monitor, elements + popped, page_text, texts=texts, menu=open_menu(elements, popped), blocks=_blocks(nodes))
    focus = observation.focused
    # Text editors often do not report their contents as a value; read it so the
    # model can see what is already typed (and not type it again).
    if focus and not focus.password and (
        focus.kind == "edit" or (focus.kind == "document" and info.process not in BROWSER_PROCESSES)
    ):
        text = _focused_text()
        observation.focused_text = text if text is not None else focus.value
    return observation


# ---------------------------------------------------------- annotated screenshot

_COLORS = ("#d62828", "#1d4ed8", "#15803d", "#7e22ce", "#c2410c", "#0e7490")


def annotated_jpeg(observation: Observation, max_dim: int = 1024, max_bytes: int = 180_000) -> str:
    """Screenshot of the front window with numbered badges, as a data URL."""
    image = observation.screenshot().convert("RGB")
    area = observation.window_rect
    scale = min(1.0, max_dim / max(image.size))
    canvas = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))))
    draw = ImageDraw.Draw(canvas)
    size = max(11, round(max(canvas.size) / 80))
    try:
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont = ImageFont.truetype("arialbd.ttf", size)
    except OSError:
        font = ImageFont.load_default(size)
    placed: list[tuple[float, float, float, float]] = []
    for element in _prioritized(observation.elements, MAX_ELEMENTS):
        r = element.rect
        box = (
            (r.left - area.left) * scale,
            (r.top - area.top) * scale,
            (r.right - area.left) * scale,
            (r.bottom - area.top) * scale,
        )
        color = _COLORS[element.id % len(_COLORS)]
        if element.kind != "document":
            draw.rectangle(box, outline=color, width=1)
        label = str(element.id)
        width = draw.textlength(label, font=font) + 4
        x, y = max(0.0, box[0] - width), max(0.0, box[1])
        if any(abs(x - px) < width and abs(y - py) < size for px, py, _, _ in placed):
            x, y = box[0], max(0.0, box[1] - size - 2)
        placed.append((x, y, x + width, y + size + 2))
        draw.rectangle((x, y, x + width, y + size + 2), fill=color)
        draw.text((x + 2, y), label, fill="white", font=font)
    for quality in (75, 60, 45, 35):
        buffer = io.BytesIO()
        canvas.save(buffer, "JPEG", quality=quality, optimize=True)
        if buffer.tell() <= max_bytes:
            break
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def grid_to_screen(observation: Observation, x: float, y: float) -> tuple[int, int]:
    """Map a point given on a 0..1000 grid of the window screenshot to screen pixels."""
    r = observation.window_rect
    if not (0 <= x <= 1000 and 0 <= y <= 1000):
        raise ValueError(f"Coordinates must be 0-1000, got {x},{y}")
    return r.left + round(x * r.width / 1000), r.top + round(y * r.height / 1000)


def change_signature(observation: Observation) -> str:
    """A cheap fingerprint to tell whether an action changed anything."""
    parts = [observation.window.title]
    parts += [f"{e.kind}|{e.name}|{e.value}|{e.selected}" for e in observation.elements]
    parts.append(re.sub(r"\b\d{1,2}:\d{2}(:\d{2})?\b", "", observation.page_text))
    return "\n".join(parts)
