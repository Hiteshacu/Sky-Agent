"""The AI that decides the next step of a longer task: a capable model on this PC (Ollama), or, only when the user
switched that on, an online service. It answers in a fixed form and never acts by itself; see tasker.py.

The small AI that comes with the program is not used for this. Measured on 2026-12-22 with 24 made-up screens it
picked the right control 15 times, which is not enough for a task of ten steps.
"""

from __future__ import annotations

import collections
import contextlib
import http.client
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from . import answers, groq, providers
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
_full_until: dict[str, float] = {}  # a model that was too busy: when to try it first again
_asked: dict[str, collections.deque[float]] = {}  # when each service was asked, in the last minute
AGAIN = (1.0, 1.0, 2.0, 2.0, *(3.0,) * 18)
QUICKEST, SLOWEST = 45.0, 150.0  # seconds for an online answer, without and with thinking first
THOUGHTS = 6000  # words the online AI may think before a hard answer
BUDGET = 1200  # words Nemotron may think before a hard answer
_NO_MONEY = re.compile(r"insufficient_quota|credit balance|billing_error|billing_not_active|used all available credits|spending limit", re.IGNORECASE)
_NOT_FOR_WORDS = re.compile(r"image|imagine|audio|realtime|video|voice|embed|transcri|tts|moderation|search|instruct|build|codex", re.IGNORECASE)
_found: tuple[float, list[str]] = (-1e9, [])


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


class TaskBrain:
    """One AI for tasks. ``title`` is what the user reads, ``online`` whether the screen's text leaves this PC."""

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
            said = [{"role": "assistant", "content": text.strip()[:1500]}] if text.strip() and not self._cut else []
            told = [*asked, *said, {"role": "user", "content": again}]
        raise GroqError(f"The task AI gave no usable answer: {fault}." if fault else "The task AI gave no usable answer.")

    _cut = False  # was the last answer cut off, because it was too long?

    def warm_up(self, instructions: str, form: Mapping[str, Any]) -> None:
        """Load the model while the user is still speaking; the first time it takes long. The instructions that every
        step begins with are read already."""
        if self.online or time.monotonic() - _last_warm[0] < 120:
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

    def _online(self, messages: Sequence[Mapping[str, Any]], stop: Callable[[], bool], most: int, deep: bool, form: Mapping[str, Any] | None = None) -> str:
        """The chosen model; if it is gone or too busy, the other ones of the same service."""
        why = "no answer"
        others = providers.PROVIDERS[self._service].models if self._service in providers.PROVIDERS and not self.exact else ()
        shows = any(m.get("picture") for m in messages)  # then only a model that can see is of use
        blind = shows and not self.exact and self._service in providers.PROVIDERS and self.model not in providers.PROVIDERS[self._service].seeing
        waiting = list(dict.fromkeys((*(() if blind else (self.model,)), *(m for m in others if not shows or m in providers.PROVIDERS[self._service].seeing)))) or [self.model]
        if not self.exact:  # one that was full a moment ago comes last; a model the user chose is never replaced
            waiting.sort(key=lambda m: _full_until.get(f"{self._base} {m}", 0.0) > time.monotonic())
        gone = 0  # models this service does not know (any more)
        tried: set[str] = set()
        while waiting:
            model = waiting.pop(0)
            tried.add(model)
            known = f"{self._base} {model}"
            refused = _says_no.get(known, 0)
            formless = known in _no_form
            waited, late = 0, False
            while True:
                if stop():
                    raise GroqError("Cancelled")
                self._keep_pace(stop)
                began = time.monotonic()
                held = None if formless else form  # held to the form by the service itself
                status, reply, pause = self._post(self._body(model, messages, refused, deep, most, held), stop, (SLOWEST if deep else QUICKEST) * (8 if self._nearby else 1))
                if status == 200:
                    _says_no[known] = refused
                    if isinstance(reply, dict) and reply.get("stop_reason") == "refusal":
                        raise GroqError(f"{self._at} declined to help with this.")
                    text, cut = _words_of(reply)
                    if text.strip():
                        if formless:  # only now is it sure that the form was what it did not take
                            _no_form.add(known)
                        self._cut = cut
                        return text
                    if cut and deep:  # it used up all its words for thinking
                        deep = False
                        continue
                    if held:  # "schema_enforcement_failed", or a model that cannot do both, think and keep to a form
                        formless = True
                        continue
                    why = "an empty answer"
                elif status and _NO_MONEY.search(str(reply)):
                    page = providers.PROVIDERS[self._service].key_page if self._service in providers.PROVIDERS else ""
                    raise GroqError(f"There is no credit left at {self._at}. Please add some there" + (f" ({urllib.parse.urlsplit(page).hostname})" if page else "") + ", or choose another AI in Settings, Tasks.")
                elif status in (401, 403):
                    raise GroqError(f"{self._at} did not accept the key. Please check it in Settings, Tasks.")
                elif status in (400, 422) and held:  # this one does not take a form: from now on it gets it in words only
                    formless = True
                    continue
                elif status in (400, 422) and refused < 2:  # this model does not know the switch for thinking, or only the newer names
                    refused += 1
                    continue
                elif "TimeoutError" in str(reply) and not status and not late and (self.exact or not waiting):
                    late, deep = True, False  # one slow answer does not end a long task: once more, with less thinking
                    continue
                elif status == 429 and not self.exact and waiting and waited >= 2:  # this model is full, and the next one mostly is not
                    _full_until[known] = time.monotonic() + 20
                    why = "too many requests a minute"
                    if self.told_busy:
                        self.told_busy(f"{model.split('/')[-1]} is very busy at {self._at}. {waiting[0].split('/')[-1]} answers this step…")
                elif (status == 429 and waited < len(AGAIN)) or (status >= 500 and waited < 2) or (not status and waited < 2 and time.monotonic() - began < 8):
                    waited += 1  # busy, or the line was gone for a moment
                    ends = time.monotonic() + min(pause or (AGAIN[waited - 1] if status == 429 else 2.0 * waited), 30)
                    if self.told_busy and status and waited > 1:
                        self.told_busy(f"{self._at} is very busy. I try again…")
                    while time.monotonic() < ends and not stop():
                        time.sleep(0.1)
                    continue
                elif not status and "URLError" in str(reply):
                    raise GroqError(f"I cannot reach {self._at}. Is this laptop online?")
                else:
                    gone += status == 404
                    if status == 404 and self.exact:
                        raise GroqError(f"{self._at} has no model “{model}” that I can use with your key{_told(reply, self._key)}. Is the name spelled right? You can choose another one: ⋯ → Choose the AI.")
                    if status in (400, 422) and self.exact:
                        raise GroqError(f"{self._at} does not take my questions for the model “{model}”{_told(reply, self._key)}. Please choose another one: ⋯ → Choose the AI.")
                    why = "too many requests a minute" if status == 429 else f"error {status}" if status else str(reply)
                break
            if not waiting and gone == len(tried) and others:  # the names in this program are too old: what is there now?
                waiting = [m for m in self.offered(stop) if m not in tried and m[:4] == others[0][:4]][:2]
        full = " Or choose “Automatic”: ⋯ → Choose the AI. Then another model helps out when this one is full." if self.exact and "too many requests" in why and self._service in providers.PROVIDERS else ""
        raise GroqError(f"The online task AI does not answer now ({why}). Please try again in a minute.{full}")

    def _keep_pace(self, stop: Callable[[], bool]) -> None:
        """A free key may ask so many questions a minute. A short wait before that is better than being refused again and again after it."""
        most = providers.PROVIDERS[self._service].a_minute if self._service in providers.PROVIDERS else 0
        if not most:
            return
        asked = _asked.setdefault(self._base, collections.deque())
        while not stop():
            now = time.monotonic()
            while asked and now - asked[0] > 60:
                asked.popleft()
            if len(asked) < most:
                break
            time.sleep(0.1)
        asked.append(time.monotonic())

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
            return {"model": model, "messages": [_openly(m) for m in messages], **_extras(self._service, refused, deep, most), **held}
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
    """A message as OpenAI and those like it want it. ``picture``: a JPEG; the words come first, so the AI knows what to look for."""
    if not message.get("picture"):
        return {k: v for k, v in message.items() if k != "picture"}
    return {"role": message["role"], "content": [{"type": "text", "text": message["content"]}, {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{message['picture']}"}}]}


def _for_claude(message: Mapping[str, Any]) -> dict[str, Any]:
    if not message.get("picture"):
        return {k: v for k, v in message.items() if k != "picture"}
    return {"role": message["role"], "content": [{"type": "text", "text": message["content"]}, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": message["picture"]}}]}


def _for_ollama(message: Mapping[str, Any]) -> dict[str, Any]:
    return {**{k: v for k, v in message.items() if k != "picture"}, **({"images": [message["picture"]]} if message.get("picture") else {})}


def _extras(service: str, refused: int, deep: bool, most: int) -> dict[str, Any]:
    """What goes with a question, from all to nothing special: services know different switches."""
    if service in ("openai", "grok"):  # they think first unless they are told how much
        return {"max_completion_tokens": most + THOUGHTS, **({"reasoning_effort": "medium" if deep else "low"} if refused == 0 else {})} if refused < 2 else {"max_tokens": most + THOUGHTS}
    if refused == 0:
        effort: dict[str, Any] = {"reasoning_effort": "medium" if deep else "none"} if service == "own" else {}  # Ollama and LM Studio know only this switch
        if service == "nvidia" and deep:  # measured: the same right program after 2.3 s instead of 8 s, or of 45 s when it thinks in circles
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
    return choose(settings) if settings.task_ai == "online" else None


def check(settings: Settings) -> list[str]:
    """One tiny question to the AI for tasks, for the button in Settings and --doctor. Only its own words go out, nothing of the screen."""
    mind = choose(settings)
    if mind is None:
        return [] if settings.task_ai == "off" else [f"✗ {about(settings)}"]
    began = time.monotonic()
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
