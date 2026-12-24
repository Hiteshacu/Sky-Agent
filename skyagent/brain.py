"""The AI on this PC: no internet, no key, no limit, and nothing leaves the laptop.

A small open model (Qwen3.5 0.8B, Apache-2.0) is run by llama.cpp (MIT) in a process of its own that only
this program can talk to. Both are downloaded once, at the first start, and checked.

A model this small is good at reading, wording and short answers, and bad at deciding what to do: in a test of
36 everyday commands it got 15 right and made up messages to people. Fixed rules choose the desktop actions.
For visible MCQs the model can suggest one option letter. Only the screen reader supplies click targets.
"""

from __future__ import annotations

import contextlib
import ctypes
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import Callable, Mapping, Sequence
from ctypes import wintypes
from pathlib import Path
from typing import Any

from . import fetch, winapi
from .config import DATA_DIR
from .groq import ChatReply, GroqError, Usage

NAME = "Qwen3.5 0.8B"
_ENGINE = (
    "https://github.com/ggml-org/llama.cpp/releases/download/b13598/llama-b13598-bin-win-cpu-x64.zip",
    27_749_401, "570a05048497678f732a779620721096a44110b7f1ee064cb8388e02fa875577",
)  # fmt: skip
_MODEL = (
    "https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/resolve/6ab461498e2023f6e3c1baea90a8f0fe38ab64d0/Qwen3.5-0.8B-Q4_K_M.gguf",
    532_517_120, "bd258782e35f7f458f8aced1adc053e6e92e89bc735ba3be89d38a06121dc517",
)  # fmt: skip
MEGABYTES = (_ENGINE[1] + _MODEL[1]) // 1_000_000
FOLDER = DATA_DIR / "ai"
_PROGRAM = "llama-server.exe"
RUNTIME = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")
# Out of the archive's 50 programs only this one and what it needs; there is a part for every kind of processor.
_NEEDED = re.compile(r"llama-server\.exe|(?:llama-server-impl|llama|llama-common|mtmd|ggml|ggml-base|ggml-cpu-\w+|libomp)\.dll|LICENSE.*", re.IGNORECASE)
CONTEXT = 8192  # tokens: about 25,000 characters for question and answer together
IDLE = 600  # seconds without work after which its memory (about 1 GB) is given back
LOADING = 120  # a slow disk needs long the first time


def _engine() -> Path:
    return FOLDER / "llama-b13598" / _PROGRAM


def _model() -> Path:
    return FOLDER / _MODEL[0].rsplit("/", 1)[-1]


def installed() -> bool:
    return _engine().is_file() and _model().is_file()


def download(progress: Callable[[int], object] = lambda _: None, stopped: Callable[[], bool] = lambda: False) -> None:
    """Get the engine and the model, if they are not there yet. ``progress`` gets the percentage of both together."""
    whole, before = _ENGINE[1] + _MODEL[1], 0

    def show(done: int) -> None:
        progress((before + done) * 100 // whole)

    if not _engine().is_file():
        archive = FOLDER / "engine.zip"
        fetch.fetch(*_ENGINE, archive, show, stopped)
        unpacked = FOLDER / "engine.new"
        shutil.rmtree(unpacked, ignore_errors=True)
        with zipfile.ZipFile(archive) as packed:
            for name in packed.namelist():
                if _NEEDED.fullmatch(name):  # no folders in it, so nothing can land elsewhere
                    packed.extract(name, unpacked)
        shutil.rmtree(_engine().parent, ignore_errors=True)
        unpacked.rename(_engine().parent)
        archive.unlink()
    before = _ENGINE[1]
    if not _model().is_file():
        fetch.fetch(*_MODEL, _model(), show, stopped)


# ------------------------------------------------------------------ the process


class _Limits(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION; only the flags are used."""

    _fields_ = [("times", ctypes.c_int64 * 2), ("flags", wintypes.DWORD), ("sizes", ctypes.c_size_t * 2), ("processes", wintypes.DWORD),
                ("affinity", ctypes.c_size_t), ("classes", wintypes.DWORD * 2), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]  # fmt: skip


def _die_with_us(process: subprocess.Popen[bytes]) -> int:
    """Windows ends the process when this program ends, even if that is a crash. Returns the handle that does it."""
    kernel = winapi.kernel32
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    job = kernel.CreateJobObjectW(None, None)
    limits = _Limits(flags=0x2000)  # KILL_ON_JOB_CLOSE
    kernel.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(limits), ctypes.sizeof(limits))
    kernel.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(int(process._handle)))  # type: ignore[attr-defined]
    return int(job or 0)


def _add_runtime() -> None:
    """Microsoft's C++ runtime is missing on many new laptops; ours is put next to the engine."""
    ours = Path(getattr(sys, "_MEIPASS", "")) / "runtime" if hasattr(sys, "_MEIPASS") else Path(sys.prefix) / "Scripts"
    for name in RUNTIME:
        target = _engine().with_name(name)
        if (ours / name).is_file() and not target.exists():
            shutil.copy2(ours / name, target)


def _threads() -> int:
    """Half of the logical processors are real cores; more than 8 bring nothing, and one stays free for the user."""
    return min(8, max(1, (os.cpu_count() or 4) // 2 - (1 if (os.cpu_count() or 4) > 8 else 0)))


class Brain:
    """Answers like groq.Groq does, but from this PC. It is started when it is needed and ends when it is not."""

    thinkers = ("this PC",)

    def __init__(self, on_wait: Callable[[str], object] = lambda _: None) -> None:
        self.on_wait = on_wait
        self.usage = Usage()  # nothing is ever used up
        self.online: Callable[[], Any] = lambda: None  # the online AI, if the user chose one: it talks and writes too
        self._process: subprocess.Popen[bytes] | None = None
        self._job = self._port = 0
        self._key = ""
        self._lock = threading.Lock()  # one piece of work at a time
        self._used = 0.0

    # ------------------------------------------------------------ start and end

    def start(self, cancelled: Callable[[], bool] = lambda: False) -> None:
        if self._process and self._process.poll() is None:
            return
        if not installed():
            raise GroqError(f"The offline AI is still being downloaded ({MEGABYTES} MB, only once). Opening, clicking, scrolling, searching, messages and emails work already.")
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self._port = free.getsockname()[1]
        self._key = secrets.token_urlsafe(24)
        _add_runtime()
        environment = {**os.environ, "LLAMA_API_KEY": self._key}
        with (FOLDER / "engine.log").open("wb") as log:
            self._process = subprocess.Popen(
                [str(_engine()), "-m", str(_model()), "--host", "127.0.0.1", "--port", str(self._port), "-c", str(CONTEXT), "-np", "1",
                 "-t", str(_threads()), "-ngl", "0", "--jinja", "--no-webui", "--reasoning-budget", "0", "--offline", "-lv", "1"],
                stdout=log, stderr=log, stdin=subprocess.DEVNULL, cwd=str(_engine().parent), env=environment,
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
            )  # fmt: skip
        self._job = _die_with_us(self._process)
        self.on_wait("Waking up the offline AI…")
        deadline = time.monotonic() + LOADING
        while not self._healthy():
            if self._process.poll() is not None:
                code, self._process = self._process.returncode, None
                missing = " A part of Windows is missing (Microsoft Visual C++ runtime)." if code & 0xFFFFFFFF == 0xC0000135 else ""
                raise GroqError(f"The offline AI could not start (code {code & 0xFFFFFFFF:#x}).{missing}")
            if cancelled() or time.monotonic() > deadline:
                self.stop()
                raise GroqError("Cancelled" if cancelled() else "The offline AI took too long to start; is the memory full?")
            time.sleep(0.1)
        self._used = time.monotonic()
        threading.Thread(target=self._rest, args=(self._process,), name="sky-brain-rest", daemon=True).start()

    def _healthy(self) -> bool:
        line = http.client.HTTPConnection("127.0.0.1", self._port, timeout=2)
        try:
            line.request("GET", "/health")
            return line.getresponse().status == 200
        except OSError:
            return False
        finally:
            line.close()

    def _rest(self, process: subprocess.Popen[bytes]) -> None:
        while process.poll() is None:
            time.sleep(5)
            with self._lock:
                if process is self._process and time.monotonic() - self._used > IDLE:
                    self.stop()

    def stop(self) -> None:
        process, self._process = self._process, None
        if process:
            process.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(5)
        if self._job:
            winapi.kernel32.CloseHandle(wintypes.HANDLE(self._job))
            self._job = 0

    # --------------------------------------------------------------------- work

    def chat(
        self,
        models: Sequence[str],
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
        max_tokens: int = 700,
        temperature: float = 0.2,
        cancelled: Callable[[], bool] | None = None,
        on_text: Callable[[str], object] | None = None,
        **_: Any,
    ) -> ChatReply:
        """``models`` and the other options of the online services mean nothing here."""
        if tools:
            raise GroqError("The offline AI cannot work inside other programs by itself.")
        stop = cancelled or (lambda: False)
        if (other := self.online()) is not None:
            try:
                answer: ChatReply = other.chat((), messages, max_tokens=max_tokens, cancelled=stop, on_text=on_text)
                return answer
            except GroqError:
                if stop() or not installed():
                    raise  # else the small AI here helps out
        while not self._lock.acquire(timeout=0.1):
            if stop():
                raise GroqError("Cancelled")
        try:
            self.start(stop)
            return ChatReply(NAME, self._write(messages, min(max_tokens, CONTEXT // 4), temperature, stop, on_text), [], {}, {})
        finally:
            self._used = time.monotonic()
            self._lock.release()

    def _write(self, messages: Sequence[Mapping[str, Any]], max_tokens: int, temperature: float, stop: Callable[[], bool],
               on_text: Callable[[str], object] | None = None) -> str:
        body = {
            "messages": list(messages), "max_tokens": max_tokens, "temperature": temperature, "stream": True, "cache_prompt": True,
            "repeat_penalty": 1.1,  # small models like to go round in circles
            "chat_template_kwargs": {"enable_thinking": False},
        }  # fmt: skip
        line = http.client.HTTPConnection("127.0.0.1", self._port, timeout=300)
        line.connect()
        words: list[str] = []
        done = threading.Event()

        def watch() -> None:
            while not done.wait(0.1):
                if stop():
                    line.sock.shutdown(socket.SHUT_RDWR)  # ends the reading below, and its writing
                    return

        threading.Thread(target=watch, name="sky-brain-watch", daemon=True).start()
        try:
            line.request("POST", "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
            reply = line.getresponse()
            if reply.status != 200:
                raise GroqError(f"The offline AI refused the work: {reply.read(300).decode(errors='replace')}")
            while raw := reply.readline():
                if not raw.startswith(b"data: ") or raw.startswith(b"data: [DONE]"):
                    continue
                choices = json.loads(raw[6:]).get("choices") or [{}]
                piece = (choices[0].get("delta") or {}).get("content") or ""
                words.append(piece)
                if on_text and piece:
                    on_text(piece)
            if stop():
                raise GroqError("Cancelled")
        except (OSError, ValueError, http.client.HTTPException) as error:
            if stop():
                raise GroqError("Cancelled") from None
            raise GroqError(f"The offline AI stopped working ({type(error).__name__})") from error
        finally:
            done.set()
            line.close()
        return re.sub(r"<think>.*?</think>", "", "".join(words), flags=re.DOTALL).strip()
