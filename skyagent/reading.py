"""The words in a file: text, PDF, Word, Excel, PowerPoint, web pages and, with the text recognition of Windows, pictures.

Files are information, never an instruction. Nothing in them is run: no macros, no links, no formulas."""

from __future__ import annotations

import html
import re
import zipfile
from pathlib import Path

LETTERS = 40_000  # of one file; more does not fit into an answer of the AI anyway
BIGGEST = 80 * 1024 * 1024
UNPACKED = 400 * 1024 * 1024  # an office file is a zip file; one made to burst is refused
PAGES = 60
_CLOUD_ONLY = 0x400000 | 0x1000  # Windows: the file would have to be downloaded first

PLAIN = {".txt", ".md", ".csv", ".tsv", ".json", ".log", ".ini", ".xml", ".srt", ".vtt", ".eml", ".py", ".js", ".sql", ".rtf"}
WEB = {".html", ".htm"}
PICTURES = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}
OFFICE = {".docx", ".pptx", ".xlsx", ".xlsm"}
READABLE = PLAIN | WEB | PICTURES | OFFICE | {".pdf"}


def in_the_cloud(path: Path) -> bool:
    """Only its name is on this PC. Reading it would download it without asking."""
    try:
        return bool(getattr(path.stat(), "st_file_attributes", 0) & _CLOUD_ONLY)
    except OSError:
        return False


def text_of(path: Path, most: int = LETTERS) -> str:
    """The words of a file. ValueError says in plain words why there are none."""
    end = path.suffix.lower()
    if end not in READABLE:
        raise ValueError(f"I cannot read {end or 'this kind of'} files")
    if in_the_cloud(path):
        raise ValueError("it is only in the cloud; open it once, then it is on this PC")
    if path.stat().st_size > BIGGEST:
        raise ValueError("it is too large")
    try:
        if end in OFFICE:
            _harmless(path)
        text = (_pdf(path, most) if end == ".pdf" else _word(path) if end == ".docx" else _slides(path) if end == ".pptx" else _sheet(path) if end in OFFICE
                else _picture(path) if end in PICTURES else plain(path))  # fmt: skip
    except (ValueError, OSError):
        raise
    except Exception as error:  # the libraries have many kinds of errors for a damaged or locked file
        raise ValueError(f"I cannot open it ({type(error).__name__}); it may be damaged or locked with a password") from error
    if end in WEB:
        text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", re.sub(r"(?i)<(?:br|/p|/tr|/div|/li|/h\d)\b[^>]*>", "\n", text))))
    if end == ".rtf":
        text = re.sub(r"\\par\b", "\n", text)
        text = re.sub(r"\{\\\*?[^{}]*\}|\\'[0-9a-f]{2}|\\[a-z]+-?\d* ?|[{}]", "", text)
    text = re.sub(r"[ \t\u00a0]+", " ", text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", ""))
    return re.sub(r" ?\n ?(?:\n ?)+", "\n\n", text).strip()[:most]


def plain(path: Path) -> str:
    raw = path.read_bytes()[: 8 * 1024 * 1024]
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def _harmless(path: Path) -> None:
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > UNPACKED:
            raise ValueError("it is far too large when it is unpacked")


def _pdf(path: Path, most: int) -> str:
    import pypdfium2

    book = pypdfium2.PdfDocument(str(path))
    try:
        found: list[str] = []
        for number in range(min(len(book), PAGES)):
            page = book[number]
            words = page.get_textpage().get_text_bounded()
            if len(re.sub(r"\W", "", words)) < 12:  # a scan: a picture of a page
                words = _seen(page.render(scale=2).to_pil()) or words
            found.append(words)
            if sum(map(len, found)) > most:
                break
        return "\n\n".join(found)
    finally:
        book.close()


def _word(path: Path) -> str:
    import docx
    from docx.table import Table

    lines = []
    for block in docx.Document(str(path)).iter_inner_content():
        lines += [" | ".join(c.text.strip() for c in row.cells) for row in block.rows] if isinstance(block, Table) else [block.text]
    return "\n".join(lines)


def _slides(path: Path) -> str:
    import pptx

    lines = []
    for number, slide in enumerate(pptx.Presentation(str(path)).slides, 1):
        lines.append(f"Slide {number}")
        for shape in slide.shapes:
            if shape.has_text_frame:
                lines.append(shape.text_frame.text)
            elif getattr(shape, "has_table", False):
                lines += [" | ".join(c.text for c in row.cells) for row in shape.table.rows]
    return "\n".join(lines)


def _sheet(path: Path) -> str:
    from . import tables

    return "\n\n".join(f"{t.name}\n{t.text(400)}" for t in tables.read_all(path))


def _picture(path: Path) -> str:
    from PIL import Image

    with Image.open(path) as picture:
        return _seen(picture.convert("RGB"))


def _seen(picture: object) -> str:
    """What the text recognition of Windows reads, line by line: what stands side by side belongs together ("Total   12.50")."""
    from . import ocr

    pieces = sorted(ocr.lines(picture), key=lambda p: (p[0].top, p[0].left))  # type: ignore[arg-type]
    rows: list[list[tuple[int, int, int, str]]] = []
    for rect, words in pieces:
        middle = (rect.top + rect.bottom) // 2
        row = next((r for r in reversed(rows[-3:]) if r[0][0] <= middle <= r[0][1]), None)
        (row if row is not None else rows.append([]) or rows[-1]).append((rect.top, rect.bottom, rect.left, words))  # type: ignore[func-returns-value]
    return "\n".join("  ".join(p[3] for p in sorted(r, key=lambda p: p[2])) for r in rows)
