"""The AI that decides the next step of a longer task: a capable model on this PC (Ollama), or, only when the user
switched that on, an online service. It answers in a fixed form and never acts by itself; see tasker.py.

The small AI that comes with the program is not used for this. Measured on 2026-12-22 with 24 made-up screens it
picked the right control 15 times, which is not enough for a task of ten steps.
"""

from __future__ import annotations

import http.client
import json
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from . import groq, providers
from .config import Settings
from .groq import GroqError

CHOICES = ("laptop", "online", "off")  # Settings: which AI does longer tasks
HOST, PORT = "127.0.0.1", 11434
CONTEXT = 8192
KEEP = "10m"  # how long the model stays in memory after a task
_last_warm = [-1e9]  # when the model was last loaded ahead
ONLINE = "nvidia"  # the only online service that may be used for tasks
_FAMILIES = re.compile(r"^(?:qwen3\.5|qwen3\.8|qwen3-vl|gemma4|ministral|gpt-oss)", re.IGNORECASE)
_SMALLEST = 2_400_000_000  # bytes on disk: smaller models choose the wrong step too often
_JSON = re.compile(r"\{.*\}", re.DOTALL)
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


def shape(form: Mapping[str, Any]) -> str:
    """The wanted answer in words: Ollama holds the AI to the form, but does not show it what the parts mean."""
    parts = form["properties"].items()
    fields = ", ".join(f'"{name}": ' + ("|".join(part["enum"]) if "enum" in part else {"integer": "0", "boolean": "true or false", "array": '["…"]'}.get(part["type"], '"…"')) for name, part in parts)
    meaning = "\n".join(f"{name}: {part['description']}" for name, part in parts if "description" in part)
    return "Answer only with one JSON object: {" + fields + "}\n" + meaning


class TaskBrain:
    """One AI for tasks. ``title`` is what the user reads, ``online`` whether the screen's text leaves this PC."""

    def __init__(self, model: str, online: bool, key: str = "") -> None:
        self.model, self.online, self._key = model, online, key
        self.title = f"{providers.PROVIDERS[ONLINE].title.split(' (')[0]} (online)" if online else f"{model} on this laptop"

    # ------------------------------------------------------------------ asking

    def decide(self, messages: Sequence[Mapping[str, Any]], form: Mapping[str, Any], stop: Callable[[], bool], most: int = 260) -> dict[str, Any]:
        """The answer in the wanted form. One more try if it is not readable."""
        # Ollama 0.17.6 to about 0.31.1 ignored "format" for Qwen without thinking (ollama issue 14645): say it in words too.
        messages = [{**messages[0], "content": f"{messages[0]['content']}\n\n{shape(form)}"}, *messages[1:]]
        for _ in (0, 1):
            text = self._online(messages, form, stop, most) if self.online else self._laptop(messages, form, stop, most)
            if stop():
                raise GroqError("Cancelled")
            found = _JSON.search(text)
            try:
                answer = json.loads(found[0]) if found else None
            except ValueError:
                answer = None
            if isinstance(answer, dict) and all(k in answer for k in form["required"] if k not in ("note", "proof", "result")):  # it can go on without these
                return answer
        raise GroqError("The task AI gave no usable answer.")

    def warm_up(self, instructions: str) -> None:
        """Load the model while the user is still speaking; the first time it takes long. The instructions that every
        step begins with are read already."""
        if self.online or time.monotonic() - _last_warm[0] < 120:
            return
        _last_warm[0] = time.monotonic()

        def work() -> None:
            try:
                self._laptop([{"role": "system", "content": instructions}, {"role": "user", "content": "ok"}], None, lambda: False, 1)
            except GroqError:
                pass

        threading.Thread(target=work, name="sky-task-warm", daemon=True).start()

    def _laptop(self, messages: Sequence[Mapping[str, Any]], form: Mapping[str, Any] | None, stop: Callable[[], bool], most: int) -> str:
        body: dict[str, Any] = {
            "model": self.model, "messages": list(messages), "stream": True, "think": False, "keep_alive": KEEP,
            "options": {"temperature": 0, "num_predict": most, "num_ctx": CONTEXT},
        }  # fmt: skip
        if form:
            body["format"] = form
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
                    raise GroqError(f"The task AI stopped: {str(piece['error'])[:200]}")
                words.append(str((piece.get("message") or {}).get("content") or ""))
        except (OSError, ValueError, http.client.HTTPException) as error:
            if stop():
                raise GroqError("Cancelled") from None
            raise GroqError("The task AI on this laptop does not answer. Is Ollama running?") from error
        finally:
            done.set()
            line.close()
        return "".join(words)

    def _online(self, messages: Sequence[Mapping[str, Any]], form: Mapping[str, Any], stop: Callable[[], bool], most: int) -> str:
        service = providers.PROVIDERS[ONLINE]
        why = "no answer"
        for model in service.models:
            if stop():
                raise GroqError("Cancelled")
            body = {"model": model, "messages": list(messages), "temperature": 0, "max_tokens": most + 2500}
            request = urllib.request.Request(
                service.base + "/chat/completions", json.dumps(body).encode(),
                {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json", "Accept": "application/json", "User-Agent": groq.USER_AGENT},
            )  # fmt: skip
            try:
                with groq._OPENER.open(request, timeout=40) as reply:
                    text = str(json.loads(reply.read())["choices"][0]["message"].get("content") or "")
                    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
            except urllib.error.HTTPError as error:
                if error.code in (401, 403):
                    raise GroqError(f"{service.title} did not accept the key. Please check it in Settings, Tasks.") from None
                why = "too many requests a minute" if error.code == 429 else f"error {error.code}"
            except (OSError, ValueError, LookupError) as error:
                why = type(error).__name__
        raise GroqError(f"The online task AI does not answer now ({why}). Please try again in a minute.")


def choose(settings: Settings) -> TaskBrain | None:
    """The AI for tasks, as the user set it. Never online unless that was switched on."""
    if settings.task_ai == "online":
        key = settings.other_keys().get(ONLINE, "")
        return TaskBrain(ONLINE, True, key) if key else None
    if settings.task_ai == "laptop":
        here = on_this_pc()
        wanted = settings.local_model.strip()
        model = wanted if wanted in here else here[0] if here else ""
        return TaskBrain(model, False) if model else None
    return None


def about(settings: Settings) -> str:
    """One line for Settings and for the user: what does the tasks now, or what is missing."""
    if settings.task_ai == "off":
        return "Longer tasks are switched off."
    if brain := choose(settings):
        return f"Longer tasks are done by {brain.title}."
    if settings.task_ai == "online":
        return "Online tasks need an NVIDIA key."
    return "No AI for longer tasks was found on this laptop. It needs Ollama with a model such as qwen3.5:9b (6.6 GB) and a good graphics card."
