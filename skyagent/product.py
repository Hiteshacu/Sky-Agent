"""What makes this copy a product: its name, version, and the server it works with.

A build for customers contains a small file, product.json, next to this module:
    {"name": "...", "server": "https://api.example.com", "support": "help@example.com", "privacy": "https://..."}
Without it this is the developer version, which uses your own AI keys.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

VERSION = "0.15.0"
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
INSTALLED = bool(getattr(sys, "frozen", False))
# The address customers' requests go to. Only https, except for a test on this very PC.
SERVER = (_info.get("server") or ("" if INSTALLED else os.environ.get("SKY_SERVER", ""))).rstrip("/")
if SERVER and not SERVER.startswith(("https://", "http://127.0.0.1:")):
    SERVER = ""


def data_dir() -> Path:
    """Installed: the user's own profile, because the program folder is read-only for them."""
    if INSTALLED:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / "".join(c for c in NAME if c.isalnum() or c in " -_").strip()
    return Path(__file__).resolve().parent.parent / "data"
