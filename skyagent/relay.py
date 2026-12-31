"""Which model answers now? The models of one key take turns, so that work of many steps does not stop because one of them is full.

    resting()            does it rest because it refused, or has it only had its share?
    ready(), rest()      may this model be asked now, and if not, in how many seconds
    asks()               it is asked now: this counts, whatever comes of it
    good(), trouble()    what came of the last question
    took(), outrun(), slow()   how long did its last answer take, and is it slow just now? Then somebody who waits gets another one first
    refused()            it said "too many": from now on it gets fewer a minute

Measured on 26 December 2026 with a free key: the service counts for each model on its own. One model alone took 30 to 40 questions a
minute and then refused, while the others answered at once; the four of them together took 133 in 50 seconds. So the pace is kept for
each model, and the next one is asked before the first is full and not only after it has refused. How many a model takes changes with
the hour: the number goes down at once when it refuses, and up again little by little with every answer.

A model that refused rests for a moment, longer each time, and is the first choice again as soon as it has rested. Nothing is remembered on
the disk: it holds for all work of this program, also for two tasks at a time.
"""

from __future__ import annotations

import collections
import threading
import time

LONGEST = 30.0  # seconds of rest after many refusals: a full model is mostly free again within that
SLOW = 45.0  # after an answer that never came
POOR = 20.0  # after answers that could not be used

TARDY = 4.0  # seconds: most short answers take one
MINUTE = 60.0
LONG_SLOW = 900.0  # seconds at most that a slow model is asked last
FEWEST = 6  # a minute: so many are always tried
GROWS = 0.5  # with every answer that came

_asked: dict[str, collections.deque[float]] = {}  # when each model was asked in the last minute
_takes: dict[str, float] = {}  # how many a minute it takes, as far as known
_until: dict[str, float] = {}  # "address model": when it may be asked again
_slow: dict[str, float] = {}  # until when it counts as slow; after that it gets another chance
_tardy: dict[str, int] = {}  # how often in a row it was too slow
_outrun: dict[str, int] = {}  # how often in a row one that was asked later was quicker
_row: dict[str, int] = {}  # troubles in a row
_refused = -1e9  # when a service said last that it was asked too much
_lock = threading.Lock()


def _lately(known: str) -> collections.deque[float]:
    asked, now = _asked.setdefault(known, collections.deque()), time.monotonic()
    while asked and now - asked[0] > MINUTE:
        asked.popleft()
    return asked


def rest(known: str, most: int = 0) -> float:
    """Seconds until it may be asked. ``most``: how many a minute such a model takes, 0 if nothing is known."""
    with _lock:
        now = time.monotonic()
        pause = max(0.0, _until.get(known, 0.0) - now)
        takes = int(_takes.get(known, most))
        asked = _lately(known)
        if takes and len(asked) >= takes:
            pause = max(pause, asked[len(asked) - takes] + MINUTE - now)
        return pause


def resting(known: str) -> bool:
    """It refused or failed a moment ago. Not so: it had its share of this minute, but may still take one more."""
    return _until.get(known, 0.0) > time.monotonic()


def ready(known: str, most: int = 0) -> bool:
    return rest(known, most) <= 0


def asks(known: str) -> None:
    with _lock:
        _lately(known).append(time.monotonic())


def tight() -> bool:
    """Did a service refuse within the last minute, because it was asked too much? Then nothing is asked ahead and nobody twice: a free key has few questions a minute."""
    return time.monotonic() - _refused < MINUTE


def refused(known: str, most: int = 0) -> None:
    """Too many. If we asked a lot, that was us, and it gets fewer; else the model is full of other people's questions and only rests."""
    global _refused
    _refused = time.monotonic()
    with _lock:
        asked = _lately(known)
        if asked:
            asked.pop()  # not taken, so not used up
        n = len(asked)
        if n >= FEWEST and not _row.get(known):  # further refusals in a row say nothing new
            _takes[known] = max(float(FEWEST), min(0.8 * n, _takes.get(known, float(most or n))))


def took(known: str, seconds: float) -> None:
    """An answer came after so long, or nobody waited for it any longer."""
    with _lock:
        if seconds > TARDY:
            _is_slow(known)
        else:
            _slow.pop(known, None)
            _tardy.pop(known, None)
            _outrun.pop(known, None)


def outrun(known: str) -> None:
    """One that was asked later has answered already. Once can be chance."""
    with _lock:
        _outrun[known] = _outrun.get(known, 0) + 1
        if _outrun[known] > 1:
            _is_slow(known)


def _is_slow(known: str) -> None:
    """For a minute it is asked last, and longer each time it is slow again: on 31 December 2026 one model needed 30 seconds for every
    answer, the whole day, and each new chance for it cost somebody 6 seconds."""
    _tardy[known] = times = _tardy.get(known, 0) + 1
    _slow[known] = time.monotonic() + min(MINUTE * 2 ** min(times - 1, 6), LONG_SLOW)


def slow(known: str) -> bool:
    return _slow.get(known, 0.0) > time.monotonic()


def good(known: str, most: int = 0) -> None:
    with _lock:
        if known in _takes:
            _takes[known] += GROWS
            if most and _takes[known] >= most:
                del _takes[known]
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
    global _refused
    _refused = -1e9
    with _lock:
        _asked.clear()
        _takes.clear()
        _until.clear()
        _slow.clear()
        _tardy.clear()
        _outrun.clear()
        _row.clear()
