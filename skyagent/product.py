"""What makes this copy a product: its name, version, and the server it works with.

A build for customers contains a small file, product.json, next to this module:
    {"name": "...", "server": "https://api.example.com", "support": "help@example.com", "privacy": "https://...",
     "updates": "https://.../update.json"}
Without it this is the developer version, which uses your own AI keys.
"""

from __future__ import annotations

import json
import os
import sys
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


def data_dir() -> Path:
    """Installed: the user's own profile, because the program folder is read-only for them."""
    if INSTALLED:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / "".join(c for c in NAME if c.isalnum() or c in " -_").strip()
    return Path(__file__).resolve().parent.parent / "data"
