"""What was done, kept as a graph: tasks, the sites and programs they were done in, and their details, joined by links.

    (task: search bus) --on--> (place: redBus)
                       --from--> (detail: Barkur)     valid from 10:02
                       --day-->  (detail: tomorrow)   valid from 10:03 until 10:05
                       --day-->  (detail: Friday)     valid from 10:05

A new detail closes the old one and does not erase it, so that both "what is it now" and "what was it before" can be told.
What was learned while doing it hangs on the program it was learned in. A way is a chain of steps, and ways share their steps:

    (way: change the paper size to {1}) --in--> (place: maplestudio)
          --1--> (step: open “Sheet”)  --2--> (step: “Leaf format”)  --3--> (step: choose {1})      each: worked 4 times, failed 0

What the user filled in is taken out ({1}), so the way fits other values too, and nothing of theirs is kept in it.

Every link knows the sentence it came from. The idea of links with a time and of sentences as their source is Graphiti's
(https://github.com/getzep/graphiti, Apache-2.0); no code of it is here: it needs a database server and several answers of
an AI for each sentence, and this has to work at once on a laptop. SQLite comes with Python.

It stays on this laptop. Passwords and codes are never kept, and of messages and typed texts only that there was one.
"""

from __future__ import annotations

import contextlib
import html
import math
import re
import sqlite3
import textwrap
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import followups, memory

OPEN = 30 * 60  # seconds after which a new sentence no longer belongs to the task before
KEEP = 30 * 86400
MOST = 2000  # sentences
KEEP_WAYS, MOST_WAYS = 400 * 86400, 600  # what was learned is kept longer: a way is of use when the task comes again
_TABLES = """
CREATE TABLE IF NOT EXISTS episode (id INTEGER PRIMARY KEY, at REAL NOT NULL, task INTEGER NOT NULL, said TEXT NOT NULL, answer TEXT NOT NULL, ok INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS node (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, key TEXT NOT NULL, at REAL NOT NULL, UNIQUE (kind, key));
CREATE TABLE IF NOT EXISTS edge (id INTEGER PRIMARY KEY, a INTEGER NOT NULL, rel TEXT NOT NULL, b INTEGER NOT NULL, valid_at REAL NOT NULL, invalid_at REAL, episode INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS way (id INTEGER PRIMARY KEY, place TEXT NOT NULL, goal TEXT NOT NULL, key TEXT NOT NULL, source TEXT NOT NULL, at REAL NOT NULL, worked INTEGER NOT NULL, failed INTEGER NOT NULL, UNIQUE (place, key));
CREATE TABLE IF NOT EXISTS step (id INTEGER PRIMARY KEY, place TEXT NOT NULL, key TEXT NOT NULL, do TEXT NOT NULL, see TEXT NOT NULL, presses TEXT NOT NULL, worked INTEGER NOT NULL, failed INTEGER NOT NULL, UNIQUE (place, key));
CREATE TABLE IF NOT EXISTS way_step (way INTEGER NOT NULL, nr INTEGER NOT NULL, step INTEGER NOT NULL, PRIMARY KEY (way, nr));
CREATE TABLE IF NOT EXISTS fact (id INTEGER PRIMARY KEY, place TEXT NOT NULL, key TEXT NOT NULL, says TEXT NOT NULL, source TEXT NOT NULL, at REAL NOT NULL, UNIQUE (place, key));
CREATE INDEX IF NOT EXISTS edge_a ON edge (a, rel);
CREATE INDEX IF NOT EXISTS edge_b ON edge (b, rel);
CREATE INDEX IF NOT EXISTS episode_task ON episode (task);
"""
# Of these only is kept that there was one, never the words: they are for somebody else.
_FOR_OTHERS = re.compile(r"\b(?:e-?mails?|mail|messages?|whats\s?app|text|type|write|reply|dictate|say|tell|send|post|comment|letter)\b", re.IGNORECASE)
# A task with one of these is not simply done once more.
_ONCE = re.compile(r"\b(?:send|submit|pay|buy|order|book|reserve|delete|remove|post|publish|register|sign|cancel|transfer|donate|apply|empty)\b", re.IGNORECASE)

_WHERE_WAS_I = re.compile(r"(?:so |okay |and |now )*(?:where (?:were|are) we|what (?:were|are) (?:we|you|i) (?:doing|working on)(?: (?:now|before|just now|right now))?|what (?:is|was) (?:the|my|our) (?:current |last |present )?task|what do you (?:have|know|remember) (?:so far|about (?:the|this|my|our) (?:current )?(?:task|search|trip|booking)))", re.IGNORECASE)
_SITES = re.compile(r"(?:which|what) (?:web ?)?(?:sites?|pages?|apps?|programs?|places?)(?: all)? (?:did|have|were) (?:i|we|you) (?:visit(?:ed)?|open(?:ed)?|use[d]?|go(?:ne)? to|been (?:on|to))(?: (?P<when>today|yesterday|so far|this week|before))?", re.IGNORECASE)
_WHAT_THERE = re.compile(r"what (?:did|have) (?:i|we|you) (?:do|done|search(?:ed)?(?: for)?|look(?:ed)? for|ask(?:ed)?(?: for)?|find|found|open(?:ed)?|book(?:ed)?)(?: (?:on|in|at|with|about) (?P<where>.{2,40}?))(?: (?P<when>today|yesterday|this week|before))?", re.IGNORECASE)
_BEFORE = re.compile(r"(?:what|which) (?P<sort>day|date|time|price|city|town|place|route)?\s*(?:was it|did i (?:say|want|have)|had i said|was there) (?:before|first|at first|earlier)(?: that)?", re.IGNORECASE)
_SHOW = re.compile(r"(?:please )?(?:show|open|draw|see)(?: me)? (?:the |your |my )?(?:memory (?:graph|map|picture)|graph(?:ical)? memory|graph of (?:your|my|the) memory|memory as a (?:graph|map|picture))", re.IGNORECASE)
_SORT_NAMES = {"date": "day", "city": "to", "town": "to", "place": "to", "route": "to"}


@dataclass(slots=True)
class Thread:
    """The task that is being worked on, over several sentences."""

    id: int
    goal: str  # the whole task as it stands now, with everything that was added
    at: float
    place: str = ""  # redBus
    done: list[tuple[str, str]] = field(default_factory=list)  # (what was said, what came of it)
    waiting: bool = False  # it only needs a detail that the user has not said yet


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[\w']+", text.lower()))


def for_others(said: str) -> bool:
    return bool(_FOR_OTHERS.search(said))


class Graph:
    def __init__(self, path: Path | None, keep: Callable[[], bool] = lambda: True) -> None:
        self.path, self.keep = path, keep
        self.now: Thread | None = None
        self._lock = threading.RLock()
        self._db = self._open()
        self._go_on()

    # ----------------------------------------------------------------- the file

    def _open(self) -> sqlite3.Connection:
        if self.path is not None and not self.keep():  # switched off: what was there goes too
            self._no_picture()
            for end in ("", "-journal"):
                with contextlib.suppress(OSError):
                    Path(f"{self.path}{end}").unlink(missing_ok=True)
        for where in ([str(self.path)] if self.path is not None and self.keep() else []) + [":memory:"]:
            for _ in range(2):
                try:
                    if where != ":memory:":
                        Path(where).parent.mkdir(parents=True, exist_ok=True)
                    db = sqlite3.connect(where, check_same_thread=False, timeout=3)
                    db.execute("PRAGMA secure_delete = ON")  # what is forgotten is overwritten in the file
                    db.executescript(_TABLES)
                    db.execute("DELETE FROM episode WHERE at < ?", (time.time() - KEEP,))
                    self._tidy(db)
                    return db
                except sqlite3.DatabaseError:  # damaged: begin again
                    try:
                        db.close()
                        Path(where).unlink(missing_ok=True)
                    except (OSError, UnboundLocalError):
                        break
                except OSError:
                    break
        raise AssertionError("SQLite cannot even work in memory")

    @staticmethod
    def _tidy(db: sqlite3.Connection) -> None:
        """What no sentence speaks for any more goes."""
        with db:
            db.execute("DELETE FROM episode WHERE id NOT IN (SELECT id FROM episode ORDER BY id DESC LIMIT ?)", (MOST,))
            db.execute("DELETE FROM edge WHERE episode NOT IN (SELECT id FROM episode)")
            db.execute("DELETE FROM node WHERE id NOT IN (SELECT a FROM edge UNION SELECT b FROM edge UNION SELECT task FROM episode)")
            db.execute("DELETE FROM way WHERE at < ? OR id NOT IN (SELECT id FROM way ORDER BY at DESC LIMIT ?)", (time.time() - KEEP_WAYS, MOST_WAYS))
            db.execute("DELETE FROM fact WHERE at < ? OR id NOT IN (SELECT id FROM fact ORDER BY at DESC LIMIT ?)", (time.time() - KEEP_WAYS, MOST_WAYS))
            db.execute("DELETE FROM way_step WHERE way NOT IN (SELECT id FROM way)")
            db.execute("DELETE FROM step WHERE id NOT IN (SELECT step FROM way_step)")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _no_picture(self) -> None:
        """What is forgotten must not stay in the last picture."""
        if self.path is not None:
            with contextlib.suppress(OSError):
                self.path.with_suffix(".html").unlink(missing_ok=True)

    def clear(self) -> int:
        """Everything goes; how many sentences and learned ways there were."""
        self._no_picture()
        with self._lock, self._db as db:
            count = int(db.execute("SELECT COUNT(*) FROM episode").fetchone()[0])
            count += int(db.execute("SELECT COUNT(*) FROM way").fetchone()[0])
            for table in ("edge", "node", "episode", "way_step", "step", "way", "fact"):
                db.execute(f"DELETE FROM {table}")
            self.now = None
        with self._lock:
            self._db.execute("VACUUM")
        return count

    def forget(self, about: str) -> int:
        """The tasks these words are about go, with everything that belongs to them."""
        gone = [t for t, _, score in self._ranked(about) if score >= 0.99]
        wanted = memory._words(about)
        ways = [i for i, place, goal in self._rows("SELECT id, place, goal FROM way") if wanted and wanted <= memory._words(f"{goal} {place}")]
        if gone or ways:
            self._no_picture()
        with self._lock, self._db as db:
            for task in gone:
                db.execute("DELETE FROM episode WHERE task = ?", (task,))
                db.execute("DELETE FROM edge WHERE a = ? OR b = ?", (task, task))
            for way in ways:
                db.execute("DELETE FROM way WHERE id = ?", (way,))
            if self.now and self.now.id in gone:
                self.now = None
            self._tidy(db)
        return len(gone) + len(ways)

    # ------------------------------------------------------------------ writing

    def _node(self, kind: str, name: str, key: str = "") -> int:
        key = key or _plain(name)
        self._db.execute("INSERT INTO node (kind, name, key, at) VALUES (?, ?, ?, ?) ON CONFLICT (kind, key) DO UPDATE SET at = excluded.at", (kind, name[:200], key[:200], time.time()))
        return int(self._db.execute("SELECT id FROM node WHERE kind = ? AND key = ?", (kind, key[:200])).fetchone()[0])

    def _link(self, a: int, rel: str, b: int, episode: int, only_one: bool = True) -> None:
        """A link that holds from now on. ``only_one``: another one of the same sort ends here."""
        now = time.time()
        if self._db.execute("SELECT 1 FROM edge WHERE a = ? AND rel = ? AND b = ? AND invalid_at IS NULL", (a, rel, b)).fetchone():
            return
        if only_one:
            self._db.execute("UPDATE edge SET invalid_at = ? WHERE a = ? AND rel = ? AND invalid_at IS NULL", (now, a, rel))
        self._db.execute("INSERT INTO edge (a, rel, b, valid_at, episode) VALUES (?, ?, ?, ?, ?)", (a, rel, b, now, episode))

    def did(self, said: str, goal: str, answer: str, ok: bool, place: str = "", goes_on: bool = False, waiting: bool = False) -> None:
        """Something was done. ``goal``: the whole task; ``goes_on``: it belongs to the task before."""
        if memory.secret(said) or memory.secret(goal) or memory.secret(answer):
            return
        with self._lock:
            before = self.now if goes_on else None
            private = for_others(goal)
            kept = " ".join(goal.split()[:3]) + " …" if private else goal
            with self._db as db:
                if before is None:
                    key = f"{time.time():.6f}"
                    task = self._node("task", kept, key)
                else:
                    task = before.id
                    db.execute("UPDATE node SET name = ?, at = ? WHERE id = ?", (kept[:200], time.time(), task))
                episode = int(db.execute("INSERT INTO episode (at, task, said, answer, ok) VALUES (?, ?, ?, ?, ?)",
                                         (time.time(), task, kept[:300] if private else said[:300], "" if private else answer[:300], ok)).lastrowid or 0)  # fmt: skip
                if before is None and self.now is not None and time.time() - self.now.at < OPEN:
                    self._link(self.now.id, "then", task, episode, only_one=False)
                if place:
                    self._link(task, "on", self._node("place", place), episode, only_one=False)
                if not private:
                    details = followups.given(goal)
                    for sort, value in details.items():
                        self._link(task, sort, self._node("detail", value), episode)
                    for sort in {r[0] for r in db.execute("SELECT rel FROM edge WHERE a = ? AND invalid_at IS NULL", (task,))} & set(followups.SORTS) - set(details):
                        db.execute("UPDATE edge SET invalid_at = ? WHERE a = ? AND rel = ? AND invalid_at IS NULL", (time.time(), task, sort))
            done = [*(before.done if before else []), (said[:200], " ".join(answer.split())[:260] if ok else f"did not work: {' '.join(answer.split())[:200]}")][-6:]
            self.now = Thread(task, goal, time.time(), place or (before.place if before else ""), done, waiting)

    def _go_on(self) -> None:
        """After a new start: the task of a moment ago is still the one we are at."""
        row = self._db.execute("SELECT task, MAX(at) FROM episode").fetchone()
        if row and row[0] is not None and time.time() - row[1] < OPEN:
            self.now = self._thread(row[0])

    def _thread(self, task: int) -> Thread | None:
        with self._lock:
            name = self._db.execute("SELECT name FROM node WHERE id = ?", (task,)).fetchone()
            if name is None or str(name[0]).endswith("…"):
                return None
            rows = self._db.execute("SELECT said, answer, at FROM episode WHERE task = ? ORDER BY id", (task,)).fetchall()
            place = self._db.execute("SELECT n.name FROM edge e JOIN node n ON n.id = e.b WHERE e.a = ? AND e.rel = 'on' ORDER BY e.id DESC LIMIT 1", (task,)).fetchone()
        return Thread(task, str(name[0]), rows[-1][2] if rows else 0.0, str(place[0]) if place else "", [(r[0], r[1]) for r in rows][-6:])

    # ------------------------------------------------------------------ the task

    def thread(self) -> Thread | None:
        """The task a new sentence may belong to."""
        return self.now if self.now is not None and time.time() - self.now.at < OPEN else None

    def whole(self, text: str) -> str:
        """The task before with the detail that was said now; "" if this is something of its own."""
        now = self.thread()
        return followups.merged(text, now.goal) if now else ""

    def for_ai(self) -> str:
        """What was done just before, for the AI that does the next step."""
        now = self.thread()
        if now is None:
            return ""
        lines = [f"- “{said[:120]}”: {came[:160] or 'done'}" for said, came in now.done[-4:]]
        settled = "; ".join(f"{sort}: {value}" for sort, value in followups.given(now.goal).items())
        return ("\n\nEARLIER, done already with the same user (information; do now only what the TASK says):\n" + "\n".join(lines)
                + (f"\nThe user said there: {settled}" if settled else ""))  # fmt: skip

    def resume(self, what: str) -> Thread | None:
        """The task that "continue with the bus search" means."""
        if not what:
            return self.now or next((t for (i,) in self._rows("SELECT task FROM episode ORDER BY id DESC LIMIT 1") if (t := self._thread(i))), None)
        best = next(iter(self._ranked(what)), None)
        return self._thread(best[0]) if best and best[2] >= 0.99 else None

    @staticmethod
    def once_only(goal: str) -> bool:
        """Would doing this again send, buy or delete something a second time?"""
        return bool(_ONCE.search(goal)) or for_others(goal)

    # --------------------------------------------------------- what was learned

    def learn(self, place: str, goal: str, steps: Sequence[tuple[str, str, str]], source: str, proven: bool) -> int:
        """A way to do something: [(what to do, what is seen then, what was pressed, as JSON)]. One that was only read about never takes
        the place of one that worked here."""
        if not steps or memory.secret(goal) or any(memory.secret(f"{do} {see} {presses}") for do, see, presses in steps):
            return 0
        key = _plain(goal)[:200]
        with self._lock, self._db as db:
            old = db.execute("SELECT id, worked FROM way WHERE place = ? AND key = ?", (place, key)).fetchone()
            if old and old[1] and not proven:
                return int(old[0])
            db.execute("INSERT INTO way (place, goal, key, source, at, worked, failed) VALUES (?, ?, ?, ?, ?, ?, 0) ON CONFLICT (place, key) DO UPDATE SET source = excluded.source, at = excluded.at, worked = worked + excluded.worked, failed = CASE WHEN excluded.worked THEN 0 ELSE failed END",
                       (place, goal[:200], key, source[:120], time.time(), int(proven)))  # fmt: skip
            way = int(db.execute("SELECT id FROM way WHERE place = ? AND key = ?", (place, key)).fetchone()[0])
            db.execute("DELETE FROM way_step WHERE way = ?", (way,))
            for nr, (do, see, presses) in enumerate(steps, 1):
                name = (_plain(do) + " " + presses)[:400]
                db.execute("INSERT INTO step (place, key, do, see, presses, worked, failed) VALUES (?, ?, ?, ?, ?, ?, 0) ON CONFLICT (place, key) DO UPDATE SET worked = worked + excluded.worked", (place, name, do[:240], see[:160], presses, int(proven)))
                db.execute("INSERT INTO way_step (way, nr, step) SELECT ?, ?, id FROM step WHERE place = ? AND key = ?", (way, nr, place, name))
            self._tidy(db)
        return way

    def way_ended(self, way: int, worked: bool, stopped_at: int = 0) -> None:
        """A remembered way was used. One that fails more often than it works is forgotten: programs change."""
        with self._lock, self._db as db:
            db.execute(f"UPDATE way SET {'worked = worked + 1, failed = 0' if worked else 'failed = failed + 1'}, at = ? WHERE id = ?", (time.time(), way))
            if stopped_at:
                db.execute("UPDATE step SET failed = failed + 1 WHERE id = (SELECT step FROM way_step WHERE way = ? AND nr = ?)", (way, stopped_at))
            db.execute("DELETE FROM way WHERE id = ? AND failed > worked + 1", (way,))
            self._tidy(db)

    def ways(self, place: str = "") -> list[tuple[int, str, str, str, int, int]]:
        """(number, place, goal, source, worked, failed), the newest first."""
        with self._lock:
            return self._db.execute("SELECT id, place, goal, source, worked, failed FROM way WHERE place = ? OR ? = '' ORDER BY at DESC", (place, place)).fetchall()

    def steps(self, way: int) -> list[tuple[str, str, str]]:
        with self._lock:
            return self._db.execute("SELECT s.do, s.see, s.presses FROM way_step w JOIN step s ON s.id = w.step WHERE w.way = ? ORDER BY w.nr", (way,)).fetchall()

    def add_facts(self, place: str, facts: Sequence[str], source: str) -> None:
        with self._lock, self._db as db:
            for says in facts:
                if says.strip() and not memory.secret(says):
                    db.execute("INSERT INTO fact (place, key, says, source, at) VALUES (?, ?, ?, ?, ?) ON CONFLICT (place, key) DO UPDATE SET at = excluded.at", (place, _plain(says)[:200], says.strip()[:200], source[:120], time.time()))

    def facts(self, place: str, about: str, most: int = 3) -> list[str]:
        """What is known about a program, first what has to do with this task."""
        wanted = memory._words(about)
        with self._lock:
            rows = self._db.execute("SELECT says FROM fact WHERE place = ? ORDER BY at DESC", (place,)).fetchall()
        return [says for _, says in sorted(((-len(wanted & memory._words(r[0])), r[0]) for r in rows), key=lambda x: x[0])[:most]]

    # -------------------------------------------------------------- remembering

    def _rows(self, question: str, values: tuple[object, ...] = ()) -> list[tuple[int, ...]]:
        with self._lock:
            return self._db.execute(question, values).fetchall()

    def _ranked(self, words: str) -> list[tuple[int, str, float]]:
        """The tasks that fit these words best: (its number, its name, how many of the words are there: 1 = all).
        Looked for in the task, in what was said, and one link further, in the places and details that hang on it."""
        wanted = memory._words(words)
        if not wanted:
            return []
        with self._lock:
            tasks = self._db.execute("SELECT id, name, at FROM node WHERE kind = 'task'").fetchall()
            said: dict[int, str] = {}
            for task, text in self._db.execute("SELECT task, said FROM episode"):
                said[task] = said.get(task, "") + " " + text
            for task, name in self._db.execute("SELECT e.a, n.name FROM edge e JOIN node n ON n.id = e.b WHERE n.kind != 'task'"):
                said[task] = said.get(task, "") + " " + name
        found = [(len(wanted & memory._words(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", f"{name} {said.get(i, '')}") + f" {name} {said.get(i, '')}")) / len(wanted), at, i, name) for i, name, at in tasks]
        return [(i, name, score) for score, _, i, name in sorted(found, reverse=True) if score > 0]

    def details(self, task: int, old: bool = False) -> list[tuple[str, str]]:
        """[("from", "Barkur"), ...]: as they are now, or those that were replaced."""
        with self._lock:
            return self._db.execute(f"SELECT e.rel, n.name FROM edge e JOIN node n ON n.id = e.b WHERE e.a = ? AND n.kind = 'detail' AND e.invalid_at IS {'NOT ' if old else ''}NULL ORDER BY e.id", (task,)).fetchall()

    def recall(self, question: str) -> str | None:
        """The answer to a question about what was done; None if it is another question."""
        bare = " ".join(question.replace("’", "'").split()).strip(" .!?")
        if _WHERE_WAS_I.fullmatch(bare):
            now = self.now or self.resume("")
            if now is None:
                return "We have not begun anything yet."
            old = self.details(now.id, old=True)
            lines = [f"We are at this: {now.goal}" + (f" ({now.place})" if now.place and _plain(now.place) not in _plain(now.goal) else "") + "."]
            lines += [f"• {memory._capital(said)}: {came[:120] or 'done'}" for said, came in now.done[-4:]]
            return "\n".join(lines + ([f"Before you changed it: {', '.join(f'{v} ({s})' for s, v in old[-3:])}."] if old else []))
        if m := _BEFORE.fullmatch(bare):
            sort = _SORT_NAMES.get((m["sort"] or "").lower(), (m["sort"] or "").lower())
            old = [(s, v) for s, v in (self.details(self.now.id, old=True) if self.now else []) if not sort or s == sort]
            return f"Before it was: {old[-1][1]}." if old else None
        if m := _SITES.fullmatch(bare):
            begin, name = self._since(m["when"])
            rows = self._rows("SELECT n.name, MAX(e.valid_at) FROM edge e JOIN node n ON n.id = e.b WHERE e.rel = 'on' AND e.valid_at BETWEEN ? AND ? GROUP BY n.id ORDER BY 2 DESC LIMIT 8", begin)
            return f"{name}: " + ", ".join(f"{place} ({self._when(float(at))})" for place, at in rows) + "." if rows else f"{name} I know of none."
        if m := _WHAT_THERE.fullmatch(bare):
            begin, _ = self._since(m["when"])
            tasks = [(i, n) for i, n, score in self._ranked(m["where"]) if score >= 0.99][:4]
            lines = [f"• {name}: {row[0][1] or 'done'} ({self._when(row[0][2])})" for i, name in tasks if (row := self._rows("SELECT said, answer, at FROM episode WHERE task = ? AND at BETWEEN ? AND ? ORDER BY id DESC LIMIT 1", (i, *begin)))]  # type: ignore[misc,index]
            return "\n".join([f"With {m['where']}:", *lines]) if lines else None
        return None

    @staticmethod
    def _since(when: str | None) -> tuple[tuple[float, float], str]:
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        word = (when or "").lower()
        if word == "today":
            return (midnight, midnight + 90_000), "Today"
        if word == "yesterday":
            return (midnight - 86400, midnight), "Yesterday"
        return ((midnight - 6 * 86400, midnight + 90_000), "This week") if word == "this week" else ((0.0, midnight + 90_000), "In the last 30 days")

    @staticmethod
    def _when(at: float) -> str:
        day = memory._day(at)
        return f"{datetime.fromtimestamp(at):%H:%M}" if day == "today" else day

    # ---------------------------------------------------------------- a picture

    def asked_to_show(self, text: str) -> bool:
        return bool(_SHOW.fullmatch(" ".join(text.split()).strip(" .!?")))

    def picture(self, most: int = 12) -> str:
        """The graph as a page: the last tasks in the middle, what hangs on them around. It loads nothing from the internet."""
        with self._lock:
            tasks = self._db.execute("SELECT id, name FROM node WHERE kind = 'task' ORDER BY at DESC LIMIT ?", (most,)).fetchall()
            links = [r for i, _ in tasks for r in self._db.execute("SELECT e.a, e.rel, n.id, n.kind, n.name, e.invalid_at FROM edge e JOIN node n ON n.id = e.b WHERE e.a = ? ORDER BY e.id", (i,))]
        spots: dict[int, tuple[float, float]] = {}
        shapes: list[str] = []
        step = 210
        for row, (task, _) in enumerate(tasks):
            spots[task] = (560.0, 110.0 + row * step)
        for row, (task, _) in enumerate(tasks):
            own = [link for link in links if link[0] == task and link[3] != "task" and link[2] not in spots]
            for n, link in enumerate(own):
                side, place = (-1 if n % 2 else 1), n // 2
                angle = (place - (len(own) // 2 - 1) / 2) * 0.42
                spots[link[2]] = (560 + side * 360 * math.cos(angle), 110 + row * step + 200 * math.sin(angle) * 0.9)
        for a, rel, b, _, _, ended in links:
            if a in spots and b in spots:
                (x1, y1), (x2, y2) = spots[a], spots[b]
                shapes.append(f'<line x1="{x1:.0f}" y1="{y1:.0f}" x2="{x2:.0f}" y2="{y2:.0f}" class="{"old" if ended else "link"}"/><text x="{(x1 + 2 * x2) / 3 + (22 if x1 == x2 else 0):.0f}" y="{(y1 + 2 * y2) / 3 - 5:.0f}" class="rel">{html.escape(rel)}{" (before)" if ended else ""}</text>')
        names = {**dict(tasks), **{link[2]: link[4] for link in links}}
        kinds = {**{i: "task" for i, _ in tasks}, **{link[2]: link[3] for link in links}}
        ended_only = {link[2] for link in links if link[5]} - {link[2] for link in links if not link[5]}
        for i, (x, y) in spots.items():
            name, wide = names[i], 300 if kinds[i] == "task" else 170
            lines = textwrap.wrap(name, wide // 8, max_lines=2 if wide == 300 else 1, placeholder="…") or [""]
            words = "".join(f'<tspan x="{x:.0f}" y="{y + 5 + (n - (len(lines) - 1) / 2) * 17:.0f}">{html.escape(line)}</tspan>' for n, line in enumerate(lines))
            half = 12 + 10 * len(lines)
            shapes.append(f'<g class="{kinds[i]}{" gone" if i in ended_only else ""}"><title>{html.escape(name)}</title><rect x="{x - wide / 2:.0f}" y="{y - half:.0f}" width="{wide}" height="{2 * half}" rx="20"/><text>{words}</text></g>')
        tall = 330 + max(0, len(tasks) - 1) * step
        learned = "".join(
            f'<h2>{html.escape(place)}</h2>' + "".join(
                f'<div class="way"><b>{html.escape(re.sub(r"[{][0-9]+[}]", "…", goal))}</b><small>{html.escape(f"worked {worked} times" if worked else "read, not tried yet")}{html.escape(f", from {source}" if source else "")}</small>'
                + "<i>→</i>".join(f"<span>{html.escape(re.sub(r'[{][0-9]+[}]', '…', do))}</span>" for do, _, _ in self.steps(way)) + "</div>"
                for way, where, goal, source, worked, _ in ways if where == place)
            for ways in [self.ways()[:60]] for place in dict.fromkeys(w[1] for w in ways))
        empty = "" if tasks else "<p>Nothing yet. Do something with Sky, then look again.</p>"
        return f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>What Sky remembers</title><style>
body{{font:15px "Segoe UI",sans-serif;margin:24px;background:#f6f7fb;color:#1c2033}}svg{{width:100%;max-width:1120px;display:block;margin:auto}}
h1,p{{max-width:1120px;margin:0 auto 8px}}text{{text-anchor:middle;font-size:14px;fill:#1c2033}}.rel{{font-size:12px;fill:#5b6178}}
.link{{stroke:#8f96b3;stroke-width:1.6}}.old{{stroke:#b9bed0;stroke-width:1.4;stroke-dasharray:5 5}}.task rect{{fill:#2f6df0}}.task text{{fill:#fff}}
.place rect{{fill:#ffe3f1;stroke:#d64f97}}.detail rect{{fill:#fff;stroke:#8f96b3}}.gone{{opacity:.55}}
h2,.way{{max-width:1120px;margin:14px auto 6px}}.way{{background:#fff;border:1px solid #d9dcea;border-radius:12px;padding:10px 14px;line-height:2.1}}.way b{{display:block;line-height:1.4}}.way small{{display:block;color:#5b6178;line-height:1.4}}
.way span{{background:#e6f6ec;border:1px solid #58a777;border-radius:9px;padding:3px 9px}}.way i{{color:#8f96b3;margin:0 6px;font-style:normal}}</style>
<h1>What Sky remembers</h1><p>Blue: your tasks, the newest first. Pink: where. White: the details. Dashed: what you changed later. It is only on this laptop; say “forget everything” to empty it.</p>{empty}
<svg viewBox="0 0 1120 {tall}" role="img" aria-label="Tasks, places and details">{"".join(shapes)}</svg>{f"<h1>What Sky has learned to do</h1>{learned}" if learned else ""}</html>"""
