"""Tables: read them from Excel and CSV files, compute with them, write them with totals and charts.

Every number here is computed by this code, never by an AI. An AI may only say which question the user means."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from . import dates

ROWS = 50_000
_MONEY = r"(?:₹|\$|€|£|¥|₩|rs\.?|inr|usd|eur|gbp|jpy|chf|aed)"
_NUMBER = re.compile(rf"\(?\s*[-+−]?\s*{_MONEY}?\s*[-+−]?\s*(?P<n>\d+(?:[.,'’  ]\d+)*)\s*(?P<k>k|m|bn|b|lakhs?|crores?|cr|million|billion|thousand)?\s*(?:{_MONEY}|/-|%)?\s*\)?", re.IGNORECASE)
_TIMES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9, "lakh": 1e5, "lakhs": 1e5, "cr": 1e7, "crore": 1e7, "crores": 1e7}
_WORDS = re.compile(r"[\w%]+")


def number(text: Any) -> float | int | None:
    """ "₹1,20,000.50", "1.234,50 €", "(12.00)", "1.2K"; None if it is not one number and nothing else."""
    if isinstance(text, bool) or text is None:
        return None
    if isinstance(text, int | float):
        return text
    m = _NUMBER.fullmatch(str(text).strip())
    if not m:
        return None
    n = re.sub(r"['’  ]", "", m["n"])
    if "," in n and "." in n:
        point = max(n.rfind(","), n.rfind("."))
        n = re.sub(r"[.,]", "", n[:point]) + "." + n[point + 1 :]
    elif "," in n:
        n = n.replace(",", "") if re.fullmatch(r"\d{1,3}(?:,\d{2,3})*,\d{3}", n) else n.replace(",", ".") if n.count(",") == 1 else n.replace(",", "")
    elif n.count(".") > 1:
        n = n.replace(".", "") if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", n) else ""  # else a date or a version, not a number
    if not n:
        return None
    if re.fullmatch(r"0\d+", n) or len(n.partition(".")[0]) > 15:
        return None  # a phone number or a code: its zeros and digits count
    value = float(n) * _TIMES.get((m["k"] or "").lower(), 1)
    if re.match(rf"\(?\s*{_MONEY}?\s*[-−]", str(text).strip(), re.IGNORECASE) or str(text).strip().startswith("(") and str(text).strip().endswith(")"):
        value = -value
    return int(value) if value == int(value) and "." not in n else round(value, 6)


def day(text: Any) -> date | None:
    """A date, if it can be read in only one way. 3/4/2026 can be April or March: it stays as it is (see ``days``)."""
    if isinstance(text, datetime):
        return text.date()
    if isinstance(text, date):
        return text
    found = _day(str(text or "").strip())
    return found[0] if len(found) == 1 else None


def _day(t: str) -> list[date]:
    t = re.sub(r"^(?:mon|tue|wed|thu|fri|sat|sun)\w*,?\s+", "", re.sub(r"[ T]\d{1,2}:\d\d.*$", "", t), flags=re.IGNORECASE)
    found: list[date] = []
    try:
        if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", t):
            found.append(date(int(m[1]), int(m[2]), int(m[3])))
        elif m := re.fullmatch(r"(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4}|\d\d)", t):
            year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            for d, mo in dict.fromkeys(((int(m[1]), int(m[2])), (int(m[2]), int(m[1])))):
                if 1 <= mo <= 12 and 1 <= d <= 31:
                    found.append(date(year, mo, d))
        elif (m := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?[-. ]*(?:of )?([A-Za-z]{3,9})\.?,?[-. ]*(\d{4}|\d\d)", t)) or (m := re.fullmatch(r"(?P<b>[A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})", t)):
            first, name = (m[2], m[1]) if "b" in m.groupdict() else (m[1], m[2])
            mo = next((i for i, x in enumerate(dates.MONTHS, 1) if name.lower() == x.lower() or name.lower() in (x[:3].lower(), x[:4].lower())), 0)
            if mo:
                found.append(date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), mo, int(first)))
    except ValueError:
        pass
    return found


def month_first() -> bool:
    """Does this PC write 12/31 or 31/12? As it is set in Windows."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\International") as key:
            return str(winreg.QueryValueEx(key, "sShortDate")[0]).lower().startswith("m")
    except (ImportError, OSError):
        return False


def unclear(text: Any) -> bool:
    """3/4/2026: April or March?"""
    return isinstance(text, str) and len(_day(text.strip())) > 1


def days(texts: Sequence[str], month_first: bool = False) -> list[date | None]:
    """The dates of one column: one that can only be read one way tells how the others are meant."""
    every = [_day(str(t).strip()) if not isinstance(t, date) else [day(t)] for t in texts]
    for t, found in zip(texts, every, strict=True):
        if len(found) == 1 and isinstance(found[0], date) and (m := re.match(r"(\d{1,2})[-/. ](\d{1,2})[-/. ]\d", str(t).strip())) and m[1] != m[2]:
            month_first = found[0].month == int(m[1])
            break
    return [None if not f else f[-1] if month_first and len(f) > 1 else f[0] for f in every]


@dataclass
class Table:
    columns: list[str]
    rows: list[list[Any]] = field(default_factory=list)
    name: str = "Table"

    def __post_init__(self) -> None:
        width = len(self.columns)
        self.rows = [[*r[:width], *[None] * (width - len(r))] for r in self.rows]

    def values(self, column: str) -> list[Any]:
        i = self.columns.index(column)
        return [r[i] for r in self.rows]

    def kind(self, column: str) -> str:
        """number, date or text: what most of the filled cells are."""
        filled = [v for v in self.values(column) if v not in (None, "")]
        for name, test in (("number", lambda v: isinstance(v, int | float) and not isinstance(v, bool)), ("date", lambda v: isinstance(v, date))):
            if filled and sum(map(test, filled)) >= 0.8 * len(filled):
                return name
        return "text"

    def typed(self) -> Table:
        """Words that are numbers or dates become numbers and dates, for whole columns only."""
        for i in range(len(self.columns)):
            filled = [r[i] for r in self.rows if r[i] not in (None, "")]
            if not filled or not all(isinstance(v, str) for v in filled):
                continue
            as_days = days(filled, month_first())
            values: list[Any] = as_days if all(as_days) else [number(v) for v in filled]
            if all(v is not None for v in values):
                fresh = iter(values)
                for r in self.rows:
                    r[i] = next(fresh) if r[i] not in (None, "") else None
        return self

    def text(self, most: int = 40) -> str:
        lines = [" | ".join(self.columns)] + [" | ".join(shown(v) for v in r) for r in self.rows[:most]]
        return "\n".join(lines) + (f"\n… and {len(self.rows) - most} more rows" if len(self.rows) > most else "")

    def column(self, said: str) -> str | None:
        """The column that is meant by a word: "region", "the prices"."""
        want = _stems(said)
        best = max(self.columns, key=lambda c: _fit(want, _stems(c)), default=None)
        return best if best is not None and _fit(want, _stems(best)) >= 0.5 else None


def _stems(text: str) -> set[str]:
    return {re.sub(r"(?:ies|es|s|y)$", "", w) or w for w in _WORDS.findall(text.lower()) if w not in ("the", "a", "of", "by", "per", "each", "column", "for", "in")}


def _fit(a: set[str], b: set[str]) -> float:
    return len(a & b) / max(1, min(len(a), len(b))) * (0.7 + 0.3 * len(a & b) / max(1, len(a | b))) if a & b else 0.0


def shown(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:,.2f}"
    if isinstance(value, int):
        return f"{value:,}" if abs(value) >= 10_000 else str(value)
    if isinstance(value, datetime) and (value.hour or value.minute):
        return f"{value:%Y-%m-%d %H:%M}"
    return f"{value:%Y-%m-%d}" if isinstance(value, date) else str(value)


# --------------------------------------------------------------------- files


def read(path: Path, sheet: str = "") -> Table:
    found = read_all(path)
    if not found:
        raise ValueError(f"{path.name} holds no table")
    if sheet:
        return next((t for t in found if t.name.lower() == sheet.lower()), found[0])
    return max(found, key=lambda t: len(t.rows) * len(t.columns))


def read_all(path: Path) -> list[Table]:
    end = path.suffix.lower()
    if end in (".csv", ".tsv", ".txt"):
        from . import reading

        text = reading.plain(path)
        try:
            split: Any = csv.Sniffer().sniff(text[:5000], ",;\t|")
        except csv.Error:
            split = csv.excel_tab if end == ".tsv" else csv.excel
        grid = [list(r) for _, r in zip(range(ROWS), csv.reader(io.StringIO(text), split), strict=False)]
        return [t for t in [_from_grid(grid, path.stem)] if t]
    if end not in (".xlsx", ".xlsm"):
        raise ValueError(f"I can work with Excel (.xlsx) and CSV files, not with {end or 'this one'}")
    import openpyxl

    from . import reading

    reading._harmless(path)
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        grids = [([list(r) for r in s.iter_rows(max_row=ROWS, values_only=True)], s.title) for s in book.worksheets]
    finally:
        book.close()
    return [t for t in (_from_grid(g, n) for g, n in grids) if t]


def _from_grid(grid: list[list[Any]], name: str) -> Table | None:
    """The table in a sheet: the first line in which most cells are filled with words is its head."""
    grid = [r for r in grid if any(v not in (None, "") for v in r)]
    if not grid:
        return None
    width = max(len(r) for r in grid)
    grid = [[*r, *[None] * (width - len(r))] for r in grid]
    keep = [i for i in range(width) if any(r[i] not in (None, "") for r in grid)]
    grid = [[r[i] for i in keep] for r in grid]
    most = max(sum(v not in (None, "") for v in r) for r in grid)
    head = next((i for i, r in enumerate(grid[:12]) if sum(isinstance(v, str) and bool(v.strip()) and number(v) is None for v in r) >= max(1, 0.6 * most)), None)
    if head is None:
        columns, rows = [f"Column {i + 1}" for i in range(len(keep))], grid
    else:
        columns, rows = [str(v).strip() if v not in (None, "") else f"Column {i + 1}" for i, v in enumerate(grid[head])], grid[head + 1 :]
    while len(rows) > 1 and re.match(r"(?:grand |sub)?total\b|sum\b|altogether\b", next((str(v) for v in rows[-1] if v not in (None, "")), ""), re.IGNORECASE):
        rows = rows[:-1]  # its numbers would be counted twice
    for i, c in enumerate(columns):
        if c in columns[:i]:
            columns[i] = f"{c} {i + 1}"
    return Table(columns, rows, name).typed()


def free(path: Path) -> Path:
    """This name, or the next one that is not taken."""
    count, wanted = 2, path
    while path.exists():
        path, count = wanted.with_name(f"{wanted.stem} ({count}){wanted.suffix}"), count + 1
    return path


@dataclass(frozen=True, slots=True)
class Chart:
    kind: str  # bar, line, pie
    label: str
    value: str


def write(path: Path, sheets: Sequence[Table], totals: bool = False, chart: Chart | None = None) -> Path:
    """A new file; never over an old one. Words that begin with "=" stay words: what stood on a page must not become a formula."""
    path = free(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".csv":
        with path.open("x", encoding="utf-8-sig", newline="") as f:
            out = csv.writer(f)
            for t in sheets[:1]:
                out.writerow(t.columns)
                out.writerows([f"'{v}" if isinstance(v, str) and v[:1] in "=+-@\t" and v and number(v) is None else "" if v is None else v for v in r] for r in t.rows)
        return path
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = openpyxl.Workbook()
    book.remove(book.active)  # type: ignore[arg-type]
    for t in sheets:
        s = book.create_sheet(re.sub(r"[\[\]:*?/\\]", " ", t.name)[:31] or "Table")
        for x, c in enumerate(t.columns, 1):
            cell = s.cell(1, x, c)
            cell.data_type, cell.font, cell.fill = "s", Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="2F5597")
        for y, r in enumerate(t.rows, 2):
            for x, v in enumerate(r, 1):
                if v in (None, ""):
                    continue
                if isinstance(v, str):
                    v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v)[:32_000]
                cell = s.cell(y, x, v)
                if isinstance(v, str):
                    cell.data_type = "s"
                elif isinstance(v, date):
                    cell.number_format = "yyyy-mm-dd"
                elif isinstance(v, float):
                    cell.number_format = "#,##0.00"
        for x, c in enumerate(t.columns, 1):
            letter = get_column_letter(x)
            s.column_dimensions[letter].width = min(60, max([len(c) + 3, *(len(shown(r[x - 1])) + 2 for r in t.rows[:300])]))
            if totals and t.rows and t is sheets[0] and t.kind(c) == "number" and adds_up(c):
                cell = s.cell(len(t.rows) + 2, x, f"=SUM({letter}2:{letter}{len(t.rows) + 1})")
                cell.font = Font(bold=True)
                cell.number_format = "#,##0.00" if any(isinstance(v, float) for v in t.values(c)) else "#,##0"
        if totals and t.rows and t is sheets[0] and t.kind(t.columns[0]) != "number":
            s.cell(len(t.rows) + 2, 1, "Total").font = Font(bold=True)
        s.freeze_panes = "A2"
        if t.rows:
            s.auto_filter.ref = f"A1:{get_column_letter(len(t.columns))}{len(t.rows) + 1}"
    if chart:
        _draw(book, sheets, chart)
    book.save(path)
    return path


def adds_up(column: str) -> bool:
    """A sum of ages, years, percentages or ratings says nothing."""
    return not re.search(r"\b(?:year|age|rating|stars?|rank|id|no|number|nr|percent\w*|rate|average|avg|zip|pin|phone|size|month|day|price each|unit price|score)\b|%", column, re.IGNORECASE)


def _draw(book: Any, sheets: Sequence[Table], chart: Chart) -> None:
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference

    at = next((i for i, t in enumerate(sheets) if chart.label in t.columns and chart.value in t.columns), None)
    if at is None:
        return
    t, s = sheets[at], book.worksheets[at]
    drawing: Any = {"line": LineChart, "pie": PieChart}.get(chart.kind, BarChart)()
    x, y, last = t.columns.index(chart.label) + 1, t.columns.index(chart.value) + 1, len(t.rows) + 1
    drawing.add_data(Reference(s, min_col=y, min_row=1, max_row=last), titles_from_data=True)
    drawing.set_categories(Reference(s, min_col=x, min_row=2, max_row=last))
    drawing.title, drawing.width, drawing.height = f"{chart.value} by {chart.label}", 20, 11
    if chart.kind != "pie":
        drawing.legend, drawing.x_axis.title, drawing.y_axis.title = None, chart.label, chart.value
        drawing.x_axis.delete = drawing.y_axis.delete = False  # openpyxl hides them in newer Excel otherwise
    s.add_chart(drawing, f"{chr(ord('A') + min(20, len(t.columns) + 1))}2")


# ----------------------------------------------------------------- questions


@dataclass(frozen=True, slots=True)
class Question:
    """What is asked of a table. ``do``: sum, average, count, highest, lowest, list."""

    do: str
    column: str = ""
    by: str = ""
    where: tuple[tuple[str, str, Any], ...] = ()  # (column, one of is, not, over, under, has, value)
    top: int = 0
    falling: bool = True


_DO = (
    ("average", r"average|mean|avg"), ("count", r"how many|count|number of"), ("highest", r"highest|most|best|largest|biggest|maximum|max|top|greatest|expensive|strongest|busiest"),
    ("lowest", r"lowest|least|worst|smallest|minimum|min|cheapest|weakest|slowest|quietest"), ("sum", r"total|sum|how much|altogether|add up|spent|earned|revenue"),
)  # fmt: skip


def dated(table: Table) -> Table:
    """The table with the month, year, quarter, week and weekday of its dates, for "which month was best". Only if it has one column of dates."""
    when = [c for c in table.columns if table.kind(c) == "date"]
    if len(when) != 1:
        return table
    at = table.columns.index(when[0])
    ways = {"Month": lambda d: f"{d:%B %Y}", "Year": lambda d: f"{d.year}", "Quarter": lambda d: f"Q{(d.month + 2) // 3} {d.year}", "Week": lambda d: f"week of {d - timedelta(days=d.weekday()):%Y-%m-%d}", "Weekday": lambda d: f"{d:%A}"}
    new = {n: way for n, way in ways.items() if n.lower() not in (c.lower() for c in table.columns)}
    rows = sorted(table.rows, key=lambda r: (not isinstance(r[at], date), r[at].isoformat() if isinstance(r[at], date) else ""))
    return Table([*table.columns, *new], [[*r, *(way(r[at]) if isinstance(r[at], date) else "" for way in new.values())] for r in rows], table.name)


def asked(text: str, table: Table) -> Question | None:
    """The question, if words of the user name the columns; None when it needs more thought."""
    table = dated(table)
    low = " " + re.sub(r"[\w-]+\.(?:csv|xlsx?m?|tsv)\b", " ", text.lower()) + " "
    do = next((d for d, words in _DO if re.search(rf"\b(?:{words})\b", low)), "")
    numbers = [c for c in table.columns if table.kind(c) == "number"]
    where, left = _only(low, table)
    m = re.search(r"\b(?:by|per|for each|for every|in each|each|every)\s+(?:the\s+)?([\w ]{2,30}?)(?=\s*(?:$|[,.?!]|\band\b|\bin\b|\bfrom\b|\bas\b|\bwith\b))", left)
    by = table.column(m[1]) if m else None
    if m and not by or _LIMITS.search(left):
        return None  # something in the question is not understood: no number is better than a wrong one
    value = by if by in numbers and do in ("highest", "lowest") else None  # "top 2 products by revenue"
    if value:
        by = None
    rest = left.replace(m[0], " ") if m else left
    named = [c for c in table.columns if c != by and _stems(c) & _stems(rest)]
    value = value or next((c for c in named if c in numbers), None) or next((c for c in numbers if re.search(r"total|amount|sales|revenue|price|cost|value|sum", c, re.IGNORECASE)), None) or (numbers[0] if len(numbers) == 1 else None)
    if not do:
        return Question("sum", value, by, where) if by and value else None
    if do == "count":
        return Question("count", "", by or "", where)
    if not value:
        return None
    if do in ("highest", "lowest") and not by and (re.search(r"\bwhich\b|\bwho\b", left) or not re.search(rf"\b(?:{dict(_DO)[do]})\b (?:\w+ )?{re.escape(value.lower())}\W*$", left)):  # "which product sold best", not "the highest price"
        by = next((c for c in named if c != value and c not in numbers), None) or ""
        if not by and re.search(r"\bwhich\b|\bwho\b", left):
            return None
    top = re.search(r"\b(?:top|best|first|highest|lowest|worst|last) (\d+)\b", low)
    return Question(do, value, by or "", where, int(top[1]) if top else 0)


_LIMITS = re.compile(r"\b(?:over|above|under|below|more than|less than|at least|at most|between|before|after|since|until|except|without|not|only|last|this|next|exactly|compared?|versus|vs|percent|percentage|share|\d{4}|" + "|".join(dates.MONTHS) + r")\b", re.IGNORECASE)


def _only(text: str, table: Table) -> tuple[tuple[tuple[str, str, Any], ...], str]:
    """Conditions in plain words, a value that stands in a column of words ("in the north") or "over 500", and what is left of the sentence without them."""
    found: list[tuple[str, str, Any]] = []
    for c in table.columns:
        if table.kind(c) != "text":
            continue
        values = {str(v).strip() for v in table.values(c) if v not in (None, "")}
        if c == "Month" and len({v[-4:] for v in values}) == 1:  # one year only: "in March" is clear
            text = re.sub(r"\b(" + "|".join(v[:-5].lower() for v in values) + r")\b(?! \d{4})", lambda m: f"{m[0]} {next(iter(values))[-4:]}", text)
        hit = [v for v in values if len(v) > 1 and re.search(rf"(?<!\w){re.escape(v.lower())}s?(?!\w)", text)] if len(values) <= 500 else []
        if len(hit) == 1 and hit[0].lower() not in (x.lower() for x in table.columns):
            found.append((c, "is", hit[0]))
            text = re.sub(rf"(?:\b(?:in|of|for|from|at|with) (?:the )?)?(?<!\w){re.escape(hit[0].lower())}s?(?!\w)", " ", text)
    how = r"(over|above|more than|under|below|less than)"
    for m in [*re.finditer(rf"\b(?P<c>\w+) (?:is |are |was )?{how} (?P<v>\S*\d\S*)", text), *re.finditer(rf"\b{how} (?P<v>\S*\d\S*) (?P<c>\w+)", text)]:
        value, column = number(m["v"].strip(" .,?!")), table.column(m["c"])
        if value is not None and column and table.kind(column) == "number":
            found.append((column, "over" if re.search("over|above|more", m[0]) else "under", value))
            text = text.replace(m[0], " ")
            break
    return tuple(found), text


def chosen(table: Table, where: Iterable[tuple[str, str, Any]]) -> Table:
    rows = table.rows
    for column, how, value in where:
        i = table.columns.index(column)
        want = number(value) if table.kind(column) == "number" else (day(value) or value)
        def fits(v: Any, how: str = how, want: Any = want) -> bool:
            if v in (None, ""):
                return how == "not"
            same = str(v).strip().lower() == str(want).strip().lower() or v == want
            if how in ("is", "not"):
                return same is (how == "is")
            if how == "has":
                return str(want).lower() in str(v).lower()
            try:
                return bool(v > want) if how == "over" else bool(v < want)
            except TypeError:
                return False
        rows = [r for r in rows if fits(r[i])]
    return Table(list(table.columns), [list(r) for r in rows], table.name)


def worked_out(question: Question, table: Table) -> tuple[str, Table]:
    """The answer in one sentence, and the table behind it."""
    own = list(table.columns)
    part = chosen(dated(table), question.where)

    def bare(t: Table) -> Table:
        """Without the months and weeks that only the calculation needs."""
        return Table(own, [r[: len(own)] for r in t.rows], t.name)

    only = " where " + " and ".join(f"{c} {({'is': 'is', 'not': 'is not', 'over': 'is over', 'under': 'is under', 'has': 'has'})[h]} {shown(v)}" for c, h, v in question.where) if question.where else ""
    if question.do == "list":
        if question.column:
            part = ordered(part, question.column, question.falling)
        part.rows = part.rows[: question.top or None]
        return f"{len(part.rows)} rows{only}.", bare(part)
    if not part.rows:
        return f"There are no rows{only}.", bare(part)
    c, by = question.column, question.by
    nothing = sum(v in (None, "") for v in part.values(c)) if c else 0
    left = f" ({nothing} rows without {c} are left out)" if nothing else ""

    def work(values: list[Any]) -> Any:
        filled = [v for v in values if isinstance(v, int | float)]
        if question.do == "count":
            return len(values)
        if not filled:
            return None
        if question.do == "average":
            return round(sum(filled) / len(filled), 2)
        value = sum(filled)
        return round(value, 2) if isinstance(value, float) else value

    if not by:
        if question.do in ("highest", "lowest"):
            best = (max if question.do == "highest" else min)((v for v in part.values(c) if isinstance(v, int | float)), default=None)
            hits = Table(part.columns, [r for r in part.rows if r[part.columns.index(c)] == best], "Result")
            return f"The {question.do} {c}{only} is {shown(best)}{left}.", bare(hits)
        value = work(part.values(c) if c else [1] * len(part.rows))
        what = {"sum": f"The total of {c}", "average": f"The average of {c}", "count": "The number of rows"}[question.do]
        return f"{what}{only} is {shown(value)}, from {len(part.rows)} rows{left}.", Table([c or "Rows"], [[value]], "Result")
    groups: dict[str, list[Any]] = {}
    names: dict[str, Any] = {}
    at, col = part.columns.index(by), part.columns.index(c) if c else -1
    for r in part.rows:
        key = str(r[at] if r[at] not in (None, "") else "(empty)").strip()
        names.setdefault(key.lower(), key if not isinstance(r[at], date) else r[at])
        groups.setdefault(key.lower(), []).append(r[col] if c else 1)
    title = {"average": f"Average {c}", "count": "Rows"}.get(question.do, f"Total {c}" if not re.match(r"total\b", c, re.IGNORECASE) else c)
    result = Table([by, title], [[names[k], work(v)] for k, v in groups.items()], f"By {by}")
    if by in own or question.do in ("highest", "lowest"):  # months stay in the order of time
        result = ordered(result, title, question.do != "lowest")
    if question.do in ("highest", "lowest"):
        first = [r for r in result.rows if r[1] == result.rows[0][1]][: max(1, question.top)]
        if question.top > 1:
            result.rows = result.rows[: question.top]
            return f"The {question.top} {question.do} by {c}{only}: " + "; ".join(f"{shown(a)} {shown(b)}" for a, b in result.rows) + f"{left}.", result
        both = " and ".join(shown(r[0]) for r in first)
        return f"{both} {'have' if len(first) > 1 else 'has'} the {question.do} {c}{only}: {shown(first[0][1])}" + (f", then {shown(result.rows[len(first)][0])} with {shown(result.rows[len(first)][1])}" if len(result.rows) > len(first) else "") + f"{left}.", result
    told = "; ".join(f"{shown(a)}: {shown(b)}" for a, b in result.rows[:12])
    more = f"; and {len(result.rows) - 12} more" if len(result.rows) > 12 else ""
    whole = f". Together {shown(work(part.values(c)) if c else len(part.rows))}" if question.do in ("sum", "count") else ""
    return f"{title} by {by}{only}: {told}{more}{whole}{left}.", result


def ordered(table: Table, column: str, falling: bool = False) -> Table:
    i = table.columns.index(column)
    filled = [r for r in table.rows if r[i] not in (None, "")]
    empty = [r for r in table.rows if r[i] in (None, "")]
    try:
        filled.sort(key=lambda r: r[i], reverse=falling)
    except TypeError:
        filled.sort(key=lambda r: str(r[i]).lower(), reverse=falling)
    return Table(table.columns, filled + empty, table.name)


def repeated(table: Table, column: str = "") -> tuple[Table, Table]:
    """(the rows that came before already, the table without them). The first of the same rows stays."""
    seen: set[tuple[str, ...]] = set()
    again: list[list[Any]] = []
    once: list[list[Any]] = []
    for r in table.rows:
        cells = [r[table.columns.index(column)]] if column else r
        key = tuple(str(v if v is not None else "").strip().lower() for v in cells)
        (again if key in seen else once).append(r)
        seen.add(key)
    return Table(table.columns, again, "Duplicates"), Table(table.columns, once, table.name)


def difference(a: Table, b: Table) -> tuple[str, list[Table]]:
    """What stands only in one of two tables, and which cells changed in rows that both have."""
    same = [c for c in a.columns if b.column(c)]
    if not same:
        return "The two tables have no column in common, so I cannot compare them.", []
    pair = {c: b.column(c) or "" for c in same}
    words = lambda t, c: [str(v if v is not None else "").strip().lower() for v in t.values(c)]  # noqa: E731
    key = next((c for c in sorted(same, key=lambda c: a.kind(c) == "number") if len(set(words(a, c))) == len(a.rows) and len(set(words(b, pair[c]))) == len(b.rows)), "")
    if not key:
        left, right = ({tuple(shown(r[t.columns.index(cols[c])]) for c in same) for r in t.rows} for t, cols in ((a, {c: c for c in same}), (b, pair)))
        only_a, only_b = Table(same, [list(r) for r in sorted(left - right)], f"Only in {a.name}"), Table(same, [list(r) for r in sorted(right - left)], f"Only in {b.name}")
        told = [f"Only in {t} ({len(x.rows)}): " + "; ".join(", ".join(map(str, r)) for r in x.rows[:6]) for t, x in ((a.name, only_a), (b.name, only_b)) if x.rows]
        return ". ".join(told) + "." if told else "The rows of both are the same.", [only_a, only_b]
    mine, theirs = dict(zip(words(a, key), a.rows, strict=True)), dict(zip(words(b, pair[key]), b.rows, strict=True))
    changed = Table([key, "Column", a.name[:40], b.name[:40]] if a.name != b.name else [key, "Column", "First", "Second"], [], "Changed")
    for k in mine.keys() & theirs.keys():
        for c in same:
            one, two = mine[k][a.columns.index(c)], theirs[k][b.columns.index(pair[c])]
            if one != two and str(one if one is not None else "").strip().lower() != str(two if two is not None else "").strip().lower():
                changed.rows.append([mine[k][a.columns.index(key)], c, one, two])
    changed.rows.sort(key=lambda r: str(r[0]))
    only_a = Table(a.columns, [r for k, r in mine.items() if k not in theirs], f"Only in {a.name}")
    only_b = Table(b.columns, [r for k, r in theirs.items() if k not in mine], f"Only in {b.name}")
    said = [f"{len(changed.rows)} cells differ" + (": " + "; ".join(f"{shown(r[0])}, {r[1]}: {shown(r[2]) or 'empty'} and {shown(r[3]) or 'empty'}" for r in changed.rows[:6]) if changed.rows else "")]
    said += [f"{len(t.rows)} rows are {t.name[0].lower() + t.name[1:]}" + (": " + ", ".join(shown(r[t.columns.index(key if t is only_a else pair[key])]) for r in t.rows[:6]) if t.rows else "") for t in (only_a, only_b)]
    return ". ".join(said) + ".", [t for t in (changed, only_a, only_b) if t.rows]
