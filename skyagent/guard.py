"""Keeps the program going. The window runs in a process of its own; this small one starts it again after a crash.

    guard.watch()            the outer process: one copy at a time, starts the inner one, starts it again if it falls
    guard.begin(), .fault()  the inner process: writes down where something went wrong, never what the user said

It imports almost nothing, so that it takes little memory and cannot fall over the same fault.
"""

from __future__ import annotations

import contextlib
import ctypes
import faulthandler
import os
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable
from ctypes import wintypes
from typing import IO, Any

from . import product, winapi

INSIDE = "--inside"  # the program itself, started by watch()
AGAIN = "--again"  # and this is not its first start today
AGAIN_PLEASE = 75  # exit code: "start me again", from the program itself
FAULT = 70  # exit code: a fault that Python noticed
FALLS, WITHIN = 5, 600.0  # more falls than this in ten minutes: something is really broken, so stop
LARGEST = 1_000_000  # bytes of crash.log
_ENDED_BY_WINDOWS = {0xC000013A, 0x40010004, 0xC000026B}  # Ctrl+C, sign out, shut down
_file: IO[str] | None = None
_seen: dict[str, int] = {}
_writing = threading.Lock()


def fell(code: int) -> bool:
    """Did it crash? No: the user closed it, ended it in the Task Manager (1) or signed out."""
    code &= 0xFFFFFFFF
    return code in (FAULT, AGAIN_PLEASE, 3) or code >= 0xC0000000 and code not in _ENDED_BY_WINDOWS


def _name(what: str) -> str:
    return f"Local\\{''.join(c for c in product.NAME if c.isalnum())}-{what}"


def _only_one() -> bool:
    """Is no other copy running for this user? The mark goes away with this process, also after a crash."""
    winapi.kernel32.CreateMutexW.restype = wintypes.HANDLE
    ctypes.set_last_error(0)
    mark = winapi.kernel32.CreateMutexW(None, False, _name("runs"))
    return not (mark and ctypes.get_last_error() == 183)  # ERROR_ALREADY_EXISTS


def hold() -> None:
    """The inner process keeps the mark too: if somebody ends only the outer one, there are still no two copies."""
    _only_one()


def call_the_other() -> None:
    """The copy that runs shows itself."""
    kernel = winapi.kernel32
    kernel.OpenEventW.restype = wintypes.HANDLE
    if event := kernel.OpenEventW(0x0002, False, _name("show")):  # EVENT_MODIFY_STATE
        kernel.SetEvent(wintypes.HANDLE(event))
        kernel.CloseHandle(wintypes.HANDLE(event))


def when_called(show: Callable[[], object]) -> None:
    """``show`` runs whenever the user starts the program a second time."""
    kernel = winapi.kernel32
    kernel.CreateEventW.restype = wintypes.HANDLE
    event = kernel.CreateEventW(None, False, False, _name("show"))
    if not event:
        return

    def wait() -> None:
        while kernel.WaitForSingleObject(wintypes.HANDLE(event), 0xFFFFFFFF) == 0:
            show()

    threading.Thread(target=wait, name="sky-called", daemon=True).start()


def _command(more: list[str]) -> list[str]:
    return [sys.executable, *([] if product.INSTALLED else ["-m", "skyagent"]), INSIDE, *more]


def _being_replaced() -> bool:
    """Does the installer of an update copy its files just now? Then this start leaves at once, before it holds one of them, and the
    installer starts the program when it is ready."""
    if not product.INSTALLED:
        return False
    kernel = winapi.kernel32
    kernel.OpenMutexW.restype = wintypes.HANDLE
    if not (mark := kernel.OpenMutexW(0x00100000, False, _name("setup"))):  # SYNCHRONIZE; the installer makes it, see build_tools/prepare.py
        return False
    kernel.CloseHandle(wintypes.HANDLE(mark))
    with contextlib.suppress(OSError):
        (product.data_dir() / "updates" / "again").write_text("1")
        return True
    return False


def watch(run: Callable[[list[str]], int] | None = None, pause: float = 1.5) -> int:
    """Start the program, and start it again if it falls. Returns when the user has closed it."""
    if run is None:
        if _being_replaced():
            return 0
        if not _only_one():
            call_the_other()
            return 0
        if (product.data_dir() / "updates" / "state.json").is_file():  # only then is there something to look at
            from . import updates

            if updates.at_start():
                return 0
        run = lambda command: subprocess.Popen(command).wait()  # noqa: E731
    falls: list[float] = []
    while True:
        code = run(_command([AGAIN] if falls else []))
        if not fell(code):
            return 0
        now = time.monotonic()
        falls = [t for t in falls if now - t < WITHIN] + [now]
        begin()
        note(f"the program ended with {code & 0xFFFFFFFF:#x}")
        if len(falls) > FALLS:
            _tell(f"{product.NAME} stopped {len(falls)} times within a few minutes, so I do not start it again by myself.\n\nWhere it went wrong is written in\n{product.data_dir() / 'logs' / 'crash.log'}\n(no words of yours are in it).")
            return FAULT
        time.sleep(pause)


def _tell(text: str) -> None:
    if os.environ.get("SKY_QUIET"):  # a check without a person
        return
    ctypes.WinDLL("user32").MessageBoxW(None, text, product.NAME, 0x10)


# ------------------------------------------------------------------ the notes about faults


def begin() -> None:
    """Open crash.log, and let Python write the place of a hard crash into it."""
    global _file
    if _file is not None:
        return
    with contextlib.suppress(OSError, ValueError):
        folder = product.data_dir() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "crash.log"
        if path.exists() and path.stat().st_size > LARGEST:
            path.replace(folder / "crash.old.log")
        _file = path.open("a", encoding="utf-8", buffering=1)
        faulthandler.enable(_file, all_threads=False)


def note(text: str) -> None:
    with _writing, contextlib.suppress(OSError, ValueError):
        if _file is not None:
            if _file.tell() > LARGEST:  # Windows' own messages may go in here again and again
                _file.truncate(0)
            _file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {product.VERSION} {text}\n")


def fault(where: str, error: BaseException) -> None:
    """Only the kind of the fault and the lines of the program it went through. Its message could hold words of the user."""
    steps = [f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in traceback.extract_tb(error.__traceback__)[-8:]]
    kind = f"{where}: {type(error).__name__} at {' > '.join(steps) or '?'}"
    _seen[kind] = _seen.get(kind, 0) + 1
    if _seen[kind] in (1, 10, 100, 1000):  # the same one again and again is written a few times only
        note(kind + (f" ({_seen[kind]} times)" if _seen[kind] > 1 else ""))


def catch_all() -> None:
    """Faults that nobody caught, in any thread, are written down."""

    def in_thread(what: threading.ExceptHookArgs) -> None:
        if what.exc_value is not None:
            fault(what.thread.name if what.thread else "thread", what.exc_value)

    def anywhere(_kind: Any, error: BaseException, _trace: Any) -> None:
        fault("main", error)

    threading.excepthook = in_thread
    sys.excepthook = anywhere


def safely[T](where: str, work: Callable[[], T]) -> T | None:
    """Run it; a fault in it is written down and goes no further."""
    try:
        return work()
    except Exception as error:  # noqa: BLE001 - that is the point
        fault(where, error)
        return None


def forever(where: str, work: Callable[[], object], over: Callable[[], bool]) -> None:
    """A loop that must not end: begun again after a fault."""
    while not over():
        safely(where, work)
        time.sleep(0.2)


def start_again(why: str) -> None:
    """Leave at once and be started again by watch(). Everything is saved when it changes, so nothing is lost."""
    note(why)
    if _file is not None:
        with contextlib.suppress(OSError, ValueError):
            faulthandler.dump_traceback(_file, all_threads=True)
    os._exit(AGAIN_PLEASE)
