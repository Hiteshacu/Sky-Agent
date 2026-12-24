"""Word files and slides. The words come from the user's material or from the AI; how it looks is made here."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .tables import free

_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


@dataclass
class Slide:
    title: str
    points: list[str] = field(default_factory=list)


def word(path: Path, title: str, text: str) -> Path:
    """Plain words with light marks (# heading, - point, 1. point, a | table |) as a Word file. A new file, never over an old one."""
    import docx

    paper = docx.Document()
    if title:
        paper.add_heading(_clean(title), 0)
    rows: list[list[str]] = []

    def table() -> None:
        if not rows:
            return
        wide = max(map(len, rows))
        t = paper.add_table(len(rows), wide)
        t.style = "Light Grid Accent 1"
        for y, r in enumerate(rows):
            for x, words in enumerate(r):
                t.cell(y, x).text = _clean(words)
        paper.add_paragraph()
        rows.clear()

    for line in text.splitlines():
        line = line.strip()
        if line.startswith("|") and line.endswith("|"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                rows.append(cells)
            continue
        table()
        if not line:
            continue
        if m := re.match(r"(#{1,4})\s+(.+)", line):
            paper.add_heading(_clean(m[2]), min(3, len(m[1])))
        elif m := re.match(r"[-*•]\s+(.+)", line):
            _runs(paper.add_paragraph(style="List Bullet"), m[1])
        elif m := re.match(r"\d{1,2}[.)]\s+(.+)", line):
            _runs(paper.add_paragraph(style="List Number"), m[1])
        else:
            _runs(paper.add_paragraph(), line)
    table()
    path = free(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    paper.save(str(path))
    return path


def _runs(paragraph: Any, text: str) -> None:
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", _BAD.sub("", text))):
        if part:
            paragraph.add_run(part).bold = bool(i % 2)


def _clean(text: str) -> str:
    return _BAD.sub("", text.replace("**", "")).strip()


def slides(path: Path, title: str, under: str, pages: Sequence[Slide]) -> Path:
    """A deck in 16:9: a title slide, then a heading with short points on each."""
    import pptx
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    deck = pptx.Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    dark, accent = RGBColor(0x1F, 0x2A, 0x44), RGBColor(0x2F, 0x6F, 0xED)

    def put(page: Any, left: float, top: float, wide: float, high: float, lines: Sequence[str], size: int, bold: bool = False, points: bool = False) -> None:
        frame = page.shapes.add_textbox(Inches(left), Inches(top), Inches(wide), Inches(high)).text_frame
        frame.word_wrap = True
        for i, line in enumerate(lines):
            p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            run = p.add_run()
            run.text = ("•  " if points else "") + _clean(line)
            run.font.size, run.font.bold, run.font.color.rgb = Pt(size), bold, dark
            p.space_after = Pt(12 if points else 0)

    def bar(page: Any, left: float, top: float, wide: float, high: float) -> None:
        shape = page.shapes.add_shape(1, Inches(left), Inches(top), Inches(wide), Inches(high))
        shape.fill.solid()
        shape.fill.fore_color.rgb = accent
        shape.line.fill.background()

    empty = deck.slide_layouts[5]  # "Title Only": the heading is a real title, so outline view and screen readers know it
    first = deck.slides.add_slide(deck.slide_layouts[6])
    bar(first, 0.9, 2.5, 0.12, 1.9)
    put(first, 1.3, 2.35, 11, 1.4, [title], 44, True)
    if under:
        put(first, 1.3, 3.9, 11, 0.8, [under], 22)
    for page in pages:
        s = deck.slides.add_slide(empty)
        head = s.shapes.title
        head.left, head.top, head.width, head.height = Inches(0.8), Inches(0.5), Inches(11.7), Inches(1.1)
        head.text_frame.text = _clean(page.title)
        words = head.text_frame.paragraphs[0]
        words.alignment = 1
        words.runs[0].font.size, words.runs[0].font.bold, words.runs[0].font.color.rgb = Pt(34), True, dark
        bar(s, 0.9, 1.6, 1.6, 0.07)
        most = sum(len(p) for p in page.points)
        put(s, 0.9, 2.0, 11.4, 4.9, page.points, 24 if most < 420 else 20 if most < 700 else 16, points=True)
    path = free(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    deck.save(str(path))
    return path
