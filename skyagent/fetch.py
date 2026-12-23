"""Download a file once: goes on where it stopped, and accepts exactly the expected file only."""

from __future__ import annotations

import hashlib
import shutil
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

TRIES = 8


class Stopped(Exception):
    """The program is closing."""


def fetch(url: str, size: int, digest: str, target: Path, progress: Callable[[int], object] = lambda _: None, stopped: Callable[[], bool] = lambda: False) -> None:
    """``progress`` gets the bytes that are there. A bad line is tried again; what was loaded is kept, also until the next start."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    if shutil.disk_usage(target.parent).free < size - (part.stat().st_size if part.exists() else 0) + 300_000_000:
        raise OSError(f"there is not enough room on the disk ({size // 1_000_000 + 300} MB are needed)")
    failed = 0
    while (done := part.stat().st_size if part.exists() else 0) < size:
        try:
            _more(url, size, part, done, progress, stopped)
        except OSError:
            failed = failed + 1 if part.exists() and part.stat().st_size == done or not part.exists() else 1
            if failed >= TRIES:
                raise
            for _ in range(min(2**failed, 30) * 5):
                if stopped():
                    raise Stopped from None
                time.sleep(0.2)
    checksum = hashlib.sha256()
    with part.open("rb") as file:
        while chunk := file.read(1 << 20):
            checksum.update(chunk)
    if part.stat().st_size != size or checksum.hexdigest() != digest:
        part.unlink()
        raise ValueError("the file is damaged or was changed")
    part.replace(target)


def _more(url: str, size: int, part: Path, done: int, progress: Callable[[int], object], stopped: Callable[[], bool]) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "SkyAgent", **({"Range": f"bytes={done}-"} if done else {})})
    with urllib.request.urlopen(request, timeout=30) as response:
        if done and response.status != 206:  # this server always starts at the beginning
            done = 0
        with part.open("ab" if done else "wb") as file:
            while chunk := response.read(262_144):
                if stopped():
                    raise Stopped
                done += len(chunk)
                if done > size:
                    file.close()
                    part.unlink()
                    raise ValueError("the file is larger than expected")
                file.write(chunk)
                progress(done)
