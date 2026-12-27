"""What makes this copy a product: its name, version, and the server it works with.

A build for customers contains a small file, product.json, next to this module:
    {"name": "...", "server": "https://api.example.com", "support": "help@example.com", "privacy": "https://...",
     "updates": "https://.../update.json"}
Without it this is the developer version, which uses your own AI keys.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

VERSION = "0.16.0"
# Off: everything is understood and written on this PC (offline.py, brain.py), no AI service is asked and no key is
# needed. On: the online services in providers.py do the thinking again; all of that is still here.
ONLINE_AI = False


def _load() -> dict[str, str]:
    try:
        data = json.loads((Path(__file__).with_name("product.json")).read_text(encoding="utf-8"))
        return {k: str(v).strip() for k, v in data.items()}
    except (OSError, ValueError, AttributeError):
        return {}


_info = _load()
NAME = _info.get("name") or "Sky Agent"
SUPPORT = _info.get("support", "")
PRIVACY = _info.get("privacy", "")
VERSION = _info.get("version") or VERSION  # only for trying out updates
UPDATES = _info.get("updates", "")  # where the note about the newest version lies, if not at the usual place; see updates.py
UPDATE_KEY = _info.get("update_key", "")  # one more public key that may sign updates
INSTALLED = bool(getattr(sys, "frozen", False))
# The address customers' requests go to. Only https, except for a test on this very PC.
SERVER = (_info.get("server") or ("" if INSTALLED else os.environ.get("SKY_SERVER", ""))).rstrip("/")
if SERVER and not SERVER.startswith(("https://", "http://127.0.0.1:")):
    SERVER = ""
if not UPDATES.startswith(("https://", "http://127.0.0.1:")):
    UPDATES = ""


def made() -> str:
    """From when this copy of the code is, such as "27 Dec 2026 18:40 (90b11aa)"; "" if nobody can tell. Copies look the same from
    outside, and an old one was tried again and again as if it were the new one."""
    here = Path(__file__).resolve().parent
    if INSTALLED:
        return ""
    if (here.parent / ".git").exists():
        try:
            return subprocess.run(["git", "-C", str(here.parent), "log", "-1", "--date=format-local:%d %b %Y %H:%M", "--format=%cd (%h)"], capture_output=True, text=True, timeout=5,
                                  stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()  # fmt: skip
        except (OSError, ValueError, subprocess.SubprocessError):
            return ""
    try:
        text = (here / "made.txt").read_text(encoding="utf-8").strip()  # filled in by GitHub when it packs the ZIP file, see .gitattributes
        seconds, short = text.split()
        return time.strftime("%d %b %Y %H:%M", time.localtime(int(seconds))) + f" ({short})"
    except (OSError, ValueError):
        return ""


def data_dir() -> Path:
    """Installed: the user's own profile, because the program folder is read-only for them."""
    if INSTALLED:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / "".join(c for c in NAME if c.isalnum() or c in " -_").strip()
    return Path(__file__).resolve().parent.parent / "data"
