"""The AI that decides the next step of a longer task: a capable model on this PC (Ollama), or, only when the user
switched that on, an online service. It answers in a fixed form and never acts by itself; see tasker.py.

The small AI that comes with the program is not used for this. Measured on 2026-12-22 with 24 made-up screens it
picked the right control 15 times, which is not enough for a task of ten steps.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import queue
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from . import answers, groq, providers, relay
from .config import Settings
from .groq import ChatReply, GroqError

CHOICES = ("laptop", "online", "off")  # Settings: which AI does longer tasks
HOST, PORT = "127.0.0.1", 11434
CONTEXT = 8192
KEEP = "30m"  # how long the model stays in memory after a task
_last_warm = [-1e9]  # when the model was last loaded ahead
ONLINE = "nvidia"  # the online service for tasks, unless the user chose another one
SERVICES = ("claude", "openai", "grok", "nvidia", "gemini", "openrouter", "zai", "own")  # own: an address the user typed in
_no_form: set[str] = set()  # models that do not take the form of the answer as a rule; they get it in words only
_says_no: dict[str, int] = {}  # how many of the extras a model refused, so that each is offered only once
_FAMILIES = re.compile(r"^(?:qwen3\.5|qwen3\.8|qwen3-vl|gemma4|ministral|gpt-oss)", re.IGNORECASE)
_SMALLEST = 2_400_000_000  # bytes on disk: smaller models choose the wrong step too often
# Seconds until a service that has too much to do is asked again, a minute in all. NVIDIA's free one said no to two of three questions by
# chance, however long the pause was: many short ones bring the answer sooner than a few long ones. A pause that the service names goes first.
_works: set[str] = set()  # addresses where the key was accepted: a later "no" is about one model
_refused: dict[str, tuple[str, float]] = {}  # addresses that did not accept the key: which key, and when
ONCE_MORE = 120.0  # seconds until a refused key is tried again: it may have been allowed meanwhile
AGAIN = (1.0, 1.0, 2.0, 2.0, *(3.0,) * 18)
HEDGE = 6.0  # seconds after which a second model of a free key is asked too; answers mostly take half a second to 3
QUICKEST, SLOWEST = 45.0, 150.0  # seconds for an online answer, without and with thinking first
THOUGHTS = 6000  # words the online AI may think before a hard answer
BUDGET = 1200  # words Nemotron may think before a hard answer
_NO_MONEY = re.compile(r"insufficient_quota|credit balance|billing_error|billing_not_active|used all available credits|spending limit", re.IGNORECASE)
_NOT_FOR_WORDS = re.compile(r"image|imagine|audio|realtime|video|voice|embed|transcri|tts|moderation|search|instruct|build|codex", re.IGNORECASE)
_found: tuple[float, list[str]] = (-1e9, [])


class KeyRefused(GroqError):
    """The service does not accept the key. No other question will do better, so nobody waits for one."""


on_refused: list[Callable[[str], object]] = []  # told once for each key, in words for the user


def refused(settings: Settings) -> bool:
    """Is it known that the service does not take the key of the online AI? Then everything goes on as if there was no online AI."""
    mind = choose(settings) if settings.task_ai == "online" else None
    return mind is not None and mind.is_refused()


def on_this_pc(fresh: bool = False) -> list[str]:
    """The models in Ollama that are good enough, the best guess first. Empty when Ollama is not running."""
    global _found
    if not fresh and time.monotonic() - _found[0] < 60:
        return _found[1]
    names: list[str] = []
    line = http.client.HTTPConnection(HOST, PORT, timeout=0.6)
    try:
        line.request("GET", "/api/tags")
        listed = json.loads(line.getresponse().read()).get("models") or []
        good = [m for m in listed if "tools" in (m.get("capabilities") or ["tools"]) and int(m.get("size") or 0) >= _SMALLEST and _FAMILIES.match(str(m.get("name")))]
        good.sort(key=lambda m: (not str(m["name"]).lower().startswith("qwen"), abs(int(m["size"]) - 6_000_000_000)))
        names = [str(m["name"]) for m in good]
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        line.close()
    _found = (time.monotonic(), names)
    return names


def on_the_card(model: str) -> float | None:
    """How much of the loaded model lies in the memory of the graphics card, 0 to 1. If it is not all of it, every answer takes several times as long."""
    line = http.client.HTTPConnection(HOST, PORT, timeout=0.6)
    try:
        line.request("GET", "/api/ps")
        for m in json.loads(line.getresponse().read()).get("models") or []:
            if m.get("name") == model and int(m.get("size") or 0) > 0:
                return min(1.0, int(m.get("size_vram") or 0) / int(m["size"]))
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        line.close()
    return None


def _speed(mind: TaskBrain) -> str:
    part = None if mind.online else on_the_card(mind.model)
    if part is None or part > 0.85:  # the word tables, up to a tenth, may stay outside even if everything else fits
        return ""
    if part < 0.02:
        return ". It runs on the processor, not on a graphics card, so each step takes long"
    return f". Only {part:.0%} of it fits on the graphics card, which makes it slow: close games, browsers with many tabs and other AI programs, or choose a smaller model"


def shape(form: Mapping[str, Any]) -> str:
    """The wanted answer in words: Ollama holds the AI to the form, but does not show it what the parts mean."""
    parts = form["properties"].items()
    fields = ", ".join(f'"{name}": ' + (f"[{part['example']}]" if "example" in part else "|".join(part["enum"]) if "enum" in part else {"integer": "0", "boolean": "true or false", "array": '["…"]'}.get(part["type"], '"…"')) for name, part in parts)
    meaning = "\n".join(f"{name}: {part['description']}" for name, part in parts if "description" in part)
    return "Answer only with one JSON object: {" + fields + "}\n" + meaning


def _bare(form: Mapping[str, Any]) -> dict[str, Any]:
    """The form as Ollama knows it, without what is only for shape()."""
    return {**{k: v for k, v in form.items() if k != "_told"}, "properties": {n: {k: v for k, v in p.items() if k != "example"} for n, p in form["properties"].items()}}


class Fell(GroqError):
    """The model on this laptop broke off in the middle, for example because the memory was full."""


class _Asks:
    """What is known about one model while one question is asked."""

    def __init__(self, refused: int, formless: bool, deep: bool) -> None:
        self.refused, self.formless, self.deep = refused, formless, deep
        self.busy = self.failed = self.late = 0

    def spent(self, others: bool) -> bool:
        """Without patience: was it asked often enough?"""
        return self.busy > (2 if others else len(AGAIN)) or self.failed > 2 or self.late > (0 if others else 1)


class TaskBrain:
    """One AI for tasks. ``title`` is what the user reads, ``online`` whether the screen's text leaves this PC."""

    hedge: float | None = None  # for a question whose answer somebody waits for, a second model is asked sooner
    only: tuple[str, ...] = ()  # on "Automatic" nobody else is asked, for a kind of question that the small models answer wrongly
    crowded = False  # the service refused, because too much was asked in this minute
    prefers: tuple[str, ...] = ()  # on "Automatic" this model of the key is asked first, for a kind of question that it answers best

    def __init__(self, model: str, online: bool, key: str = "", service: str = ONLINE, address: str = "", exact: bool = False) -> None:
        self.model, self.online, self._key, self._service = model, online, key, service
        self.service = service if online else "laptop"
        self.exact = exact  # the user chose this very model: no other one, which may cost more, takes its place
        self._base = address or providers.PROVIDERS[service].base
        self._at = place(service, address)
        self._nearby = self._at in ("localhost", "127.0.0.1")  # a server on this very PC, maybe without a graphics card: it needs its time
        self.title = f"{model.split('/')[-1]} at {self._at} (online)" if online else f"{model} on this laptop"

    @property
    def where(self) -> str:
        """Who gets what is asked, for the user."""
        return self._at if self.online else "this laptop"

    @property
    def checks_better_by_thinking(self) -> bool:
        """Should the last look at a finished task be thought about first? Measured with practice/check_checks.py: Nemotron tells right
        from false endings as well without it, in 2 seconds instead of 17. The other services are not measured, so they think."""
        return self.service != "nvidia"

    # ------------------------------------------------------------------ asking

    def decide(self, messages: Sequence[Mapping[str, Any]], form: Mapping[str, Any], stop: Callable[[], bool], most: int = 260, deep: bool = False) -> dict[str, Any]:
        """The answer in the wanted form. If it cannot be used, the AI is told exactly why and answers again: online twice, as that
        is quick, on the laptop once. ``deep``: think first, for hard questions (only online; on a laptop that would take minutes)."""
        # Ollama 0.17.6 to about 0.31.1 ignored "format" for Qwen without thinking (ollama issue 14645): say it in words too.
        asked = [{**messages[0], "content": f"{messages[0]['content']}\n\n{shape(form.get("_told", form))}"}, *messages[1:]]
        told, fault = asked, ""
        for left in range(2 if self.online else 1, -1, -1):
            self._cut = False
            try:
                text = self._online(told, stop, most, deep, form) if self.online else self._laptop(told, form, stop, most)
            except Fell:
                if not left or stop():
                    raise
                continue  # Ollama loads the model again by itself; a task of many steps must not end because of it
            if stop():
                raise GroqError("Cancelled")
            if (answer := answers.read(text, form)) is not None:
                return answer
            if self._cut:  # half an answer is dropped as a whole: nothing in it was finished
                most, fault = most * 2, f"it was longer than the space for it and was cut off after {len(text.split())} words"
                again = f"Your last answer was not used: {fault}. Answer again, much shorter: only the JSON object, and every text in it as short as it can be."
            else:
                fault = answers.faults(text, form)
                again = f"Your last answer was not used: {fault}. Nothing was done. Answer again with the whole JSON object, mended, and nothing before or after it."
            if self.online and not self.exact and self.last and not self._cut:  # another model does better, perhaps
                relay.trouble(f"{self._base} {self.last}", relay.POOR)
            said = [{"role": "assistant", "content": text.strip()[:1500]}] if text.strip() and not self._cut else []
            told = [*asked, *said, {"role": "user", "content": again}]
        raise GroqError(f"The task AI gave no usable answer: {fault}." if fault else "The task AI gave no usable answer.")

    def answer(self, messages: Sequence[Mapping[str, Any]], stop: Callable[[], bool], most: int = 400) -> str:
        """Plain words instead of a form: the quick look (live.py) reads them line by line."""
        self._cut = False
        text = self._online(messages, stop, most, False) if self.online else self._laptop(messages, None, stop, most)
        return text.rsplit("</think>", 1)[-1].strip()

    def is_refused(self) -> bool:
        if not self.online:
            return False
        key, when = _refused.get(self._base, ("", 0.0))
        return bool(key) and key == self._key and time.monotonic() - when < ONCE_MORE

    def _no_key(self) -> KeyRefused:
        page = provider.key_page if (provider := providers.PROVIDERS.get(self._service)) else ""
        return KeyRefused(f"{self._at} does not accept your API key, so the online AI cannot work now. Please make a new key" + (f" at {urllib.parse.urlsplit(page).hostname}" if page else "") + " and enter it: ⋯ → Choose the AI.")

    _cut = False  # was the last answer cut off, because it was too long?

    def line_ready(self) -> None:
        """Online: the secure connection is made while the user speaks, so that the first question does not wait for it. Nothing is sent."""
        if self.online:
            groq._OPENER.warm(self._base)

    def warm_up(self, instructions: str, form: Mapping[str, Any]) -> None:
        """Load the model while the user is still speaking; the first time it takes long. The instructions that every
        step begins with are read already."""
        if self.online:
            return self.line_ready()
        if time.monotonic() - _last_warm[0] < 120:
            return
        _last_warm[0] = time.monotonic()

        def work() -> None:
            try:
                self._laptop([{"role": "system", "content": f"{instructions}\n\n{shape(form)}"}, {"role": "user", "content": "ok"}], None, lambda: False, 1)
            except GroqError:
                pass

        threading.Thread(target=work, name="sky-task-warm", daemon=True).start()

    told_busy: Callable[[str], object] | None = None  # told when the service lets us wait, so that nobody thinks that Sky hangs
    progress: Callable[[int], None] | None = None  # told how many words are written, for long texts

    def _laptop(self, messages: Sequence[Mapping[str, Any]], form: Mapping[str, Any] | None, stop: Callable[[], bool], most: int) -> str:
        body: dict[str, Any] = {
            "model": self.model, "messages": [_for_ollama(m) for m in messages], "stream": True, "think": False, "keep_alive": KEEP,
            "options": {"temperature": 0, "num_predict": most, "num_ctx": CONTEXT},
        }  # fmt: skip
        if form:
            body["format"] = _bare(form)
        line = http.client.HTTPConnection(HOST, PORT, timeout=300)
        done = threading.Event()
        words: list[str] = []
        try:
            line.connect()

            def watch() -> None:
                while not done.wait(0.1):
                    if stop() and line.sock:
                        line.sock.shutdown(socket.SHUT_RDWR)
                        return

            threading.Thread(target=watch, name="sky-task-watch", daemon=True).start()
            line.request("POST", "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
            reply = line.getresponse()
            if reply.status != 200:
                raise GroqError(f"The task AI refused the work: {reply.read(300).decode(errors='replace')}")
            while raw := reply.readline():
                piece = json.loads(raw)
                if piece.get("error"):
                    raise Fell(f"The task AI stopped: {str(piece['error'])[:200]}. Is the memory full? Close some programs.")
                words.append(str((piece.get("message") or {}).get("content") or ""))
                self._cut = self._cut or piece.get("done_reason") == "length"
                if self.progress and len(words) % 25 == 0:
                    self.progress(len("".join(words).split()))
        except (OSError, ValueError, http.client.HTTPException) as error:
            if stop():
                raise GroqError("Cancelled") from None
            raise GroqError("The task AI on this laptop does not answer. Is Ollama running?") from error
        finally:
            done.set()
            line.close()
        return "".join(words)

    patience = 0.0  # seconds to wait for a service that is full or not reached, before the work ends; tasks have much (tasker.PATIENCE)
    lost = 0.0  # seconds that were waited for such a service: they do not count as time of the task
    last = ""  # the model that gave the last answer
    _told_at = -1e9

    def _online(self, messages: Sequence[Mapping[str, Any]], stop: Callable[[], bool], most: int, deep: bool, form: Mapping[str, Any] | None = None) -> str:
        """The first model of the service that can answer now. One that is full, slow or gone is replaced for this question by the next
        one, which gets the same question with the whole state of the work in it. If none of them can, it waits as long as ``patience`` says."""
        if self.is_refused():
            raise self._no_key()
        provider = providers.PROVIDERS.get(self._service)
        shows = any(m.get("picture") for m in messages)  # then only a model that can see is of use
        others = provider.models if provider and not self.exact else ()
        blind = shows and provider is not None and not self.exact and self.model not in provider.seeing
        wished = self.prefers or (provider.solves if deep and provider else ())  # the ones that think best are also the quickest at it
        first = tuple(m for m in wished if m in (provider.seeing if shows else others)) if provider and not self.exact else ()
        models = list(dict.fromkeys((*first, *(() if blind else (self.model,)), *((provider.seeing if shows else others) if provider and not self.exact else ())))) or [self.model]
        if self.only and provider and not self.exact:
            models = [m for m in models if m in self.only] or models
        most_a_minute = provider.a_minute if provider else 0
        free = bool(most_a_minute)  # a free key: another model costs nothing, so it is asked sooner
        depth = " deep" if deep else ""  # what a model does not take when it shall think says nothing about its quick answers
        asks = {m: _Asks(_says_no.get(f"{self._base} {m}{depth}", 0), f"{self._base} {m}" in _no_form, deep) for m in models}
        gone: set[str] = set()  # this service does not know them (any more), or they do not take this question
        flying: dict[str, float] = {}  # the models that are asked right now, and since when
        landed: queue.Queue[tuple[str, bool, tuple[int, Any, float]]] = queue.Queue()
        over = threading.Event()
        began, why, line_down, looked = time.monotonic(), "no answer", 0, False

        def ask(model: str) -> None:
            mine = asks[model]
            relay.asks(f"{self._base} {model}")
            held = None if mine.formless else form  # held to the form by the service itself
            body = self._body(model, messages, mine.refused, mine.deep, most, held)
            patience = (SLOWEST if mine.deep else QUICKEST) * (8 if self._nearby else 1)
            flying[model] = time.monotonic()

            def fly() -> None:
                try:
                    got = self._post(body, lambda: over.is_set() or stop(), patience)
                except GroqError:
                    got = (0, "Cancelled", 0.0)
                except Exception as error:  # noqa: BLE001 - whatever it is, somebody waits for this answer
                    got = (0, type(error).__name__, 0.0)
                landed.put((model, bool(held), got))

            threading.Thread(target=fly, name="sky-task-ask", daemon=True).start()

        try:
            while True:
                if stop():
                    if not deep:
                        self._were_slow(flying)
                    raise GroqError("Cancelled")
                patient = time.monotonic() - began < self.patience
                left = [m for m in models if m not in gone and m not in flying and (patient or not asks[m].spent(len(models) > 1))]
                ready = [m for m in left if relay.ready(f"{self._base} {m}", most_a_minute)]
                if not deep:  # one that was slow a moment ago is not asked first
                    ready.sort(key=lambda m: relay.slow(f"{self._base} {m}"))
                if not flying:
                    if not left:
                        if gone >= set(models) and others and not looked:  # the names in this program are too old: what is there now?
                            looked = True
                            new = [m for m in self.offered(stop) if m not in gone and m[:4] == others[0][:4]][:2]
                            models += new
                            asks.update({m: _Asks(0, False, deep) for m in new})
                            if new:
                                continue
                        break
                    if not ready and most_a_minute and len(models) > 1:  # all had their share of this minute: a try costs half a second, a wait maybe twenty
                        ready = [m for m in left if not relay.resting(f"{self._base} {m}")][:1]
                    if not ready:
                        self._wait(min(relay.rest(f"{self._base} {m}", most_a_minute) for m in left), stop, began, len(models) > 1)
                        continue
                    ask(ready[0])
                elif free and len(flying) < (3 if self.hedge else 2) and ready and len(models) > 1 and time.monotonic() - max(flying.values()) > (self.hedge or HEDGE) * (3 if deep else 1):
                    ask(ready[0])  # the first one lets us wait: whoever answers first is taken
                try:
                    model, held, (status, reply, pause) = landed.get(timeout=0.05)
                except queue.Empty:
                    continue
                took = time.monotonic() - flying.pop(model)
                mine, known = asks[model], f"{self._base} {model}"
                if status == 200:
                    line_down = 0
                    _says_no[known + depth] = mine.refused
                    if isinstance(reply, dict) and reply.get("stop_reason") == "refusal":
                        raise GroqError(f"{self._at} declined to help with this.")
                    text, cut = _words_of(reply)
                    if text.strip():
                        if mine.formless:  # only now is it sure that the form was what it did not take
                            _no_form.add(known)
                        relay.good(known, most_a_minute)
                        if not deep:  # thinking may take its time
                            if self.hedge or took <= relay.TARDY:
                                relay.took(known, took)
                            self._were_slow(flying)
                            now = time.monotonic()
                            for other, since in flying.items():
                                if since < now - took and (now - since <= relay.TARDY or not self.hedge):  # the others are counted as slow already
                                    relay.outrun(f"{self._base} {other}")
                        _works.add(self._base)
                        _refused.pop(self._base, None)
                        self._cut, self.last, self.crowded = cut, model, False
                        self.lost += max(0.0, time.monotonic() - began - took)
                        return text
                    if cut and mine.deep:  # it used up all its words for thinking
                        mine.deep = False
                    elif held:  # "schema_enforcement_failed", or a model that cannot do both, think and keep to a form
                        mine.formless = True
                    else:
                        why = "an empty answer"
                        mine.failed += 1
                        relay.trouble(known, relay.POOR)
                elif status and _NO_MONEY.search(str(reply)):
                    page = provider.key_page if provider else ""
                    raise GroqError(f"There is no credit left at {self._at}. Please add some there" + (f" ({urllib.parse.urlsplit(page).hostname})" if page else "") + ", or choose another AI in Settings, Tasks.")
                elif status == 401 or status == 403 and (self._base not in _works or self.exact or len(models) - len(gone) < 2):
                    first_time = _refused.get(self._base, ("",))[0] != self._key
                    _refused[self._base] = self._key, time.monotonic()
                    fault = self._no_key()
                    for tell in on_refused if first_time else ():
                        tell(str(fault))
                    raise fault
                elif status in (400, 422) and held:  # this one does not take a form: from now on it gets it in words only
                    mine.formless = True
                elif status in (400, 422) and mine.refused < 2:  # this model does not know the switch for thinking, or only the newer names
                    mine.refused += 1
                elif status in (400, 403, 404, 422):
                    if status == 404 and self.exact:
                        raise GroqError(f"{self._at} has no model “{model}” that I can use with your key{_told(reply, self._key)}. Is the name spelled right? You can choose another one: ⋯ → Choose the AI.")
                    if self.exact:
                        raise GroqError(f"{self._at} does not take my questions for the model “{model}”{_told(reply, self._key)}. Please choose another one: ⋯ → Choose the AI.")
                    why = f"error {status}"
                    gone.add(model)
                elif not status and "URLError" in str(reply):  # no line at all: that is no fault of the model
                    line_down += 1
                    if not patient and line_down > 2:
                        raise GroqError(f"I cannot reach {self._at}. Is this laptop online?")
                    if line_down == 3 and self.told_busy:
                        self.told_busy(f"I cannot reach {self._at}. I wait and go on by myself as soon as the internet is back.")
                    self._rest(min(2.0 * line_down, 15.0), stop)
                elif not status and "TimeoutError" in str(reply):  # one slow answer does not end a long task: another one, or with less thinking
                    why, mine.late, mine.deep = str(reply), mine.late + 1, False
                    if len(models) > 1 or mine.late > 1:
                        relay.trouble(known, relay.SLOW if patient or len(models) > 1 else 0.0)
                    self._shifts(model, [m for m in models if m not in gone and m != model], "does not answer")
                else:  # too many questions, or a fault of the service or of the line
                    why = "too many requests a minute" if status == 429 else f"error {status}" if status else str(reply)
                    mine.busy += status == 429
                    if status == 429:
                        self.crowded = True
                        relay.refused(known, most_a_minute)
                    mine.failed += status != 429
                    again = AGAIN[min(mine.busy, len(AGAIN)) - 1] if status == 429 else 2.0 * mine.failed
                    if pause and pause <= 2 or not free and mine.busy + mine.failed <= 2:  # it is free in a moment, or the next one may cost more: the same again
                        self._rest(pause or again, stop)
                    else:
                        relay.trouble(known, min(pause, 60.0) or again)
                        self._shifts(model, [m for m in models if m not in gone and m != model], "is very busy")
                    if self.told_busy and len(models) == 1 and mine.busy + mine.failed > 1:
                        self._tell(f"{self._at} is very busy. I try again…")
        finally:
            over.set()
        self.lost += time.monotonic() - began
        full = " Or choose “Automatic”: ⋯ → Choose the AI. Then another model helps out when this one is full." if self.exact and "too many requests" in why and provider else ""
        waited = f" I waited {round(self.patience / 60)} minutes." if self.patience >= 60 else ""
        raise GroqError(f"The online task AI does not answer now ({why}).{waited} Please try again in a minute.{full}")

    def _were_slow(self, flying: Mapping[str, float]) -> None:
        """Those that are still thinking when nobody waits for them any more."""
        for model, since in flying.items():
            if self.hedge and (took := time.monotonic() - since) > relay.TARDY:
                relay.took(f"{self._base} {model}", took)

    def _rest(self, seconds: float, stop: Callable[[], bool]) -> None:
        ends = time.monotonic() + seconds
        while time.monotonic() < ends and not stop():
            time.sleep(min(0.1, seconds))

    def _wait(self, seconds: float, stop: Callable[[], bool], began: float, several: bool) -> None:
        """None of the models can be asked right now."""
        if time.monotonic() - began > 8:
            self._tell(f"{'All models' if several else 'The model'} at {self._at} {'are' if several else 'is'} busy. Nothing is lost: I wait and go on by myself…")
        self._rest(max(0.02, min(seconds, 5.0)), stop)

    def _shifts(self, model: str, rest: list[str], what: str) -> None:
        if after := next((m for m in rest if relay.ready(f"{self._base} {m}")), ""):
            self._tell(f"{model.split('/')[-1]} {what} at {self._at}. {after.split('/')[-1]} goes on with the same work…")

    def _tell(self, text: str) -> None:
        """Told to the user, but not again and again."""
        if self.told_busy and time.monotonic() - self._told_at > 10:
            self._told_at = time.monotonic()
            self.told_busy(text)

    def offered(self, stop: Callable[[], bool] = lambda: False) -> list[str]:
        """The models this service has for this key, the newest first; empty if it does not say."""
        return self.look(stop)[0]

    def look(self, stop: Callable[[], bool] = lambda: False) -> tuple[list[str], str]:
        """The models, and what is wrong: "key" (not accepted), "line" (not reached), "list" (it tells no list) or ""."""
        status, reply, _ = self._post(None, stop, 20.0)
        found = reply.get("data") if status == 200 and isinstance(reply, dict) else None
        rows = [r for r in found or [] if isinstance(r, dict) and r.get("id") and not _NOT_FOR_WORDS.search(str(r["id"]))]
        rows.sort(key=lambda r: str(r.get("created_at") or r.get("created") or ""), reverse=True)
        names = list(dict.fromkeys(str(r["id"]) for r in rows))
        return names, "" if names else "key" if status in (401, 403) or status == 400 and re.search(r"api.?key", str(reply), re.IGNORECASE) else "line" if not status else "list"

    def _body(self, model: str, messages: Sequence[Mapping[str, Any]], refused: int, deep: bool, most: int, form: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """The question as this service wants it. ``refused``: how much of what is special was not taken. ``form``: the service
        itself holds the model to it, so that no answer comes in a wrong form."""
        if self._service != "claude":
            held = {"response_format": {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": answers.schema(form)}}} if form else {}
            return {"model": model, "messages": [_openly(m) for m in messages], **_extras(self._service, refused, deep, most, model), **held}
        told = "\n\n".join(str(m["content"]) for m in messages if m["role"] == "system")
        body: dict[str, Any] = {
            "model": model, "max_tokens": most + THOUGHTS,  # its thoughts count too
            # The same instructions begin every step: Claude keeps them for a few minutes, which is quicker and cheaper.
            "system": [{"type": "text", "text": told, "cache_control": {"type": "ephemeral"}}],
            "messages": [_for_claude(m) for m in messages if m["role"] != "system"] or [{"role": "user", "content": "Go on."}],
        }  # fmt: skip
        if refused < 2:
            body["output_config"] = {"effort": "medium" if deep else "low"}
        if form:
            body.setdefault("output_config", {})["format"] = {"type": "json_schema", "schema": answers.schema(form)}
        if refused < 1 and "haiku" not in model:
            body["fallbacks"] = "default"  # another Claude answers if this one declines something harmless
        return body

    def _post(self, body: Mapping[str, Any] | None, stop: Callable[[], bool], patience: float) -> tuple[int, Any, float]:
        """(status, answer, seconds to wait) from the service; status 0 if it could not be reached. Esc does not wait for it.
        Without a body: the list of its models."""
        if self._service == "claude":
            path, who = "/messages", {"x-api-key": self._key, "anthropic-version": "2026-10-21"}
            if body and "fallbacks" in body:
                who["anthropic-beta"] = "server-side-fallback-2026-07-01"
        else:
            path, who = "/chat/completions", {"Authorization": f"Bearer {self._key}"}
        request = urllib.request.Request(
            self._base.rstrip("/") + (path if body else "/models?limit=1000" if self._service == "claude" else "/models"), json.dumps(body).encode() if body else None,
            {**who, "Content-Type": "application/json", "Accept": "application/json", "User-Agent": groq.USER_AGENT},
        )  # fmt: skip
        got: list[tuple[int, Any, float]] = []

        def work() -> None:
            try:
                with groq._OPENER.open(request, timeout=patience) as reply:
                    got.append((200, json.loads(reply.read()), 0.0))
            except urllib.error.HTTPError as error:
                pause = str(error.headers.get("Retry-After") or "") if error.headers else ""
                told = ""
                with contextlib.suppress(OSError, ValueError, AttributeError, KeyError, http.client.HTTPException):
                    told = error.read(2000).decode(errors="replace")
                got.append((error.code, told, float(pause) if pause.replace(".", "", 1).isdigit() else 0.0))
            except (OSError, ValueError, http.client.HTTPException) as error:
                got.append((0, type(error).__name__, 0.0))

        thread = threading.Thread(target=work, name="sky-task-online", daemon=True)
        thread.start()
        while thread.is_alive():
            thread.join(0.05)
            if stop():
                raise GroqError("Cancelled")
        return got[0] if got else (0, "no answer", 0.0)

    def chat(self, models: Sequence[str], messages: Sequence[Mapping[str, Any]], tools: Any = None, max_tokens: int = 700, temperature: float = 0.2,
             cancelled: Callable[[], bool] | None = None, on_text: Callable[[str], object] | None = None, **_: Any) -> ChatReply:
        """Free words instead of a form: a talk, a letter, a summary. The same call as brain.Brain.chat, online only."""
        text = self._online(messages, cancelled or (lambda: False), max_tokens, False).strip()
        if on_text:
            on_text(text)
        return ChatReply(self.model, text, [], {}, {})


def _told(reply: Any, key: str) -> str:
    """What the service itself says about a fault, in one line; never with the key in it."""
    try:
        said = json.loads(reply) if isinstance(reply, str) else reply
        said = said.get("error") or said.get("detail") or said.get("message") or ""
        said = said.get("message") or "" if isinstance(said, dict) else said
    except (ValueError, AttributeError):
        return ""
    line = " ".join(str(said).split())[:160].strip(" .")
    return f" (it says: {line})" if line and (not key or key not in line) else ""


def model_name(typed: str) -> str:
    """The name of a model as it was typed or copied, such as model="gpt-6.2-sol"; "" if that cannot be one."""
    name = re.sub(r"^[\"']?model(?:[ _]?(?:id|name))?[\"']?\s*[:=]\s*", "", typed.strip(), flags=re.IGNORECASE).strip(" \t\r\n\"'`,;")
    return name if re.fullmatch(r"[\w.:/@+~\-]{2,200}", name) else ""


def _openly(message: Mapping[str, Any]) -> dict[str, Any]:
    """A message as OpenAI and those like it want it. ``picture``: a JPEG; the words come first, so the AI knows what to look for. ``sound``: a WAV."""
    if message.get("sound"):
        return {"role": message["role"], "content": [{"type": "text", "text": message["content"]}, {"type": "input_audio", "input_audio": {"data": message["sound"], "format": "wav"}}]}
    if not message.get("picture"):
        return {k: v for k, v in message.items() if k != "picture"}
    return {"role": message["role"], "content": [{"type": "text", "text": message["content"]}, {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{message['picture']}"}}]}


def _for_claude(message: Mapping[str, Any]) -> dict[str, Any]:
    if not message.get("picture"):
        return {k: v for k, v in message.items() if k != "picture"}
    return {"role": message["role"], "content": [{"type": "text", "text": message["content"]}, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": message["picture"]}}]}


def _for_ollama(message: Mapping[str, Any]) -> dict[str, Any]:
    return {**{k: v for k, v in message.items() if k != "picture"}, **({"images": [message["picture"]]} if message.get("picture") else {})}


def _extras(service: str, refused: int, deep: bool, most: int, model: str = "") -> dict[str, Any]:
    """What goes with a question, from all to nothing special: services know different switches."""
    if service in ("openai", "grok"):  # they think first unless they are told how much
        return {"max_completion_tokens": most + THOUGHTS, **({"reasoning_effort": "medium" if deep else "low"} if refused == 0 else {})} if refused < 2 else {"max_tokens": most + THOUGHTS}
    if refused == 0:
        effort: dict[str, Any] = {"reasoning_effort": "medium" if deep else "none"} if service == "own" else {}  # Ollama and LM Studio know only this switch
        if service == "nvidia" and deep and "nemotron" in model:  # the others there refuse this switch; measured: the same right program after 2.3 s instead of 8 s, or of 45 s when it thinks in circles
            effort = {"reasoning_budget": BUDGET}
        return {"temperature": 0, "max_tokens": most + (THOUGHTS if deep else 300), "chat_template_kwargs": {"enable_thinking": deep}, **effort}
    if refused == 1:
        return {"temperature": 0, "max_tokens": most + THOUGHTS}
    return {"max_completion_tokens": most + THOUGHTS}


def place(service: str, address: str = "") -> str:
    """Where the text of the screen goes, in words for the user."""
    if service == "own":
        return urllib.parse.urlsplit(address).hostname or "your own service"
    return "NVIDIA" if service == "nvidia" else providers.PROVIDERS[service].title.partition(" (")[0]


def address_fault(address: str) -> str:
    """Why a key must not be sent to this address, or ""."""
    try:
        parts = urllib.parse.urlsplit(address.strip())
        host = parts.hostname or ""
    except ValueError:
        return "that is no web address"
    if parts.scheme == "http" and host in ("localhost", "127.0.0.1"):
        return ""
    if parts.scheme != "https" or not host or parts.username or parts.query or parts.fragment:
        return "it has to look like https://api.example.com/v1"
    return ""


def _words_of(reply: Any) -> tuple[str, bool]:
    """(the answer without the thoughts before it, whether it was cut off)."""
    if isinstance(reply, dict) and isinstance(reply.get("content"), list):  # Claude: a row of parts, thoughts among them
        return "".join(str(p.get("text") or "") for p in reply["content"] if isinstance(p, dict) and p.get("type") == "text"), reply.get("stop_reason") == "max_tokens"
    try:
        choice = reply["choices"][0]
        text = str(choice["message"].get("content") or "")
    except (LookupError, TypeError, AttributeError):
        return "", False
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    return text.split("</think>")[-1], choice.get("finish_reason") == "length"


def choose(settings: Settings) -> TaskBrain | None:
    """The AI for tasks, as the user set it. Never online unless that was switched on."""
    if settings.task_ai == "online":
        service, model = settings.task_service if settings.task_service in SERVICES else ONLINE, settings.task_model.strip()
        if service == "own":
            address, key = settings.own_api_address.strip().rstrip("/").removesuffix("/chat/completions"), settings.own_api_key.strip()
            return TaskBrain(model, True, key, "own", address) if model and key and not address_fault(address) else None
        key = settings.other_keys().get(service, "")
        if model not in (*providers.PROVIDERS[service].models, *settings.own_models(service)) and any(model in (*p.models, *settings.own_models(name)) for name, p in providers.PROVIDERS.items() if name != service):
            model = ""  # it was chosen for another service
        return TaskBrain(model or providers.PROVIDERS[service].models[0], True, key, service, exact=bool(model)) if key else None
    if settings.task_ai == "laptop":
        here = on_this_pc()
        wanted = settings.local_model.strip()
        model = wanted if wanted in here else here[0] if here else ""
        return TaskBrain(model, False) if model else None
    return None


def talker(settings: Settings) -> TaskBrain | None:
    """The AI for talks and letters, if the user chose an online one; else the small one on this PC does them (brain.py)."""
    mind = choose(settings) if settings.task_ai == "online" else None
    return None if mind is None or mind.is_refused() else mind


def check(settings: Settings) -> list[str]:
    """One tiny question to the AI for tasks, for the button in Settings and --doctor. Only its own words go out, nothing of the screen."""
    mind = choose(settings)
    if mind is None:
        return [] if settings.task_ai == "off" else [f"✗ {about(settings)}"]
    began = time.monotonic()
    if mind.is_refused():
        _refused.pop(mind._base, None)  # it is asked for again: perhaps it is allowed now
    try:
        mind.decide([{"role": "system", "content": "You check a connection."}, {"role": "user", "content": "Is 7 more than 3?"}],
                    {"type": "object", "properties": {"answer": {"type": "string", "enum": ["yes", "no"]}}, "required": ["answer"]}, lambda: False, 20)  # fmt: skip
    except GroqError as error:
        return [f"✗ Longer tasks: {error}"]
    return [f"✓ Longer tasks: {mind.title} works ({time.monotonic() - began:.1f} s){_speed(mind)}"]


def about(settings: Settings) -> str:
    """One line for Settings and for the user: what does the tasks now, or what is missing."""
    if settings.task_ai == "off":
        return "Longer tasks are switched off."
    if brain := choose(settings):
        return f"Longer tasks are done by {brain.title}."
    if settings.task_ai == "online":
        if settings.task_service == "own":
            fault = address_fault(settings.own_api_address)
            return "Online tasks with your own service need its address, a model and a key." + (f" The address does not fit: {fault}." if fault and settings.own_api_address else "")
        return f"Online tasks need {'an NVIDIA key' if settings.task_service not in SERVICES or settings.task_service == ONLINE else 'a key for ' + place(settings.task_service)}."
    return "No AI for longer tasks was found on this laptop. Click ⋯ and “Choose the AI”: I can set one up (about 9 GB), or you add an API key."
