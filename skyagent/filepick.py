"""Which file is meant, and giving it to a program: "the third latest screenshot", in the file explorer and in the window
"Open" that every program and every website uses for uploading.

A file is taken only by the words of the user, never by what a page says. The newest ones are found by their time on the
disk and not by looking at the window: that is quick, and right however the user has sorted the folder.
"""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import apps, files, inputs, modes, names, reading, screen, winapi
from .safety import Declined, Level, Risk, Unverified

if TYPE_CHECKING:
    from typing import Any as _Base

    from .inputs import Control
else:
    _Base = object

DIALOG, NAME_BOX, OPEN_BUTTON = "#32770", "1148", "1"  # the same in every language of Windows
REMEMBERED = 600.0  # seconds: "upload it" means the file that was chosen just before
_NTH = {w: i for i, both in enumerate(("first|1st", "second|2nd", "third|3rd", "fourth|4th", "fifth|5th", "sixth|6th", "seventh|7th", "eighth|8th", "ninth|9th", "tenth|10th"), 1) for w in both.split("|")}
_COUNT = {w: i for i, w in enumerate("two three four five six seven eight nine ten".split(), 2)}
_KIND = (r"(?:(?:pdf|word|excel|image|picture|video|zip) )?files?|screen ?shots?|screen captures?|pdfs?|pictures?|photos?|images?|pics|documents?|videos?|clips?|recordings?|songs?|spreadsheets?|presentations?|"
         r"invoices?|receipts?|bills?|statements?|contracts?|downloads?|zips?")
_PLACE = r"(?:from|in|on|of|under|inside|out of) (?:the |my )?(?:folder )?(?P<where>(?!(?:the )?(?:file|windows) explorer\b)[\w .&-]{2,40}?)(?: folder)?"
_WHICH = re.compile(
    rf"(?:the |my |a |an )*(?:(?:(?P<n>{'|'.join(_NTH)})[ -]+(?:to |from )?(?:the )?)?(?P<new>latest|last|newest|most recent|recent|oldest)(?: (?P<count>[2-9]|10|{'|'.join(_COUNT)}))? (?P<kind>{_KIND})|(?P<but>last but one) (?P<kind2>{_KIND}))"
    rf"(?: (?:that )?(?:i |you )?(?:have )?(?:just )?(?:took|taken|made|downloaded|saved|got))?(?: {_PLACE})?(?: (?:in|on|from) (?:the )?(?:file |windows )explorer)?", re.IGNORECASE)  # fmt: skip
_NAMED = re.compile(rf"(?:the |my |a |an )*(?P<kind>{_KIND}) (?:called|named|with the name) [\"“]?(?P<name>[\w .()&-]+?)[\"”]?(?: {_PLACE})?", re.IGNORECASE)
_FILE_NAME = re.compile(r"(?:the |my )?(?:file )?[\"“]?(?P<name>[\w()&-][\w .()&-]*?\.(?:png|jpe?g|gif|webp|bmp|heic|pdf|docx?|xlsx?|pptx?|csv|txt|md|mp[34]|mov|zip))[\"”]?", re.IGNORECASE)


_GOES_TO = re.compile(r"\b(?:go to|open|navigate to|from|in) (?:the |my )?(?P<where>screen ?shots?|downloads?|documents|pictures|desktop|videos|music)\b(?! (?:latest|from|called))", re.IGNORECASE)
_THAT_FILE = re.compile(r"\b(?:it|that|this|them|(?:the|this|that) (?:file|image|picture|photo|screenshot|document|pdf|video))\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Which:
    """Files as the user names them: the third latest screenshot is nth 3, count 1."""

    kind: str = ""
    nth: int = 1
    count: int = 1
    where: str = ""
    name: str = ""
    oldest: bool = False
    said: str = ""


@dataclass(frozen=True, slots=True)
class Act:
    do: str  # go: to a folder; mark: select the file; take: open, upload or attach it; keep: "select it"; press: the button of the window; page: "upload it", and no window has asked yet
    which: Which | None = None
    where: str = ""


def _made(m: re.Match[str]) -> Which:
    g = m.groupdict()
    kind, count = (g.get("kind") or g.get("kind2") or "file").lower(), (g.get("count") or "1").lower()
    nth = 2 if g.get("but") else _NTH.get((g.get("n") or "first").lower(), 1)
    return Which(kind, nth, _COUNT.get(count, int(count) if count.isdigit() else 1), (g.get("where") or "").strip(), (g.get("name") or "").strip(), (g.get("new") or "").lower() == "oldest", m[0].strip())


def which(text: str) -> Which | None:
    """The file that a piece of a sentence names, and nothing but the file."""
    text = text.strip(" .!?,")
    return _made(m) if (m := _WHICH.fullmatch(text) or _NAMED.fullmatch(text) or _FILE_NAME.fullmatch(text)) else None


def all_named(text: str) -> list[Which]:
    """Every file that a task names, in order: "upload the latest screenshot … and then the PDF called rules"."""
    found: list[tuple[int, Which]] = []
    for piece in re.finditer(r"(?:(?!\s+(?:and|then)\s+|[,;!?\n]|\.\s).)+", text, re.DOTALL):
        for pattern in (_WHICH, _NAMED, _FILE_NAME):
            for m in re.finditer(rf"\b(?:{pattern.pattern})(?=$|[\s,.;!?])", piece[0], re.IGNORECASE):
                one = _made(m)
                if one.where and _place_of(one.where) is None:  # "the latest screenshot in Instagram": no folder
                    one = Which(one.kind, one.nth, one.count, "", one.name, one.oldest, one.said)
                if not any(piece.start() + m.start() < at + len(w.said) and at < piece.start() + m.end() for at, w in found):
                    found.append((piece.start() + m.start(), one))
    folders = [(m.start(), m["where"]) for m in _GOES_TO.finditer(text)]
    return [w if w.where or w.name else Which(w.kind, w.nth, w.count, next((f for i, f in reversed(folders) if i < at), ""), w.name, w.oldest, w.said) for at, w in sorted(found, key=lambda x: x[0])]


# ------------------------------------------------------------ which one is it


def screenshots() -> Path | None:
    """Where Windows puts them; it lies in OneDrive on many computers."""
    with contextlib.suppress(ImportError, OSError):
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            if (p := Path(os.path.expandvars(str(winreg.QueryValueEx(k, "{B7BEDE81-DF94-4682-A7D8-57A52620B86F}")[0])))).is_dir():
                return p
    pictures = files.place("pictures")
    return next((p for p in (pictures / "Screenshots", pictures) if p.is_dir()), None) if pictures else None


def _place_of(name: str) -> Path | None:
    bare = re.sub(r"^(?:the |my )|(?: folder)$", "", name.strip(), flags=re.IGNORECASE)
    if re.fullmatch(r"screen ?shots?", bare, re.IGNORECASE):
        return screenshots()
    return files.folder(bare)


def _below(root: Path, deep: int) -> list[Path]:
    found: list[Path] = []
    for where, folders, every in os.walk(root):
        folders[:] = [f for f in folders if not f.startswith((".", "$")) and f.lower() not in ("node_modules", "appdata", "__pycache__")] if len(Path(where).relative_to(root).parts) < deep else []
        found += [p for f in every if not files.hidden(p := Path(where) / f)]
        if len(found) > 20_000:
            break
    return found


def find(wanted: Which) -> list[Path]:
    """The files that are meant; an error in plain words if there are none, or too few."""
    kind = "" if re.fullmatch(r"(?:files?|downloads?)", wanted.kind) else wanted.kind.replace("screen shot", "screenshot").replace("screen capture", "screenshot")
    if wanted.where:
        if (there := _place_of(wanted.where)) is None:
            raise ValueError(f"I find no folder called “{wanted.where}”.")
        roots = [there]
    elif "screenshot" in kind:
        roots = [p for p in (screenshots(),) if p]
    else:
        roots = [p for n in ("downloads", *(("pictures", "desktop") if re.search(r"photo|picture|image|pic", kind) else () if re.search("download", wanted.kind) else ("documents", "desktop"))) if (p := files.place(n)) and p.is_dir()]
    every = list(dict.fromkeys(p for r in roots for p in _below(r, 1 if wanted.where or "screenshot" in kind else 2)))
    where = " or ".join(r.name for r in roots) or "this computer"
    if wanted.name:
        plain = names.plain(wanted.name)
        some = [p for p in every if p.name.lower() == wanted.name.lower() or names.plain(p.stem) == plain] or [p for p in every if names.likeness(wanted.name, p.stem) > 0.86]
        if not some and not wanted.where:
            some = files.by_name(wanted.name, files.places())
        if not some:
            raise ValueError(f"I find no file called “{wanted.name}” in {where}.")
        return [max(some, key=lambda p: p.stat().st_mtime)]
    if "screenshot" in kind and any(re.fullmatch("screenshots", r.name, re.IGNORECASE) for r in roots):
        every = [p for p in every if p.suffix.lower() in reading.PICTURES]  # all in there are screenshots, whatever they are called
    elif kind:
        every = files.pick(every, kind)
    every.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=not wanted.oldest)
    chosen = every[wanted.nth - 1 : wanted.nth - 1 + wanted.count]
    if len(chosen) < wanted.count:
        raise ValueError(f"There {'is' if len(every) == 1 else 'are'} only {len(every) or 'no'} {wanted.kind.rstrip('s')}{'' if len(every) == 1 else 's'} in {where}.")
    return chosen


# --------------------------------------------------------- what is to be done

_POLITE = re.compile(r"^(?:(?:please|now|okay|ok|so|then|and|later|also|just|after that|can you|could you|you should|i want you to)[\s,]+)+|[\s,]+(?:please|now|for me|then|okay)$", re.IGNORECASE)
_IN_EXPLORER = r"(?: (?:in|on|with|using) (?:the )?(?:file |windows )?explorer)"
_GO = re.compile(rf"(?:go(?: in)?to|go to|open|show(?: me)?|navigate to|switch to) (?:the |my )?(?P<where>[\w .&-]{{2,40}}?)(?P<f> folder)?(?P<e>{_IN_EXPLORER})?", re.IGNORECASE)
_MARK = re.compile(r"(?:select|choose|pick|mark|highlight|click(?: on)?|take) (?P<what>.+)", re.IGNORECASE)
_TAKE = re.compile(r"(?:open|upload|attach|add|insert|use|double[- ]click(?: on)?) (?P<what>.+)", re.IGNORECASE)
_IT = r"(?:it|that|this|them|(?:the|this|that) (?:one|file|files|image|picture|photo|screenshot|document|pdf|video))"
_KEEP = re.compile(rf"(?:select|choose|pick|mark|click(?: on)?) {_IT}", re.IGNORECASE)
_PRESS = re.compile(rf"(?:open|upload|attach|add|insert|use|confirm)(?: {_IT})?(?: here| there)?", re.IGNORECASE)


def acts(text: str) -> list[Act]:
    """"Go to screenshots, select the third latest one and upload it": [go, mark, press]. [] if any part of it is something else."""
    found: list[Act] = []
    for piece in re.split(r"\s*[,;]\s*|\s*[.!?]+(?=\s|$)\s*|\s+(?:and|then)\s+", " ".join(text.split())):
        while (shorter := _POLITE.sub("", piece).strip()) != piece:
            piece = shorter
        if not piece:
            continue
        piece = re.sub(r"\b((?:latest|last|newest|oldest|recent)) one\b", rf"\1 {_kind_before(found)}", piece, flags=re.IGNORECASE)
        if (m := _MARK.fullmatch(piece)) and (one := which(m["what"])):
            found.append(Act("mark", one))
        elif (m := _TAKE.fullmatch(piece)) and (one := which(m["what"])):
            found.append(Act("take", one))
        elif _KEEP.fullmatch(piece):
            found.append(Act("keep"))
        elif _PRESS.fullmatch(piece):
            found.append(Act("press"))
        elif (m := _GO.fullmatch(piece)) and (m["f"] or m["e"] or re.fullmatch(r"(?:the )?(?:screen ?shots?|downloads?|documents|pictures|desktop|videos|music)", m["where"], re.IGNORECASE)):
            found.append(Act("go", where=m["where"].strip()))
        else:
            return []
    for i, act in enumerate(found):  # "go to Downloads and select the latest photo": the one in there
        folder = next((a.where for a in reversed(found[:i]) if a.do == "go"), "")
        if act.which and folder and not act.which.where:
            w = act.which
            found[i] = Act(act.do, Which(w.kind, w.nth, w.count, folder, w.name, w.oldest, w.said))
    return found


def _kind_before(found: list[Act]) -> str:
    where = next((a.where for a in reversed(found) if a.where), "")
    return "screenshot" if re.search(r"screen ?shot", where, re.IGNORECASE) else "file"


def open_dialog(observation: screen.Observation) -> screen.Element | None:
    """The box "File name" if the window in front asks for a file to be opened. Saving has another box: that is not meant."""
    if observation.window.class_name != DIALOG:
        return None
    return next((e for e in observation.elements if e.automation_id == NAME_BOX and (e.editable or e.kind == "edit")), None)


def _row(observation: screen.Observation, path: Path) -> screen.Element | None:
    """The line of a file in the file explorer, which shows names with or without their ending."""
    return next((e for e in observation.elements if e.kind == "listitem" and e.name.strip().lower() in (path.name.lower(), path.stem.lower())), None)


def _told(paths: list[Path], wanted: Which | None) -> str:
    what = " and ".join(f"“{p.name}”" for p in paths[:3]) + (f" and {len(paths) - 3} more" if len(paths) > 3 else "")
    said = re.sub(r"^(?:the|my|a|an) ", "", wanted.said, flags=re.IGNORECASE) if wanted and not wanted.name else ""
    return f"{what} ({f'the {said}, ' if said else ''}from {paths[0].parent.name})"


class FilePick(_Base):
    """Part of the agent."""

    _files_kept: tuple[float, list[Path], str] = (0.0, [], "")  # when, which files, and how they were called
    _folder_kept: tuple[float, str] = (0.0, "")
    _files_given: int = 0  # how many files of this task a window has got

    def _dialog_in_front(self) -> bool:
        front = winapi.root_window(winapi.foreground_window())
        hwnd = self.host.target_window() if self.host.own_window(front) else front
        return bool(hwnd) and winapi.class_name(hwnd) == DIALOG

    def _back_in_front(self, control: Control) -> bool:
        """The window "Open" is still wanted, but for a moment something else is in front, as when it has just changed its folder."""
        ends = time.monotonic() + 3
        while not (there := self._dialog_in_front()) and self._expected and self._window_there(self._expected) and time.monotonic() < ends:
            control.sleep(0.1)
        return there

    def _recent_files(self) -> list[Path]:
        at, paths, _ = self._files_kept
        return [p for p in paths if p.is_file()] if time.monotonic() - at < REMEMBERED else []

    def _file_wish(self, task: str) -> list[Act] | None:
        """Is this only about choosing a file? What needs a page as well ("open Instagram, upload …") is a longer task."""
        found = acts(task)
        if not found or self.mode != modes.DRIVE:
            return None
        if self._dialog_in_front():
            return found
        if all(a.do in ("press", "keep") for a in found):
            return [Act("page", where=task)] if found[-1].do == "press" and self._recent_files() and re.search(r"\b(?:upload|attach|add|insert|use)\b", task, re.IGNORECASE) else None
        if found[-1].do == "press" or any(a.do == "take" and re.search(r"\b(?:upload|attach|add|insert|use)\b", task, re.IGNORECASE) for a in found):
            return None
        if files.wish(task):  # "open the newest PDF in Downloads" has its own way
            return None
        return found if any(a.which for a in found) or re.search(r"\bexplorer\b", task, re.IGNORECASE) else None

    def _pick_files(self, wish: list[Act], control: Control, steps: list[str]) -> Any:
        from .agent import RunResult

        done: list[str] = []
        for act in wish:
            control.checkpoint()
            dialog = self._dialog_in_front()
            if act.do == "go":
                self._folder_kept = (time.monotonic(), act.where)
                done.append(self._dialog_folder(self._folder(act.where), control) if dialog else self._explorer(self._folder(act.where), [], control))
            elif act.do == "page":
                return self._run_job(act.where, control, steps) or self._needs_task_ai(act.where, sure=True)
            elif act.do == "keep":
                if not self._dialog()[2].strip():
                    raise LookupError("no file is chosen yet. Say for example “select the latest screenshot”")
                done.append("kept the file that stands there")
            elif act.do == "press":
                done.append(self._dialog_press(control))
            else:
                assert act.which is not None
                wanted = self._in_that_folder(act.which)
                paths = find(wanted)
                self._files_kept = (time.monotonic(), paths, wanted.said)
                if dialog:
                    done.append(self._give(paths, wanted, control, act.do == "take"))
                elif act.do == "take":
                    if paths[0].suffix.lower() in reading.PICTURES | reading.READABLE | {".mp3", ".mp4", ".wav", ".m4a"}:
                        self._opened = apps.open_file(paths[0])
                        done.append(f"opened {_told(paths[:1], wanted)}")
                    else:
                        done.append(f"found {_told(paths, wanted)}. It is no document, so I did not open it")
                else:
                    done.append(self._explorer(paths[0].parent, paths, control))
                    done[-1] = f"selected {_told(paths, wanted)}" if done[-1].startswith("selected") else done[-1]
            steps.append(done[-1])
            self.host.status(done[-1][:160])
        said = ". Then I ".join(done)
        return RunResult(said[:1].upper() + said[1:] + ".", True, steps)

    def _folder(self, name: str) -> Path:
        if (there := _place_of(name)) is None or not there.is_dir():
            raise ValueError(f"I find no folder called “{name}”.")
        return there

    def _in_that_folder(self, wanted: Which) -> Which:
        """"Go to Downloads" - "select the latest photo": the one in the folder that is open."""
        at, folder = self._folder_kept
        if wanted.where or not folder or time.monotonic() - at > REMEMBERED:
            return wanted
        if "screenshot" in wanted.kind.replace(" ", "") and not re.search(r"screen ?shot", folder, re.IGNORECASE):
            return wanted
        return Which(wanted.kind, wanted.nth, wanted.count, folder, wanted.name, wanted.oldest, wanted.said)

    def _explorer(self, folder: Path, paths: list[Path], control: Control) -> str:
        """The folder in the file explorer; with a file in it that is selected."""
        if not paths:
            self._opened = apps.show_folder(self.app_index, folder)
            return f"opened the folder {folder.name}"
        before = {w.hwnd for w in winapi.app_windows()}
        winapi.user32.AllowSetForegroundWindow(-1)
        subprocess.Popen(f'explorer.exe /select,"{paths[0]}"')
        ends = time.monotonic() + 12
        while time.monotonic() < ends:
            time.sleep(0.3)
            for w in winapi.app_windows():
                if w.process != "explorer.exe" or folder.name.lower() not in w.title.lower():
                    continue
                if w.hwnd not in before or time.monotonic() > ends - 9 and w.hwnd == winapi.root_window(winapi.foreground_window()):  # usually a new window comes
                    winapi.focus_window(w.hwnd, timeout=1.5)
                    self._opened = w.hwnd
                    new = w.hwnd not in before
                    seen = self._until(lambda o: (e := _row(o, paths[0])) and e.selected, control, 2 if new else 0.1)[1]
                    if not seen and not new:
                        continue  # an older window with the same folder: the one with the file is still coming
                    self._expected = w.hwnd
                    for i, path in enumerate(paths):  # the explorer selects only one, and sometimes shows the folder without that
                        if i or not seen:
                            self._select_row(path, control, i > 0)
                    return "selected"
        raise Unverified(f"I asked the file explorer for “{paths[0].name}”, but no window came")

    def _select_row(self, path: Path, control: Control, as_well: bool) -> None:
        row = _row(self._observe(), path)
        if row is None:
            raise Unverified(f"I opened {path.parent.name}, but I do not see “{path.name}” there")
        self.host.point(*row.center)
        if as_well:
            inputs.click_as_well(*row.center, control)
        else:
            inputs.click(*row.center, control)
        if not self._until(lambda o: (e := _row(o, path)) and e.selected, control, 3)[1]:
            raise Unverified(f"I opened {path.parent.name}, but I cannot see that “{path.name}” is selected")

    # --------------------------------------------------- the window "Open"

    def _dialog(self) -> tuple[int, tuple[int, int], str, tuple[int, int] | None]:
        """The window that asks for a file: its number, where its box is, what stands in it, where its button is."""
        front = winapi.root_window(winapi.foreground_window())
        front = self.host.target_window() if self.host.own_window(front) else front
        if front and winapi.class_name(front) == DIALOG and (edit := winapi.box_in(front, int(NAME_BOX), "ComboBoxEx32")):  # at once; looking at the whole window takes seconds
            self._expected = front
            button = winapi.user32.GetDlgItem(front, int(OPEN_BUTTON))
            return front, winapi.window_rect(edit).center, winapi.control_text(edit), winapi.window_rect(button).center if button else None
        now = self._observe()
        box = open_dialog(now)
        if box is None:
            raise LookupError("this window does not ask for a file")
        self._expected = now.window.hwnd
        press = next((e for e in now.elements if e.automation_id == OPEN_BUTTON and e.kind in ("button", "splitbutton")), None)
        return now.window.hwnd, box.center, next((e.value for e in now.elements if e.automation_id == NAME_BOX and e.value), ""), press.center if press else None

    def _in_name_box(self, words: str, control: Control, enter: bool) -> None:
        _, (x, y), _, _ = self._dialog()
        self.host.point(x, y)
        inputs.click(x, y, control)
        inputs.press("ctrl+a", control)
        inputs.type_text(words, control)
        ends = time.monotonic() + 2
        while self._dialog()[2].strip() != words and time.monotonic() < ends:  # Windows may still be finishing the word by itself
            control.sleep(0.1)
        if enter:
            inputs.press("enter", control)

    def _dialog_folder(self, folder: Path, control: Control) -> str:
        self._in_name_box(str(folder), control, True)
        ends = time.monotonic() + 3
        while self._dialog_in_front() and self._dialog()[2].strip() == str(folder) and time.monotonic() < ends:  # empty again: it went there
            control.sleep(0.1)
        control.sleep(0.2)
        if not self._dialog_in_front():
            raise Unverified(f"I went to {folder.name}, but the window for choosing the file is gone")
        return f"opened the folder {folder.name} in the window for choosing a file"

    def _give(self, paths: list[Path], wanted: Which | None, control: Control, take: bool) -> str:
        """The file into the window "Open". take: and press its button; else it only stands there, for "upload it"."""
        hwnd = self._dialog()[0]
        if not take or len(paths) > 1:
            self._dialog_folder(paths[0].parent, control)
            self._in_name_box(" ".join(f'"{p.name}"' for p in paths) if len(paths) > 1 else paths[0].name, control, take)
        else:
            self._in_name_box(str(paths[0]), control, True)
        if not take:
            return f"chose {_told(paths, wanted)}. Say “upload it” and I press Open"
        self._dialog_closed(hwnd, control)
        return f"chose the file {_told(paths, wanted)} in the window “Open”"

    def _dialog_press(self, control: Control) -> str:
        hwnd, _, words, button = self._dialog()
        words = words.strip(' "')
        if not words:
            raise LookupError("no file is chosen yet. Say for example “select the latest screenshot”")
        if button is None:
            inputs.press("enter", control)
        else:
            self.host.point(*button)
            inputs.click(*button, control)
        self._dialog_closed(hwnd, control)
        return f"gave “{words[:80]}” to the page"

    def _dialog_closed(self, hwnd: int, control: Control) -> None:
        ends = time.monotonic() + 6
        while time.monotonic() < ends:
            control.sleep(0.25)
            if not self._window_there(hwnd):
                self._expected = 0
                return
        now = self._observe()
        words = next((t for _, t in now.texts if len(t) > 15), "")
        raise Unverified("The window for choosing the file is still open" + (f". It says: {words[:120]}" if words else ""))

    def _window_there(self, hwnd: int) -> bool:
        return bool(winapi.user32.IsWindow(hwnd) and winapi.user32.IsWindowVisible(hwnd))

    # ---------------------------------------------------- in a longer task

    def _file_for_task(self, said: str, control: Control) -> str:
        """A page in a task asks for a file: the one that the task names, or the one of just before, or the user is asked."""
        wanted = all_named(said)
        one = wanted[min(self._files_given, len(wanted) - 1)] if wanted else None
        self._files_given += 1
        question = "Which file shall I take? Say for example “the third latest screenshot”, or the name of the file."
        if one is not None:
            try:
                paths = find(one)
            except ValueError as error:
                question = f"{error} Which file shall I take?"
            else:
                self._files_kept = (time.monotonic(), paths, one.said)
                return self._give(paths, one, control, True)
        elif (kept := self._recent_files()) and _THAT_FILE.search(said):  # only if they speak of it: another file must never go out by mistake
            return self._give(kept, None, control, True)
        for _ in range(6):
            answer = self._question(question, words=True).strip()
            if re.fullmatch(r"\W*(?:cancel|stop|no|none|nothing|never ?mind|leave it)\W*", answer, re.IGNORECASE):
                break
            found = acts(answer) or ([Act("take", w)] if (w := which(answer)) else [])
            if not found and len(close := files.look_for(re.sub(r"^(?:the|my|a) ", "", answer, flags=re.IGNORECASE), patience=6, stopped=lambda: control.stopped)) > 0:
                self._confirm(Risk(Level.ALLOW, f"takes the file “{close[0][0].name}” from {close[0][0].parent.name}"))
                return self._give([close[0][0]], None, control, True)
            try:
                result = self._pick_files(found, control, []) if found else None
            except (ValueError, LookupError) as error:
                question = f"{error} Which file shall I take?"
                continue
            if result is None:
                question = f"I did not understand “{answer[:60]}”. Say for example “the latest screenshot”, or the name of the file."
            elif not self._dialog_in_front() and (found[-1].do not in ("go", "mark") or not self._back_in_front(control)):
                return str(result.summary).rstrip(".")
            else:
                question = f"{result.summary} Shall I take it?" if self._recent_files() and found[-1].do == "mark" else f"{result.summary} Which file?"
                if found[-1].do == "mark" and re.match(r"\W*(?:yes|yeah|ok(?:ay)?|sure|upload|open|take|do)\b", self._question(question, words=True), re.IGNORECASE):
                    return self._dialog_press(control)
        raise Declined("No file was chosen", final=True)
