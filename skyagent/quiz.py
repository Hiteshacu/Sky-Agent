"""A practice quiz answered quickly: the whole page is read in one look, also what is scrolled away; the AI gets only the
question and its choices; the program finds the place, scrolls exactly there, clicks and looks whether it was taken.

Measured on a film of the owner's friend: the general loop needed 16 to 20 seconds for each step and answered nothing, because
the choices lay below the screen. choices.py reads one question that is in view, also from a picture; here is the rest."""
from __future__ import annotations

import contextlib
import copy
import re
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from PIL import Image, ImageChops

from . import choices, eyes, guard, inputs, modes, question_intent, reader, safety, screen, tasker, touch, winapi
from .choices import Question
from .screen import Element, Observation
from .winapi import Rect

if TYPE_CHECKING:
    from typing import Any as _Base

    from .inputs import Control
else:
    _Base = object

NOTCH = 100  # pixels that one notch of the wheel moves a page, until it was seen
TRIES = 6  # to bring something into view
AT_ONCE = 3  # questions asked at the same time, if all of them stand on one page
AHEAD = 20.0  # seconds that an answer is kept which was asked while the user was still speaking
_ALL_OF_THEM = re.compile(
    r"(?:(?:okay|ok|now|please|so|then|sky|and|just) )*(?:answer|solve|complete|finish|do|attempt) (?:them all|all(?: of (?:them|these|those|this|it))?|all (?:these|those|here)|these|those|them|everything|the rest|the remaining ones?|(?:this|the|my) (?:whole |full |entire |practice )*(?:test|quiz|page|paper|exercise))"
    r"(?: (?:here|now|please|too|on (?:this|the) page|one by one|for me))*", re.IGNORECASE)
_THIS_ONE = re.compile(  # with a question on the page there is no doubt what is meant
    r"(?:(?:okay|ok|now|please|so|then|sky|and|just|yes|yeah|yep|sure) )*(?:(?:answer|solve|attempt) (?:it|this|that)(?: one| question)?|(?:click|select|choose|mark|tick|pick|take|give|put|find)(?: on)? (?:the )?(?:(?:correct|right|best) (?:one|answer|option|choice)|answer))"
    r"(?: (?:here|now|please|too|for (?:me|this|that|it)|(?:for|of|in|to) (?:this|the|that)(?: above| below)? (?:one|question|page)))*", re.IGNORECASE)
_THE_REST = re.compile(
    r"(?:(?:okay|ok|now|please|so|then|sky|and|just|yes|yeah) )*(?:(?:do|answer|solve) (?:the )?(?:same(?: thing)?|this|it|like (?:this|that))(?: only)? (?:for|with|to|in) (?:all|every|each|the (?:other|rest|next|remaining))\b.{0,30}|(?:continue|go on|carry on|keep going|keep answering)(?: (?:like (?:that|this)|the same way|answering|with (?:the (?:rest|others|next(?: ones)?)|all(?: of them)?)))(?: only)?)"
    r"(?: (?:questions?|ones?|too|now|please))*", re.IGNORECASE)
_WHICH = re.compile(r"(?:(?:okay|ok|so|and|sky|please|tell me|now) )*(?:what|which)(?: one)?(?: is|'s|s) (?:the )?(?:(?:correct|right|best) )?(?:answer|option|one)(?: (?:here|now|please|(?:for|of|to) (?:this|it|that|the)(?: question| one)?))*", re.IGNORECASE)
_DO_IT = re.compile(r"(?:(?:yes|yeah|yep|ok|okay|sure|please|haan|go ahead|do it|do that|answer it|click it|tick it|that|allow it|allow)[ ,.!]*)+", re.IGNORECASE)
AFTER_READING = 90.0  # seconds in which "yes" means the question that was read out
PAGE_READY, PAGE_STILL = 6.0, 1.2  # seconds until a page must have told what is on it, and in which it says nothing new
NEW_PAGE = 6.0  # seconds until the next question must be there
_ALONE = ("button", "radio", "listitem", "custom", "group", "link", "checkbox")
_WAYS = re.compile(  # what stands around a question and is no answer
    r"\W*(?:next|previous|prev|back|skip|submit|finish|end|hint|use hint|help|report|share|save|menu|start|restart|reset|review|clear|mark|flag|bookmark|home|"
    r"log ?in|log ?out|sign ?(?:in|up|out)|settings|close|cancel|continue|check|subscribe|comment|leave a comment|reply|print|download|show|view|explain|explanation|"
    r"solution|answer|discuss|subjects?)\b.{0,24}", re.IGNORECASE)
_NEW_ONE = re.compile(r"(?:(?:question|q)\.?\s*)?\d{1,3}\s*[.):]\s+\S.*|(?:question|q)\s*\d{1,3}\b.*|.*\?", re.IGNORECASE | re.DOTALL)
_ABOUT_QUESTIONS = re.compile(r"\b(?:quiz(?:zes)?|questions?|mcqs?|scores?|points?|marks)\b", re.IGNORECASE)
_WRITTEN = re.compile(r"[=+×÷*/^<>;{}²³√∑]|\w\(")  # the picture holds a program or a formula
_DRAWN = re.compile(r"\b(?:diagram|graph|chart|map|circuit|drawing|photo|shape|colou?r)\b", re.IGNORECASE)
_IN_A_PICTURE = re.compile(r"\b(?:picture|image|figure|diagram|graph|chart|shown|below|above|following|given)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Found:
    """A question on the whole page."""

    question: Question
    around: str  # everything that stands with it: code, a table, a hint what to do
    picture: Rect | None = None  # an empty place between the question and its choices, as large as a picture


@dataclass
class Vote:
    letter: int | None
    sure: bool = True


# ------------------------------------------------------------------ reading


def _things(o: Observation) -> list[Element]:
    """In the order in which the page is written. The order on the screen would mix a bar that stays at the top with the
    question that is scrolled under it."""
    return [e for e in o.flow if e.name.strip() and not e.editable and not e.password and (e.kind == "text" or e.kind in _ALONE)]


def _groups(things: list[Element]) -> list[tuple[int, int]]:
    """Where the choices of each question begin and end."""
    if radios := [i for i, e in enumerate(things) if e.kind == "radio"]:
        groups = [[radios[0], radios[0]]]
        names = {things[i].name for i in radios}
        for a, b in zip(radios, radios[1:], strict=False):
            if any(e.kind == "text" and e.name not in names and _NEW_ONE.fullmatch(e.name) for e in things[a + 1 : b]):
                groups.append([b, b])
            groups[-1][1] = b
        end = lambda i: next((j for j in range(i + 1, min(i + 3, len(things))) if things[j].kind == "text" and things[j].name in things[i].name), i)  # noqa: E731 - its own words come after it
        return [(a, end(b)) for a, b in groups]
    found: list[tuple[int, int]] = []
    begun, last, letter = -1, -1, ""
    for i, e in enumerate(things):
        m = choices._LABEL.fullmatch(e.name)
        if not m or e.kind == "text" and len(e.name) > 2 and e.name[1] not in ".):-":
            continue
        if m[1] == "A":
            if begun >= 0 and letter > "A":
                found.append((begun, last))
            begun, last, letter = i, i, "A"
        elif begun >= 0 and m[1] in (letter, chr(ord(letter) + 1)):  # the same once more: a button and the words in it
            last, letter = i, m[1]
    if begun >= 0 and letter > "A":
        found.append((begun, last))
    result = []
    for a, b in found:  # the words that stand beside or in the last box
        if len(things[b].name) < 3 and b + 1 < len(things) and things[b + 1].kind == "text":
            b += 1
        result.append((a, b))
    return result


def _without_letters(things: list[Element]) -> list[Element]:
    """Choices that are only a row or a column of boxes of the same size, as "Yes" and "No"; they get their letters here."""
    boxes = [e for e in things if e.kind in _ALONE and e.kind != "radio" and not _WAYS.fullmatch(e.name) and not choices._NUMBER.fullmatch(e.name)]
    best: list[Element] = []
    for i, e in enumerate(boxes):
        same = [x for x in boxes[i:] if x.kind == e.kind and abs(x.rect.width - e.rect.width) <= 0.1 * e.rect.width and abs(x.rect.height - e.rect.height) <= 0.35 * e.rect.height]
        near = all(b.rect.top - a.rect.bottom < 2 * a.rect.height for a, b in zip(same, same[1:], strict=False))
        if 2 <= len(same) <= 8 and near and len({x.name for x in same}) == len(same) and len(same) > len(best):
            best = same
    if not best:
        return things
    begin = next(i for i, e in enumerate(things) if e is best[0])
    if not any(choices._NUMBER.fullmatch(e.name) for e in things) and not any(e.kind == "text" and (e.name.rstrip().endswith(("?", ":", "…", "...")) or "__" in e.name) for e in things[max(0, begin - 6) : begin]):
        return things  # a row of buttons, and no question before it
    inside = [x for x in things if x.kind == "text" and any(b.rect.contains(*x.center) and x.name in b.name for b in best)]
    gone = {id(x) for x in inside}
    words = choices.bare([e.name for e in best])  # "APine", "BOak": the letter and the words are two things on the page
    letter = {id(e): replace(e, name=f"{chr(65 + i)}. {words[i].strip()}") for i, e in enumerate(best)}
    return [letter.get(id(x), x) for x in things if id(x) not in gone]


def _before(things: list[Element], first: Element) -> list[Element]:
    """What leads to the choices, without what only lies over it or beside it: a bar that stays, a list of links in a column of its own."""
    kept, top = [], first.rect.top
    for e in reversed(things):
        if e.rect.top <= top + max(6, e.rect.height // 2):
            kept.append(e)
            top = min(top, e.rect.top)
    return kept[::-1]


def questions(o: Observation) -> list[Found]:
    """Every question of a page that has all its choices, from the top to the bottom."""
    things = _things(o)
    groups = _groups(things)
    drawn = not groups
    if drawn:
        things = _without_letters(things)
        groups = _groups(things)
    loose = any(_ABOUT_QUESTIONS.search(t) for _, t in o.texts)
    found, begin = [], 0
    for n, (a, b) in enumerate(groups):
        before = _before(things[begin:a], things[a])
        marker = next((i for i in range(len(before) - 1, -1, -1) if choices._NUMBER.fullmatch(before[i].name)), None)
        before = before[marker:] if marker is not None else before[-40:]
        after = things[b + 1 :] if n == len(groups) - 1 else []
        begin = b + 1
        asks = next((e.name for e in reversed(before) if e.kind == "text" and _NEW_ONE.fullmatch(e.name) and len(e.name) > 6), "")
        if (q := choices._question([*before, *things[a : b + 1]], loose=loose or marker is not None or bool(asks))) is None:
            continue
        if asks and asks not in q.text and not _NEW_ONE.fullmatch(q.text):
            q = replace(q, text=asks[:1200])  # right above the choices stands a piece of code or the words under a picture
        onward = [e for e in after if choices._NEXT.fullmatch(e.name)]
        buttons = [e for e in onward if e.kind != "text"] or onward
        takers = [e for e in after if e.kind == "button" and tasker._ONE_ANSWER.fullmatch(e.name.strip())]
        q = replace(q, onward=buttons[0] if len(buttons) == 1 else None, finish=any(choices._FINAL.fullmatch(e.name) for e in after),
                    single=bool(takers), taker=takers[0] if len(takers) == 1 else None, lettered=q.lettered and not drawn)
        above = [e for e in before[marker is not None :] if e.kind == "text"]
        around = "\n".join(o.blocks.get(e.name, e.name) for e in above)[-3000:]
        found.append(Found(q, around, _empty_place(q, above, min(e.rect.top for e in q.options))))
    return found


def _empty_place(q: Question, above: list[Element], first: int) -> Rect | None:
    """A picture is told by nothing but the place it takes: a wide gap in the text before the choices."""
    rows = sorted({(e.rect.top, e.rect.bottom) for e in above})
    if not rows:
        return None
    lines = sorted(b - t for t, b in rows)
    usual, edge, best = max(24, lines[len(lines) // 2]), rows[0][1], (0, 0)
    for t, b in [*rows[1:], (first, first)]:
        if t - edge > best[1] - best[0]:
            best = (edge, t)
        edge = max(edge, b)
    if best[1] - best[0] < (90 if _IN_A_PICTURE.search(q.text) else max(130, 4 * usual)):
        return None
    left, right = min(e.rect.left for e in (*above, *q.options)), max(e.rect.right for e in (*above, *q.options))
    return Rect(left, best[0], right, best[1])


def _up_to_the_next(place: Rect, page: Observation, seen: Rect) -> Rect:
    """A drawing is often wider than the words above it and the choices below: a fifth leaf was cut off, and the AI rightly counted four. So it
    reaches to the edge of the page, or to what stands beside it."""
    beside = [e.rect for e in page.flow if e.name.strip() and e.rect.top < place.bottom - 4 and e.rect.bottom > place.top + 4]
    left = max([seen.left, *(r.right for r in beside if r.right <= place.left + 2)])
    right = min([seen.right, *(r.left for r in beside if r.left >= place.right - 2)])
    return Rect(min(left, place.left), place.top, max(right, place.right), place.bottom)


def _without_margin(shown: Image.Image) -> Image.Image:
    """Without the empty paper around it: what is left is larger for the AI, and quicker."""
    picture = shown.convert("RGB")
    box = ImageChops.difference(picture, Image.new("RGB", picture.size, picture.getpixel((0, 0)))).convert("L").point([0] * 13 + [255] * 243).getbbox()
    if box is None:
        return shown
    left, top, right, bottom = box
    box = (max(0, left - 16), max(0, top - 16), min(picture.width, right + 16), min(picture.height, bottom + 16))
    return picture.crop(box) if box[2] - box[0] >= 20 and box[3] - box[1] >= 20 else shown


# ------------------------------------------------------------------- acting


def _span(q: Question, onward: bool) -> Rect:
    """From the first choice to the last, with "Next" if that is pressed afterwards."""
    parts = [e.rect for e in (*q.options, *((q.onward, q.taker) if onward else ())) if e is not None]
    return Rect(min(r.left for r in parts), min(r.top for r in parts), max(r.right for r in parts), max(r.bottom for r in parts))


def _rest(seen: Rect, before: Image.Image | None, control: Control) -> None:
    """Pages glide after the wheel, and tell their places late: wait until the picture has moved and stands still."""
    if before is None:
        return control.sleep(0.3)
    began, last, moved = time.monotonic(), before, False
    while (passed := time.monotonic() - began) < 1.5:
        control.sleep(0.05)
        if (now := touch._picture(seen)) is None:
            return
        moves = touch.differs(last, now)
        moved, last = moved or moves, now
        if not moves and (moved or passed > 0.35):
            break
    control.sleep(0.08)


def laid_out(lines: list[tuple[Rect, str]]) -> str:
    """The words of a picture as they stand there: rows, and what is indented, which belongs to the meaning of code."""
    if not lines:
        return ""
    letter = sorted(r.width / max(1, len(t)) for r, t in lines)[len(lines) // 2] or 1.0
    left = min(r.left for r, _ in lines)
    rows: list[list[tuple[Rect, str]]] = []
    for r, t in sorted(lines, key=lambda x: x[0].center[1]):
        if rows and abs(r.center[1] - rows[-1][0][0].center[1]) < 0.5 * min(r.height, rows[-1][0][0].height):
            rows[-1].append((r, t))
        else:
            rows.append([(r, t)])
    written = []
    for row in rows:
        text = ""
        for r, t in sorted(row, key=lambda x: x[0].left):
            text += " " * max(1 if text else 0, round((r.left - left) / letter) - len(text)) + t
        written.append(text)
    return "\n".join(written)


def colour(shown: Image.Image) -> str:
    """Is a choice painted green or red? Many practice pages mark it like that as soon as it is clicked."""
    pixels = shown.convert("RGB").resize((60, 12)).tobytes()
    green = red = 0
    for i in range(0, len(pixels), 3):
        r, g, b = pixels[i : i + 3]
        green += g >= r + 12 and g >= b + 8
        red += r >= g + 12 and r >= b + 8
    least = 0.03 * len(pixels) / 3
    return "green" if green > least and green > 2 * red else "red" if red > least and red > 2 * green else ""


class _Moved(Exception):
    """What was to be clicked is not where it was a moment ago."""


class Quiz(_Base):
    _ahead: tuple[tuple[Any, ...], Future[Vote], float] | None = None  # the first question, asked while the user was still speaking

    read_out = -1e9  # when a question was read out, and the user was asked whether it shall be answered

    def yes_to_the_question(self, text: str) -> bool:
        return time.monotonic() - self.read_out < AFTER_READING and bool(_DO_IT.fullmatch(text.strip(" .!,?")))

    def about_a_quiz(self, text: str) -> str:
        """ "Answer all of them", "pick the right one", "do the same for the rest", "yes" after a question was read out: orders like that mean
        the questions, if there are some on the page. What was meant, in words that need no page, or ""."""
        words = re.sub(r"\s*[,.]\s+", " ", text.strip(" .!,?"))
        meant = ("answer this question" if self.yes_to_the_question(words) or _THIS_ONE.fullmatch(words)
                 else "answer all the questions" if _ALL_OF_THEM.fullmatch(words) or _THE_REST.fullmatch(words)
                 else "read this question and tell me the correct answer" if _WHICH.fullmatch(words) else "")
        return meant if meant and self.mode == modes.DRIVE and (page := self._whole_page()) and questions(page[0]) else ""

    def _from_under(self, element: Element, o: Observation, control: Control) -> Element:
        """On a web page something may lie over a control that counts as visible: a bar that stays at the top, a banner at the bottom. The click would
        hit that instead, and open its menu. Then the control is brought to the middle first; the same control where it is now."""
        if self.mode != modes.DRIVE or o.window.process not in screen.BROWSER_PROCESSES or not (element.name or element.near) or not touch.lies_over(element):
            return element
        page = self._whole_page()
        if page is None or page[1].top + 0.3 * page[1].height < element.center[1] < page[1].bottom - 0.25 * page[1].height:
            return element  # in the middle it is a window of the page, and no bar: scrolling does not help
        self._brought: Element | None = None
        self._scroll_to(element, control, 0.3)
        return replace(element, rect=self._brought.rect) if self._brought is not None else element

    def _scroll_to(self, wanted: Element, control: Control, edge: float = 0.0) -> bool:
        """Bring something of this page into view that lies further down or up; it is known by its kind, its name and how many like it come before.
        edge: this part of the page at the top and at the bottom is not good enough."""
        def like(o: Observation) -> list[Element]:
            return [e for e in o.flow if e.kind == wanted.kind and e.name == wanted.name and e.near == wanted.near]

        if (page := self._whole_page()) is None:
            return False
        nth = next((i for i, e in enumerate(like(page[0])) if abs(e.rect.top - wanted.rect.top) < 40 and abs(e.rect.left - wanted.rect.left) < 40), 0)
        notch, last = float(NOTCH), None
        for _ in range(TRIES):
            control.checkpoint()
            if (page := self._whole_page()) is None or len(same := like(page[0])) <= nth:
                return False
            seen, y = page[1], same[nth].rect.center[1]
            self._brought = same[nth]
            if seen.top + max(0.13, edge) * seen.height <= y <= seen.bottom - max(0.08, edge) * seen.height:
                return True
            if last is not None:
                if y == last[0]:
                    return seen.top < y < seen.bottom  # the end of the page
                notch = max(20.0, min(400.0, abs(y - last[0]) / abs(last[1])))
            notches = max(-60, min(60, round((y - seen.center[1]) / notch))) or (1 if y > seen.center[1] else -1)
            last, before = (y, notches), touch._picture(seen)
            self.host.point(*seen.center)
            inputs.scroll(*seen.center, notches, control)
            _rest(seen, before, control)
        return False

    def _whole_question(self) -> Question | None:
        """The one question of this page, also if its choices are scrolled away."""
        page = self._whole_page()
        found = questions(page[0]) if page else []
        return found[0].question if len(found) == 1 else None

    def begin_ahead(self, text: str) -> None:
        """The user is still speaking, and it is clear already that questions are to be answered: the first one is read and asked now."""
        goal = question_intent.interpret(text)
        if not goal or goal[0] != "answer_choices" or goal[1].get("from") or self._ahead and time.monotonic() - self._ahead[2] < AHEAD:
            return

        def work() -> None:
            page = self._whole_page()
            found = questions(page[0]) if page else []
            if page is None or not found or tasker.real_exam(page[0]) or tasker.real_exam(self._observe()):
                return
            f = found[0]
            place = f"question {f.question.number} of {f.question.total}" if f.question.number else f"{len(found)} question{'s' * (len(found) > 1)}"
            self.host.status(f"I see the quiz: {place}")  # said while the user is still speaking
            if f.picture is not None or any(e.selected for e in f.question.options):
                return
            answer: Future[Vote] = Future()
            self._ahead = (f.question.key, answer, time.monotonic())
            try:
                answer.set_result(_Run(self, goal[1], inputs.Control(), page[0]).ask(f))
            except Exception as error:  # noqa: BLE001 - only a short cut: it is asked again when the work begins
                answer.set_exception(error)

        self._ahead = None
        threading.Thread(target=lambda: guard.safely("quiz ahead", work), name="sky-quiz-ahead", daemon=True).start()

    def _asked_ahead(self, key: tuple[Any, ...], control: Control) -> Vote | None:
        ahead, self._ahead = self._ahead, None
        if ahead is None or ahead[0] != key or time.monotonic() - ahead[2] > AHEAD:
            return None
        while not ahead[1].done():
            control.checkpoint()
            if control.has_messages:
                return None
            time.sleep(0.02)
        return None if ahead[1].exception() else ahead[1].result()

    def _whole_page(self) -> tuple[Observation, Rect] | None:
        with contextlib.suppress(OSError, RuntimeError, ValueError, screen.comtypes.COMError):
            return screen.whole(self._expected or winapi.foreground_window())
        return None

    def _first_look(self, context: Any, control: Control) -> tuple[tuple[Observation, Rect] | None, list[Found]]:
        """A browser tells what is on its pages only from the first question on, and a page may still be loading: look again until there is a
        question, or nothing more comes. It was given up after half a second before, and the slow general way guessed."""
        began = since = time.monotonic()
        things = -1
        while True:
            page = self._whole_page()
            found = questions(page[0]) if page else []
            now = time.monotonic()
            if found or context.observation.window.process not in screen.BROWSER_PROCESSES:
                return page, found
            if (count := len(page[0].flow) if page else 0) != things:
                things, since = count, now
            if now - began > PAGE_READY or things > 0 and now - since > PAGE_STILL:
                return page, found
            self.host.status("Reading the whole page…")
            control.sleep(0.15)

    def _do_answer_choices(self, args: dict[str, Any], context: Any, control: Control) -> str:
        first, found = self._first_look(context, control)
        if not found or first is None:
            return self._answer_by_sight(args, context, control)  # one question in view, maybe drawn as a picture
        limit = int(args.get("limit", 50))
        if not 1 <= limit <= 50:
            raise ValueError("Please choose between 1 and 50 questions per run.")
        if tasker.real_exam(context.observation) or tasker.real_exam(first[0]):
            raise safety.Declined("This looks like a real test that counts for something. I only help with practice pages.", final=True)
        run = _Run(self, args, control, first[0])
        if limit > 1:
            self._remember_whole(self._request)
        return run.all_on_one_page(found, limit) if len(found) > 1 else run.one_after_the_other(found[0], limit)


class _Run:
    def __init__(self, agent: Any, args: dict[str, Any], control: Control, o: Observation) -> None:
        self.agent, self.args, self.control = agent, args, control
        self.window, self.place = o.window, self._place(o)
        self.notch = float(NOTCH)
        self.bar = 0.13  # this part at the top of the page may lie under a bar that stays there
        self.answered: list[str] = []
        self.unsure: list[str] = []
        self.open: list[str] = []  # nobody could answer them, and the page lets them be passed over
        self.marked: dict[str, str] = {}  # what the page itself shows: "green", or the letter that it shows as right instead
        self.taken_back = False
        self.allowed = False  # to click "Submit answer" after each question
        self.began = time.monotonic()
        self.brain = agent._task_brain() or agent.brain
        if any(f.picture is not None for f in questions(o)):
            reader.warm_up()

    @staticmethod
    def _place(o: Observation) -> tuple[int, int, str]:
        """The same site in the same window; the address may name the question and change with it."""
        address = next((e.value or "" for e in o.elements if e.kind == "document"), "")
        return o.window.hwnd, o.window.pid, re.sub(r"^\w+://", "", address).split("/")[0].lower()

    # -------------------------------------------------------------- looking

    def look(self) -> tuple[Observation, Rect]:
        self.control.checkpoint()
        if self.control.has_messages:
            raise safety.Instead(self.control.take_messages()[-1])
        now = self.agent._whole_page()
        if now is None or self._place(now[0]) != self.place:
            raise safety.Unverified("The active page changed. I stopped the question sequence." + self.so_far())
        return now

    def there(self, key: tuple[Any, ...]) -> tuple[Observation, Rect, Found] | None:
        o, seen = self.look()
        return next(((o, seen, f) for f in questions(o) if f.question.key == key), None)

    def so_far(self) -> str:
        return f" {len(self.answered)} question(s) are answered." if self.answered else ""

    # ------------------------------------------------------------- the answer

    def ask(self, f: Found) -> Vote:
        q, shown, words, enough = f.question, None, "", False
        around = f.around if len(f.around) > len(q.text) + 3 else ""
        if f.picture is not None:
            shown, words = self.picture_of(f)
            around += f"\nTHE TEXT IN THE PICTURE of this question, as a program read it (single letters and signs may be wrong, such as l for 1):\n{words}" if words else "\n(There is a picture with this question.)"
            enough = bool(words) and "(This reading is poor" not in words and bool(_WRITTEN.search(words)) and not _DRAWN.search(q.text) and (bool(getattr(self.brain, "online", False)) or not self.sees_quickly())
        brain = copy.copy(self.brain) if hasattr(self.brain, "decide") else self.brain  # several may be asked at the same time
        if shown is None or enough:  # a program or a formula is words: they say all of it, and are answered sooner than a picture. It is looked at only if they do not do
            by_words = Vote(*choices.vote(brain, q, self.control, around))
            if shown is None or by_words.letter is not None and by_words.sure:
                return by_words
        picture = eyes._sent(shown) if self.may_send() else ""
        if enough and not picture:
            return by_words
        seen = Vote(*choices.vote(brain, q, self.control, around, picture))
        if shown is not None and not picture and not _WRITTEN.search(words):
            return Vote(seen.letter, False)  # it has not seen the drawing: a small AI says "the image shows 4 leaves" all the same
        return by_words if enough and seen.letter is None else seen

    def sees_quickly(self) -> bool:
        """The model on this PC lies on the graphics card. Without one, the picture of a question costs 5 to 10 seconds more (measured)."""
        return (tasker.taskbrain.on_the_card(getattr(self.brain, "model", "")) or 0.0) > 0.85

    def may_send(self) -> bool:
        """The picture of the question goes to an AI that can see, if the user allows pictures at all."""
        if choices.no_pictures_now() or not hasattr(self.brain, "decide") or not isinstance(self.brain, tasker.taskbrain.TaskBrain):
            return False
        if not self.brain.online:  # nothing leaves this PC, and the part with the question is small: it is looked at without a graphics card too
            return eyes.can_see(self.brain)
        if not self.agent._may_look(self.brain):
            return False
        if self.agent.settings.task_eyes != "on":
            return bool(self.agent._pictures_allowed(self.brain, self.window.title))
        return True

    def picture_of(self, f: Found) -> tuple[Image.Image | None, str]:
        assert f.picture is not None
        now = self.bring(f.question.key, lambda x: x.picture, whole=True)
        if now is None or now[2].picture is None:
            return None, ""
        page, seen, again = now
        assert again.picture is not None
        r = _up_to_the_next(again.picture, page, seen)
        r = Rect(max(r.left, seen.left), max(r.top, seen.top), min(r.right, seen.right), min(r.bottom, seen.bottom))
        if r.width < 20 or r.height < 20:
            return None, ""
        words = ""
        for wait in (0.7, 0.0):  # many pages load a picture only when it comes into view: an empty place is looked at once more
            o = self.agent._observe()
            part = _without_margin(eyes._patch(eyes._without_secrets(o), o.window_rect, r))
            with contextlib.suppress(OSError, ValueError, RuntimeError, TimeoutError):
                found, well = reader.lines(part)
                words = laid_out(found)[:1500]
                if words and not well:
                    words += "\n(This reading is poor: lines and signs may be missing. If something needed is missing, the answer is ?.)"
            if words or not wait:
                break
            self.control.sleep(wait)
        return part, words

    # --------------------------------------------------------------- the place

    def bring(self, key: tuple[Any, ...], which: Any, whole: bool = False) -> tuple[Observation, Rect, Found] | None:
        """Scroll until a part of the question lies well inside the page: not under a bar at its top or its bottom."""
        before: int | None = None
        turned = 0
        for _ in range(TRIES + 2):
            if (now := self.there(key) or self.soon(key)) is None:
                return None
            _, seen, f = now
            r: Rect | None = which(f)
            if r is None:
                return now
            top, bottom = seen.top + self.bar * seen.height, seen.bottom - 0.08 * seen.height
            y = r.center[1]
            if (r.top >= top and r.bottom <= bottom) if whole and r.height < bottom - top else top <= y <= bottom:
                return now
            if before is not None and y == before:
                return now if seen.top < y < seen.bottom else None  # the end of the page: more is not possible
            if before is not None and abs(turned) > 1 and (before - y) * turned > 0:  # measured here, when the page has come to rest: while it still glides a notch seems short
                self.notch = max(20.0, min(400.0, abs(y - before) / abs(turned)))
            before, aim, all_of_it = y, y, _span(f.question, bool(self.args.get("advance")))
            if not whole and all_of_it.height < bottom - top and all_of_it.top <= r.top and r.bottom <= all_of_it.bottom:
                aim = all_of_it.center[1]  # then the next click needs no scrolling
            notches = round((aim - (top + bottom) / 2) / self.notch) or (1 if y > seen.center[1] else -1)
            if notches * turned < 0:  # it went too far: back by half of that at most, or it swings more and more
                notches = max(1, min(abs(notches), abs(turned) // 2)) * (1 if notches > 0 else -1)
            turned = notches
            self.agent.host.point(*seen.center)
            looked = touch._picture(seen)
            inputs.scroll(*seen.center, notches, self.control)
            _rest(seen, looked, self.control)
            self.still(key, which, y)
        return None

    def soon(self, key: tuple[Any, ...]) -> tuple[Observation, Rect, Found] | None:
        """A page that is just being drawn anew has only a part of its question for a moment."""
        ends = time.monotonic() + 1.0
        while time.monotonic() < ends:
            self.control.sleep(0.06)
            if now := self.there(key):
                return now
        return None

    def marks(self, f: Found) -> None:
        """Does the page show which choice was right? The one that was taken is red then, and another one green."""
        name = self.name(f.question) or str(len(self.answered))
        taken = next((ord(a.split()[1]) - 65 for a in self.answered if a.split()[0] == name), None)
        if taken is None or taken >= len(f.question.options):
            return
        area = _span(f.question, False)
        if (shown := touch._picture(area)) is None:
            return
        colours = [colour(shown.crop((r.left - area.left, r.top - area.top, r.right - area.left, r.bottom - area.top))) for r in (e.rect for e in f.question.options)]
        others = [i for i, c in enumerate(colours) if c == "green" and i != taken]
        if colours[taken] == "red" and len(others) == 1:
            self.marked[name] = chr(65 + others[0])
        elif colours[taken] == "green" and not others:
            self.marked[name] = "green"

    def hit(self, key: tuple[Any, ...], which: Any, see: Any = None) -> tuple[Observation, Element, Found, Image.Image | None] | None:
        """Bring it into view and click it; its place is read once more when the pointer is there already."""
        for _ in range(TRIES):
            now = self.bring(key, lambda x: e.rect if (e := which(x)) else None)
            target: Element | None = which(now[2]) if now else None
            if now is None or target is None:
                return None
            place = target.rect
            if self.bar < 0.4 and place.center[1] < now[1].center[1] and touch.lies_over(target):
                self.bar += 0.12
                continue
            self.agent.host.point(*place.center)
            before = self.shot(target)

            def there_still(place: Rect = place) -> None:
                again = self.there(key)
                e = which(again[2]) if again else None
                if again is None or e is None or abs(e.rect.top - place.top) > 3 or abs(e.rect.left - place.left) > 3:
                    raise _Moved
                if see:
                    see(again[2])

            try:
                inputs.click(*place.center, self.control, ready=there_still)
            except _Moved:
                self.control.sleep(0.12)
                continue
            return now[0], target, now[2], before
        return None

    def still(self, key: tuple[Any, ...], which: Any, before: int) -> int | None:
        """Pages glide: wait until it moves no more."""
        last, ends = None, time.monotonic() + 1.2
        while time.monotonic() < ends:
            now = self.there(key)
            r = which(now[2]) if now else None
            if r is None:
                return None
            y = int(r.center[1])
            if y == last and (y != before or time.monotonic() > ends - 0.8):
                return y
            last = y
            self.control.sleep(0.04)
        return last

    # -------------------------------------------------------------- the clicks

    def choose(self, f: Found, index: int) -> tuple[Found, bool]:
        """Click a choice; the question as it is afterwards, and whether the page has gone on by itself."""
        q = f.question
        def option_of(x: Found) -> Element:
            e = x.question.options[index]
            if not self.is_answer(x, e):
                raise safety.Unverified("This control may perform another action. I left it alone." + self.so_far())
            return e

        if (clicked := self.hit(q.key, option_of)) is None:
            raise safety.Unverified("The question changed just before the click." + self.so_far())
        o, target, live, before = clicked
        ends, asked, once_more = time.monotonic() + 3, live.question, True
        while True:
            o, _ = self.look()
            there = questions(o)
            after = next((x for x in there if x.question.key == q.key), None)
            if after is not None:
                option = after.question.options[index]
                if option.selected or option.selected is None and (after.question.onward and not asked.onward or after.question.single and not asked.single
                                                                    or after.question.finish and not asked.finish):
                    return after, False
                if option.selected is None and time.monotonic() > ends - 2.4 and self.painted(before, option):
                    return after, False
                if once_more and time.monotonic() > ends - 2.2 and not option.rect.contains(*target.center):  # the page was still gliding, and the click went beside it
                    once_more = False
                    if (clicked := self.hit(q.key, option_of)) is None:
                        raise safety.Unverified("The question changed just before the click." + self.so_far())
                    o, target, live, before = clicked
                    ends = time.monotonic() + 3
                    continue
            elif there and q.number and there[0].question.number == q.number + 1:
                return there[0], True
            if time.monotonic() > ends:
                raise safety.Unverified(f"I could not verify selection on question {self.name(q)}. I stopped before Next." + self.so_far())
            self.control.sleep(0.06)

    @staticmethod
    def is_answer(f: Found, target: Element) -> bool:
        """Lettered boxes and radio buttons between a question and "Next" are answers, whatever they say: "Delete the file" may be right.
        A box without a letter that does something else on many pages is not clicked."""
        return target.kind == "radio" or target.kind == "text" or f.question.lettered or not choices._UNSAFE.match(target.name) and safety.for_click(target).level == safety.Level.NONE

    def shot(self, e: Element) -> Image.Image | None:
        r = e.rect
        shown = touch._picture(Rect(r.left - 24, r.top - 6, r.right + 6, r.bottom + 6))
        return shown.convert("RGB") if shown else None

    def painted(self, before: Image.Image | None, e: Element) -> bool:
        """No word tells that it is chosen, but it looks different now, also after the pointer has left it."""
        if before is None:
            return False
        inputs.move_to(e.rect.left - 40, e.rect.top - 30, self.control)
        self.control.sleep(0.25)
        after = self.shot(e)
        if after is None or after.size != before.size:
            return False
        changed = ImageChops.difference(before, after).convert("L").point(lambda v: 255 if v > 14 else 0).histogram()[255]
        return changed > 0.02 * after.width * after.height

    def press(self, key: tuple[Any, ...], which: Any, see: Any = None) -> Found:
        """Click the button that belongs to this question: "Next", "Submit answer"."""
        if (clicked := self.hit(key, which, see)) is None:
            raise safety.Unverified("The page changed before Next." + self.so_far())
        return clicked[2]

    # ------------------------------------------------------------- the two ways

    @staticmethod
    def name(q: Question) -> str:
        return str(q.number) if q.number else (m[1] if (m := re.match(r"(?:question|q)?\s*(\d{1,3})\s*[.):]", q.text, re.IGNORECASE)) else "")

    def decided(self, f: Found, vote: Vote) -> int:
        q = f.question
        if vote.letter is None:
            why = "I cannot see the picture of this question: the AI takes no pictures now" if f.picture is not None and choices.no_pictures_now() else "I’m unsure"
            answer = self.agent._question(f"{why}. Say an option letter or stop.\n" + "\n".join(f"{chr(i + 65)}. {e.name}" for i, e in enumerate(q.options)), of_these=True)
            if not re.fullmatch("[A-Ha-h]", answer) or ord(answer.upper()) - 65 >= len(q.options):
                raise safety.Unverified("I did not select an answer." + self.so_far())
            return ord(answer.upper()) - 65
        if self.agent.settings.ask_before_every_action:
            self.agent._confirm(safety.Risk(safety.Level.ALLOW, f"Select {q.options[vote.letter].name}?"))
        return vote.letter

    def note(self, f: Found, choice: int, vote: Vote) -> None:
        name = self.name(f.question) or str(len(self.answered) + 1)
        self.answered.append(f"{name} {chr(65 + choice)}")
        if vote.letter is not None and not vote.sure:
            self.unsure.append(name)

    def one_after_the_other(self, f: Found, limit: int) -> str:
        done: set[tuple[Any, ...]] = set()
        onward, last = bool(self.args.get("advance")), int(self.args.get("until") or 0)
        start = int(self.args.get("from") or 0)
        while True:
            q = f.question
            if q.key in done:
                raise safety.Unverified("The page returned to a previous question. I stopped." + self.so_far())
            done.add(q.key)
            position = f"{q.number} of {q.total}" if q.number else str(len(self.answered) + 1)
            mine = not (start and q.number and q.number < start)
            chosen = next((e for e in q.options if e.selected), None)
            if mine and chosen is None:
                self.agent.host.status(f"Question {position}…")
                vote = self.ask_and_go_there(f, first=not self.answered)
                if vote.letter is None and self.args.get("repeat") and onward and q.onward and not q.single and not q.finish:  # it does not stop a whole quiz
                    self.open.append(self.name(q) or position)
                    gone_on = False
                else:
                    choice = self.decided(f, vote)
                    self.agent.host.status(f"Question {position} · {chr(65 + choice)} · {q.options[choice].name[:55]}")
                    f, gone_on = self.choose(f, choice)
                    self.note(Found(q, ""), choice, vote)
            elif not self.args.get("repeat"):
                raise safety.Unverified("An answer is already selected. I left it alone.")
            else:
                gone_on = False
            at_end = len(self.answered) + len(self.open) >= limit or bool(last and q.number and q.number >= last) or not self.args.get("repeat")
            if gone_on:
                if at_end:
                    return self.told()
                continue
            if f.question.single and onward:
                f = self.take_it(f)
            if not onward or q.number == q.total != 0 or f.question.finish or at_end and self.args.get("repeat"):
                if mine and (now := self.there(f.question.key)):
                    self.control.sleep(0.25)  # colours fade in
                    self.marks(now[2])
                return self.told()
            if not f.question.onward:
                if self.agent._task_brain() is not None and mine and self.answered:
                    raise LookupError(choices.HANDED_OVER.replace(" and pressed Next", "").format(len(self.answered)))
                if not mine:
                    raise safety.Unverified(f"Question {start} is not open, and this page goes on only when question {q.number} is answered.")
                raise safety.Unverified("I could not identify a unique Next button." + self.so_far())
            if self.agent.settings.ask_before_every_action:
                self.agent._confirm(safety.Risk(safety.Level.ALLOW, "Click Next?"))
            f = self.following(f)
            if at_end:
                return self.told() + ". The next question is open"

    def ask_and_go_there(self, f: Found, first: bool) -> Vote:
        """While the AI works on it, the choices and "Next" are brought into view: afterwards two clicks are left."""
        if f.picture is not None:  # it has to be in view itself, to be looked at
            with self.control.thinking():
                return self.ask(f)
        key, onward = f.question.key, bool(self.args.get("advance"))

        def asked() -> Vote:
            return (self.agent._asked_ahead(key, self.control) if first else None) or self.ask(f)

        with ThreadPoolExecutor(1, "sky-quiz") as pool:
            answer = pool.submit(asked)
            self.bring(key, lambda x: _span(x.question, onward), whole=True)
            with self.control.thinking():
                return answer.result()

    def take_it(self, f: Found) -> Found:
        """ "Submit answer", "Check": takes the answer to this one question. One Allow for the whole quiz, and it says so."""
        key = f.question.key
        def button(x: Found) -> Element | None:
            return x.question.taker
        label = f.question.taker.name if f.question.taker else "Submit answer"
        before = self.agent._allowed_in_this_task  # inside a longer task it may have been allowed already, for this button on this site
        place = (label.strip().lower(), self.window.process, tasker._site(self.agent._observe())) if before is not None and not self.allowed else ("", "", "")
        if not self.allowed and not (before and place in before):
            self.agent._confirm(safety.Risk(safety.Level.ALLOW, f'clicks "{label[:60]}" after each question of this practice quiz, not only once'))
            self.agent._focus_expected()
            if before is not None:
                before.add(place)
        self.allowed = True
        self.press(key, button)
        ends = time.monotonic() + NEW_PAGE
        while time.monotonic() < ends:
            o, _ = self.look()
            there = questions(o)
            after = next((x for x in there if x.question.key == key), None)
            if after and (after.question.onward and not after.question.single or after.question.finish):
                return after
            self.control.sleep(0.08)
        raise LookupError(choices.HANDED_OVER.replace(" and pressed Next", "").format(len(self.answered)))

    def following(self, f: Found) -> Found:
        """Press "Next" and wait for a new question with its choices."""
        q = f.question
        self.press(q.key, lambda x: None if x.question.finish else x.question.onward, self.marks)
        ends = time.monotonic() + NEW_PAGE
        while time.monotonic() < ends:
            o, _ = self.look()
            for new in questions(o)[:1]:
                k = new.question.key
                if k[2:] != q.key[2:] and (not q.number or new.question.number == q.number + 1 and new.question.total == q.total):
                    if tasker.real_exam(o):
                        raise safety.Declined("This looks like a real test that counts for something. I only help with practice pages.", final=True)
                    return new
            self.control.sleep(0.08)
        if self.agent._task_brain() is not None:
            raise LookupError(choices.HANDED_OVER.format(len(self.answered)))  # the next one is of another kind: code, a text, several answers
        raise safety.Unverified("I could not verify a new question after Next." + self.so_far())

    def all_on_one_page(self, found: list[Found], limit: int) -> str:
        """Every question stands there already: the AI is asked about the next ones while the first are clicked."""
        start, last = int(self.args.get("from") or 0), int(self.args.get("until") or 0)
        number = {id(f): int(self.name(f.question) or i) for i, f in enumerate(found, 1)}
        if not self.args.get("repeat"):  # "answer this question": the one that is in view
            _, seen = self.look()
            found = [f for f in found if seen.top <= f.question.options[0].center[1] <= seen.bottom][:1] or found[:1]
        wanted = [f for f in found if not any(o.selected for o in f.question.options) and number[id(f)] >= start and (not last or number[id(f)] <= last)][:limit]
        if not wanted:
            raise safety.Unverified("An answer is already selected. I left it alone.")
        with ThreadPoolExecutor(AT_ONCE, "sky-quiz") as pool:
            votes: list[Future[Vote] | None] = [None if f.picture else pool.submit(self.ask, f) for f in wanted]  # a picture must be in view first
            try:
                for f, answer in zip(wanted, votes, strict=True):
                    self.agent.host.status(f"Question {number[id(f)]} of {len(found)}…")
                    with self.control.thinking():
                        vote = answer.result() if answer else self.ask(f)
                    if vote.letter is None and len(wanted) > 1:
                        self.open.append(self.name(f.question) or str(number[id(f)]))
                        continue
                    choice = self.decided(f, vote)
                    self.agent.host.status(f"Question {number[id(f)]} of {len(found)} · {chr(65 + choice)} · {f.question.options[choice].name[:55]}")
                    self.choose(f, choice)
                    self.note(f, choice, vote)
            finally:
                for answer in votes:
                    if answer:
                        answer.cancel()
        return self.told()

    def told(self) -> str:
        n, seconds = len(self.answered), round(time.monotonic() - self.began)
        if not n and not self.open:
            return "there was nothing left to answer"
        words = f"answered {n} question{'s' * (n > 1)} in {seconds} s: {', '.join(self.answered)}"
        if self.unsure:
            words += f". I am not sure about {', '.join(self.unsure)}"
        if self.open:
            words += f". I left {', '.join(self.open)} open, because I could not answer " + ("it" if len(self.open) == 1 else "them")
        wrong = {n: right for n, right in self.marked.items() if right != "green"}
        if wrong:  # only then is it sure that green means right on this page, and not only "chosen"
            words += f". The page shows {len(self.marked) - len(wrong)} as right and {len(wrong)} as wrong: " + ", ".join(f"{n} should be {right}" for n, right in wrong.items())
        elif self.marked and len(self.marked) == n:
            words += ". The page shows " + ("it" if n == 1 else "all of them") + " in green"
        return words + ". I did not press Submit"
