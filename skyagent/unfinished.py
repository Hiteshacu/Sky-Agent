"""The memory of the work that is being done right now: every step, every fact, and what was just about to be done.

Whichever model answers next gets all of it, and so does the program itself after a crash, a restart of the PC or an AI that did not answer
for a long time: "continue" goes on from there instead of from the beginning. A step is written down before it is done and again after it,
so that after a crash it is known which one may be done or not: that is looked at, and never simply done a second time.

It lies in data/ locked to the Windows account, and goes away when the task is done. If remembering is switched off, it is never written.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import lock

TOO_OLD = 12 * 3600.0
BY_ITSELF = 2  # how often one task is taken up without a word of the user: it may be the task that makes the program fall


@dataclass
class Work:
    task: str
    history: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    said: str = ""  # what the user said on the way counts as said
    about: str = ""  # the step that was being done
    commits: bool = False  # and it sends, books, pays or deletes
    running: bool = True
    window: int = 0
    title: str = ""
    at: float = 0.0
    tries: int = 0
    anew: bool = False  # it has no steps of its own to go on from: the same sentence again does what is still open, as in a quiz

    def told(self) -> list[str]:
        """The steps for the AI that goes on with it."""
        last = f" {self.about} was just being done: it may be done or not, so look before you do it again." if self.about else ""
        return [*self.history, f"the work stopped here for a while and goes on now.{last} Look at the SCREEN, and go on with what is still missing"]


class Unfinished:
    def __init__(self, path: Path, keep: Callable[[], bool]) -> None:
        self.path, self._keep = path, keep
        self.work: Work | None = self._read()

    def _read(self) -> Work | None:
        try:
            if not self._keep():
                self.path.unlink(missing_ok=True)
                return None
            found = json.loads(lock.open_(self.path.read_text(encoding="utf-8")))
            known = {f.name for f in fields(Work)}
            work = Work(**{k: v for k, v in found.items() if k in known})
            lists = (work.history, work.notes, work.steps)
            if not isinstance(work.task, str) or not work.task or not all(isinstance(x, list) and all(isinstance(s, str) for s in x) for x in lists):
                raise ValueError("not a task")
        except (OSError, ValueError, TypeError, AttributeError):
            return None
        return work if time.time() - work.at < TOO_OLD else None

    def write(self, work: Work) -> None:
        """Never half written: the file is put in place as a whole. A full disk does not stop the work."""
        work.at = time.time()
        self.work = work
        if not self._keep():
            return
        beside = self.path.with_suffix(".new")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            beside.write_text(lock.close(json.dumps(asdict(work), ensure_ascii=False)), encoding="utf-8")
            os.replace(beside, self.path)
        except OSError:
            pass

    def rest(self) -> None:
        """The program itself stopped working on it, with a word to the user: only "continue" takes it up again."""
        if self.work and self.work.running:
            self.work.running = False
            self.write(self.work)

    def done(self) -> None:
        self.work = None
        for path in (self.path, self.path.with_suffix(".new")):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def fell(self) -> Work | None:
        """The work in the middle of which the program ended."""
        return self.work if self.work and self.work.running and time.time() - self.work.at < TOO_OLD else None
