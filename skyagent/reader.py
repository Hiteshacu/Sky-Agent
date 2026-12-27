"""Reading a picture that holds code or small signs, where the text recognition of Windows (ocr.py) loses too much: RapidOCR with PP-OCR's
models, on this PC, offline. Measured on 24 pictures of little programs: 99.7 % of the letters right instead of 86 %, and the AI that got
only these words answered 24 of 24 instead of 8.

It runs in a small process of its own: it brings another copy of the engine that the speech recognition uses, which must not meet the first
one, and the 300 MB are free again when no picture was read for a while. Without its parts installed, Windows reads the picture.
"""

from __future__ import annotations

import contextlib
import io
import os
import secrets
import subprocess
import sys
import threading
import time
from importlib import util
from multiprocessing.connection import Client, Connection, Listener
from typing import Any

from PIL import Image

from . import guard, ocr, product
from .winapi import Rect

SWITCH = "--read-pictures"
_KEY = "SKY_READER_KEY"
_AT = "SKY_READER_AT"
STARTS = 20.0  # seconds for the first picture: the models are loaded
READS = 8.0  # for each one after that
IDLE = 600.0
_lock = threading.Lock()
_line: Connection | None = None
_helper: subprocess.Popen[bytes] | None = None
_failed = 0


def there() -> bool:
    return _failed < 2 and util.find_spec("rapidocr") is not None and util.find_spec("onnxruntime") is not None


def lines(picture: Image.Image) -> tuple[list[tuple[Rect, str]], bool]:
    """(the pieces of text and where they are, read well?). The second one is False if only Windows could read it."""
    if there():
        with contextlib.suppress(OSError, EOFError, ValueError, TimeoutError, subprocess.SubprocessError):
            return _asked(picture), True
    return ocr.lines(picture), False


def works() -> bool:
    """For the check of the setup."""
    from PIL import ImageDraw, ImageFont

    picture = Image.new("RGB", (420, 70), "white")
    ImageDraw.Draw(picture).text((20, 16), "total += 12 % 5", font=ImageFont.load_default(28), fill="black")
    found, well = lines(picture)
    _close()
    return well and "total+=12%5" in "".join(t for _, t in found).replace(" ", "")


def warm_up() -> None:
    """A picture will come soon: load the models beside the other work."""
    def work() -> None:
        with contextlib.suppress(OSError, EOFError, ValueError, TimeoutError, subprocess.SubprocessError):
            _asked(Image.new("RGB", (64, 32), "white"))

    if there() and _line is None:
        threading.Thread(target=work, name="sky-reader", daemon=True).start()


def _asked(picture: Image.Image) -> list[tuple[Rect, str]]:
    global _failed
    kept = io.BytesIO()
    picture.convert("RGB").save(kept, "PNG", compress_level=1)
    with _lock:
        try:
            line = _open()
            line.send_bytes(kept.getvalue())
            if not line.poll(READS):
                raise TimeoutError("the reader does not answer")
            found = line.recv()
        except (OSError, EOFError, TimeoutError):
            _failed += 1
            _close()
            raise
        _failed = 0
    return [(Rect(*(int(n) for n in box)), str(text)) for box, text in found]


def _open() -> Connection:
    global _line, _helper
    if _line is not None and _helper is not None and _helper.poll() is None:
        return _line
    _close()
    key = secrets.token_bytes(32)
    with Listener(authkey=key) as door:
        came: list[Any] = []

        def wait() -> None:
            with contextlib.suppress(Exception):
                came.append(door.accept())

        waiting = threading.Thread(target=wait, name="sky-reader-door", daemon=True)
        waiting.start()
        _helper = subprocess.Popen(
            [sys.executable, *([] if product.INSTALLED else ["-m", "skyagent"]), SWITCH],
            env={**os.environ, _KEY: key.hex(), _AT: str(door.address)}, cwd=None if product.INSTALLED else os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )  # fmt: skip
        ends = time.monotonic() + STARTS
        while waiting.is_alive() and time.monotonic() < ends and _helper.poll() is None:
            waiting.join(0.05)
    if not came:
        _close()
        raise TimeoutError("the reader did not start")
    line: Connection = came[0]
    _line = line
    if not line.poll(STARTS) or line.recv() != "ready":
        raise TimeoutError("the reader did not get ready")
    return came[0]


def _close() -> None:
    global _line, _helper
    if _line is not None:
        with contextlib.suppress(OSError):
            _line.close()
    if _helper is not None and _helper.poll() is None:
        with contextlib.suppress(OSError):
            _helper.kill()
    _line = _helper = None


# ---------------------------------------------------------------- the helper


def serve() -> int:
    """The process of its own. It ends with the program, or when nothing was to read for a while."""
    key = bytes.fromhex(os.environ.pop(_KEY, ""))
    at = os.environ.pop(_AT, "")
    if not key or not at:
        return 1
    with Client(at, authkey=key) as line:
        read = _engine()
        line.send("ready")
        while line.poll(IDLE):
            try:
                picture = line.recv_bytes()
            except EOFError:
                return 0
            try:
                line.send(read(picture))
            except Exception as error:  # noqa: BLE001 - one odd picture does not end it
                guard.note(f"reader: {type(error).__name__}")
                line.send([])
    return 0


def _engine() -> Any:
    import logging

    import numpy as np
    from rapidocr import RapidOCR

    logging.disable(logging.WARNING)
    engine = RapidOCR()

    def read(picture: bytes) -> list[tuple[tuple[int, int, int, int], str]]:
        with Image.open(io.BytesIO(picture)) as shown:
            pixels = np.array(shown.convert("RGB"))[:, :, ::-1]
        found: Any = engine(pixels)
        if found is None or found.boxes is None or not found.txts:
            return []
        return [((round(min(p[0] for p in box)), round(min(p[1] for p in box)), round(max(p[0] for p in box)), round(max(p[1] for p in box))), text)
                for box, text in zip(found.boxes, found.txts, strict=False)]  # fmt: skip

    return read
