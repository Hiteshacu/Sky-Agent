"""How Sky Agent looks: its symbol, its own pointer and soft-edged cards, drawn here and shown in see-through windows.

The symbol is a white kite that is also a pointer, on a disc in the colours of the evening sky.
"""

from __future__ import annotations

import ctypes
import functools
import math
import tkinter as tk
from ctypes import wintypes

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import winapi

VIOLET, ROSE, CORAL = (108, 77, 246), (222, 84, 160), (255, 138, 92)
INK, SOFT, FAINT, CARD = "#1b1833", "#5f5b78", "#9a96b0", "#ffffff"
ACCENT = "#6c4df6"
_FINE = 4  # drawn this many times larger, then made smaller, for smooth edges


def _mix(a: tuple[int, ...], b: tuple[int, ...], t: float) -> tuple[int, ...]:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b, strict=True))


@functools.lru_cache(maxsize=8)
def _dusk(size: int) -> Image.Image:
    """The colours of the disc, from the upper left to the lower right."""
    small = Image.new("RGB", (32, 32))
    for y in range(32):
        for x in range(32):
            t = (x * 0.45 + y * 0.75) / 37.2
            small.putpixel((x, y), _mix(VIOLET, ROSE, t * 2) if t < 0.5 else _mix(ROSE, CORAL, min(1.0, t * 2 - 1)))
    return small.resize((size, size), Image.Resampling.BICUBIC)


# The kite, on a square from -1 to 1. Its tip points to the upper left, like a pointer.
_KITE = ((-0.62, -0.62), (0.55, -0.12), (0.10, 0.10), (-0.12, 0.55))
_TAIL = ((0.36, 0.36, 0.085), (0.58, 0.56, 0.062))


def _kite(draw: ImageDraw.ImageDraw, middle: float, half: float, turn: float = 0.0, fill: object = "white") -> None:
    c, s = math.cos(turn), math.sin(turn)

    def at(x: float, y: float) -> tuple[float, float]:
        return middle + (x * c - y * s) * half, middle + (x * s + y * c) * half

    points = [at(x, y) for x, y in _KITE]
    draw.polygon(points, fill=fill)  # type: ignore[arg-type]
    round_by = half * 0.075
    draw.line([*points, points[0], points[1]], fill=fill, width=max(1, round(round_by * 2)), joint="curve")  # type: ignore[arg-type]
    for x, y, r in _TAIL:
        px, py = at(x, y)
        draw.ellipse((px - r * half, py - r * half, px + r * half, py + r * half), fill=fill)  # type: ignore[arg-type]


@functools.lru_cache(maxsize=256)
def symbol(size: int, turn: float = 0.0, grey: bool = False) -> Image.Image:
    """The symbol alone, ``size`` pixels wide."""
    big = size * _FINE
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
    disc = _dusk(big).convert("RGBA")
    light = Image.new("L", (big, big), 0)
    ImageDraw.Draw(light).ellipse((big * 0.08, -big * 0.42, big * 0.92, big * 0.42), fill=70)
    disc = Image.composite(Image.new("RGBA", (big, big), "white"), disc, light.filter(ImageFilter.GaussianBlur(big / 12)))
    _kite(ImageDraw.Draw(disc), big / 2, big * 0.40, turn)
    if grey:
        disc = Image.blend(disc, disc.convert("L").convert("RGBA"), 0.75)
    disc.putalpha(mask)
    return disc.resize((size, size), Image.Resampling.LANCZOS)


@functools.lru_cache(maxsize=256)
def avatar(size: int, ring: int = 0, turn: int = -1, grey: bool = False) -> Image.Image:
    """The symbol with its shadow. ``ring`` 0..8: how loud the user speaks; ``turn`` 0..23: a dot going round at work."""
    disc = round(size * 0.62)
    picture = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
    draw, middle = ImageDraw.Draw(picture), size
    if ring:
        for spread, alpha in ((0.055, 110), (0.10, 55)):
            r = disc * (1 + spread * ring / 3)
            draw.ellipse((middle - r, middle - r, middle + r, middle + r), fill=(*VIOLET, alpha))
    else:
        shadow = Image.new("RGBA", picture.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).ellipse((middle - disc, middle - disc * 0.90, middle + disc, middle + disc * 1.10), fill=(40, 25, 90, 110))
        picture = Image.alpha_composite(picture, shadow.filter(ImageFilter.GaussianBlur(size / 14)))
    picture = picture.resize((size, size), Image.Resampling.LANCZOS)
    sway = math.sin(turn / 24 * math.tau) * 0.16 if turn >= 0 else 0.0
    picture.alpha_composite(symbol(disc, round(sway, 3), grey), ((size - disc) // 2, (size - disc) // 2))
    if turn >= 0:
        dot = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
        draw = ImageDraw.Draw(dot)
        for back in range(5):
            angle = (turn - back * 0.8) / 24 * math.tau
            x, y, r = size + math.cos(angle) * disc * 1.17, size + math.sin(angle) * disc * 1.17, size * (0.055 - back * 0.008)
            draw.ellipse((x - r, y - r, x + r, y + r), fill=(*_mix(VIOLET, CORAL, back / 4), 255 - back * 45))
        picture.alpha_composite(dot.resize((size, size), Image.Resampling.LANCZOS))
    return picture


@functools.lru_cache(maxsize=32)
def pointer(size: int, press: int = 0) -> Image.Image:
    """The agent's own pointer: the kite in colour with a white edge. ``press`` 1..6: the ring of a click."""
    big = size * _FINE
    outline = Image.new("L", (big, big), 0)
    inner = Image.new("L", (big, big), 0)
    # The tip is at a quarter of the picture, so that the ring fits around it.
    middle, half = big * 0.25 + big * 0.62 * 0.40, big * 0.40
    points = [(middle + x * half, middle + y * half) for x, y in _KITE]
    for mask, wide in ((outline, big * 0.085), (inner, big * 0.022)):
        draw = ImageDraw.Draw(mask)
        draw.polygon(points, fill=255)
        draw.line([*points, points[0], points[1]], fill=255, width=round(wide), joint="curve")
    result = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    if press:
        ring, r = Image.new("RGBA", (big, big), (0, 0, 0, 0)), big * (0.05 + 0.032 * press)
        tip = big * 0.25
        ImageDraw.Draw(ring).ellipse((tip - r, tip - r, tip + r, tip + r), outline=(*VIOLET, 230 - press * 30), width=round(big * 0.022))
        result = Image.alpha_composite(result, ring)
    shadow = Image.new("RGBA", (big, big), (30, 18, 70, 0))
    shadow.putalpha(ImageChops.offset(outline, 0, round(big * 0.02)).filter(ImageFilter.GaussianBlur(big / 40)).point(lambda v: v * 2 // 5))
    result = Image.alpha_composite(result, shadow)
    white = Image.new("RGBA", (big, big), (255, 255, 255, 0))
    white.putalpha(outline)
    result = Image.alpha_composite(result, white)
    colour = _dusk(big).convert("RGBA")
    colour.putalpha(inner)
    return Image.alpha_composite(result, colour).resize((size, size), Image.Resampling.LANCZOS)


@functools.lru_cache(maxsize=24)
def card(width: int, height: int, radius: int, edge: int) -> Image.Image:
    """A white card with round corners and a soft shadow; ``edge`` pixels of room around it for the shadow."""
    w, h = width + 2 * edge, height + 2 * edge
    shadow = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shadow).rounded_rectangle((edge, edge + edge // 4, edge + width, edge + height + edge // 4), radius, fill=78)
    result = Image.new("RGBA", (w, h), (30, 20, 70, 0))
    result.putalpha(shadow.filter(ImageFilter.GaussianBlur(edge / 2.6)))
    big = Image.new("L", (width * 3, height * 3), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, width * 3 - 1, height * 3 - 1), radius * 3, fill=255)
    white = Image.new("RGBA", (width, height), CARD)
    white.putalpha(big.resize((width, height), Image.Resampling.LANCZOS))
    result.alpha_composite(white, (edge, edge))
    return result


# --------------------------------------------------------------- see-through windows


class _Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_byte)]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG), ("planes", wintypes.WORD), ("bits", wintypes.WORD),
        ("compression", wintypes.DWORD), ("image", wintypes.DWORD), ("xppm", wintypes.LONG), ("yppm", wintypes.LONG), ("used", wintypes.DWORD), ("important", wintypes.DWORD),
    ]  # fmt: skip


_gdi32 = ctypes.WinDLL("gdi32")
_user32 = ctypes.WinDLL("user32")
_gdi32.CreateCompatibleDC.restype = _gdi32.CreateDIBSection.restype = _gdi32.SelectObject.restype = ctypes.c_void_p
_gdi32.CreateCompatibleDC.argtypes = (ctypes.c_void_p,)
_gdi32.CreateDIBSection.argtypes = (ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD)
_gdi32.SelectObject.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
_gdi32.DeleteObject.argtypes = _gdi32.DeleteDC.argtypes = (ctypes.c_void_p,)
_user32.UpdateLayeredWindow.argtypes = (
    wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
)  # fmt: skip
_LAYERED, _THROUGH, _TOOL, _QUIET = 0x80000, 0x20, 0x80, 0x08000000


def frame(window: tk.Misc) -> int:
    return int(window.wm_frame(), 16)  # type: ignore[attr-defined]


def quiet(window: tk.Misc, through: bool = False) -> None:
    """No button in the taskbar; with ``through`` also no focus, and clicks go to what is below."""
    style = winapi.user32.GetWindowLongW(frame(window), -20)
    winapi.user32.SetWindowLongW(frame(window), -20, style | _TOOL | (_LAYERED | _THROUGH | _QUIET if through else 0))


class Picture:
    """A window that is nothing but a picture with soft edges."""

    def __init__(self, root: tk.Misc, through: bool = True) -> None:
        self.window = tk.Toplevel(root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.withdraw()
        self.window.update_idletasks()
        style = winapi.user32.GetWindowLongW(frame(self.window), -20)
        winapi.user32.SetWindowLongW(frame(self.window), -20, style | _LAYERED | _TOOL | _QUIET | (_THROUGH if through else 0))
        self.shown = False
        self._last: tuple[int, int, int] | None = None

    def show(self, image: Image.Image, x: int, y: int) -> None:
        if self._last != (id(image), x, y):
            self._paint(image, x, y)
            self._last = (id(image), x, y)
        if not self.shown:
            self.shown = True
            self.window.geometry(f"{image.width}x{image.height}+{x}+{y}")
            self.window.deiconify()
            self.window.attributes("-topmost", True)
            self._paint(image, x, y)

    def hide(self) -> None:
        if self.shown:
            self.shown = False
            self._last = None
            self.window.withdraw()

    def _paint(self, image: Image.Image, x: int, y: int) -> None:
        width, height = image.size
        info = _BitmapInfo(ctypes.sizeof(_BitmapInfo), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        dc = _gdi32.CreateCompatibleDC(None)
        bitmap = _gdi32.CreateDIBSection(dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        if not bitmap:
            _gdi32.DeleteDC(dc)
            return
        data = image.convert("RGBa").tobytes("raw", "BGRa")
        ctypes.memmove(bits, data, len(data))
        old = _gdi32.SelectObject(dc, bitmap)
        size, zero, place = wintypes.SIZE(width, height), wintypes.POINT(0, 0), wintypes.POINT(x, y)
        blend = _Blend(0, 0, 255, 1)
        _user32.UpdateLayeredWindow(frame(self.window), None, ctypes.byref(place), ctypes.byref(size), dc, ctypes.byref(zero), 0, ctypes.byref(blend), 2)
        _gdi32.SelectObject(dc, old)
        _gdi32.DeleteObject(bitmap)
        _gdi32.DeleteDC(dc)


@functools.lru_cache(maxsize=16)
def plate(width: int, height: int, color: str) -> Image.Image:
    """A button's background: a rounded plate on white."""
    big = Image.new("RGB", (width * 3, height * 3), CARD)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, width * 3 - 1, height * 3 - 1), height * 3 // 2, fill=color)
    return big.resize((width, height), Image.Resampling.LANCZOS)
