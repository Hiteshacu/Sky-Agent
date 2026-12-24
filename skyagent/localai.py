"""Sets up the open-source AI on this laptop, after the user pressed "Run on open source model": the free program Ollama
(MIT licence) and a Qwen model (Apache 2.0). Nothing is installed without that click.

    wake()      start Ollama if it is installed but not running
    set_up()    download, install, get the model; goes on where it stopped, also after a restart
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import ears, taskbrain
from .config import DATA_DIR
from .fetch import Stopped, fetch

VERSION = "0.40.25"  # change the three together; the checksum is in sha256sum.txt of the same release
URL = f"https://github.com/ollama/ollama/releases/download/v{VERSION}/OllamaSetup.exe"
SIZE = 2_108_669_680
SHA256 = "60604424688d1f4faf091db6fc83b7c995124f2f5880ef49385108cd8fad2489"
MODELS = (("qwen3.5:9b", 6.6, 15.0), ("qwen3.5:4b", 3.4, 7.5))  # name, GB to download, GB of memory the laptop should have
ROOM = 6.0  # GB on the disk for Ollama itself
_waking = threading.Lock()
_woke = [-1e9]

Progress = Callable[[str, int], object]  # what is being done, percent (-1: not known)


def fitting(memory: float | None = None) -> str:
    """The best model for the memory of this laptop; "" if none would run well."""
    has = ears.memory_gb() if memory is None else memory
    return next((name for name, _, needs in MODELS if has >= needs), "")


def gigabytes(model: str) -> float:
    return next((size for name, size, _ in MODELS if name == model), 7.0)


def program() -> str:
    """Where ollama.exe is; "" if it is not installed."""
    usual = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Programs" / "Ollama" / "ollama.exe"
    return str(usual) if usual.is_file() else shutil.which("ollama") or ""


def running() -> bool:
    line = http.client.HTTPConnection(taskbrain.HOST, taskbrain.PORT, timeout=1.0)
    try:
        line.request("GET", "/api/version")
        return line.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        line.close()


def wake(patience: float = 20.0, stopped: Callable[[], bool] = lambda: False) -> bool:
    """Is Ollama running, if need be after starting it? It is started at most once a minute."""
    if running():
        return True
    with _waking:
        if running():
            return True
        path = program()
        if not path or time.monotonic() - _woke[0] < 60:
            return False
        _woke[0] = time.monotonic()
        try:
            subprocess.Popen([path, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            return False
        ends = time.monotonic() + patience
        while time.monotonic() < ends and not stopped():
            if running():
                return True
            time.sleep(0.3)
    return False


def _install(progress: Progress, stopped: Callable[[], bool]) -> None:
    setup = DATA_DIR / "downloads" / "OllamaSetup.exe"
    if not setup.exists():
        fetch(URL, SIZE, SHA256, setup, lambda done: progress("Ollama", done * 100 // SIZE), stopped)
    progress("Installing Ollama", -1)
    try:
        code = subprocess.run([str(setup), "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"], timeout=1200, stdin=subprocess.DEVNULL).returncode
    except subprocess.TimeoutExpired:
        raise OSError("the installation of Ollama did not end") from None
    if code or not program():
        raise OSError(f"Ollama could not be installed (code {code}). You can install it yourself from ollama.com")
    setup.unlink(missing_ok=True)


def _pull(model: str, progress: Progress, stopped: Callable[[], bool]) -> None:
    """Ollama loads the model; what is there already is kept, so a second try goes on."""
    line = http.client.HTTPConnection(taskbrain.HOST, taskbrain.PORT, timeout=300)
    parts: dict[str, tuple[int, int]] = {}
    try:
        line.request("POST", "/api/pull", json.dumps({"model": model, "stream": True}).encode(), {"Content-Type": "application/json"})
        reply = line.getresponse()
        done = False
        while raw := reply.readline():
            if stopped():
                raise Stopped
            piece = json.loads(raw)
            if piece.get("error"):
                raise OSError(f"the model could not be loaded: {str(piece['error'])[:200]}")
            if piece.get("total"):
                parts[str(piece.get("digest"))] = (int(piece.get("completed") or 0), int(piece["total"]))
                whole = max(sum(t for _, t in parts.values()), int(gigabytes(model) * 0.9e9))
                progress(model, min(99, sum(c for c, _ in parts.values()) * 100 // whole))
            done = done or piece.get("status") == "success"
        if not done:
            raise OSError("the download of the model was cut off")
    except (ValueError, http.client.HTTPException) as error:
        raise OSError(f"Ollama gave no proper answer ({type(error).__name__})") from None
    finally:
        line.close()


def set_up(model: str, progress: Progress, stopped: Callable[[], bool]) -> None:
    """Everything that is still missing. Raises OSError or ValueError with the reason in plain words."""
    if model in taskbrain.on_this_pc(fresh=True):
        return
    here = program() or running()
    folder = Path(os.environ.get("OLLAMA_MODELS") or Path.home())
    needs = gigabytes(model) + (0 if here else ROOM)
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    if (free := shutil.disk_usage(folder).free / 1e9) < needs + 1:
        raise OSError(f"there is not enough room on the disk: {needs + 1:.0f} GB are needed, {free:.0f} GB are free")
    if not here:
        _install(progress, stopped)
    progress("Starting Ollama", -1)
    _woke[0] = -1e9
    if not wake(60, stopped):
        raise OSError("Ollama does not start")
    _pull(model, progress, stopped)
    for _ in range(30):  # after some gigabytes Ollama can be too busy to answer at once
        if model in taskbrain.on_this_pc(fresh=True):
            return
        if stopped():
            raise Stopped
        time.sleep(1)
    raise OSError("the model was loaded, but Ollama does not list it")
