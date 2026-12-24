"""Work with files: sort, move, rename, zip, find, and take it back again.

The plan is made by code from the real names and shown first. Nothing is ever deleted or written over; every move is
written down, so that "undo" brings all of it back. An AI only helps where a file has to be read (its date, its company)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import time
import zipfile
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from . import dates, names, reading

MOST = 3000  # files in one go
KEPT = 10  # pieces of work that can be taken back
_KNOWN = {
    "desktop": ("Desktop", "Desktop"), "documents": ("Personal", "Documents"), "downloads": ("{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
    "pictures": ("My Pictures", "Pictures"), "music": ("My Music", "Music"), "videos": ("My Video", "Videos"),
}  # fmt: skip
_CALLED = {"download": "downloads", "document": "documents", "my documents": "documents", "photos": "pictures", "picture": "pictures", "images": "pictures", "video": "videos", "movies": "videos", "screen": "desktop"}
KINDS: dict[str, tuple[str, set[str]]] = {
    "Pictures": (r"pictures?|photos?|images?|pics", reading.PICTURES | {".heic", ".svg", ".raw", ".psd", ".ico", ".avif"}),
    "PDF": (r"pdfs?", {".pdf"}),
    "Documents": (r"documents|word (?:files?|documents?)|texts?|text files?", {".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".epub"}),
    "Spreadsheets": (r"spreadsheets?|excel(?: files?| sheets?)?|csvs?|tables?", {".xls", ".xlsx", ".xlsm", ".csv", ".tsv", ".ods"}),
    "Presentations": (r"presentations?|slides?|power\s?points?(?: files?)?", {".ppt", ".pptx", ".odp", ".key"}),
    "Videos": (r"videos?|movies?|films?|clips?", {".mp4", ".mov", ".mkv", ".avi", ".webm", ".wmv", ".m4v"}),
    "Music": (r"music|songs?|audio(?: files?)?|recordings?|mp3s?", {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".wma"}),
    "Archives": (r"archives?|zips?|zip files?", {".zip", ".rar", ".7z", ".tar", ".gz"}),
    "Programs": (r"programs?|installers?|apps?|setups?", {".exe", ".msi", ".msix", ".appx", ".apk", ".dmg", ".iso"}),
    "Code": (r"code(?: files?)?|scripts?", {".py", ".js", ".ts", ".html", ".css", ".java", ".c", ".cpp", ".cs", ".sql", ".json", ".xml", ".ipynb", ".sh", ".bat", ".ps1"}),
}  # fmt: skip
_PAPERS = {"invoice": r"invoice|\binv[-_ ]?\d|bill|rechnung|facture", "receipt": r"receipt|\brcpt|quittung|kassenbon|\bpaid (?:by|with|in) (?:card|cash)", "screenshot": r"screen\s?-?shot|screen capture|snip|bildschirmfoto", "statement": r"statement", "contract": r"contract|agreement", "resume": r"resume|\bcv\b", "ticket": r"ticket|boarding"}
_LEAVE = {".lnk", ".url", ".ini", ".tmp", ".crdownload", ".part", ".partial", ".download", ".db", ".sys"}  # shortcuts, and downloads that are still running


def place(name: str) -> Path | None:
    """Desktop, Documents, Downloads …, also when they lie in OneDrive."""
    key = name.strip().lower().removesuffix(" folder").removeprefix("my ").removeprefix("the ")
    key = _CALLED.get(key, key)
    if key not in _KNOWN:
        return None
    entry, plain = _KNOWN[key]
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return Path(os.path.expandvars(str(winreg.QueryValueEx(k, entry)[0])))
    except (ImportError, OSError):
        return Path.home() / plain


def places() -> list[Path]:
    return [p for n in _KNOWN if (p := place(n)) is not None and p.is_dir()]


# ------------------------------------------------------------- what is wanted


@dataclass
class Wish:
    do: str  # sort, move, copy, rename, zip, unzip, same, biggest, count, find, latest, undo, folder
    where: str = ""  # Downloads, or the name of a folder
    what: str = ""  # which files: invoices, PDF, "from last week"
    to: str = ""  # the folder they go to
    by: str = "type"
    pattern: str = ""  # of the new names
    plan_only: bool = False
    text: str = ""


_START = r"^(?:(?:please|now|okay|ok|hey|sky|so|then|and|just|can you|could you|will you|would you|i (?:want|need) you to|i(?:'d| would) like you to|help me(?: to)?|let'?s)[\s,]+)*"
_END = r"[\s.!?]*$"
_SPOT = r"(?:(?:in|on|from|of|inside|at) )(?:the |my |a )?(?P<where>(?:desktop|downloads?|(?:my )?documents?|pictures?|photos|images|music|videos?|movies)(?: folder)?|folder (?:called |named )?[\"“]?[\w .&-]+?[\"”]?|[\w .&-]+? folder)"
_THINGS = r"(?P<what>(?:(?:all|every|any)(?: of)?(?: the| my)? |the |my |these |those |loose |old |recent |new )*(?:[\w.'-]+ ){0,3}?(?:files?|stuff|things|everything|items?|mess|folder|pdfs?|pictures?|photos?|images?|screenshots?|invoices?|receipts?|bills?|documents?|videos?|movies|songs|music|spreadsheets?|presentations?|slides|zips?|archives?|installers?|excel files?|statements?|contracts?|tickets?|recordings?|csvs?)(?: files?)?(?: (?:from|of) (?:today|yesterday|this week|last week|this month|last month|this year|last year|\d{4}|(?:january|february|march|april|may|june|july|august|september|october|november|december)(?: \d{4})?))?(?: older than \w+ (?:days?|weeks?|months?|years?))?(?: (?:with|containing) [\"“]?[\w .-]+?[\"”]? in (?:the|their) names?)?)"
_FOLDER = r"(?:a |the |my |one )?(?:new )?(?:folder |subfolder )?(?:(?:called|named|for) )?[\"“]?(?P<to>[\w .&()-]+?)[\"”]?(?: folder)?"
_OWN = r"(?:resume|résumé|cv|passport|certificates?|marks? ?(?:sheet|card)s?|licen[cs]e|assignments?|homework|project report|thesis|essay|cover letter|id card|tickets?|payslips?|salary slips?|bank statements?|contracts?|invoices?|receipts?|lecture notes|notes file)"
_PLAN = re.compile(r"[,.;]?\s*(?:and |but )?(?:first )?(?:(?:tell|show|give|explain)(?: to)? me (?:the|your|a) plan(?: first| before\b.*)?|(?:only |just )?(?:make|show) (?:me )?a plan(?: first)?|(?:do not|don'?t) (?:move|delete|touch|change) anything(?: yet| before\b.*)?|(?:do not|don'?t) delete anything|(?:nothing|not) (?:should be|is) deleted)", re.IGNORECASE)
_NO_DELETE = re.compile(r"^[,.;]?\s*(?:and |but )?(?:do not|don'?t) delete anything$", re.IGNORECASE)
_BY = r"(?: (?:in)?to (?:sub)?folders?)?(?:,? (?:by|per|according to) (?P<by>(?:file )?(?:type|kind|extension|date|month|year|day|size|name|letter|topic|subject|project|company|customer|client)))?(?: (?:in)?to (?:sub)?folders?)?(?: (?:by|per) (?P<by2>type|kind|date|month|year|topic|subject|project|company|customer|client))?"
_WAYS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((do, re.compile(_START + rf"(?:{words})" + _END, re.IGNORECASE)) for do, words in (
    ("undo", r"(?:undo|take back|reverse|revert) (?:the |that |my |your )?(?:last )?(?:sorting|moving|renaming|tidying|clean(?:ing)?[- ]?up|sort|move|rename|file \w+)(?: (?:of|in|on) .{2,40})?|(?:put|move|bring) (?:the|all(?: the)?|my) files back(?: (?:where|to) .{2,40})?|(?:rename|name) (?:the|them|those)(?: files)? back"),
    ("sort", rf"(?:sort|organi[sz]e|arrange|group|tidy(?: up)?|clean(?: up)?|declutter|sort out) (?:up )?(?:{_THINGS} )?(?:{_SPOT}|(?:the |my )?(?P<where2>desktop|downloads?|documents|pictures|photos|videos|music|[\w&-]+(?: [\w&-]+)?(?= folder))(?: folder)?){_BY}"),
    ("rename_one", r"(?:rename|change the name of) (?:(?:the |my |this |that )?(?:file|document|picture|photo|pdf|folder|spreadsheet|presentation|video|song)(?: called| named)? [\"“]?(?P<one>[^\"”]{1,80}?)[\"”]?|(?:the |my )?[\"“]?(?P<one2>[\w .&()-]{1,80}\.\w{2,5})[\"”]?)(?: (?:in|on) (?:my |the )?(?P<at4>desktop|documents|downloads|pictures|videos|music)(?: folder)?)? (?:to|into|as) [\"“]?(?P<new>[^\"”]{1,100}?)[\"”]?"),
    ("rename", rf"(?:rename|name) {_THINGS}(?: {_SPOT})? (?:to|as|by|with|after|into|using) (?P<pattern>.{{3,120}}?)"),
    ("move", rf"(?:move|put|transfer|bring|collect|gather|take|shift) {_THINGS}(?: {_SPOT})? (?:in)?to {_FOLDER}(?: (?:on|in) (?:my |the )?(?P<at>desktop|documents|downloads|pictures))?"),
    ("copy", rf"(?:copy|back up|backup) {_THINGS}(?: {_SPOT})? (?:in)?to {_FOLDER}(?: (?:on|in) (?:my |the )?(?P<at>desktop|documents|downloads|pictures))?"),
    ("zip", rf"(?:zip|compress|make a zip(?: file)? (?:of|from)|pack)(?: up)? (?:{_THINGS} {_SPOT}|(?:the |my )?folder (?:called |named )?[\"“]?(?P<where3>[\w .&-]+?)[\"”]?|(?:the |my )?(?P<where4>[\w .&-]+?) folder)(?: into (?:a |one )?(?:zip|archive)(?: file)?)?"),
    ("unzip", r"(?:unzip|unpack|extract)(?: the)?(?: zip(?: file)?| archive)?(?: (?:called|named))? [\"“]?(?P<thing>[\w .&()-]+?)(?:\.zip)?[\"”]?(?: (?:in|from) (?:my |the )?(?P<at2>desktop|documents|downloads|pictures)(?: folder)?)?"),
    ("same", rf"(?:find|show|list|look for|search for|are there|check for|which are)(?: me)?(?: any| all| the)? (?:duplicates?|double|same|identical|repeated)(?: files?| pictures?| photos?| images?| documents?)?(?: {_SPOT})"),
    ("biggest", rf"(?:(?:which|what)(?: files?)?(?: are| is)? .{{0,40}}?(?:biggest|largest|most space)|(?:find|show|list|tell)(?: me)?(?: the)? (?:\w+ )?(?:biggest|largest)(?: files?)?|what (?:takes|uses|fills|needs)(?: up)?(?: the)? most (?:space|room)|which files? {_SPOT.replace('?P<where>', '?P<where5>')} (?:are|is|takes?)(?: up)?(?: the)? (?:biggest|largest|most space))(?: {_SPOT})?"),
    ("count", rf"(?:how many|count(?: the| my| all)*|what kinds? of) (?P<what2>[\w ]{{0,30}}?(?:files?|pdfs?|pictures?|photos?|images?|screenshots?|documents?|videos?|invoices?|receipts?))(?: are(?: there)?| do i have| have i)? {_SPOT}|(?:list|show me) (?:all |the |my )*(?P<what3>[\w ]{{0,20}}?(?:files?|pdfs?|pictures?|photos?|screenshots?|documents?|videos?|invoices?|receipts?)) {_SPOT.replace('?P<where>', '?P<where6>')}"),
    ("latest", rf"(?:open|show(?: me)?|find) (?:the |my )?(?:last|latest|newest|most recent)(?: (?P<what4>pdf|picture|photo|image|screenshot|document|video|spreadsheet|excel|word|invoice|receipt|presentation|download|zip))?(?: file| document)?(?: i downloaded| that i downloaded| i have downloaded)?(?: {_SPOT})?"),
    ("folder", rf"(?:make|create|add) (?:a |an |the )?(?:new )?folder (?:called|named) [\"“]?(?P<to2>[\w .&()-]+?)[\"”]?(?: (?:on|in) (?:my |the )?(?P<at3>desktop|documents|downloads|pictures|videos|music)(?: folder)?)?"),
    ("find", r"(?:find|search for|look for|locate|where is|where did i (?:put|save)|open) (?:me )?(?:the |my |a |that )?(?P<kind>pdf|file|document|word file|word document|excel file|spreadsheet|picture|photo|presentation|invoice|receipt|contract|letter|statement)(?: files?| document)? (?:about|on|for|with|of|from|called|named|regarding|that (?:says|mentions|is about)|mentioning|containing) (?P<about>.{2,80}?)(?: (?:on|in) (?:my |this |the )?(?:pc|computer|laptop|files|documents|downloads|desktop))?"),
    ("find", rf"(?:(?:find|search for|look for|locate|where is|where's|open|show me) (?:me )?my (?P<about2>(?:\w+ ){{0,3}}?{_OWN}(?: file| document| pdf)?)|(?:find|locate|where is|where's|look for|search for) (?:the |my |a |that )?(?P<about3>(?:[\w-]+ ){{1,4}}?)(?:file|document|pdf|spreadsheet|presentation)|(?:where did i|where have i|do you know where i) (?:save|store|keep|put|saved|stored|kept)(?:ed)? (?:the |my |a |that )?(?P<about4>[\w -]{{2,60}}?(?: file| document| pdf| picture| photo| presentation| spreadsheet)|(?:\w+ ){{0,3}}?{_OWN}))(?: (?:on|in) (?:my |this |the )?(?:pc|computer|laptop|files))?"),
))  # fmt: skip
_THEN_OPEN = re.compile(r"[\s,]+(?:and |then )+open (?:it|that|(?:the|that|this)(?: new)? folder)(?: (?:in|with|using|inside) (?:the )?(?P<program>[\w +#.-]{2,40}?))?[\s.!?]*$", re.IGNORECASE)
_AND_MORE = re.compile(r"(?:\b(?:and|then)|,)(?: (?:then|also|now))* (?:open|make|create|write|type|put|add|save|move|copy|start|run|send|search|go|download)\b", re.IGNORECASE)
_MESS = re.compile(r"^(?:my |the )?(?P<p>desktop|downloads?|documents|pictures|photos|videos|music)(?: folder)? (?:is|looks|has become|got) .{0,40}?[,.;:]?\s*(?:and |so |can you |could you |please )*(?:tidy|clean|sort|organi[sz]e|arrange)(?: (?:it|that|this|everything))?(?: (?:up|out))?(?: (?:for me|please))?[ .!?]*$", re.IGNORECASE)
_ON_SCREEN = re.compile(r"\b(?:on (?:this|the) (?:page|site|website|screen|tab)|here|in (?:this|the) (?:table|list|chat|inbox|app|cart|basket)|google drive|gmail|whatsapp|website|online|in the browser)\b", re.IGNORECASE)


def wish(text: str) -> Wish | None:
    """Is this about files on the PC? Only clear sentences; everything else keeps its own way."""
    whole = " ".join(text.split())
    if m := _MESS.match(whole):  # "my Downloads folder is a mess, please tidy it up"
        whole = f"sort {m['p']} folder"
    plan = [m[0] for m in _PLAN.finditer(whole)]
    bare = _PLAN.sub("", whole).strip(" ,.;")
    if _ON_SCREEN.search(bare):
        return None
    opened = _THEN_OPEN.search(bare)  # "make a folder named my app in documents and open it in vs code"
    if opened and re.match(_START + r"(?:make|create|add)\b", bare, re.IGNORECASE):
        bare = bare[: opened.start()]
    else:
        opened = None
    for do, pattern in _WAYS:
        if not (m := pattern.match(bare)):
            continue
        g = {k: v for k, v in m.groupdict().items() if v}
        if do == "folder" and _AND_MORE.search(g.get("to2", "")):
            continue  # that is no name, but the next thing to do
        if opened and do != "folder":
            continue
        where = next((g[k] for k in ("where", "where2", "where3", "where4", "where5", "where6", "at2", "at4") if k in g), "")
        where = re.sub(r"^folder (?:called |named )?|[\"“”]", "", where, flags=re.IGNORECASE).strip()
        what = next((g[k] for k in ("what", "what2", "what3", "what4", "kind", "thing", "one", "one2") if k in g), "").strip()
        to = g.get("to") or g.get("to2") or ""
        if at := g.get("at") or g.get("at3"):
            to = f"{at}/{to}"
        by = (g.get("by") or g.get("by2") or "type").lower().removeprefix("file ")
        if do == "sort" and not place(where) and not re.search(r"\bfolder\b", bare, re.IGNORECASE) and not re.search(r"\bfiles?\b", bare, re.IGNORECASE):
            continue  # "sort the list"
        if do in ("move", "copy") and not (where or place(to) or re.search(r"\bfolder\b", bare, re.IGNORECASE)):
            continue  # "put the music to 30 percent"
        if do in ("move", "copy") and not (to and place(to)) and re.search(r"\b(?:spread ?sheet|excel|csv|xlsx|table|word (?:file|document)|presentation|slides|e-?mail|message|chat)\b", to, re.IGNORECASE):
            continue  # what stands in the papers is wanted, not the files in another place
        if do == "find" and re.fullmatch(r"(?:the |a |that |this |last |latest |newest |new |other |right |same |next |first |best )*", (g.get("about3") or "x")):
            continue  # no name was said
        if do == "rename" and not (where or re.search(r"\bfiles?|folder|pdfs?|pictures?|photos?|images?|screenshots?|invoices?|receipts?\b", what, re.IGNORECASE)):
            continue
        if do == "latest" and not (where or re.search(r"\bfile\b|download|pdf|screenshot|document", bare, re.IGNORECASE)):
            continue
        if opened:
            return Wish(do, to=to.strip(), by="open", pattern=opened["program"] or "", text=text)
        return Wish(do, where, what, to.strip(), {"kind": "type", "extension": "type", "subject": "topic", "client": "customer"}.get(by, by), (g.get("pattern") or g.get("new") or g.get("about") or g.get("about2") or g.get("about3") or g.get("about4") or "").strip(" .\"“”"), any(not _NO_DELETE.match(p) for p in plan), whole)
    return None


# ---------------------------------------------------------- finding the files


def folder(name: str, near: Sequence[Path] = ()) -> Path | None:
    """A folder by its name: a known one, or one that lies up to two levels inside of those."""
    bare = re.sub(r"^(?:the |my |a )|(?: folder)$", "", name.strip(), flags=re.IGNORECASE)
    if known := place(bare):
        return known
    want, best = names.plain(bare), None
    for root in dict.fromkeys([*near, *places()]):
        for level in ("*", "*/*"):
            with contextlib.suppress(OSError):
                for p in root.glob(level):
                    if p.is_dir() and not p.name.startswith("."):
                        if names.plain(p.name) == want:
                            return p
                        if best is None and names.likeness(bare, p.name) > 0.9:
                            best = p
    return best


def hidden(path: Path) -> bool:
    try:
        return path.name.startswith((".", "~$")) or path.suffix.lower() in _LEAVE or bool(getattr(path.stat(), "st_file_attributes", 0) & 0x6)
    except OSError:
        return True


def inside(where: Path) -> list[Path]:
    """The files that lie loose in a folder. Folders, shortcuts, hidden files and running downloads are left alone."""
    try:
        return sorted((p for p in where.iterdir() if p.is_file() and not hidden(p)), key=lambda p: p.name.lower())[:MOST]
    except OSError as error:
        raise ValueError(f"I cannot look into {where}") from error


def kind_of(path: Path) -> str:
    return next((k for k, (_, ends) in KINDS.items() if path.suffix.lower() in ends), "Other")


def changed(path: Path) -> date:
    return datetime.fromtimestamp(path.stat().st_mtime).date()


def by_name(name: str, near: Sequence[Path]) -> list[Path]:
    """The files or folders that are called so, with or without their ending; up to three levels deep."""
    want, found = name.strip(" .\"“”").lower(), []
    for root in near:
        for where, folders, every in os.walk(root):
            folders[:] = [f for f in folders if not f.startswith((".", "$"))] if len(Path(where).relative_to(root).parts) < 3 else []
            found += [p for f in (*every, *folders) if want in (f.lower(), (p := Path(where) / f).stem.lower()) and not hidden(p)]
    return list(dict.fromkeys(found))[:20]


def pick(files: Iterable[Path], what: str, today: date | None = None, content: Callable[[Path], str] | None = None) -> list[Path]:
    """Those of the files that are meant by "all PDF files from last week"."""
    today, low = today or date.today(), f" {what.lower()} "
    found = list(files)
    tests: list[Callable[[Path], bool]] = []
    named = m[1].lower() if (m := re.search(r"(?:with|containing) [\"“]?([\w .-]+?)[\"”]? in (?:the|their) names?", low)) else ""
    if m:
        low = low.replace(m[0], " ")
        tests.append(lambda p: named in p.name.lower())
    if m := re.search(r"older than (\w+) (day|week|month|year)s?", low):
        count = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}.get(m[1], int(m[1]) if m[1].isdigit() else 0)
        before = today - timedelta(days=count * {"day": 1, "week": 7, "month": 30, "year": 365}[m[2]])
        if count:
            tests.append(lambda p: changed(p) < before)
    elif span := _span(low, today):
        tests.append(lambda p: span[0] <= changed(p) <= span[1])
    papers = [k for k in _PAPERS if re.search(rf"\b{k}s?\b", low)] + (["invoice"] if re.search(r"\bbills?\b", low) else [])
    kinds = {k for k, (words, _) in KINDS.items() if re.search(rf"\b(?:{words})\b", low)} if not papers else set()
    if papers:
        pattern = re.compile("|".join(_PAPERS[k] for k in papers), re.IGNORECASE)
        by_name = [p for p in found if pattern.search(p.name)]
        if papers == ["screenshot"]:
            by_name = [p for p in by_name if p.suffix.lower() in reading.PICTURES]
        if content and papers != ["screenshot"]:  # "scan0012.pdf" can be an invoice too
            by_name += [p for p in found if p not in by_name and p.suffix.lower() in (".pdf", ".docx", *reading.PICTURES) and pattern.search(content(p)[:3000])]
        found = [p for p in found if p in by_name]
    elif kinds:
        found = [p for p in found if kind_of(p) in kinds and not (re.search(r"\bphotos?\b", low) and re.search(_PAPERS["screenshot"], p.name, re.IGNORECASE))]
    return [p for p in found if all(t(p) for t in tests)]


def _span(low: str, today: date) -> tuple[date, date] | None:
    monday, first = today - timedelta(days=today.weekday()), today.replace(day=1)
    spans = {
        "today": (today, today), "yesterday": (today - timedelta(1), today - timedelta(1)), "this week": (monday, today), "last week": (monday - timedelta(7), monday - timedelta(1)),
        "this month": (first, today), "last month": ((first - timedelta(1)).replace(day=1), first - timedelta(1)), "this year": (date(today.year, 1, 1), today), "last year": (date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)),
    }  # fmt: skip
    if hit := next((v for k, v in spans.items() if re.search(rf"\b(?:from|of) {k}\b", low)), None):
        return hit
    if m := re.search(rf"\b(?:from|of) (?:({'|'.join(dates.MONTHS)})(?: (\d{{4}}))?|(\d{{4}}))\b", low, re.IGNORECASE):
        if m[3]:
            return date(int(m[3]), 1, 1), date(int(m[3]), 12, 31)
        month = next(i for i, x in enumerate(dates.MONTHS, 1) if x.lower() == m[1].lower())
        year = int(m[2]) if m[2] else today.year - (month > today.month)
        return date(year, month, 1), (date(year + month // 12, month % 12 + 1, 1) - timedelta(1))
    return None


def look_for(about: str, kind: str = "", patience: float = 25.0, stopped: Callable[[], bool] = lambda: False) -> list[tuple[Path, str]]:
    """Files whose name or words fit, best first, with the reason. Names first; then the words of the newest documents."""
    want = [w for w in re.findall(r"\w+", about.lower()) if len(w) > 2 and w not in ("the", "about", "from", "with", "for", "and", "file", "that", "his", "her")]
    want = want or re.findall(r"\w+", about.lower())
    stems = [re.sub(r"(?:ies|es|s|y)$", "", w) for w in want]
    ends = next((e for k, (words, e) in KINDS.items() if re.fullmatch(words, kind.lower())), None) if kind else None
    every: list[tuple[float, Path]] = []
    for root in places():
        for where, folders, files in os.walk(root):
            folders[:] = [f for f in folders if not f.startswith((".", "$")) and f.lower() not in ("node_modules", "appdata", "__pycache__", ".git")]
            if len(Path(where).relative_to(root).parts) > 5 or stopped():
                folders[:] = []
            for f in files:
                p = Path(where) / f
                if not hidden(p) and (ends is None or p.suffix.lower() in ends):
                    with contextlib.suppress(OSError):
                        every.append((p.stat().st_mtime, p))
            if len(every) > 60_000:
                break
    every.sort(reverse=True)
    found: list[tuple[float, Path, str]] = []
    for _, p in every:
        name = " ".join(re.findall(r"\w+", f"{p.stem} {p.parent.name}".lower().replace("_", " ")))
        if share := sum(s in name for s in stems) / len(stems):
            found.append((share + 0.2 * (sum(s in p.stem.lower() for s in stems) / len(stems)), p, "its name fits"))
    found.sort(key=lambda x: -x[0])
    if found and found[0][0] >= 1:
        return [(p, why) for share, p, why in found if share >= 1][:8]
    ends_at = time.monotonic() + patience
    for _, p in [e for e in every if e[1].suffix.lower() in {".pdf", ".docx", ".txt", ".md", ".pptx", ".xlsx", ".csv", ".html", ".rtf"}][:400]:
        if time.monotonic() > ends_at or stopped():
            break
        with contextlib.suppress(ValueError, OSError):
            words = reading.text_of(p, 20_000).lower()
            if (share := sum(s in words for s in stems) / len(stems)) == 1:
                line = next((x.strip() for x in words.splitlines() if stems[0] in x), "")
                found.append((1.0, p, f"it says “{line[:80]}”"))
    found.sort(key=lambda x: -x[0])
    return [(p, why) for share, p, why in found if share >= max(0.5, found[0][0] - 0.3)][:8]


# ------------------------------------------------------------------ the plan


@dataclass
class Plan:
    moves: list[tuple[Path, Path]] = field(default_factory=list)
    copy: bool = False
    left: list[str] = field(default_factory=list)  # files that stay, and why

    def told(self, most: int = 14) -> str:
        """The plan in lines a person can check: folders with their files, or old and new names."""
        groups: dict[Path, list[Path]] = {}
        for a, b in self.moves:
            groups.setdefault(b.parent, []).append(a)
        if all(a.parent == b.parent for a, b in self.moves):
            lines = [f"{a.name}  →  {b.name}" for a, b in self.moves[:most]]
            rest = len(self.moves) - most
        else:
            lines = [f"{where.name} ({len(files)}): " + ", ".join(f.name for f in files[:3]) + (" …" if len(files) > 3 else "") for where, files in list(groups.items())[:most]]
            rest = 0
        return "\n".join(lines) + (f"\n… and {rest} more" if rest > 0 else "") + ("\nStays as it is: " + "; ".join(self.left[:5]) + (f" and {len(self.left) - 5} more" if len(self.left) > 5 else "") if self.left else "")


def clean_name(text: str) -> str:
    """What Windows allows as a name."""
    text = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .")[:120]
    return f"{text} file" if re.fullmatch(r"(?:con|prn|aux|nul|com\d|lpt\d)", text, re.IGNORECASE) else text


def _aim(wanted: Path, taken: set[str], source: Path) -> Path:
    count, aim = 2, wanted
    while str(aim).lower() in taken or aim.exists() and str(aim).lower() != str(source).lower():
        aim, count = wanted.with_name(f"{wanted.stem} ({count}){wanted.suffix}"), count + 1
    taken.add(str(aim).lower())
    return aim


def planned(files: Iterable[tuple[Path, Path]], copy: bool = False) -> Plan:
    """No two files get the same name, and none takes the place of one that is there."""
    plan, taken = Plan(copy=copy), set[str]()
    for source, aim in files:
        if aim != source:
            plan.moves.append((source, _aim(aim, taken, source)))
    return plan


def sorted_by(files: Sequence[Path], by: str, root: Path, topics: dict[str, str] | None = None) -> Plan:
    def group(p: Path) -> str:
        if by in ("date", "month", "day"):
            return f"{changed(p):%Y-%m-%d}" if by == "day" else f"{changed(p):%Y-%m}"
        if by == "year":
            return str(changed(p).year)
        if by == "size":
            size = p.stat().st_size
            return "Large (over 100 MB)" if size > 1e8 else "Medium (1 to 100 MB)" if size > 1e6 else "Small (under 1 MB)"
        if by in ("name", "letter"):
            return p.name[0].upper() if p.name[0].isalpha() else "0-9"
        if topics is not None:
            return topics.get(p.name) or ""
        return "Screenshots" if re.search(_PAPERS["screenshot"], p.name, re.IGNORECASE) and p.suffix.lower() in reading.PICTURES else kind_of(p)

    plan = planned((p, root / g / p.name) for p in files if (g := clean_name(group(p))))
    plan.left = [f"{p.name}" for p in files if not group(p)]
    return plan


def renamed(files: Sequence[Path], pattern: str, facts: dict[str, dict[str, str]] | None = None) -> Plan | None:
    """New names from plain words: "Holiday 1, 2, 3", "their date and company", "lower case". None: the pattern is not clear."""
    p = " ".join(pattern.lower().split())
    if re.search(r"\blower ?case\b", p):
        return planned((f, f.with_name(f.name.lower())) for f in files)
    if m := re.search(r"\b(?:replace |with )?(spaces?|underscores?|dashes) (?:with|by|instead of|to|for) (?:the )?(spaces?|underscores?|dash(?:es)?)", p):
        signs = {"s": " ", "u": "_", "d": "-"}
        return planned((f, f.with_name(f.stem.replace(signs[m[1][0]], signs[m[2][0]]) + f.suffix)) for f in files)
    if facts is not None:
        plan = planned((f, f.with_name(clean_name(" ".join(v for v in facts[str(f)].values() if v)) + f.suffix.lower())) for f in files if all(facts.get(str(f), {"": ""}).values()))
        plan.left = [f"{f.name} (I found no {' and no '.join(k for k, v in facts.get(str(f), {'readable words': ''}).items() if not v)})" for f in files if not all(facts.get(str(f), {"": ""}).values())]
        return plan
    if re.search(r"^(?:the |their |its )?(?:creation |file |own )?(?:date|day)s?(?: (?:they were )?(?:taken|made|changed))?(?: (?:in front|first|at the (?:start|beginning)))?$", p):
        front = "front" in p or "first" in p or "beginning" in p or "start" in p
        return planned((f, f.with_name(f"{changed(f):%Y-%m-%d}" + (f" {f.name}" if front else f.suffix))) for f in files)
    if m := re.fullmatch(r"[\"“]?(?P<base>[\w &'()-]+?)[\"”]?(?:[ ,]+(?:0*1[ ,]+(?:0*2)?[ ,.]*(?:and so on|etc\.?|0*3.*)?|(?:and|with|plus) (?:a |the |running )*(?:numbers?|counter)|(?:number(?:ed|s)?).*))", pattern.strip(), re.IGNORECASE):
        wide = max(2, len(str(len(files))))
        in_order = sorted(files, key=lambda f: (f.stat().st_mtime, f.name.lower()))
        return planned((f, f.with_name(f"{clean_name(m['base'])} {i:0{wide}d}{f.suffix}")) for i, f in enumerate(in_order, 1))
    return None


# ----------------------------------------------------------- doing and undoing


class Diary:
    """Every move, so that it can be taken back. Only on this PC."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _all(self) -> list[dict[str, Any]]:
        try:
            found = json.loads(self.path.read_text(encoding="utf-8"))
            return found if isinstance(found, list) else []
        except (OSError, ValueError):
            return []

    def _keep(self, entries: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fresh = self.path.with_suffix(".new")
        fresh.write_text(json.dumps(entries[-KEPT:], ensure_ascii=False), encoding="utf-8")
        fresh.replace(self.path)

    def begin(self, plan: Plan) -> None:
        """Written down before the first file moves: a crash in the middle can be taken back as well."""
        self._keep([*self._all(), {"at": time.time(), "copy": plan.copy, "moves": [[str(a), str(b)] for a, b in plan.moves], "made": []}])

    def made(self, folders: list[Path]) -> None:
        entries = self._all()
        if entries:
            entries[-1]["made"] = [str(f) for f in folders]
            self._keep(entries)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)

    def undo(self) -> tuple[int, list[str]]:
        """(how many files are back, which could not be brought back and why)."""
        entries = self._all()
        if not entries:
            raise LookupError("There is no work with files that I could take back.")
        last, back, problems = entries.pop(), 0, []
        if last.get("copy"):
            raise LookupError("The last work only copied files, nothing was moved. Delete the copies yourself if you do not want them.")
        for a, b in reversed(last["moves"]):
            old, new = Path(a), Path(b)
            if not new.exists():
                if not old.exists():
                    problems.append(f"{new.name} is no longer there")
                continue
            if old.exists() and str(old).lower() != str(new).lower():
                problems.append(f"{old.name}: there is a new file with the old name")
                continue
            try:
                old.parent.mkdir(parents=True, exist_ok=True)
                new.rename(old) if old.drive == new.drive else shutil.move(str(new), str(old))
                back += 1
            except OSError as error:
                problems.append(f"{new.name}: {error.strerror or error}")
        for f in sorted(last.get("made") or [], key=len, reverse=True):
            with contextlib.suppress(OSError):
                Path(f).rmdir()  # only an empty folder goes
        self._keep(entries)
        return back, problems


def carry_out(plan: Plan, diary: Diary, stopped: Callable[[], bool] = lambda: False) -> tuple[int, list[str]]:
    """(how many files are at their new place, the problems). Checked on the disk, not assumed."""
    diary.begin(plan)
    done, problems, made = 0, [], []
    for source, aim in plan.moves:
        if stopped():
            problems.append("stopped by you")
            break
        try:
            missing = [p for p in (aim.parent, *aim.parent.parents) if not p.exists()]
            aim.parent.mkdir(parents=True, exist_ok=True)
            made += missing
            if aim.exists() and str(aim).lower() != str(source).lower():
                raise FileExistsError(17, "there is a file with this name already")
            if plan.copy:
                shutil.copy2(source, aim)
            elif os.path.splitdrive(source)[0] == os.path.splitdrive(aim)[0]:
                source.rename(aim)
            else:
                shutil.move(str(source), str(aim))
            if not aim.exists():
                raise OSError(0, "it did not arrive")
            done += 1
        except PermissionError:
            problems.append(f"{source.name} is open in a program")
        except OSError as error:
            problems.append(f"{source.name}: {error.strerror or error}")
    diary.made(made)
    return done, problems


def same_files(files: Sequence[Path], stopped: Callable[[], bool] = lambda: False) -> list[list[Path]]:
    """Files with exactly the same content, the oldest first."""
    sizes: dict[int, list[Path]] = {}
    for p in files:
        with contextlib.suppress(OSError):
            if p.stat().st_size and not reading.in_the_cloud(p):
                sizes.setdefault(p.stat().st_size, []).append(p)
    prints: dict[str, list[Path]] = {}
    for group in sizes.values():
        for p in group if len(group) > 1 else []:
            if stopped():
                return []
            with contextlib.suppress(OSError), p.open("rb") as f:
                prints.setdefault(hashlib.file_digest(f, "sha256").hexdigest(), []).append(p)
    return [sorted(g, key=lambda p: (p.stat().st_mtime, len(p.name))) for g in prints.values() if len(g) > 1]


def packed(source: Path, files: Sequence[Path] | None = None) -> Path:
    """A zip file beside the folder; tested before it counts as done."""
    from .tables import free

    aim = free(source.with_name(f"{source.name}.zip"))
    every = files if files is not None else [p for p in source.rglob("*") if p.is_file()]
    if not every:
        raise ValueError(f"{source.name} is empty")
    with zipfile.ZipFile(aim, "x", zipfile.ZIP_DEFLATED) as z:
        for p in every:
            z.write(p, p.relative_to(source.parent) if files is None else p.name)
    with zipfile.ZipFile(aim) as z:
        if (bad := z.testzip()) or len(z.namelist()) != len(every):
            raise ValueError(f"the zip file is not right{f' ({bad})' if bad else ''}")
    return aim


def unpacked(archive: Path) -> tuple[Path, int]:
    """Into a new folder beside it; names that lead out of this folder are refused."""
    from .tables import free

    with zipfile.ZipFile(archive) as z:
        names_ = [i for i in z.infolist() if not i.is_dir()]
        if sum(i.file_size for i in names_) > 20 * 1024**3:
            raise ValueError("it is far too large when it is unpacked")
        aim = free(archive.with_suffix(""))
        for i in names_:
            if not (aim / i.filename).resolve().is_relative_to(aim.resolve()):
                raise ValueError("this zip file tries to write outside of its folder, so I leave it alone")
        aim.mkdir(parents=True)
        z.extractall(aim)
    return aim, len(names_)


def size(count: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if count < 1024 or unit == "GB":
            return f"{count:.0f} {unit}" if unit == "bytes" or count >= 10 else f"{count:.1f} {unit}"
        count /= 1024
    return ""
