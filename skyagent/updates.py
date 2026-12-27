"""New versions of the program itself: look, download, check, install, go on.

    look()       is there a newer version? Asks for one small file; nothing about the user or this PC is sent
    get()        download its installer; goes on where it stopped
    waiting()    the installer that is downloaded, checked and ready
    install()    start it. The program has to end right after; the installer waits for that, and starts it again if asked to
    at_start()   from the outer process, before the window is there: install what was downloaded the last time
    news()       once after an update: what became of it

Whoever could put a file in the place of ours could run anything on every customer's PC. So the note about a new version is
signed with a key that only the owner of the program has (build_tools/release.py), and the note holds the size and the checksum
of the installer. Without a right signature nothing is downloaded, and never anything older than what is here.
A copy that was built without a public key only tells that there is a new version and opens the page.
"""

from __future__ import annotations

import base64
import calendar
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import fetch, product, winapi

CHOICES = ("auto", "ask", "off")
FEED = product.UPDATES or "https://github.com/Hiteshacu/Sky-Agent/releases/latest/download/update.json"
PAGE = FEED.partition("/latest/download/")[0] if "/latest/download/" in FEED else ""
FIRST, EVERY = 60.0, 12 * 3600.0  # seconds after the start, and between two looks
MOST = 2  # so often one version is tried by itself; after that the user is told
LARGEST = 1_500_000_000  # bytes
_KEYS = Path(__file__).with_name("update_keys.txt")


@dataclass(frozen=True, slots=True)
class Update:
    version: str
    url: str = ""  # empty: this copy cannot check signatures, so it only tells
    size: int = 0
    sha256: str = ""
    notes: str = ""  # what is new, in the owner's words
    note: str = ""  # the signed text itself, kept to be checked again before installing


def number(version: str) -> tuple[int, ...]:
    """"0.16.0" as something to compare; () if it is no version."""
    return tuple(map(int, version.split("."))) if re.fullmatch(r"\d{1,5}(?:\.\d{1,5}){1,3}", version) else ()


def newer(version: str, than: str = "") -> bool:
    ours, theirs = number(than or product.VERSION), number(version)
    long = max(len(ours), len(theirs))
    return bool(theirs) and theirs + (0,) * (long - len(theirs)) > ours + (0,) * (long - len(ours))


def keys() -> list[bytes]:
    """The public keys that may sign: one, or two while the owner changes from an old one to a new one."""
    lines = [product.UPDATE_KEY]
    with contextlib.suppress(OSError):
        lines += _KEYS.read_text(encoding="utf-8").splitlines()
    found = []
    for line in lines:
        with contextlib.suppress(ValueError):
            if line.strip() and line.strip()[0] != "#" and len(key := base64.b64decode(line.strip(), validate=True)) == 32:
                found.append(key)
    return found


def possible() -> bool:
    """Only an installed copy can replace itself. A copy from the Microsoft Store is updated by the Store."""
    return product.INSTALLED and "\\windowsapps\\" not in sys.executable.lower()


def _signed(text: str, signature: str, trusted: Sequence[bytes]) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        mark = base64.b64decode(signature, validate=True)
    except ValueError:
        return False
    for key in trusted:
        with contextlib.suppress(InvalidSignature):
            Ed25519PublicKey.from_public_bytes(key).verify(mark, text.encode())
            return True
    return False


def read(note: str, trusted: Sequence[bytes]) -> Update:
    """The note about the newest version: {"signed": "<JSON as text>", "signature": "..."}. ValueError if it cannot be trusted."""
    outer = json.loads(note)
    if not isinstance(outer, dict) or not isinstance(outer.get("signed"), str):
        raise ValueError("the note about the new version cannot be read")
    if trusted and not _signed(outer["signed"], str(outer.get("signature") or ""), trusted):
        raise ValueError("the note about the new version is not signed by the makers of this program")
    told = json.loads(outer["signed"])
    if not isinstance(told, dict) or told.get("app") != product.NAME or not number(str(told.get("version"))):
        raise ValueError("the note is about another program")
    version, notes = str(told["version"]), str(told.get("notes") or "")[:4000].strip()
    if not trusted:
        return Update(version)
    url, size, digest = str(told.get("url")), told.get("size"), str(told.get("sha256")).lower()
    if not url.startswith(("https://", "http://127.0.0.1:")) or not isinstance(size, int) or not 0 < size < LARGEST or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("the note about the new version is not complete")
    return Update(version, url, size, digest, notes, note)


def newest_copy() -> int:
    """For a copy of the code that is started with a double-click: the second in which the newest one was made that
    "Update Sky Agent.bat" would fetch. Only this question goes out, nothing about this one. 0 if nobody can tell."""
    with contextlib.suppress(OSError, ValueError, LookupError, TypeError, AttributeError):
        text = (Path(__file__).resolve().parent.parent / "Update Sky Agent.bat").read_text(encoding="utf-8")
        branch = re.search(r'(?m)^set "BRANCH=([\w./-]+)"', text)
        place = re.search(r"https://github\.com/([\w.-]+/[\w.-]+)/archive", text)
        if branch and place:
            url = f"https://api.github.com/repos/{place[1]}/commits?sha={branch[1]}&per_page=1"
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "SkyAgent"}), timeout=10) as reply:
                when = json.loads(reply.read(200_000))[0]["commit"]["committer"]["date"]
            return calendar.timegm(time.strptime(when, "%Y-%m-%dT%H:%M:%SZ"))
    return 0


def look() -> Update | None:
    """The newest version, if it is newer than this one. OSError without internet, ValueError if the note cannot be trusted."""
    request = urllib.request.Request(FEED, headers={"User-Agent": "SkyAgent", "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            raw = reply.read(65_537)
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 404:  # nothing was published yet
            return None
        raise
    if len(raw) > 65_536:
        raise ValueError("the note about the new version is too long")
    found = read(raw.decode("utf-8"), keys())
    return found if newer(found.version) else None


# -------------------------------------------------------------------- the installer


def folder() -> Path:
    return product.data_dir() / "updates"


def _state() -> dict[str, Any]:
    try:
        found = json.loads((folder() / "state.json").read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep(state: dict[str, Any]) -> None:
    folder().mkdir(parents=True, exist_ok=True)
    new = folder() / "state.new"
    new.write_text(json.dumps(state), encoding="utf-8")
    os.replace(new, folder() / "state.json")


def _file(update: Update) -> Path:
    return folder() / f"Setup-{update.version}.exe"


def _whole(path: Path, update: Update) -> bool:
    try:
        with path.open("rb") as file:
            return path.stat().st_size == update.size and hashlib.file_digest(file, "sha256").hexdigest() == update.sha256
    except OSError:
        return False


def get(update: Update, progress: Callable[[int], object] = lambda _: None, stopped: Callable[[], bool] = lambda: False) -> None:
    """``progress`` gets the percent. Raises OSError, ValueError or fetch.Stopped."""
    target = _file(update)
    if not _whole(target, update):
        for old in folder().glob("Setup-*"):  # of a version nobody needs any more
            if not old.name.startswith(target.name):
                with contextlib.suppress(OSError):
                    old.unlink()
        fetch.fetch(update.url, update.size, update.sha256, target, lambda done: progress(100 * done // update.size), stopped)
    if _state().get("note") != update.note:
        _keep({"note": update.note, "tries": 0})


def waiting() -> Update | None:
    """What was downloaded and is newer than this program. The signature is checked again: the file lay on the disk."""
    note = _state().get("note")
    if not isinstance(note, str) or not (trusted := keys()):
        return None
    try:
        update = read(note, trusted)
    except ValueError:
        return None
    return update if newer(update.version) and _file(update).is_file() else None


def tired(update: Update) -> bool:
    """Was it tried often enough by itself?"""
    state = _state()
    return state.get("note") == update.note and int(state.get("tries") or 0) >= MOST


def install(update: Update, again: bool) -> None:
    """Start the installer; this program must end now. ``again``: it is started once more afterwards."""
    path = _file(update)
    if not _whole(path, update):
        with contextlib.suppress(OSError):
            path.unlink()
        raise ValueError("the downloaded file was changed or is damaged; I get it once more")
    _keep({**_state(), "note": update.note, "tries": int(_state().get("tries") or 0) + 1, "from": product.VERSION})
    # Its own window with a bar if the user waits for it, nothing at all if the user has just quit.
    command = [str(path), "/SILENT" if again else "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/CLOSEAPPLICATIONS", "/UPDATE=1", f"/LOG={folder() / 'install.log'}"]
    if again:
        command.append(f"/AGAIN={sys.executable}")
    # What PyInstaller left in the surroundings of this process would confuse the new version.
    clean = {k: v for k, v in os.environ.items() if not k.startswith("_PYI")} | {"PYINSTALLER_RESET_ENVIRONMENT": "1"}
    with contextlib.suppress(OSError, AttributeError):
        winapi.kernel32.SetDllDirectoryW(None)
    subprocess.Popen(command, cwd=folder(), env=clean, close_fds=True, creationflags=0x00000008 | 0x00000200)  # on its own, without a console


def shutting_down() -> bool:
    """Is Windows being switched off? Then nothing is installed: it would be cut off in the middle."""
    return bool(winapi.user32.GetSystemMetrics(0x2000))


def at_start() -> bool:
    """True if an installer runs now, so that this start is over. Never in the way: any fault means a normal start."""
    if not possible() or not (folder() / "state.json").is_file():
        return False
    from .config import Settings

    try:
        update = waiting()
        if update is None or tired(update) or Settings.load().updates != "auto":
            return False
        install(update, again=True)
        return True
    except (OSError, ValueError):
        return False


def news() -> str:
    """Once after an installer ran: which version this is and what is new, or that it did not work."""
    state = _state()
    try:
        update = read(str(state.get("note")), keys())
    except ValueError:
        return ""
    if newer(update.version):
        if "from" not in state:
            return ""  # downloaded, but not installed yet
        _keep({k: v for k, v in state.items() if k != "from"})
        more = "I try it once more later." if not tired(update) else f"Please get it by hand: {PAGE or 'ask where you got this program'}."
        return f"The update to version {update.version} did not work, so I am still {product.VERSION}. {more}"
    for old in folder().glob("*"):
        with contextlib.suppress(OSError):
            old.unlink()
    if "from" not in state:  # the user installed it by hand meanwhile
        return ""
    return f"✓ I am version {product.VERSION} now." + (f" New:\n{update.notes}" if update.notes else "")
