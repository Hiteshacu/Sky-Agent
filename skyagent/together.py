"""Several things at once. One task has the screen. What needs no screen (files, tables, documents, making things) runs beside it,
and a short errand ("play some music", "open the calculator") is done in between: the long task waits at a safe place, and goes on
in its own window. Everything of an errand gets a window of its own, so that nothing of the long task is touched."""

from __future__ import annotations

import contextlib
import copy
import re
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import guard, instant, modes, product, winapi, workshop
from .inputs import Control

if TYPE_CHECKING:
    from .agent import Agent, RunResult

PATIENCE = 30.0  # seconds until a long task has come to a safe place
STILL_MEANT = 120.0  # so long after an errand "type hello" is meant for its window
MOST = 4  # things beside the task on the screen

_OPENS = frozenset(["open_app", "open_folder", "open_url", "web_search", "open_tab", "open_profile", "visit_site", "play", "media", "side_by_side"])
_IN_IT = frozenset(["type", "press", "scroll", "format", "clear_field", "find_on_page"])
_BY_HAND = frozenset(["scroll", "click_name", "click_nth", "press", "tab", "open_result", "look_at"])
_NEVER = frozenset(["send", "close_app", "delete_message", "delete_what", "message", "email", "switch_window", "click_here", "click_number", "again", "go_back"])
_WANTS_IT = re.compile(r"\W*(?:please |now |then |and |can you |could you )*(?:open|show|save|send|e-?mail|rename|move|copy|share|attach|read)(?: me)? (?:it|that|them|this|the (?:table|file|document|report|chart|slides?|presentation|website|site|page|app|game|program|folder|result)s?)\b", re.IGNORECASE)


@dataclass
class Side:
    """One piece of work beside the task on the screen."""

    words: str
    kind: str  # desk: needs no screen; errand: needs it for a moment
    spoken: bool = False
    making: bool = False
    doing: str = ""  # its last message
    hands: bool = False  # on the screen as it is, and not in a window of its own
    window: int = 0  # where an errand goes on: the window of the one before
    control: Control = field(default_factory=Control)
    after: list[str] = field(default_factory=list)  # what is to be done with the result
    began: float = field(default_factory=time.monotonic)


def kind(agent: Agent, words: str, mode: str | None = None) -> str:
    """"desk", "errand", or "" for what has to wait until the screen is free."""
    if product.ONLINE_AI or (mode or agent.settings.mode) != modes.DRIVE or agent.routines.find(words) is not None:
        return ""
    if instant.directed(words) is None:
        own = agent.own_way(words)
        if own is not None:
            return "desk" if without_screen(*own) else ""
        if agent._is_making(words):
            return "" if workshop._FROM_SCREEN.search(words) else "desk"
    commands = instant.parse(words)
    if not commands or len(commands) > 5 or commands[0].action not in _OPENS or any(c.action in _NEVER for c in commands):
        return ""
    if not agent.app_index.loaded:
        agent.app_index.find("notepad")  # the list of programs is read once
    if not all(agent.knows(c) for c in commands if c.action in ("open_app", "open_profile")):
        return ""  # a name that nobody knows may be something on the page of the long task
    return "errand"


def without_screen(sort: str, wish: Any) -> bool:
    if sort in ("files", "find"):
        return True
    if sort == "table":
        return str(getattr(wish, "do", "page")) != "page"
    return sort == "paper" and getattr(wish, "source", "screen") != "screen"


def twin(agent: Agent, host: Any, apart: bool) -> Agent:
    """A second pair of hands with the same memory, settings and AI, but with nothing of the running task."""
    other = copy.copy(agent)
    other.host = host
    other._changes, other._done, other._recorded, other._expected, other._opened = [], [], [], 0, 0
    other._follows, other._where, other._waiting, other._changed_task, other._settled_details = None, "", False, "", ""
    other._last_command, other._spot, other._clicked, other._in_run = None, None, None, False
    other.results, other._answers, other.memory = dict(agent.results), list(agent._answers), list(agent.memory)
    other._mine = list(agent._mine)
    other._apart, other._beside = apart, True
    other._seen = None
    return other


class Together:
    """Who has the screen, and what runs beside it. It knows nothing of the window of Sky, so that it can be tested alone."""

    def __init__(self, agent: Callable[[], Agent | None], main: Callable[[], Control | None], host_for: Callable[[Side], Any], finished: Callable[[Side, RunResult], object],
                 later: Callable[[str, bool], object], asks: Callable[[Control], bool] = lambda _: False) -> None:
        self.agent, self.main, self.host_for, self.finished, self.later, self.asks = agent, main, host_for, finished, later, asks
        self.sides: list[Side] = []
        self.errand: Side | None = None  # it has the screen now
        self._turn = threading.Lock()
        self._lock = threading.RLock()
        self._held: list[Control] = []
        self._last: tuple[int, float] = (0, 0.0)  # the window of the last errand, and when it was

    # ---------------------------------------------------------------- what to do

    def take(self, words: str, spoken: bool = False, mode: str | None = None, hands: bool = False) -> Side | None:
        """Start it beside the running task, if that is possible. None: it has to wait for its turn.
        ``hands``: a long task runs, and "scroll down" or "click the first one" would be of no use when that is done."""
        agent, main = self.agent(), self.main()
        if agent is None or len(self.sides) >= MOST:
            return None
        sort, window = kind(agent, words, mode), 0
        if not sort and main is not None and self._goes_on(agent, words, mode):
            sort, window = "errand", self._last[0]
        if by_hand := not sort and hands and self._by_hand(agent, words, mode):
            sort = "errand"
        if not sort or sort == "errand" and main is None:
            return None
        side = Side(words, sort, spoken, making=sort == "desk" and agent.own_way(words) is None, hands=by_hand, window=window)
        with self._lock:
            self.sides.append(side)
        threading.Thread(target=self._work, args=(side, agent), name=f"sky-{sort}", daemon=True).start()
        return side

    @staticmethod
    def _by_hand(agent: Agent, words: str, mode: str | None) -> bool:
        """One plain thing to do on the screen as it is now."""
        commands = instant.parse(words) if (mode or agent.settings.mode) == modes.DRIVE and not product.ONLINE_AI else None
        return bool(commands) and all(c.action in _BY_HAND for c in commands or ()) and bool(instant.certain(words, agent.knows))

    def _goes_on(self, agent: Agent, words: str, mode: str | None) -> bool:
        """"Open Notepad" was an errand a moment ago: "type hello" is meant for that window."""
        window, at = self._last
        if not window or time.monotonic() - at > STILL_MEANT or not winapi.window_open(window) or (mode or agent.settings.mode) != modes.DRIVE:
            return False
        commands = instant.parse(words)
        return bool(commands) and all(c.action in _IN_IT for c in commands or ())

    def belongs(self, words: str) -> Side | None:
        """Work beside that these words are about: "make it blue" while a website is made, "open it" before it is ready."""
        with self._lock:
            desks = [s for s in self.sides if s.kind == "desk"]
        if not desks:
            return None
        making = next((s for s in reversed(desks) if s.making), None)
        if making and workshop._ON_WITH_IT.match(words) and not workshop._ON_SCREEN.search(words) and self._no_command(words):
            making.control.tell(words)
            return making
        if _WANTS_IT.match(words):
            desks[-1].after.append(words)
            return desks[-1]
        return None

    def _no_command(self, words: str) -> bool:
        """"Make the title bigger" could be a window called "the title": there is none."""
        commands, agent = instant.parse(words), self.agent()
        return not commands or agent is not None and all(c.action == "window" and c.args.get("name") and not agent.knows(c) for c in commands)

    def told(self) -> str:
        """For "what are you doing"."""
        with self._lock:
            return "; ".join(f"“{s.words[:70]}”" + (f" ({s.doing[:90]})" if s.doing else "") for s in self.sides)

    def stop(self) -> None:
        with self._lock:
            for side in self.sides:
                side.after.clear()
                side.control.stop()

    # -------------------------------------------------------------- the screen

    def entering(self, control: Control) -> None:
        """A new task begins on the screen. If an errand is just being done there, it waits for that."""
        with self._lock:
            if self.errand is not None:
                self._hold(control)

    def _hold(self, control: Control) -> None:
        if control not in self._held:
            self._held.append(control)
            control.hold()

    @contextlib.contextmanager
    def screen(self, side: Side) -> Iterator[bool]:
        """The screen for a moment: the long task waits at a safe place meanwhile. False if it did not come to one."""
        while not self._turn.acquire(timeout=0.1):
            if side.control.stopped:
                yield False
                return
        try:
            with self._lock:
                self.errand = side
                if main := self.main():
                    self._hold(main)
            yield self._safe(main, side)
        finally:
            with self._lock:
                self.errand = None
                for control in self._held:
                    control.release()
                self._held.clear()
            self._turn.release()

    def _safe(self, main: Control | None, side: Side) -> bool:
        ends = time.monotonic() + PATIENCE
        while main is not None and self.main() is main and not main.at_rest and not self.asks(main):
            if side.control.stopped or time.monotonic() > ends:
                return False
            time.sleep(0.03)
        return not side.control.stopped

    # ---------------------------------------------------------------- the work

    def _work(self, side: Side, agent: Agent) -> None:
        from .agent import RunResult

        result: RunResult | None = RunResult("", True)
        try:
            other = twin(agent, self.host_for(side), apart=side.kind == "errand" and not side.hands)
            if side.kind == "errand":
                with self.screen(side) as free:
                    if free:
                        if side.window:
                            winapi.focus_window(side.window, timeout=1.5)
                        result = other.run(side.words, side.control, None, side.spoken)
                        if result.success and (window := other._opened or side.window):
                            self._last = (window, time.monotonic())
                    else:
                        result = None  # the long task is in the middle of something: this comes after it
            else:
                other._screen = lambda: self.screen(side)
                result = other.run(side.words, side.control, None, side.spoken)
            adopt(agent, other)
        except Exception as error:  # noqa: BLE001 - work beside must not harm the task on the screen
            guard.fault("beside", error)
            result = RunResult(f"Unexpected error: {error!r}", False)
        finally:
            with self._lock:
                self.sides.remove(side)
        stopped = side.control.stopped
        if result is None:
            if not stopped:
                self.later(side.words, side.spoken)
            return
        self.finished(side, result)
        if not stopped:
            for words in [*side.control.take_messages(), *side.after]:
                self.later(words, side.spoken)


def adopt(agent: Agent, other: Agent) -> None:
    """What was made beside is known afterwards: "open it", "make it blue"."""
    agent._made = other._made or agent._made
    agent._bench = other._bench or agent._bench
    agent._played = other._played if other._played[0] else agent._played
    agent._answers = (agent._answers + [a for a in other._answers if a not in agent._answers])[-5:]
    agent.results.update({f"R{len(agent.results) + i}": text for i, text in enumerate([t for k, t in other.results.items() if agent.results.get(k) != t], 1)})
