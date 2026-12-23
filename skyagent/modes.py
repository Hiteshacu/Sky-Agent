"""The four ways Sky Agent can work, and the words that switch between them."""

from __future__ import annotations

import re

DRIVE, BACKGROUND, GUIDE, DRY_RUN = "drive", "background", "guide", "dry-run"
NAMES = {DRIVE: "Drive", BACKGROUND: "Background", GUIDE: "Guide", DRY_RUN: "Dry run"}
EXPLAIN = {
    DRIVE: "I use your real mouse and keyboard.",
    BACKGROUND: "I press buttons and fill fields without your mouse or keyboard, so you can keep working.",
    GUIDE: "I explain and draw on the screen; you do the clicking.",
    DRY_RUN: "I only show what I would do.",
}
_SPOKEN = {
    "drive": DRIVE, "driving": DRIVE, "normal": DRIVE, "control": DRIVE,
    "background": BACKGROUND, "guide": GUIDE, "guided": GUIDE, "teach": GUIDE, "teaching": GUIDE,
    "dry run": DRY_RUN, "dry-run": DRY_RUN, "dryrun": DRY_RUN, "preview": DRY_RUN,
}  # fmt: skip
_WORDS = "|".join(sorted(_SPOKEN, key=len, reverse=True))
_SWITCH = re.compile(
    rf"(?:(?:please )?(?:switch|change|go)(?: back)? (?:to|into) |use |start |turn on |enter )?(?:the )?({_WORDS}) mode(?: on| please)?"
)
_ONCE = re.compile(
    r"(?P<b>in (?:the )?background)[,:]?\s+(?P<btask>\S.*)|(?P<d>dry[- ]run|preview)\s*[,:]\s*(?P<dtask>\S.*)",
    re.IGNORECASE | re.DOTALL,
)


def switch(text: str) -> str | None:
    """'guide mode', 'switch to background mode' -> the mode; None for anything else."""
    match = _SWITCH.fullmatch(" ".join(text.lower().strip(" .!").split()))
    return _SPOKEN[match[1]] if match else None


def once(text: str) -> tuple[str, str] | None:
    """'in the background, open X' -> (mode, 'open X'): that mode for this task only."""
    match = _ONCE.fullmatch(text.strip())
    if not match:
        return None
    return (BACKGROUND, match["btask"]) if match["b"] else (DRY_RUN, match["dtask"])
