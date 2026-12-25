"""Which model answers now? The models of one key take turns, so that work of many steps does not stop because one of them is full.

    ready(), rest()      may this model be asked now, and if not, in how many seconds
    good(), trouble()    what came of the last question

A model that refused rests for a moment, longer each time, and is the first choice again as soon as it has rested. Nothing is remembered on
the disk: it holds for all work of this program, also for two tasks at a time.
"""

from __future__ import annotations

import threading
import time

LONGEST = 30.0  # seconds of rest after many refusals: a full model is mostly free again within that
SLOW = 45.0  # after an answer that never came
POOR = 20.0  # after answers that could not be used

_until: dict[str, float] = {}  # "address model": when it may be asked again
_row: dict[str, int] = {}  # troubles in a row
_lock = threading.Lock()


def rest(known: str) -> float:
    return max(0.0, _until.get(known, 0.0) - time.monotonic())


def ready(known: str) -> bool:
    return rest(known) <= 0


def good(known: str) -> None:
    with _lock:
        _until.pop(known, None)
        _row.pop(known, None)


def trouble(known: str, seconds: float) -> float:
    """It rests for so long, and longer if this goes on. Returns the seconds."""
    with _lock:
        _row[known] = row = _row.get(known, 0) + 1
        pause = seconds if seconds >= LONGEST else min(LONGEST, seconds * 2 ** min(row - 1, 6))
        _until[known] = max(_until.get(known, 0.0), time.monotonic() + pause)
        return pause


def clear() -> None:
    with _lock:
        _until.clear()
        _row.clear()
