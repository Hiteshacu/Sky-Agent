"""Reading words off the screen with the text recognition that is part of Windows: offline and free.

For programs that do not tell what their buttons are called (games, remote desktops, some older programs).
"""

from __future__ import annotations

import re
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from PIL import Image, ImageDraw

from .winapi import Rect

_engine: list[Any] = []
_worker = ThreadPoolExecutor(1, "sky-ocr")


def _reader() -> Any:
    if not _engine:
        try:
            from winrt.windows.globalization import Language
            from winrt.windows.media.ocr import OcrEngine

            engine = OcrEngine.try_create_from_user_profile_languages()
            if engine is None:
                engine = OcrEngine.try_create_from_language(Language("en-US"))
            _engine.append(engine)
        except (ImportError, OSError, RuntimeError):  # not part of this Windows
            _engine.append(None)
    return _engine[0]


def lines(picture: Image.Image, left: int = 0, top: int = 0) -> list[tuple[Rect, str]]:
    """The pieces of text in a picture and where they are; ``left``/``top``: where the picture is on the screen.
    Windows allows waiting for the result only in a thread that has no windows of its own, so it gets one."""
    return _worker.submit(_lines, picture, left, top).result(timeout=6)


def warm_up() -> Future[list[tuple[Rect, str]]]:
    """Read one word in the background: the first time Windows may need more than the six seconds that anybody waits for it."""
    picture = Image.new("RGB", (240, 60), "white")
    ImageDraw.Draw(picture).text((20, 20), "Hello there", fill="black")
    return _worker.submit(_lines, picture, 0, 0)


def _lines(picture: Image.Image, left: int, top: int) -> list[tuple[Rect, str]]:
    engine = _reader()
    if engine is None:
        return []
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter

    limit = 2600
    scale = min(1.0, limit / max(picture.size))
    if scale < 1:
        picture = picture.resize((round(picture.width * scale), round(picture.height * scale)))
    writer = DataWriter()
    writer.write_bytes(picture.convert("RGBA").tobytes("raw", "BGRA"))
    bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, picture.width, picture.height)
    try:
        found = engine.recognize_async(bitmap).get()
    except (OSError, RuntimeError):
        return []
    result: list[tuple[Rect, str]] = []
    for line in found.lines:
        words: list[Any] = []
        for word in line.words:
            box = word.bounding_rect
            # A wide gap: the next button or column, not the same text.
            if words and box.x - (words[-1][0].x + words[-1][0].width) > 1.6 * max(box.height, words[-1][0].height):
                result.append(_piece(words, scale, left, top))
                words = []
            words.append((box, word.text))
        if words:
            result.append(_piece(words, scale, left, top))
    return [(r, t) for r, t in result if re.search(r"\w", t)]


def _piece(words: list[Any], scale: float, left: int, top: int) -> tuple[Rect, str]:
    boxes = [b for b, _ in words]
    x1, y1 = min(b.x for b in boxes), min(b.y for b in boxes)
    x2, y2 = max(b.x + b.width for b in boxes), max(b.y + b.height for b in boxes)
    return Rect(left + round(x1 / scale), top + round(y1 / scale), left + round(x2 / scale), top + round(y2 / scale)), " ".join(t for _, t in words)
