"""The program the user sees: takes words, runs tasks one after the other, asks, draws, and steps aside for the user."""

from __future__ import annotations

import contextlib
import functools
import queue
import re
import threading
import time
import tkinter as tk
from array import array
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tkinter import font as tkfont
from typing import Any

from PIL import ImageTk

from . import (
    account,
    brain,
    drawing,
    ears,
    followups,
    guard,
    hearsound,
    inputs,
    instant,
    jobs,
    later,
    localai,
    look,
    modes,
    names,
    ocr,
    offline,
    played,
    product,
    providers,
    question_intent,
    sense,
    sound,
    taskbrain,
    unfinished,
    updates,
    voice,
    winapi,
    workshop,
)
from .agent import Agent, RunResult
from .begin import StartDialog
from .dialogs import UpdateDialog
from .config import DATA_DIR, Settings, write_log
from .dialogs import SettingsDialog, WelcomeDialog
from .fetch import Stopped as Closing
from .groq import GroqError
from .hooks import GlobalHooks
from .inputs import Control
from .panel import Panel
from .planner import Plan
from .safety import Level
from .together import Side, Together
from .voice import Listener, Speaker

# A sentence does not end with one of these: the speaker is looking for the next word.
_UNFINISHED = frozenset(
    ["a", "an", "the", "my", "to", "in", "on", "at", "of", "for", "with", "and", "or", "then", "open", "launch", "start", "click", "search", "find", "go", "type", "write", "send", "message", "tell", "close", "minimize", "maximize", "switch", "play", "is", "um", "uh", "about", "from", "by", "into"]
)
_LONG = re.compile(r"(?:please |now |sky |can you |could you |i want you to )*(?:book|reserve|compare|list|read (?:each|every|all|the)|fill|find (?:me )?(?:the |a |an )|solve|answer|design|make|create|build|remind|tell me (?:when|once|as soon as)|let me know|wait (?:until|till)|every|put (?:the|all|my)|collect|rename|sort|organi[sz]e|tidy|teach|research|copy|replace|remove (?:the|every)|delete (?:the|every)|select (?:from|the)|move the|insert|add)\b")
_TAIL = re.compile(r"\W*(?:in|on|of|from|at|inside) (?:the|my|this|that) \w+(?: \w+)?\W*", re.IGNORECASE)  # where something is, and no order
UNCLEAR = 3  # sentences that the recognisers here heard differently; then the online AI's better ears are offered, once
JUDGED_EARLY = 8 * 16_000  # samples: what is longer is judged once, at its end
_FREE_WORDS = re.compile(r"(?:please |now |sky |can you |could you )*(?:type|write|find|search|look for|google|play)\b")
_COUNTS = re.compile(r"\b(?:click|open|select|choose|play|press|tap|pick|go to)(?: on)? (?:the )?(?:first|second|third|fourth|fifth|sixth|seventh|eighth|last|\d+(?:st|nd|rd|th))$")
_THING = re.compile(rf"(?:the )?(?:{instant._ITEM}|tab|window|button|box|field)s?")
STOP_WORDS = {"stop", "stop it", "stop that", "stop now", "stop here", "stop there", "stop scrolling", "enough", "that's enough", "ok stop", "okay stop", "cancel", "cancel that", "cancel it", "abort", "ruko", "bas", "band karo"}
_A_BREATH = re.compile(r"(?:(?:oh+|ah+|eh+|uh+|um+|er+m?|hu+h|h+m+|mm+|aha)\s*)+")  # no words for anybody
_ADDS = re.compile(r"\W*(?:and|then|also|after that|later|next)\b", re.IGNORECASE)  # "and then scroll down" comes after it, not in its place
PAUSE_WORDS = {"pause", "wait", "hold on", "one second", "wait a second", "wait a minute"}
CONTINUE_WORDS = {"continue", "resume", "go on", "carry on", "keep going", "yes", "yes continue"}
ALLOW_WORDS = {"allow", "yes allow", "allow it", "yes allow it", "i allow it"}
YES_WORDS = {"yes", "yes please", "yes send it", "yes send", "send", "send it", "allow", "yes allow", "allow it", "go ahead", "do it", "haan", "haan bhejo"}
NO_WORDS = {"no", "nope", "no no", "don't", "dont", "do not", "don't send", "dont send", "don't send it", "dont send it", "nahi", "mat bhejo"}
ANSWERS_ONLY = {"yes", "yes please", "yeah", "allow", "yes allow", "allow it", "haan", "no", "nope", "no no"}  # they mean nothing without a question
MIC_OFF_WORDS = {"stop listening", "mic off", "mute", "mute yourself", "go to sleep"}
CLEAR_WORDS = {"clear", "clear drawings", "clear the drawings", "clear the screen", "hide drawings", "remove the drawings"}
_WAKE = re.compile(r"\s*(?:hey|hi|ok|okay|hello)?[\s,]*(?:sky|skye)\b[\s,.!:]*", re.IGNORECASE)
MARK_BG = "#1f2937"
CLEAR = "#010101"  # this colour is see-through on the drawing sheet
_COLOR_WORDS = re.compile(
    rf"(?:please )?(?:(?:draw|mark)(?: things| it)? in|(?:change|make|set|turn)(?: the| your)? (?:drawings?|marks?|arrows?|boxes)"
    rf"(?: colou?r)?(?: to)?|(?:change|set) (?:the )?colou?r(?: of the (?:drawings|marks))? to) ({'|'.join(drawing.COLORS)})"
)
SLOWER = {"slower", "go slower", "work slower", "slow down", "move slower", "slow down please"}
FASTER = {"faster", "go faster", "work faster", "speed up", "move faster", "hurry up"}
_SPEED = re.compile(r"(?:set |change |make )?(?:the |your )?(?:action |mouse )?speed (?:to )?(deliberate|balanced|fast|slow|careful|normal|quick)")
STUCK = 45  # seconds after "stop" in which a task has to end
FROZEN = 120  # seconds the window may stand still
LINES = 1500  # in the window with the conversation
LOW_QUOTA = 25  # requests left on all of Groq's models together


class _Request:
    """A question from the agent thread that the UI thread answers."""

    def __init__(self, kind: str, text: str, level: Level = Level.NONE, countdown: int = 0) -> None:
        self.kind, self.text, self.level, self.countdown = kind, text, level, countdown
        self.done = threading.Event()
        self.answer: Any = None
        self.control: Control | None = None  # of the task that asks


READY = "Talk or type"


@dataclass
class Job:
    text: str
    plan: Plan | None = None
    spoken: bool = False
    report: Path | None = None  # open this finished report instead
    mode: str | None = None  # only for this task; None = the one chosen in the menu
    era: int | None = None  # how often "stop" had been said when it was given; see App.stop


_ONCE = frozenset(("open_app", "open_url", "open_folder", "open_tab", "open_profile", "switch_window", "compose", "email", "message", "web_search", "close_app", "research", "cancel_draft"))


def _done_by(words: str) -> list[tuple[str, dict[str, object]]]:
    return [(c.action, c.args) for c in instant.parse(words) or ()]


def once_is_enough(before: str, now: str) -> bool:
    """"Open Maple", and "open Maple" once more while it is still being opened: people say it again when nothing is to be seen yet. What is
    really wanted twice, such as scrolling, typing, clicking or "one more tab", is done twice."""
    if re.search(r"\b(?:again|another|more|second|two|both|new)\b", now, re.IGNORECASE):
        return False
    wanted = _done_by(now)
    return bool(wanted) and all(action in _ONCE or args.get("keys") == "ctrl+w" for action, args in wanted) and wanted == _done_by(before)


def _on_the_window(words: str) -> bool:
    """"Minimize" is about the window that is there when all that was said before is done."""
    return any(c.action == "window" for c in instant.parse(words) or ())


def _only_a_sound(readings: list[str]) -> bool:
    """A cough or "uh": every recogniser makes another single word of it."""
    return len({_plain(r) for r in readings}) > 1 and all(len(r.split()) == 1 for r in readings)


def _plain(text: str) -> str:
    text = re.sub(r"[^\w' ]+", " ", text.lower().replace("\u2019", "'"))
    text = re.sub(r"^(hey |ok |okay )?sky( agent)? ", "", " ".join(text.split()))
    return re.sub(r" (please|sky)$", "", text)


class App:
    def __init__(self, settings: Settings, guarded: bool = False, again: bool = False) -> None:
        self.settings = settings
        self.choosing: StartDialog | None = None
        self.getting_local = False  # the open source model is being set up
        self.tell_setup: Callable[..., object] = lambda *_, **__: None
        self.guarded, self.again = guarded, again  # guard.watch() starts it again if it falls; and it has just done so
        self.root = tk.Tk()
        self.root.report_callback_exception = lambda _kind, error, _trace: guard.fault("window", error)  # type: ignore[method-assign,assignment]
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.turns = 0  # of the window's own loop: it stands still if they do not grow
        self.scale = self.root.winfo_fpixels("1i") / 96
        self.ui_queue: queue.Queue[Callable[[], object]] = queue.Queue()
        self.tasks: queue.Queue[Job] = queue.Queue()
        # Everything that waits carries the number of "stops" there were when it came in: after a stop
        # the older things are dropped, wherever they are, also when they are just being worked out.
        self.era = 0
        self.incoming: queue.Queue[tuple[str, bool, str | None, int]] = queue.Queue()
        self.utterances: queue.Queue[tuple[bytes | str, int]] = queue.Queue()
        self.behind = False  # more was said already while the last words are being understood
        self.doubtful = False  # the recognisers did not agree on the last words
        self.heard_at: tuple[str, float] = ("", 0.0)  # the last spoken words that were taken
        self.ears = ears.Ears()
        self.hearsound, self.unclear = hearsound.Sound(), 0
        self.ears.better = settings.exact_hearing
        self.getting_ears = self.getting_brain = self.getting_better = self.better_changed = False
        self.showing = threading.Event()  # a piece of speech is just being shown
        self.closing = threading.Event()
        self.shown_percent = -1
        self.plan_ended = ""  # why a customer cannot go on, e.g. the trial is over
        self.open_jobs = 0  # queued or running
        self.jobs_lock = threading.Lock()
        self.newest = ""  # the last words that were taken as a task
        self.running = ""  # what is being done now, for understanding corrections
        self.research: dict[int, threading.Event] = {}  # background jobs and their cancel flags
        self.together = Together(lambda: self.agent, lambda: self.control, lambda side: _SideHost(self, side), lambda side, result: self.ui_queue.put(functools.partial(self._side_finished, side, result)), lambda words, spoken: self.add_job(Job(words, spoken=spoken)),
                                 lambda control: self.pending is not None and self.pending.control is control)
        self.hold_until = 0.0  # no auto-send before this: the user is saying something
        self.waiting: list[_Request] = []  # prompts waiting behind the one on screen
        self.control: Control | None = None
        self.busy = False
        self.listening: Listener | None = None
        self.speaker = Speaker()
        self.hush = sound.Hush(product.data_dir() / "quiet.json")  # other programs lower while the user speaks
        threading.Thread(target=self.hush.after_a_crash, name="sky-sound", daemon=True).start()
        self.pending: _Request | None = None
        self.last_target = 0
        self.state = "idle"
        self.user_at, self.user_keys = 0.0, False  # when the user last used the mouse or keyboard
        self.drift, self.drift_at = 0, 0.0
        self.drawn_on: tuple[int, str] | None = None  # the window the drawings belong to
        self.drawing_number = 0
        self.quota_told = False
        self.room: dict[str, Any] = {"file": DATA_DIR / "room.npz"}  # how the loudspeaker sounds at the microphone, learnt while listening
        self.update: updates.Update | None = None  # a newer version of this program
        self.update_ready = self.update_wanted = self.updating = False  # downloaded | the user said now | the installer was started
        self.told_newest = 0  # which newer copy of the code was told
        self.update_line = threading.Lock()
        self.update_dialog: UpdateDialog | None = None
        self.agent: Agent | None = None
        self.dialog: SettingsDialog | WelcomeDialog | None = None
        self._build()
        self._start_agent()
        self.hooks = GlobalHooks(
            settings.hotkey,
            on_hotkey=lambda: self.ui_queue.put(self.toggle_listening),
            on_double_escape=lambda: self.ui_queue.put(self.stop),
            on_user_mouse=self._user_mouse,
            on_user_key=self._user_key,
            on_user_scroll=self._user_scroll,
            on_user_click=self._user_click,
        )
        self.hooks.start()
        if product.SERVER:
            threading.Thread(target=self._watch_plan, name="sky-plan", daemon=True).start()
        for target in (self._worker, self._router, self._transcriber):
            threading.Thread(target=guard.forever, args=(target.__name__, target, self.closing.is_set), name=target.__name__, daemon=True).start()
        threading.Thread(target=self._look_after, name="sky-care", daemon=True).start()
        guard.when_called(lambda: self.ui_queue.put(self.show_up))
        self.root.after(40, self._pump)
        self.root.after(250, self._track_foreground)
        threading.Thread(target=self._remind, name="sky-later", daemon=True).start()
        if updates.possible():
            threading.Thread(target=self._watch_updates, name="sky-updates", daemon=True).start()

    # ------------------------------------------------------------------ layout

    def px(self, value: float) -> int:
        return round(value * self.scale)

    def _build(self) -> None:
        self.root.title(product.NAME)
        self.icon = ImageTk.PhotoImage(look.symbol(64))
        self.root.iconphoto(True, self.icon)  # type: ignore[arg-type]
        self.mode_choice = tk.StringVar(value=self.settings.mode)
        menu = tk.Menu(self.root, tearoff=False, font=("Segoe UI", 10))
        for mode, name in modes.NAMES.items():
            menu.add_radiobutton(label=f"{name}: {modes.EXPLAIN[mode]}", variable=self.mode_choice, value=mode, command=functools.partial(self.set_mode, mode))
        menu.add_separator()
        menu.add_command(label="Conversation", command=self.open_conversation)
        menu.add_command(label="What I remember", command=self.show_memory)
        menu.add_command(label="Choose the AI", command=self.choose_ai)
        menu.add_command(label="Settings", command=self.open_settings)
        menu.add_command(label="Look for updates" + (f"  (mine: {when})" if (when := product.made()) else ""), command=self.look_for_update)
        self.menu, self.update_entry = menu, menu.index("end") or 0
        menu.add_command(label="Show only the symbol", command=lambda: self.panel.fold(True))
        menu.add_separator()
        menu.add_command(label="Quit", command=self.quit)
        self.panel = Panel(self.root, self.scale, self.submit, self.toggle_listening, self.stop, menu)
        self.panel.level = lambda: self.listening.level if self.listening else 0.0
        self.entry = self.panel.entry

        self.conversation = tk.Toplevel(self.root, bg=look.CARD)
        self.conversation.title(f"{product.NAME}: conversation")
        self.conversation.geometry(f"{self.px(460)}x{self.px(460)}")
        self.conversation.protocol("WM_DELETE_WINDOW", self.conversation.withdraw)
        self.conversation.withdraw()
        self.log = tk.Text(self.conversation, font=("Segoe UI", 10), bg=look.CARD, fg=look.INK, relief="flat", wrap="word", highlightthickness=0, padx=self.px(14), pady=self.px(10), spacing3=self.px(5))
        self.log.pack(fill="both", expand=True)
        self.log.tag_configure("you", foreground=look.ACCENT)
        self.log.tag_configure("muted", foreground=look.FAINT)
        self.log.tag_configure("bad", foreground="#c2334d")
        self.log.configure(state="disabled")

        # A see-through sheet over the whole screen for drawings.
        self.sheet = tk.Toplevel(self.root, bg=CLEAR)
        self.sheet.overrideredirect(True)
        self.sheet.attributes("-topmost", True)
        self.sheet.attributes("-transparentcolor", CLEAR)
        self.sheet.withdraw()
        self.sheet.update_idletasks()
        look.quiet(self.sheet, through=True)
        self.sheet_canvas = tk.Canvas(self.sheet, bg=CLEAR, highlightthickness=0)
        self.sheet_canvas.pack(fill="both", expand=True)
        self.ready()

    def open_conversation(self) -> None:
        self.conversation.deiconify()
        self.conversation.lift()
        self.log.see("end")

    # ------------------------------------------------------------- state & words

    def ready(self) -> None:
        self.panel.status(self._listening_text() if self.listening else READY)

    def set_mode(self, mode: str) -> None:
        self.settings.mode = mode
        self.mode_choice.set(mode)
        try:
            self.settings.save()
        except OSError as error:
            self.write(f"The mode could not be saved: {error}", "bad")
        later = " It applies from the next task." if self.busy else ""
        self.write(f"{modes.NAMES[mode]} mode. {modes.EXPLAIN[mode]}{later}")

    def _hands_on(self) -> bool:
        """The running task uses the real mouse and keyboard."""
        return self.agent is not None and self.agent.mode == modes.DRIVE

    def set_state(self, state: str) -> None:
        if state == "idle" and self.listening:
            state = "listening"
        self.state = state
        self.panel.set_state(state)
        self.panel.pointer_on = self.busy and self._hands_on() and state in ("working", "waiting")

    def write(self, text: str, tag: str = "", said: str | None = None) -> None:
        """Into the conversation, and into the bubble. ``tag``: you | muted (a side note) | bad | "" (an answer)."""
        text = text.strip()
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", tag)
        if (lines := int(self.log.index("end-1c").split(".")[0])) > LINES:  # it may run for weeks
            self.log.delete("1.0", f"{lines - LINES}.0")
        self.log.see("end")
        self.log.configure(state="disabled")
        if self.pending:
            return  # the bubble holds a question
        if tag == "you":
            self.panel.say("…", said=text.removeprefix("› "))
        elif tag == "muted":
            self.panel.status(text)
            if not self.busy and not self.open_jobs:
                self.panel.hide_bubble()  # nothing more will come
        else:
            self.panel.say(text, said=said, bad=tag == "bad")

    # --------------------------------------------------------------- the agent

    def _start_agent(self) -> None:
        if product.SERVER:
            if not (self.settings.accepted_terms and self.settings.activation_key):
                self.panel.status("Please activate to start")
                self.root.after(300, self.open_settings)
                return
        elif product.ONLINE_AI and not self.settings.api_key:
            self.write("No Groq API key yet. Open ⋯ → Settings → AI services and paste it, or set the GROQ_API_KEY environment variable.", "bad")
            return
        try:
            self.agent = Agent(self.settings, _Host(self))
        except GroqError as error:
            self.write(str(error), "bad")
        if not product.ONLINE_AI:
            self.root.after(3000, self._take_up)
            self._prepare_offline()
            guard.safely("reader", ocr.warm_up)
            self.better_hearing()
            if self.settings.setting_up:
                self.set_up_local_ai()
            elif self.settings.task_ai == "laptop":
                threading.Thread(target=localai.wake, name="sky-ollama", daemon=True).start()
            if not self.settings.chosen:
                self.root.after(600, self.choose_ai)
            taskbrain.on_refused[:] = [lambda line: self.ui_queue.put(functools.partial(self._key_refused, line))]
            if self.settings.task_ai == "online":
                threading.Thread(target=taskbrain.check, args=(self.settings,), name="sky-key", daemon=True).start()

    def _key_refused(self, line: str) -> None:
        """Said at once, and not only when a task needs it: without the key most of what is said in free words cannot work."""
        more = f"{line} Until then I do what is clear without it, such as opening, clicking, typing and scrolling."
        self.write(more, "bad")
        if not self.pending:
            self.panel.say(more, said="", bad=True, seconds=0, buttons=[("Enter a new key", self.choose_ai, True), ("Later", self.panel.hide_bubble, False)])

    def _take_up(self) -> None:
        """The program ended in the middle of a task. After a crash it goes on by itself, unless the last step may have sent or booked
        something: that is for the user to look at. After an ordinary start it only says what is left."""
        work = self.agent.unfinished.fell() if self.agent and not self.open_jobs else None
        if not work or not self.agent:
            return
        self.panel.fold(False)
        if self.again and not work.commits and work.tries < unfinished.BY_ITSELF:
            self.write(f"I was started again in the middle of: “{work.task[:200]}”. I go on after step {len(work.steps)}. Say “stop” if I should not.")
            work.tries += 1
            self.agent.unfinished.write(work)
            self.add_job(Job("continue", era=self.era))
            return
        self.agent.unfinished.rest()
        sure = f" I was just doing this: {work.about}. Please look whether it is done." if work.commits else ""
        self.write(f"Not finished yet: “{work.task[:200]}” ({len(work.steps)} steps done).{sure} Say “continue”, and I go on from there.")

    def _watch_plan(self) -> None:
        """A customer's plan is looked up now and then; without internet it goes on for some days."""
        while not self.closing.is_set():
            if self.settings.activation_key and self.settings.accepted_terms:
                self.plan_ended = account.may_run(self.settings)
            self.closing.wait(60 if self.plan_ended or not self.settings.activation_key else 6 * 3600)

    # ------------------------------------------------------------ new versions

    def _watch_updates(self) -> None:
        """A minute after the start and twice a day: is there a newer version? Without internet it is tried again in an hour."""
        self.closing.wait(updates.FIRST if product.INSTALLED else 12.0)  # after the greeting
        while not self.closing.is_set():
            fine = self.settings.updates == "off" or guard.safely("updates", self._find_update if product.INSTALLED else self._older_copy)
            self.closing.wait(updates.EVERY if fine else 3600)

    def _older_copy(self) -> bool:
        """An old copy of the code was tried again and again as if it were the new one: it says so by itself, large and at once."""
        newest, (mine, _) = updates.newest_copy(), product.made_at()
        if newest > mine > 0 and newest != self.told_newest:
            self.told_newest = newest
            text = f"This is an OLD copy of me, from {product.made()}. A newer one is there, from {time.strftime('%d %b %Y %H:%M', time.localtime(newest))}. Quit me and double-click “Update Sky Agent.bat” in my folder; your settings and keys stay."
            self.ui_queue.put(functools.partial(self.write, text, "bad"))
        return newest > 0

    def _find_update(self, asked: bool = False) -> bool:
        """In the background. ``asked``: by the user, who then always gets an answer. False if it should be tried again soon."""
        answer = (lambda text, tag="": self.ui_queue.put(functools.partial(self.write, text, tag))) if asked else (lambda *_: None)
        with self.update_line:  # one after the other
            try:
                found = updates.look()
            except OSError:
                answer("I cannot look for updates now. Is this laptop online?", "bad")
                return False
            except ValueError as error:
                guard.note(f"updates: {error}")
                answer(f"I do not install anything: {error}.", "bad")
                return False
            if found is None:
                answer(f"You have the newest version, {product.VERSION}.")
                return True
            new, self.update = self.update is None or self.update.version != found.version, found
            if not found.url or not updates.possible():  # it can only be told
                if new or asked:
                    self.ui_queue.put(functools.partial(self.write, f"Version {found.version} is out; you have {product.VERSION}. Get it here: {updates.PAGE}", "" if asked else "muted"))
                return True
            self.ui_queue.put(self._show_update_entry)
            if self.settings.updates != "auto" or asked:
                if new or asked:
                    self.ui_queue.put(functools.partial(self._offer_update, asked))
                return True
            return self.get_update(found)

    def get_update(self, found: updates.Update, progress: Callable[[int], object] = lambda _: None) -> bool:
        """In the background: download it, and say so once."""
        before = updates.waiting()
        if self.update_ready and before and before.version == found.version:
            return True
        try:
            updates.get(found, progress, self.closing.is_set)
        except Closing:
            return False
        except (OSError, ValueError) as error:
            guard.note(f"update not loaded: {type(error).__name__}")
            return False
        self.update_ready = True
        self.ui_queue.put(self._show_update_entry)
        if self.settings.updates == "auto" and not self.update_wanted:
            self.ui_queue.put(functools.partial(self.write, f"Version {found.version} is ready. I install it when you quit me or start me the next time, or now: ⋯ → Update to {found.version}.", "muted"))
        return True

    @staticmethod
    def _which_copy() -> str:
        when = product.made()
        return f"{product.NAME} {product.VERSION}" + (f" of {when}" if when else "")

    def _show_update_entry(self) -> None:
        if self.update:
            self.menu.entryconfigure(self.update_entry, label=f"Update to {self.update.version}")

    def look_for_update(self) -> None:
        """The menu entry, the button in Settings, or "update yourself"."""
        if not product.INSTALLED:
            self.write(f"You have {self._which_copy()}. For the newest one, quit me and double-click “Update Sky Agent.bat” in my folder. An installed copy updates itself.")
        elif not updates.possible():
            self.write("The Microsoft Store updates this copy.")
        elif self.update and self.update.url:
            self._offer_update(True)
        else:
            self.panel.status("Looking for updates…")
            threading.Thread(target=self._find_update, args=(True,), name="sky-update", daemon=True).start()

    def _offer_update(self, asked: bool = False) -> None:
        if not self.update or self.updating or self.update_dialog and self.update_dialog.window.winfo_exists():
            return
        if not asked and (self.busy or self.open_jobs or self.pending or self.listening):  # not in the middle of something
            self.root.after(60_000, self._offer_update)
            return
        self.update_dialog = UpdateDialog(self, self.update)

    def update_now(self) -> None:
        """It is downloaded and the user said yes. A task that runs is not cut off."""
        self.update_wanted = True
        if self.busy or self.open_jobs or self.together.sides or self.research or self.pending or self.getting_brain or self.getting_local:
            self.panel.status("I update as soon as this is done")
            self.root.after(3000, lambda: self.update_now() if self.update_wanted else None)
            return
        self._install(again=True)
        if self.updating:
            self.quit()

    def _install(self, again: bool) -> None:
        self.update_wanted = False
        found = guard.safely("updates", updates.waiting)
        if self.updating or found is None:
            return
        try:
            updates.install(found, again)
            self.updating = True
        except (OSError, ValueError) as error:  # Windows may refuse a program that is not signed
            self.update_ready = False
            guard.note(f"update not started: {type(error).__name__} {getattr(error, 'winerror', '')}")
            if not self.closing.is_set():
                self.write(f"The update could not be started: {error if isinstance(error, ValueError) else 'Windows did not allow it'}." + (f" You can get it by hand: {updates.PAGE}" if updates.PAGE else ""), "bad")

    def choose_ai(self) -> None:
        """The window with the two buttons: open source model, or API key."""
        if self.choosing is not None and self.choosing.window.winfo_exists():
            self.choosing.window.lift()
            return
        self.choosing = StartDialog(self)

    def set_up_local_ai(self, tell: Callable[..., object] = lambda *_, **__: None) -> None:
        """Get Ollama and the model that the user chose. A lost connection is tried again; ``tell``: the window that shows it."""
        self.tell_setup = tell
        if self.getting_local:
            return
        self.getting_local = True

        def say(text: str, bad: bool = False) -> None:
            def show() -> None:
                self.tell_setup(text, bad=bad)
                if not (self.busy or self.open_jobs or self.listening):
                    self.panel.status(text if len(text) < 60 else "Setting up the open source model")

            self.ui_queue.put(show)

        def over() -> bool:
            return self.closing.is_set() or not self.settings.setting_up

        def work() -> None:
            last = ""

            def progress(what: str, percent: int) -> None:
                nonlocal last
                text = f"{what}…" if percent < 0 else f"Getting {what}: {percent}%"
                if text != last:
                    last = text
                    say(text)

            told = ""
            while not over():
                model = self.settings.setting_up
                try:
                    localai.set_up(model, progress, over)
                    say("Trying it out…")
                    line = "\n".join(taskbrain.check(self.settings))
                    self.settings.setting_up = ""
                    self.settings.save()
                    say(line or "✓ Ready", bad=line.startswith("✗"))
                    self.ui_queue.put(functools.partial(self.write, line or "✓ The open source model is ready.", "bad" if line.startswith("✗") else ""))
                except Closing:
                    break
                except Exception as error:  # noqa: BLE001 - no internet, full disk, a broken file...
                    if str(error) != told:
                        told = str(error)
                        self.ui_queue.put(functools.partial(self.write, f"The open source model is not ready yet: {error}. I will try again; simple commands work meanwhile.", "bad"))
                    say(f"Not ready yet: {error}", bad=True)
                    self.closing.wait(60)
            self.getting_local = False

        threading.Thread(target=work, name="sky-local-ai", daemon=True).start()

    def _prepare_offline(self) -> None:
        """Get the speech recognition and the AI at the first start. Typed commands work meanwhile; a lost connection is tried again."""
        needed = ears.missing()
        if self.getting_brain or brain.installed() and not needed:
            return
        self.getting_brain = True
        size = brain.MEGABYTES * (not brain.installed()) + sum(ears.MODELS[m][1] for m in needed) // 1_000_000

        def show(what: str, percent: int) -> None:
            if percent != self.shown_percent:
                self.shown_percent = percent
                self.ui_queue.put(lambda: None if self.busy or self.open_jobs or self.listening else self.panel.status(f"Getting {what}: {percent}%"))

        def work() -> None:
            self.ui_queue.put(functools.partial(self.write, f"Getting the offline AI ({size} MB, only once). You can already type commands.", "muted"))
            told = False
            while not self.closing.is_set():
                try:
                    for speech in ears.missing():
                        ears.download(speech, functools.partial(show, "voice"), self.closing.is_set)
                    self.ears.load() if self.ears.ready else None  # the second one may have come just now
                    brain.download(functools.partial(show, "the AI"), self.closing.is_set)
                    self.ui_queue.put(functools.partial(self.write, "Speech recognition and the small AI for talking are ready."))
                    self.ui_queue.put(lambda: None if self.busy else self.ready())
                    break
                except Closing:
                    break
                except Exception as error:  # noqa: BLE001 - no internet, full disk...: commands work without it
                    if not told:
                        told = True
                        self.ui_queue.put(functools.partial(self.write, f"The offline AI could not be downloaded yet: {error}. I will keep trying; commands work meanwhile.", "bad"))
                    self.closing.wait(60)
            self.getting_brain = False

        threading.Thread(target=work, name="sky-brain", daemon=True).start()

    def submit(self, text: str | None = None, spoken: bool = False) -> None:
        """Everything the user types or says arrives here (on the UI thread)."""
        words = (text if text is not None else self.entry.get()).strip()
        if not words:
            return
        if not spoken:
            self.entry.delete(0, "end")
        plain = _plain(words)
        if self.control and self.control.easy.is_set():
            # It is only scrolling along: any new words end that, and then count as usual.
            self.control.enough.set()
            if plain in STOP_WORDS or plain in PAUSE_WORDS:
                self.write(f"› {words}", "you")
                return
        if plain in STOP_WORDS:
            self._stop_said(words)
            return
        if plain in MIC_OFF_WORDS and self.listening and not (plain == "mute" and sound.is_playing(0.15)):
            self.listening.stop()
            return
        if self.pending and self._reply_to_prompt(words, plain, spoken):
            return
        if spoken and _A_BREATH.fullmatch(plain):
            if not self.busy and not self.pending:
                self.ready()
            return
        if plain in CLEAR_WORDS and self.drawn_on:
            self.clear_drawings()
            return
        if self._look_and_speed(plain):
            return
        if plain in ANSWERS_ONLY and not (self.agent and (self.agent.mind.was_asked() or self.agent.yes_to_the_question(plain))):
            self.write(f"› {words}", "you")
            self.write("Nothing is waiting for confirmation. What would you like me to do?")
            return
        mode = modes.switch(plain)
        if mode:
            self.write(f"› {words}", "you")
            self.set_mode(mode)
            return
        if plain in PAUSE_WORDS and self.control and (not self.control.paused or self.control.by_user):
            self.write(f"› {words}", "you")
            self.control.pause()
            self._paused()
            return
        if self.agent is None:
            self._start_agent()
            if self.agent is None:
                return
        self.write(f"› {words}", "you")
        if self.plan_ended:
            self.write(self.plan_ended, "bad")
            return
        self.hold_until = time.monotonic() + 8
        once = modes.once(words)
        if once:
            mode, words = once
        self.incoming.put((words, spoken, mode, self.era))

    def _stop_said(self, words: str) -> None:
        self.stop()
        self.write(f"› {words}", "you")
        self.panel.hide_bubble()
        self.panel.status("Stopping…" if self.busy else "Stopped")

    def _look_and_speed(self, plain: str) -> bool:
        """'Slower', 'faster' and 'draw in green'."""
        if color := _COLOR_WORDS.fullmatch(plain):
            self.settings.mark_color = color[1]
            answer = f"I will draw in {color[1]} from now on."
        elif named := _SPEED.fullmatch(plain):
            self.settings.speed = {"slow": "deliberate", "careful": "deliberate", "normal": "balanced", "quick": "fast"}.get(named[1], named[1])
            inputs.set_speed(self.settings.speed)
            answer = f"Speed: {self.settings.speed}."
        elif plain in SLOWER | FASTER:
            speeds = list(inputs.SPEEDS)
            now = speeds.index(self.settings.speed) if self.settings.speed in speeds else 1
            self.settings.speed = speeds[min(max(now + (1 if plain in FASTER else -1), 0), len(speeds) - 1)]
            inputs.set_speed(self.settings.speed)
            answer = f"Speed: {self.settings.speed}."
        else:
            return False
        self.write(f"› {plain}", "you")
        self.write(answer)
        try:
            self.settings.save()
        except OSError:
            pass
        return True

    def _reply_to_prompt(self, words: str, plain: str, spoken: bool) -> bool:
        """Use the words as the answer to the prompt on screen, if they are one."""
        request = self.pending
        assert request is not None
        if request.kind == "ask":
            self.write(f"› {words}", "you")
            self._answer(words)
            return True
        if request.kind == "continue":
            answer = True if plain in CONTINUE_WORDS else False if plain in NO_WORDS else None
        elif plain in NO_WORDS:
            answer = False
        elif spoken and request.level == Level.ALLOW:
            # Deleting and paying: a stray "yes" in the room must not approve it.
            answer = True if plain in ALLOW_WORDS else None
            if answer is None and plain in YES_WORDS:
                self.panel.status("Say “allow”, or click Allow")
                return True
        else:
            answer = True if plain in YES_WORDS else None
        if answer and spoken and self.doubtful and request.kind == "confirm":
            self.panel.status("I am not sure what I heard. Say it again, or click")
            return True
        if answer is None:
            return False  # Something else, e.g. "no, say 7 pm": handled as an instruction.
        self.write(f"› {words}", "you")
        self._answer(answer)
        return True

    def add_job(self, job: Job) -> None:
        with self.jobs_lock:
            self.open_jobs += 1
        job.era = self.era if job.era is None else job.era
        self.newest = job.text
        self.tasks.put(job)

    def _router(self) -> None:
        """Decide what new words mean: start now, change the running task, or queue."""
        while True:
            words, spoken, mode, era = self.incoming.get()
            if era != self.era:
                continue
            running = self.control
            if running and running.enough.is_set():  # slow scrolling is just ending
                deadline = time.monotonic() + 3
                while self.open_jobs and time.monotonic() < deadline:
                    time.sleep(0.05)
            agent = self.agent
            if agent is None:
                continue
            if era != self.era:
                continue
            if not self.open_jobs:
                if self._beside(words, spoken, mode):
                    continue
                self.add_job(Job(words, spoken=spoken, mode=mode, era=era))
                continue
            if agent.teaching and running:  # "next", or a question about the step
                running.tell(words)
                continue
            if running and not running.stopped and agent.live_now and not agent._sure_order(words):  # "no, the other one", "and then save it", "what is that?"
                running.tell(words)
                continue
            if spoken and running and not running.stopped and not followups.looks_like_one(words) and not _ADDS.match(words) and not agent._changes and running.replace():  # it was still thinking about the last words
                self.add_job(Job(words, spoken=spoken, mode=mode, era=era))
                continue
            if once_is_enough(self.newest, words):  # said again because nothing was to be seen yet
                self.ui_queue.put(functools.partial(self.write, "I am at it: " + words, "muted"))
                continue
            done = None if self.open_jobs > 1 and _on_the_window(words) else agent.aside(words, mode)  # "minimize Claude" does not have to wait for a long task
            if done is not None:
                self.ui_queue.put(functools.partial(self.write, done[:1].upper() + done[1:] + ".", "muted"))
                continue
            if self._beside(words, spoken, mode, hands=bool(running and not running.stopped and jobs.is_job(self.running))):  # "play some music", "scroll down" in the middle of a long task
                continue
            if running and not running.stopped and question_intent.joins(self.running or "", words):
                self.ui_queue.put(functools.partial(self.write, "Yes, I do that with every question.", "muted"))
                continue
            if instant.certain(words, agent.knows) and not agent.about_text(words):
                self.ui_queue.put(functools.partial(self.write, "Next: " + words, "muted"))
                self.add_job(Job(words, spoken=spoken, mode=mode, era=era))
                continue
            if followups.looks_like_one(words) and not product.ONLINE_AI:  # a detail for what is being done, or the next step after it
                if running and not running.stopped and jobs.is_job(self.running):
                    self.ui_queue.put(functools.partial(self.write, f"Added: {words}", "muted"))
                    running.tell(words)
                else:
                    self.ui_queue.put(functools.partial(self.write, "Next: " + words, "muted"))
                    self.add_job(Job(words, spoken=spoken, mode=mode, era=era))
                continue
            try:
                plan = agent.understand(words, spoken=spoken, running=self.running or "a task that is just starting")
            except Exception as error:  # noqa: BLE001 - network, key, ...
                self.ui_queue.put(functools.partial(self.write, f"Could not understand that: {error}", "bad"))
                continue
            if not product.ONLINE_AI and plan.steps and all(s.kind in ("talk", "groq", "remember") for s in plan.steps):
                try:  # a question does not wait until the task is done
                    self.ui_queue.put(functools.partial(self.write, agent.talk_back(plan, words)))
                except Exception as error:  # noqa: BLE001 - the AI may be busy or missing
                    self.ui_queue.put(functools.partial(self.write, str(error), "bad"))
                continue
            self.ui_queue.put(functools.partial(self._routed, words, spoken, plan, mode, era))

    def _beside(self, words: str, spoken: bool, mode: str | None, hands: bool = False) -> bool:
        """What can be done beside the task on the screen, or belongs to such work, does not wait for its turn."""
        agent = self.agent
        if agent is None or agent.teaching:
            return False
        try:
            if side := self.together.belongs(words):
                self.ui_queue.put(functools.partial(self.write, f"I add that to: {side.words[:80]}" if side.making and words not in side.after else f"When it is ready: {words}", "muted"))
                return True
            started = self.together.take(words, spoken, mode, hands)
        except Exception as error:  # noqa: BLE001 - then it takes its turn like everything else
            guard.fault("beside", error)
            return False
        if started and self.open_jobs:
            self.ui_queue.put(functools.partial(self.write, ("In between: " if started.kind == "errand" else "At the same time: ") + words, "muted"))
        self.ui_queue.put(lambda: None if self.busy or self.pending or not self.together.sides else self.set_state("working"))
        return started is not None

    def _side_finished(self, side: Side, result: RunResult) -> None:
        if not self.busy and not self.pending and not self.together.sides:
            self.set_state("idle")
        if side.control.stopped:
            return
        if result.summary:
            self.write(result.summary[:1].upper() + result.summary[1:], "" if result.success else "bad", said=result.replacement or side.words)
            if self.settings.speak_replies:
                self.speaker.say(result.summary.replace(offline.UNSURE, "").partition("\n\nI checked every instruction:")[0])
        if not self.busy:
            self.ready()

    def on_screen(self) -> Control | None:
        """The work that has the mouse and the keyboard now."""
        errand = self.together.errand
        return errand.control if errand is not None else self.control

    def _routed(self, words: str, spoken: bool, plan: Plan, mode: str | None, era: int) -> None:
        if era != self.era:
            return
        control = self.control
        if plan.kind == "ignore":
            self.write("(not for me)", "muted")
        elif plan.kind == "reply":
            self.write(plan.reply)
        elif plan.kind == "change" and control and not control.stopped:
            instruction = "; ".join(s.instruction for s in plan.steps)
            self.write(f"Changing course: {instruction}", "muted")
            control.tell(f'{instruction} (the user said: "{words}")')
            if self.pending and self.pending.kind == "continue":
                self._answer(True)
            elif self.pending and self.pending.kind == "confirm":
                self._answer(False)  # That action is out of date now.
        else:
            self.write("Next: " + "; ".join(s.instruction for s in plan.steps), "muted")
            plan.kind = "tasks"
            self.add_job(Job(words, plan, spoken, mode=mode, era=era))

    def _worker(self) -> None:
        while True:
            job = self.tasks.get()
            agent = self.agent
            result = RunResult("", True)
            control = Control()
            self.control = control
            self.together.entering(control)
            if job.era != self.era:  # looked at only now: a stop either came before this or reaches ``control``
                self.control = None
                with self.jobs_lock:
                    self.open_jobs -= 1
                self.ui_queue.put(lambda: None if self.busy or self.pending else self.set_state("idle"))
                continue
            if agent is not None:
                self.busy = True
                self.running = job.text
                self.ui_queue.put(lambda: self.set_state("working") if self.busy else None)
                try:
                    if job.report:
                        agent.open_report(job.report)
                    else:
                        result = agent.run(job.text, control, job.plan, job.spoken, job.mode)
                except Exception as error:  # noqa: BLE001 - keep the app alive on a bug.
                    guard.fault("task", error)
                    result = RunResult(f"Unexpected error: {error!r}", False)
                if control.replaced and not result.success:
                    result = RunResult("", False)
                self.busy = False
                self.control = None
                self.running = ""
                if not control.stopped:
                    for message in control.take_messages():  # said just as the task ended
                        self.add_job(Job(message, spoken=job.spoken, era=job.era))
            with self.jobs_lock:
                self.open_jobs -= 1
            self.ui_queue.put(functools.partial(self._finished, result, job))

    # ----------------------------------------------------------- background research

    def start_research(self, topic: str, depth: str) -> None:
        agent = self.agent
        if agent is None:
            return
        cancel = threading.Event()
        key = id(cancel)
        self.research[key] = cancel

        def progress(text: str) -> None:
            self.ui_queue.put(functools.partial(self._show_jobs, text))

        def work() -> None:
            try:
                report = agent.research(topic, depth, progress, cancel.is_set)
                if cancel.is_set():
                    return
                agent.remember(f"research {topic}", report.short(300))
                self.ui_queue.put(functools.partial(self._research_done, topic, report.short(700)))
                self.add_job(Job(f"open the report on {topic}", report=report.html_path))
            except Exception as error:  # noqa: BLE001
                if not cancel.is_set():
                    self.ui_queue.put(functools.partial(self.write, f"Research failed: {error}", "bad"))
            finally:
                self.research.pop(key, None)
                self.ui_queue.put(functools.partial(self._show_jobs, ""))

        threading.Thread(target=work, name="sky-research", daemon=True).start()

    def _research_done(self, topic: str, summary: str) -> None:
        self.write(f"Research finished: {topic}\n{summary}")
        if self.settings.speak_replies:
            self.speaker.say(f"Your research on {topic} is ready.")

    def _show_jobs(self, text: str) -> None:
        if text and self.research and not self.busy:
            self.panel.status(f"Researching: {text}")
        elif not self.research and not self.busy:
            self.ready()

    def _finished(self, result: RunResult, job: Job) -> None:
        self.set_state("idle")
        if job.era != self.era and not result.success:  # stopped: what was asked for since then is what counts
            if not self.pending and not self.open_jobs:
                self.panel.hide_bubble()
        elif result.summary:
            # The answer stands under its own instruction, also if something else was said meanwhile.
            self.write(result.summary[:1].upper() + result.summary[1:], "" if result.success else "bad", said=result.replacement or job.text)
        elif not self.pending:
            self.panel.hide_bubble()
        self.ready()
        self._offer_online_ears()
        self._warn_about_quota()
        if self.settings.speak_replies and result.summary:
            self.speaker.say(result.summary.replace(offline.UNSURE, "").partition("\n\nI checked every instruction:")[0])
        if not self.panel.at_top and not self.panel.moved and not self.open_jobs:
            self.panel.go_home()

    def _offer_online_ears(self) -> None:
        """Asked once, when it was hard to hear a few times: the voice leaves this PC only after a yes."""
        if self.unclear < UNCLEAR or self.settings.online_ears != hearsound.ASK or self.pending or self.open_jobs:
            return
        self.unclear = 0
        place = providers.PROVIDERS[self.settings.task_service].title.partition(" (")[0]

        def answer(on: bool) -> None:
            self.settings.online_ears = hearsound.ON if on else hearsound.OFF
            self.settings.save()
            self.panel.hide_bubble()
            self.write("Good, from now on it hears with me. You can switch it off under Settings, Voice." if on else "All right, your voice stays on this laptop.", "muted")

        self.panel.say(f"I could not hear some of your sentences well. {place}'s AI hears better, also in a noisy room. For that I would send it the sound of what you say while I listen, "
                       "and the names in the window. Until now your voice stays on this laptop. Shall I?", said="", seconds=0, buttons=[("Yes, send it", lambda: answer(True), True), ("No", lambda: answer(False), False)])

    def _warn_about_quota(self) -> None:
        """Say it once when Groq's free requests for today are nearly gone."""
        if self.agent is None or self.quota_told or not product.ONLINE_AI:
            return
        usage = self.agent.groq.usage.remaining_requests
        known = [usage[m] for m in self.settings.text_models if m in usage]
        if len(known) == len(self.settings.text_models) and sum(known) < LOW_QUOTA:
            self.quota_told = True
            if not providers.models(self.settings.other_keys(), self.settings.local_model):
                more = " Add a free NVIDIA or Gemini key under Settings → AI services to go on working."
            elif not (self.settings.others_see_screen or self.settings.others_first):
                more = " To let the other services do the screen work then, tick “may also see my screen” under Settings → AI services."
            else:
                more = " The other services take over then."
            self.write(f"Groq has only {sum(known)} free requests left for today.{more}", "bad")

    def stop(self) -> None:
        """Stop everything that is running, waiting or half understood. Listening stays on, from now on."""
        self.era += 1
        self.speaker.silence()
        if self.listening:
            self.listening.forget()
        for waiting in (self.incoming, self.utterances):
            with contextlib.suppress(queue.Empty):
                while True:
                    waiting.get_nowait()  # type: ignore[attr-defined]
        while True:
            try:
                self.tasks.get_nowait()
            except queue.Empty:
                break
            with self.jobs_lock:
                self.open_jobs -= 1
        for cancel in list(self.research.values()):
            cancel.set()
        self.together.stop()
        for request in self.waiting:
            request.done.set()
        self.waiting.clear()
        if control := self.control:
            control.stop()
            self.root.after(STUCK * 1000, lambda: self._really_stopped(control))
        if self.pending:
            self._answer(None if self.pending.kind == "ask" else False)

    # ------------------------------------------------------------------- voice

    def toggle_listening(self) -> None:
        if self.listening:
            self.listening.stop()
            return
        if self.agent is None:
            self.write("Please activate first: ⋯ → Settings." if product.SERVER else "Add your Groq API key first: ⋯ → Settings.", "bad")
            return
        self.speaker.silence()
        self.listening = Listener(
            self._take_in,
            on_end=lambda reason: self.ui_queue.put(functools.partial(self._listening_ended, reason)),
            on_speaking=lambda on: self.ui_queue.put(functools.partial(self._speaking, on)),
            hands_free=self.settings.hands_free,
            timeout=max(1, self.settings.listening_timeout_minutes) * 60,
            muted=lambda: self.speaker.audible,
            early=self._early,
            partly=self._partly,
            speech=ears.speech_detector(),
            playing=sound.level,
            played=played.Played(),
            room=self.room,
            quiet=lambda low: self.hush.quiet() if low else self.hush.back(),
            on_lost=lambda: self.ui_queue.put(functools.partial(self.write, "The microphone is gone. I listen again as soon as there is one.", "bad")),
            on_dead=lambda: self.ui_queue.put(functools.partial(self.write, "Your microphone gives no sound at all. Is it muted, or switched off in the Windows settings under Privacy → Microphone?", "bad")),
        )
        self._prepare_ears()
        if self.agent:
            self.agent.warm_up()
        self.listening.start()
        self.panel.listening(True)
        if not self.busy:
            self.set_state("listening")
            self.ready()

    def _take_in(self, words: bytes | str) -> None:
        """Something was said: a recording, or words that were understood already."""
        self.utterances.put((words, self.era))

    # ---------------------------------------------------------------- quick ears

    def better_hearing(self) -> None:
        """The setting "Better hearing" was switched, or the program starts with it: get the larger recognition if needed, and change over."""
        on = self.ears.better = self.settings.exact_hearing and ears.better_possible()
        if self.getting_better:
            self.better_changed = True  # looked at again when that is done
            return
        if on == self.ears.judges:
            return
        self.getting_better, self.better_changed = True, False
        new = on and not ears.installed(ears.BETTER)

        def finish() -> None:
            self.getting_better = False
            if new and not self.busy and not self.listening:
                self.ready()  # takes the percentage away
            if self.better_changed:
                self.better_hearing()

        def stopped() -> bool:
            return self.closing.is_set() or not self.ears.better

        def show(percent: int) -> None:
            if percent != self.shown_percent:
                self.shown_percent = percent
                self.ui_queue.put(lambda: None if self.busy or self.open_jobs or self.listening else self.panel.status(f"Getting better hearing: {percent}%" if percent < 100 else "Unpacking better hearing. This can take a minute."))

        def say(text: str, tag: str = "") -> None:
            self.ui_queue.put(functools.partial(self.write, text, tag))

        def work() -> None:
            try:
                while self.getting_brain and not stopped():  # the first start: what is needed comes first
                    self.closing.wait(1)
                if new:
                    say(f"Getting better hearing ({ears.MODELS[ears.BETTER][1] // 1_000_000} MB, only once), so that I mishear less. I go on listening as before meanwhile. You can switch it off in Settings, Voice.", "muted")
                    ears.download(ears.BETTER, show, stopped)
                if self.ears.ready:
                    self.ears.load()
                    if self.ears.better and not self.ears.judges:
                        say("Better hearing does not work on this PC. I go on listening as before.", "bad")
                        return
                if new:
                    say("Better hearing is ready.")
            except Closing:
                if not self.closing.is_set():  # switched off while it was being loaded
                    ears.remove(ears.BETTER)
            except Exception as error:  # noqa: BLE001 - no internet, full disk...: it goes on with what it has
                say(f"Better hearing could not be downloaded: {error}. I go on listening as before, and try again at the next start.", "bad")
            finally:
                self.ui_queue.put(finish)

        threading.Thread(target=work, name="sky-better", daemon=True).start()

    def _local_speech(self) -> bool:
        return not product.ONLINE_AI or self.settings.local_speech and self.settings.voice_language in ("", "en")

    def _prepare_ears(self) -> None:
        """Load the recogniser on this PC; the first time, get it."""
        if not self._local_speech() or self.ears.ready or self.getting_ears:
            return
        if not product.ONLINE_AI and not ears.usable():
            self._prepare_offline()
            self.write("The speech recognition is still being downloaded. Please type for a moment.", "muted")
            return
        self.getting_ears = True

        def work() -> None:
            try:
                if self.agent:
                    self.agent.app_index.apps()  # reading the Start menu can take a second
                if not ears.usable():
                    model = ears.best_model()
                    size = ears.MODELS[model][1] // 1_000_000
                    self.ui_queue.put(functools.partial(self.write, f"Getting the offline speech recognition ({size} MB, only once). You can go on talking.", "muted"))
                    ears.download(model)
                if self.ears.load():
                    return
                if self.ears.problem:
                    raise RuntimeError(self.ears.problem)
            except Exception as error:  # noqa: BLE001 - everything works without it, only slower
                self.ui_queue.put(functools.partial(self.write, f"No offline speech recognition: {error}", "muted"))
            finally:
                self.getting_ears = False

        threading.Thread(target=work, name="sky-ears", daemon=True).start()

    def _early(self, samples: array[int], quiet: float) -> float:
        """The speaker paused. Take the words at once if they are a complete command (returns 0),
        otherwise say how long a silence ends the sentence. Runs beside the microphone, see voice.Looks."""
        agent = self.agent
        if agent is None or not self._local_speech() or not self.ears.ready:
            return voice.END_SILENCE
        try:
            return App._take_early(self, samples, quiet, agent)
        except Exception as error:  # noqa: BLE001 - only a short cut: the whole sentence is still being recorded
            write_log("activity", {"result": "early_failed", "why": type(error).__name__})
            return voice.END_SILENCE

    def _take_early(self, samples: array[int], quiet: float, agent: Agent) -> float:
        offline = not product.ONLINE_AI
        if offline and not self.settings.wake_word and not self.pending:  # with a wake word, what others say is nobody's business
            self.hearsound.begin(self.settings, samples, quiet, agent.names_here())
        readings = self.ears.readings(samples, agent.names_here()) if offline else [self.ears.hear(samples)]
        text = readings[0] if readings else ""
        if text and not self.busy:
            self.ui_queue.put(functools.partial(self._new_words, text))  # show what was heard so far
        if offline and text and not self.pending and not self._special(readings):
            if self.ears.judges and len(samples) <= JUDGED_EARLY and self._still_quiet(only_ask=True):
                readings = App._weighed(self, samples, readings, agent)
            text = agent.heard(readings).text if len(readings) and not self.settings.wake_word else text
        words = text
        if text and not self.busy and text != readings[0]:
            self.ui_queue.put(functools.partial(self._new_words, text))
        if self.settings.wake_word and not self.pending:
            woken = _WAKE.match(text)
            words = text[woken.end() :] if woken else ""
        if words and not self.busy and not self.pending:
            agent.also_heard = tuple(readings) if offline else ()
            agent.begin_ahead(words)
        plain = _plain(words)
        if plain in STOP_WORDS and (self.busy or self.pending or self.open_jobs):
            self.ui_queue.put(functools.partial(self._stop_said, words))  # before everything that waits
            return 0.0
        if re.search(r"\b(?:type|write|older tabs?(?: in (?:the )?same browser)?)$", plain):
            return 1.7  # wait for dictated text or the rest of a tab title
        if re.search(r"\b(?:to|too|two|tool|2) (?:section|field|line|box)\b", plain) and not re.search(r"\b(?:at|dot)\b", plain):
            return 1.6  # the speaker may spell the address after the name
        if self.pending and self.pending.kind == "ask" and (plain in YES_WORDS | NO_WORDS or re.fullmatch(r"(?:number |the )?(?:\d|one|two|three|four|five|first|second|third|fourth|fifth)(?: one)?", plain)):
            return 0.5  # a whole answer
        if not plain or self.pending:
            return voice.END_SILENCE
        try:
            sure = "" if agent.doubts(words) or agent.about_text(words) else instant.certain(words, agent.knows)
        except Exception:  # noqa: BLE001 - only a short cut; the normal way follows
            return voice.END_SILENCE
        if _COUNTS.search(plain):
            return 1.5  # "click the first ...": the thing itself is still to come
        # "click Home": a whole name that is on the screen, and none there that goes on after it ("Next", "Next question").
        if sure == "now" or sure and (quiet >= 0.55 or agent.whole_name(words)):  # "open Spotify" may go on: "and play jazz"
            if not self._still_quiet():
                return voice.END_SILENCE  # the user speaks on: this was only the beginning
            self._take_in(text)
            return 0.0
        if plain.rsplit(" ", 1)[-1] in _UNFINISHED:
            return 1.6  # "open the ...": still thinking
        if sure:
            return 0.65
        # People stop to think in the middle of what is long or has free words, and nothing in the words tells it. A task of
        # minutes may wait half a second longer; to begin with half of it costs more.
        return 1.4 if jobs.is_job(words) or _LONG.match(plain) or workshop.makes(words) else 1.1 if _FREE_WORDS.match(plain) else voice.END_SILENCE

    def _still_quiet(self, only_ask: bool = False) -> bool:
        """Has the user said nothing more since the words that are being looked at? Without ``only_ask`` they are then carried out from here."""
        listening = self.listening
        return listening is None or (listening.quiet_now() if only_ask else listening.claim())

    def _weighed(self, samples: array[int], readings: list[str], agent: Agent) -> list[str]:
        """The readings, after the larger recogniser listened too if the quick ones do not agree on something clear."""
        if not readings or self.behind is True:  # more was said already: that must not wait
            return readings
        said = [_WAKE.sub("", r, count=1) for r in readings] if self.settings.wake_word else readings
        if agent.agreed(said, self.ears.alike) or not (judged := self.ears.judge(samples, agent.names_here())):
            return readings
        return [judged] if agent.clear(_WAKE.sub("", judged, count=1) if self.settings.wake_word else judged) else [judged, *(r for r in readings if r != judged)]

    def _with_the_sound(self, samples: array[int], readings: list[str], agent: Agent) -> list[str]:
        """And what the online AI heard in the sound itself, if it may. Nobody waits for it if all is clear already."""
        if not readings or not agent.for_the_quick_look(readings):
            return readings
        differ = len({_plain(r) for r in readings}) > 1
        if differ and self.settings.online_ears == hearsound.ASK and hearsound.possible(self.settings):
            self.unclear += 1
        return hearsound.with_it(readings, self.hearsound.hearing(samples, hearsound.WAITS if differ else 0.0))

    def _understood(self, wav: bytes, agent: Agent) -> str:
        """The words in a recording: from Whisper, or from this PC when Whisper is slow, busy or away."""
        settings = self.settings
        here = ""
        if self._local_speech() and self.ears.ready:
            here = self.ears.hear_all(array("h", wav[44:])) if product.ONLINE_AI else ""
        if not product.ONLINE_AI:
            if not self.ears.ready:
                raise RuntimeError(self.ears.problem or "the speech recognition is still being downloaded; please type for a moment")
            samples = array("h", wav[44:])
            readings = self.ears.readings(samples, agent.names_here())
            if self.ears.judges and not self._special(readings):
                readings = App._weighed(self, samples, readings, agent)
            if not settings.wake_word and not self.pending and not self._special(readings):
                readings = App._with_the_sound(self, samples, readings, agent)
            if settings.wake_word and readings:
                woken = [r for r in readings if _WAKE.match(r)]
                if woken and not self.pending:
                    meant = agent.heard([r[m.end() :] for r in woken if (m := _WAKE.match(r))])
                    return f"Sky, {meant.text}"
                return readings[0]
            if not readings:
                return ""  # only noise: an open question stays open
            plain = {_plain(r) for r in readings}
            self.doubtful = len(plain) > 1 and not (plain <= YES_WORDS or plain <= ALLOW_WORDS)
            if special := self._special(readings):
                return special
            if not self.pending and _only_a_sound(readings) and not any(instant.parse(r) or agent.sees(r) for r in readings):
                return ""
            agent.also_heard = tuple(readings)
            if self.pending:
                if self.pending.kind == "ask":
                    for words in readings:
                        command = instant.directed(words)
                        if command and command.action in ("draft_second", "focus_field"):
                            return words
                    if other := next((r for r in readings if instant.instead(r, agent._is_work)), ""):
                        return other  # not an answer, but something new, whichever recogniser heard it
                    if (near := agent.heard(readings)).score >= 0.9 and instant.instead(near.text) and all(c.action == "scroll" for c in instant.parse(near.text) or ()):
                        return near.text  # "crawl down"
                return readings[0]
            try:
                return agent.heard(readings).text
            except (OSError, RuntimeError, LookupError):
                return readings[0]  # the screen cannot be read just now; what was said still counts
        answers: queue.Queue[str | Exception] = queue.Queue()

        def ask() -> None:
            try:
                answers.put(agent.groq.transcribe(wav, language=settings.voice_language or None, vocabulary=agent.hints(), patient=not here))
            except Exception as error:  # noqa: BLE001 - handed over
                answers.put(error)

        threading.Thread(target=ask, name="sky-whisper", daemon=True).start()
        limit = None if not here else 2.0 if instant.parse(here) else 7.0
        try:
            answer = answers.get(timeout=limit)
        except queue.Empty:
            return here
        if isinstance(answer, Exception):
            if here:
                return here
            raise answer
        return answer

    def _special(self, readings: list[str]) -> str:
        """Words for the program itself ("stop", "yes"): never to be read as something else."""
        own = STOP_WORDS | PAUSE_WORDS | MIC_OFF_WORDS | CLEAR_WORDS | SLOWER | FASTER | (YES_WORDS | NO_WORDS | CONTINUE_WORDS if self.pending else set())
        for words in (STOP_WORDS | NO_WORDS, own):  # who says "no" is believed first
            if found := next((r for r in readings if _plain(r) in words & own), ""):
                return found
        return ""

    def _listening_text(self) -> str:
        return "Listening for “Sky, …”" if self.settings.wake_word else "Listening"

    def _partly(self, samples: array[int]) -> None:
        """Show the words while they are spoken. On a slow PC this is left out: the command comes first."""
        if self.busy or self.pending or not self.ears.ready or self.ears.seconds > 0.35 or self.showing.is_set():
            return
        self.showing.set()

        def work() -> None:
            try:
                if text := sense.once(self.ears.hear(samples)):
                    self.ui_queue.put(functools.partial(self._new_words, text))
                    if self.agent:
                        self.agent.prepare_for(text)
            finally:
                self.showing.clear()

        threading.Thread(target=work, name="sky-partly", daemon=True).start()

    def _new_words(self, text: str) -> None:
        """The user is saying something new: the answer to the last thing goes away."""
        if not self.busy and not self.pending:
            self.panel.hide_bubble()
            self.panel.status(text)

    def _look_ahead(self) -> None:
        """Read the screen while the user is still speaking, so that no time is lost afterwards."""
        if self.agent and not product.ONLINE_AI and not self.busy:
            threading.Thread(target=self.agent.look_quietly, name="sky-look", daemon=True).start()

    def _speaking(self, on: bool) -> None:
        if on:
            if self.speaker.speaking:  # interrupted: let the user speak
                self.speaker.silence()
            self._look_ahead()
            if self.agent:
                self.agent.hears_now()
                guard.safely("line", self.agent.line_ready)
        # While speaking, and then long enough to transcribe and understand it.
        self.hold_until = time.monotonic() + (60 if on else 8)
        if not self.busy:
            self.panel.status("Hearing you…" if on else "Understanding…")

    def _listening_ended(self, reason: str) -> None:
        self.listening = None
        self.panel.listening(False)
        if reason:
            self.write(reason, "bad" if reason.startswith("Microphone") else "muted")
        if not self.busy:
            self.set_state("idle")
            if not reason:
                self.ready()

    def _transcriber(self) -> None:
        """Turn utterances into text, one after the other, so their order is kept."""
        while True:
            wav, era = self.utterances.get()
            if isinstance(wav, str):  # understood on this PC already
                self.ui_queue.put(functools.partial(self._heard, wav, era))
                continue
            agent = self.agent
            if agent is None or era != self.era:
                continue
            self.behind = not self.utterances.empty()
            try:
                text = self._understood(wav, agent)
            except Exception as error:  # noqa: BLE001 - network, quota, ...
                self.ui_queue.put(functools.partial(self.write, f"Voice problem: {error}", "bad"))
                continue
            self.ui_queue.put(functools.partial(self._heard, text, era))

    def _heard(self, text: str, era: int) -> None:
        if era != self.era:
            return  # said before the stop
        last, at = self.heard_at
        if _COUNTS.search(_plain(last)) and time.monotonic() - at < 4 and _THING.fullmatch(_plain(text)):
            if not self.busy:
                self.ready()
            return  # "click the first ... contact": the end of what is done already
        if _TAIL.fullmatch(text) and time.monotonic() - at < 4 and not self.pending and instant.parse(last):
            if not self.busy:
                self.ready()
            return  # "go to Maple Leaf" is done already, and "in the WhatsApp" came after it
        self.heard_at = (text, time.monotonic())
        if text and self.settings.wake_word and not self.pending:
            woken = _WAKE.match(text)
            if not woken and _plain(text) not in STOP_WORDS | PAUSE_WORDS | MIC_OFF_WORDS:
                if not self.busy:
                    self.ready()
                return
            text = text[woken.end() :] if woken else text
        if text:
            self.submit(names.unspell(text), spoken=True)
        elif not self.busy:
            self.ready()

    # ------------------------------------------------------------ host methods

    def show_confirm(self, request: _Request) -> None:
        if self.pending:
            self.waiting.append(request)
            return
        self.pending = request
        self.set_state("confirm")
        if request.control is not None and request.control.stopped:  # it was stopped before the question came up
            self.pending = None
            request.done.set()
            self.set_state("working" if self.busy else "idle")
            return
        going_on = request.kind == "continue"
        sends = request.level == Level.COUNTDOWN and "closes the" not in request.text
        text = request.text[:1].upper() + request.text[1:]
        said = "" if going_on else "Is this right?" if sends else "This needs your OK"
        buttons = [("Continue" if going_on else "Allow", lambda: self._answer(True), True), ("Cancel", lambda: self._answer(False), False)]
        if sends and self.agent and self.agent.draft_shown and not going_on:
            buttons.insert(1, ("Edit", self._edit_draft, False))
        self.panel.say(text, said=said, buttons=buttons)
        self.panel.status("Waiting for you")
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", "muted")
        self.log.configure(state="disabled")
        if self.settings.speak_replies and request.kind == "confirm":
            self.speaker.say("Please confirm: " + request.text)
        if request.countdown > 0:
            deadline = time.monotonic() + request.countdown

            def tick() -> None:
                if self.pending is not request:
                    return
                left = max(deadline, self.hold_until) - time.monotonic()
                if left <= 0:
                    self._answer(True)
                    return
                self.panel.relabel(0, f"Allow ({left:.0f})")
                self.root.after(200, tick)

            tick()
        else:
            # Explicit approvals expire so the agent never waits forever.
            self.root.after(120_000, lambda: self._answer(False) if self.pending is request else None)

    def _edit_draft(self) -> None:
        """Change the words before they are sent: they stand in the entry, ready to be corrected."""
        words = self.agent.draft_shown if self.agent else ""
        self.entry.delete(0, "end")
        self.entry.insert(0, "change it to " + " ".join(words.split()))
        self.hold_until = time.monotonic() + 120  # nothing is sent by itself meanwhile
        self.panel.focus()

    def _answer(self, value: Any) -> None:
        request = self.pending
        if request is None:
            return
        self.pending = None
        self.panel.hide_bubble()
        request.answer = value
        request.done.set()
        self.user_at = 0.0  # the hand on the mouse was for this answer
        self.set_state("working" if self.busy else "idle")
        if self.waiting:
            following = self.waiting.pop(0)
            (self.show_question if following.kind == "ask" else self.show_confirm)(following)

    def show_question(self, request: _Request) -> None:
        if self.pending:
            self.waiting.append(request)
            return
        if request.control is not None and request.control.stopped:
            request.done.set()
            return
        self.write(request.text)
        self.pending = request
        self.set_state("confirm")
        options = re.findall(r"^(\d)\. (.+)$", request.text, re.MULTILINE)
        long = len(options) > 4  # then only the numbers fit beside each other
        buttons = [(n if long else f"{n}. {what[:22]}", functools.partial(self._answer, n), False) for n, what in options] if len(options) > 1 else []
        self.panel.say(request.text, said="", seconds=0, buttons=buttons)
        if self.settings.speak_replies:
            self.speaker.say(request.text)
        self.panel.status("Say or type your answer")
        self.root.after(120_000, lambda: self._answer(None) if self.pending is request else None)
        if not self.listening:
            self.panel.focus()

    def show_point(self, x: int, y: int, note: str) -> None:
        """The agent is about to work at this point."""
        self.panel.make_way(x, y)
        self.panel.click()
        if note:
            self.panel.status(note)

    # ---------------------------------------------------- drawing on the screen

    def draw(self, shapes: list[drawing.Shape], seconds: float) -> None:
        """Draw over the screen; clicks go through. Cleared after a while, or when the window changes."""
        self.clear_drawings()
        area = winapi.monitor_rect_for_window(self.last_target or winapi.foreground_window())
        mark = drawing.COLORS.get(self.settings.mark_color, drawing.COLORS["violet"])
        canvas = self.sheet_canvas
        self.sheet.geometry(f"{area.width}x{area.height}+{area.left}+{area.top}")
        label_font = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        pad, thick = self.px(6), self.px(3)
        taken = self.panel.area()

        def local(r: winapi.Rect, grow: int = 0) -> tuple[int, int, int, int]:
            return r.left - area.left - grow, r.top - area.top - grow, r.right - area.left + grow, r.bottom - area.top + grow

        for shape in shapes:
            number, text = shape.text.split("\n", 1) if shape.kind == "number" else ("", shape.text)
            anchor = shape.rect
            box = local(shape.rect, self.px(3))
            if shape.kind in ("box", "number"):
                canvas.create_rectangle(*box, outline=mark, width=thick)
            elif shape.kind == "circle":
                canvas.create_oval(*local(shape.rect, self.px(9)), outline=mark, width=thick)
            elif shape.kind == "underline":
                canvas.create_line(box[0], box[3], box[2], box[3], fill=mark, width=thick)
            elif shape.kind == "arrow":
                x1, y1, x2, y2 = drawing.arrow(shape.rect, area, self.px(90))
                canvas.create_line(
                    x1 - area.left, y1 - area.top, x2 - area.left, y2 - area.top, fill=mark, width=self.px(4),
                    arrow="last", arrowshape=(self.px(16), self.px(18), self.px(7)),
                )  # fmt: skip
                anchor = winapi.Rect(x1 - 4, y1 - 4, x1 + 4, y1 + 4)
                taken.append(shape.rect)
            if number:
                r = self.px(12)
                canvas.create_oval(box[0] - r, box[1] - r, box[0] + r, box[1] + r, fill=mark, outline=MARK_BG, width=2)
                canvas.create_text(box[0], box[1], text=number, fill=MARK_BG, font=label_font)
            if text:
                width = label_font.measure(text) + 2 * pad
                height = label_font.metrics("linespace") + pad
                others = [s.rect for s in shapes if s.rect != shape.rect and s.rect.width < area.width // 2]
                spot = drawing.place(width, height, anchor, area, taken + others, self.px(12))
                taken.append(spot)
                x, y, right, bottom = local(spot)
                canvas.create_rectangle(x, y, right, bottom, fill=MARK_BG, outline=mark, width=1)
                canvas.create_text((x + right) // 2, (y + bottom) // 2, text=text, fill="#ffffff", font=label_font)
        self.sheet.deiconify()
        self.sheet.attributes("-topmost", True)
        self.root.lift()
        self.drawn_on = self._where()
        number_now = self.drawing_number
        self.root.after(round(seconds * 1000), lambda: self.clear_drawings() if self.drawing_number == number_now else None)

    def clear_drawings(self) -> None:
        self.drawing_number += 1
        self.drawn_on = None
        self.sheet_canvas.delete("all")
        self.sheet.withdraw()

    def _where(self) -> tuple[int, str]:
        title = winapi.window_text(self.last_target) if self.last_target else ""
        return self.last_target, re.sub(r"^\W*(?:\(\d+\))?\W*", "", title)  # "(3) Inbox", "*notes"

    # --------------------------------------------------- hooks (other threads)

    def _user_mouse(self, x: int, y: int) -> None:
        """The user's hand on the mouse. A nudge does not count, a real movement does."""
        control = self.on_screen()
        if not control or not self._hands_on():
            return
        now = time.monotonic()
        if control.by_user:
            self.user_at = now
            return
        at = winapi.cursor_pos()  # where the pointer was before this movement
        self.drift = (0 if now - self.drift_at > 0.35 else self.drift) + abs(x - at[0]) + abs(y - at[1])
        self.drift_at = now
        if self.drift > 35:
            self._take_over(False)

    def _user_click(self) -> None:
        self._take_over(False)

    def _user_scroll(self) -> None:
        if self.drawn_on:  # the marks would now be in the wrong place
            self.ui_queue.put(self.clear_drawings)
        self._take_over(False)

    def _user_key(self) -> None:
        self._take_over(True)

    def _take_over(self, keys: bool) -> None:
        """The user works: step aside at once and without a word; ``_give_back`` goes on later."""
        control = self.on_screen()
        if not control or self.agent and self.agent.teaching or not self._hands_on() or not self.settings.pause_when_user_moves_mouse or self.pending:
            return
        self.user_at, self.user_keys = time.monotonic(), keys
        self.drift = 0
        if not control.paused:
            control.pause(by_user=True)
            self.ui_queue.put(self._stepped_aside)

    def _stepped_aside(self) -> None:
        self.set_state("paused")
        self.clear_drawings()
        self.panel.status("You have the mouse")

    def _give_back(self) -> None:
        """Go on by itself as soon as the user has let go of the mouse and keyboard."""
        control = next((c for c in (self.on_screen(), self.control) if c and c.by_user), None)
        if not control:
            return
        quiet = self.settings.resume_seconds + (1.5 if self.user_keys else 0.0)
        if time.monotonic() - self.user_at < quiet or inputs.user_holds_something():
            return
        control.resume()
        self.set_state("working")
        self.panel.status("Going on…")

    def _paused(self) -> None:
        """The user said "pause": wait until they say "continue"."""
        self.set_state("paused")
        request = _Request("continue", "Paused. Shall I go on?", Level.ALLOW)

        def resume_when_answered() -> None:
            request.done.wait()
            control = self.control
            if control is None:
                return
            if request.answer:
                self.ui_queue.put(lambda: self.set_state("working"))
                control.resume()
            else:
                control.stop()

        threading.Thread(target=resume_when_answered, daemon=True).start()
        self.show_confirm(request)

    # ------------------------------------------------------------------ helpers

    def owns(self, hwnd: int) -> bool:
        return bool(hwnd) and winapi.window_pid(hwnd) == winapi.own_process_id()

    def _track_foreground(self) -> None:
        try:
            self._see_foreground()
        except Exception as error:  # noqa: BLE001 - looked at again in a moment
            guard.fault("foreground", error)
        finally:
            self.root.after(250, self._track_foreground)

    def _see_foreground(self) -> None:
        hwnd = winapi.root_window(winapi.foreground_window())
        if hwnd and not self.owns(hwnd) and not winapi.recording_toolbar(hwnd) and (winapi.is_app_window(hwnd) or winapi.is_desktop(hwnd)):
            self.last_target = hwnd
        if self.drawn_on and self.drawn_on != self._where():
            self.clear_drawings()  # they belong to another window or page

    def _pump(self) -> None:
        """What the other threads want to show. One fault in it must not make the window stand still."""
        self.turns += 1
        try:
            while True:
                try:
                    job = self.ui_queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    job()
                except tk.TclError:
                    pass
                except Exception as error:  # noqa: BLE001
                    guard.fault("window", error)
            self._give_back()
        except Exception as error:  # noqa: BLE001
            guard.fault("window", error)
        finally:
            if not self.closing.is_set():
                self.root.after(40, self._pump)

    # ------------------------------------------------------------ staying alive

    def _remind(self) -> None:
        """Every second: what is due, and every few seconds what is awaited."""
        turn = 0
        while not self.closing.wait(1):
            agent, turn = self.agent, turn + 1
            if agent is None:
                continue
            for item, missed in guard.safely("later", agent.later.due) or ():
                if item.do == "say":
                    self.ui_queue.put(functools.partial(self._ring, f"Reminder: {item.text}" + (f" (it was due {later.time_of(item.at)[:1].lower()}{later.time_of(item.at)[1:]}, but I was not running)" if missed else "")))
                elif missed:
                    self.ui_queue.put(functools.partial(self._ring, f"I was not running {later.time_of(item.at)[:1].lower()}{later.time_of(item.at)[1:]}, so I did not do this: {item.text}. Say it now if you still want it."))
                else:
                    self.ui_queue.put(functools.partial(self._ring, f"It is time: {item.text}"))
                    self.add_job(Job(item.text, era=self.era))
            for item in agent.later.watches() if turn % 4 == 0 else ():
                told = guard.safely("later", functools.partial(agent.watcher.ready, item)) or ""
                if not told and time.time() - item.made > later.WATCHES:
                    told = f"I have waited a day and it has not happened: {item.text}. I stop looking."
                    item.then = ""
                if told:
                    agent.later.over(item)
                    self.ui_queue.put(functools.partial(self._ring, told))
                    if item.then:
                        if window := int(item.watch.get("window") or 0):
                            winapi.focus_window(window, timeout=1.5)
                        self.add_job(Job(item.then, era=self.era))

    def _ring(self, text: str) -> None:
        """Something the user waits for: seen, and heard."""
        self.panel.fold(False)
        self.write(text)
        winapi.user32.MessageBeep(0x40)
        if self.settings.speak_replies:
            self.speaker.say(text)

    def _look_after(self) -> None:
        """Every few seconds: are the window and the keyboard shortcuts still there?"""
        last, still = -1, 0
        while not self.closing.wait(5):
            guard.safely("hooks", self.hooks.check)
            still = still + 1 if self.turns == last else 0
            last = self.turns
            if still * 5 >= FROZEN:
                still = 0
                if self.guarded:
                    guard.start_again("the window stood still")
                guard.note("the window stands still")

    def _really_stopped(self, control: Control) -> None:
        """The user said stop, but another program may hold the task in a call that never returns."""
        if self.busy and self.control is control and self.guarded:
            guard.start_again("a task did not stop")

    def show_memory(self) -> None:
        if self.agent:
            self.write(self.agent.show_memory(), "muted")

    def show_up(self) -> None:
        """The user started the program again although it runs: here it is."""
        self.panel.fold(False)
        self.panel.say("I am here already. Press Ctrl+Space and talk, or click here and type.", seconds=6)

    def open_settings(self) -> None:
        if self.dialog and self.dialog.window.winfo_exists():
            self.dialog.window.lift()
        elif product.SERVER and not (self.settings.accepted_terms and self.settings.activation_key):
            self.dialog = WelcomeDialog(self)
        else:
            self.dialog = SettingsDialog(self)

    def quit(self) -> None:
        self.closing.set()
        if self.listening:
            self.listening.stop()
        self.stop()
        self.hush.back()
        if self.agent:
            self.agent.brain.stop()
        self.hooks.stop()
        if updates.possible() and not self.updating and self.settings.updates == "auto" and not updates.shutting_down():
            waits = guard.safely("updates", updates.waiting)
            if waits and not updates.tired(waits):
                self._install(again=False)
        self.root.destroy()

    def run(self) -> None:
        if self.again and self.agent and self.agent.unfinished.fell():
            pass  # _take_up tells it, and goes on
        elif self.again:
            self.panel.say("Something went wrong inside me, so I started again. If you were in the middle of something, please say it once more.", bad=True)
        elif self.agent:
            self.panel.say("Hi! What shall I do?", said="Press Ctrl+Space and talk, or click here and type." + (f"\nMy version: {when}" if (when := product.made()) else ""), seconds=9)
        if updates.possible() and (told := guard.safely("updates", updates.news)):
            self.write(told, "" if told.startswith("✓") else "bad")
        self.root.mainloop()


class _Host:
    """The agent's view of the UI. Called from the agent thread."""

    def __init__(self, app: App) -> None:
        self.app = app

    def control(self) -> Control | None:
        return self.app.control

    def update(self) -> None:
        """"Update yourself"."""
        self.app.ui_queue.put(self.app.look_for_update)

    def running(self) -> str:
        """For "what are you doing"."""
        main, beside = self.app.running, self.app.together.told()
        return "; and beside it ".join(p for p in (f"“{main[:70]}”" if main else "", beside) if p) or "nothing right now"

    def status(self, text: str, state: str = "working") -> None:
        def update() -> None:
            if self.app.state in ("confirm", "paused") or not self.app.busy:
                return
            self.app.panel.status(text)
            if state != "confirm":
                self.app.set_state(state)

        self.app.ui_queue.put(update)

    def say(self, text: str) -> None:
        if not text.strip():
            return
        self.app.ui_queue.put(lambda: self.app.write(text))
        if self.app.settings.speak_replies:
            self.app.speaker.say(text)

    def answering(self, text: str) -> None:
        """The answer as far as it is written: it is shown at once and grows."""
        def update() -> None:
            if self.app.busy and not self.app.pending:
                self.app.panel.say(text, seconds=0)

        self.app.ui_queue.put(update)

    def confirm(self, description: str, level: Level, countdown: int) -> bool:
        request = _Request("confirm", description, level, countdown)
        request.control = self.control()
        self._ask_there(self.app.show_confirm, request)
        return bool(request.answer)

    def _ask_there(self, show: Callable[[_Request], None], request: _Request) -> None:
        """Wait for the answer. If the question cannot be shown, that is a "no", not a wait without an end."""

        def present() -> None:
            try:
                show(request)
            except Exception:
                request.done.set()
                raise

        self.app.ui_queue.put(present)
        while not request.done.wait(1):
            if self.app.closing.is_set():
                return

    def ask(self, question: str) -> str | None:
        request = _Request("ask", question)
        request.control = self.control()
        self._ask_there(self.app.show_question, request)
        return request.answer if isinstance(request.answer, str) else None

    def point(self, x: int, y: int, note: str = "") -> None:
        self.app.ui_queue.put(lambda: self.app.show_point(x, y, note))
        time.sleep(0.06)

    def draw(self, shapes: list[drawing.Shape], seconds: float) -> None:
        self.app.ui_queue.put(lambda: self.app.draw(shapes, seconds))

    def clear_drawings(self) -> None:
        self.app.ui_queue.put(self.app.clear_drawings)

    def own_window(self, hwnd: int) -> bool:
        return self.app.owns(hwnd)

    def target_window(self) -> int:
        return self.app.last_target

    def start_research(self, topic: str, depth: str) -> None:
        self.app.start_research(topic, depth)


class _SideHost(_Host):
    """For work beside the task on the screen: it never covers what that one says."""

    def __init__(self, app: App, side: Side) -> None:
        super().__init__(app)
        self.side = side

    def control(self) -> Control | None:
        return self.side.control

    def status(self, text: str, state: str = "working") -> None:
        self.side.doing = text

        def update() -> None:
            if not self.app.busy and self.app.state not in ("confirm", "paused"):
                self.app.panel.status(text)

        self.app.ui_queue.put(update)

    def answering(self, text: str) -> None:
        pass

    def clear_drawings(self) -> None:
        pass

    def target_window(self) -> int:
        """Work that needs no screen looks at none."""
        return 0 if self.side.kind == "desk" else self.side.window or self.app.last_target
