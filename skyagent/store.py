"""Things the user asked to remember: notes for single apps, and routines."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import apps

MAX_APPS, MAX_NOTES, MAX_NOTE = 10, 5, 200
MAX_ROUTINES = 40


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def _line(text: str, limit: int) -> str:
    return " ".join(re.sub(r"[\x00-\x1f\x7f]+", " ", text).split())[:limit].strip()


# ----------------------------------------------------------------------- notes

_ADD_NOTE = re.compile(
    r"(?:please )?(?:remember|note|add a note|make a note|take a note|save a note)(?: that)? (?:for|in|about) (?P<rest>.+)",
    re.IGNORECASE | re.DOTALL,
)
_FORGET_NOTES = re.compile(
    r"(?:forget|delete|clear|remove) (?:the |my |all )*notes? (?:for|in|about) (?P<app>.+)", re.IGNORECASE
)
_LIST_NOTES = re.compile(r"(?:show|list|read|what are)(?: me)? (?:my |the |all )*(?:app )?notes", re.IGNORECASE)


class Notes:
    """Short standing instructions that only apply while one app or site is in front."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def all(self) -> dict[str, list[str]]:
        return {str(k): [str(n) for n in v] for k, v in _load(self.path).items() if isinstance(v, list)}

    def replace(self, notes: dict[str, list[str]]) -> None:
        clean: dict[str, list[str]] = {}
        for app, lines in list(notes.items())[:MAX_APPS]:
            kept = [n for n in (_line(x, MAX_NOTE) for x in lines) if n][:MAX_NOTES]
            if _line(app, 40) and kept:
                clean[_line(app, 40)] = kept
        _save(self.path, clean)

    def add(self, app: str, note: str) -> str:
        notes = self.all()
        key = next((k for k in notes if k.lower() == app.lower()), _line(app, 40))
        if key not in notes and len(notes) >= MAX_APPS:
            raise ValueError(f"There are already notes for {MAX_APPS} apps. Remove one first.")
        lines = notes.setdefault(key, [])
        if len(lines) >= MAX_NOTES:
            raise ValueError(f"There are already {MAX_NOTES} notes for {key}. Remove one in Settings first.")
        lines.append(_line(note, MAX_NOTE))
        self.replace(notes)
        return f"Noted for {key}: {lines[-1]}"

    def matching(self, title: str, process: str) -> list[str]:
        """The notes for the window in front, by whole words in its title or program name."""
        where = f" {re.sub(r'[^a-z0-9]+', ' ', f'{title} {process}'.lower())} "
        found: list[str] = []
        for app, lines in self.all().items():
            name = re.sub(r"[^a-z0-9]+", " ", app.lower()).strip()
            program = apps.browser_key(app)
            if (name and f" {name} " in where) or (program and process == apps.BROWSERS[program][0]):
                found += lines
        return found

    def command(self, text: str) -> str | None:
        """Handle 'remember for Gmail: ...' and friends; None if it is something else."""
        text = text.strip().rstrip(".")
        if _LIST_NOTES.fullmatch(text):
            notes = self.all()
            return "\n".join(f"{a}: {n}" for a, lines in notes.items() for n in lines) or "There are no app notes yet."
        if match := _FORGET_NOTES.fullmatch(text):
            notes = self.all()
            key = next((k for k in notes if k.lower() == match["app"].strip().lower()), None)
            if key is None:
                return f"There are no notes for {match['app'].strip()}."
            del notes[key]
            self.replace(notes)
            return f"Removed the notes for {key}."
        if match := _ADD_NOTE.fullmatch(text):
            split = _split_app(match["rest"].strip())
            return self.add(*split) if split else None
        return None


def _split_app(rest: str) -> tuple[str, str] | None:
    """'Gmail: sign as H' / 'Gmail sign as H' -> ('Gmail', 'sign as H')."""
    if match := re.match(r"([^:,]{1,40})[:,]\s*(\S.*)", rest, re.DOTALL):
        if len(match[1].split()) <= 3:
            return match[1].strip(), match[2]
    known = {*apps.WEB_APPS, *apps.ALIASES, *apps.BUILTINS, "notepad"}
    known |= {name for _, *names in apps.BROWSERS.values() for name in names}
    for name in sorted(known, key=len, reverse=True):
        if len(name) > 1 and rest.lower().startswith(name + " "):
            return rest[: len(name)], rest[len(name) :].strip()
    return None  # not clearly an app: "remember in the morning to ..." is for the planner


# -------------------------------------------------------------------- routines

_NAME = r"[\"“']?(?P<name>[\w' -]{2,40}?)[\"”']?"
_SAVE_ROUTINE = re.compile(
    rf"(?:please )?(?:save|remember|keep) (?:that|this|it) as (?:(?:a |my )?routine (?:called |named )?{_NAME}"
    rf"|(?:a |the |my )?{_NAME.replace('name', 'name2')} routine)",
    re.IGNORECASE,
)
_RUN_ROUTINE = re.compile(
    rf"(?:please )?(?:run|do|start|play) (?:the |my )?(?:routine {_NAME}|{_NAME.replace('name', 'name2')} routine)",
    re.IGNORECASE,
)
_DELETE_ROUTINE = re.compile(
    rf"(?:please )?(?:delete|forget|remove) (?:the |my )?(?:routine {_NAME}|{_NAME.replace('name', 'name2')} routine)",
    re.IGNORECASE,
)
_LIST_ROUTINES = re.compile(r"(?:show|list|what are)(?: me)? (?:my |the |all )*routines|my routines", re.IGNORECASE)


def _named(match: re.Match[str]) -> str:
    return " ".join((match["name"] or match["name2"]).lower().split())


class Routines:
    """Tasks saved under a name. Known steps are replayed without asking the model."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def all(self) -> dict[str, dict[str, Any]]:
        return {k: v for k, v in _load(self.path).items() if isinstance(v, dict) and v.get("task")}

    def save(self, name: str, task: str, actions: list[dict[str, Any]] | None) -> None:
        routines = self.all()
        if name not in routines and len(routines) >= MAX_ROUTINES:
            raise ValueError(f"There are already {MAX_ROUTINES} routines. Delete one first.")
        routines[name] = {"task": task, "actions": actions}
        _save(self.path, routines)

    def find(self, text: str) -> str | None:
        """The routine meant by 'run my morning setup routine', 'run morning setup' or its bare name."""
        text = text.strip().rstrip(".!")
        routines = self.all()
        match = _RUN_ROUTINE.fullmatch(text)
        if match:
            return _named(match)
        plain = " ".join(text.lower().split())
        plain = re.sub(r"^(?:please )?(?:run |do |start )?(?:the |my )?", "", plain)
        return plain if plain in routines else None

    @staticmethod
    def to_save(text: str) -> str | None:
        match = _SAVE_ROUTINE.fullmatch(text.strip().rstrip(".!"))
        return _named(match) if match else None

    def command(self, text: str) -> str | None:
        """Listing and deleting. Saving and running need the agent."""
        text = text.strip().rstrip(".!")
        if _LIST_ROUTINES.fullmatch(text):
            return "\n".join(f"{n}: {r['task'][:120]}" for n, r in self.all().items()) or (
                "There are no routines yet. After a task, say “save that as a routine called …”."
            )
        if match := _DELETE_ROUTINE.fullmatch(text):
            routines = self.all()
            name = _named(match)
            if name not in routines:
                return f"There is no routine called {name}."
            del routines[name]
            _save(self.path, routines)
            return f"Deleted the routine {name}."
        return None
