"""What to draw on the screen for the user: checked and turned into screen positions here."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .screen import Observation, grid_to_screen
from .winapi import Rect

COLORS = {
    "violet": "#7c5cff", "blue": "#3b82f6", "green": "#22c55e", "red": "#ef4444", "orange": "#f97316", "yellow": "#facc15", "pink": "#ec4899", "white": "#ffffff",
}  # fmt: skip
KINDS = ("box", "circle", "arrow", "underline", "number", "label")
MAX_SHAPES = 8
MAX_LABEL = 60


@dataclass(frozen=True, slots=True)
class Shape:
    kind: str
    rect: Rect  # what it marks, in screen pixels
    text: str = ""


def build(items: Sequence[Any], observation: Observation) -> list[Shape]:
    """Turn the model's drawings into shapes; raise if none of them can be placed."""
    shapes: list[Shape] = []
    problems: list[str] = []
    number = 0
    for item in list(items)[:MAX_SHAPES]:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "box")
        if kind not in KINDS:
            problems.append(f"unknown drawing {kind!r}")
            continue
        try:
            rect = _target(item, observation)
        except (LookupError, ValueError, TypeError) as error:
            problems.append(str(error))
            continue
        text = " ".join(str(item.get("label") or "").split())[:MAX_LABEL]
        if kind == "number":
            number += 1
            text = f"{number}\n{text}"
        shapes.append(Shape(kind, rect, text))
    if not shapes:
        raise ValueError("Nothing could be drawn: " + ("; ".join(problems) or "no drawings given"))
    return shapes


def _target(item: dict[str, Any], observation: Observation) -> Rect:
    if item.get("id") is not None:
        element = observation.element(int(item["id"]))
        if element is None:
            raise LookupError(f"there is no element #{item['id']}")
        return element.rect
    if item.get("x") is None or item.get("y") is None:
        raise ValueError("a drawing needs an element id, or x and y")
    x, y = grid_to_screen(observation, float(item["x"]), float(item["y"]))
    return Rect(x - 24, y - 24, x + 24, y + 24)


def place(width: int, height: int, target: Rect, area: Rect, taken: Sequence[Rect], gap: int = 8) -> Rect:
    """Find room for a label next to ``target``: beside wide things (rows in a list), else above."""
    cx = target.center[0] - width // 2
    middle = target.center[1] - height // 2
    beside = [(target.right + gap, middle), (target.left - gap - width, middle)]
    above = [(cx, target.top - gap - height), (cx, target.bottom + gap)]
    spots = [
        *(beside + above if target.width > width else above + beside),
        (cx, target.top - 3 * gap - 2 * height), (cx, target.bottom + 3 * gap + height),
    ]  # fmt: skip
    best: Rect | None = None
    for x, y in spots:
        if x < area.left - width // 2 or x + width > area.right + width // 2:
            continue
        x = min(max(x, area.left + 4), area.right - width - 4)
        spot = Rect(x, y, x + width, y + height)
        if y < area.top + 4 or spot.bottom > area.bottom - 4:
            continue
        best = best or spot
        if not any(_overlap(spot, other) for other in taken) and not _overlap(spot, target):
            return spot
    return best or Rect(area.left + 4, area.top + 4, area.left + 4 + width, area.top + 4 + height)


def _overlap(a: Rect, b: Rect) -> bool:
    return a.left < b.right and b.left < a.right and a.top < b.bottom and b.top < a.bottom


def arrow(target: Rect, area: Rect, length: int) -> tuple[int, int, int, int]:
    """An arrow that ends at the edge of ``target``, coming from the roomier side of the screen."""
    cx, cy = target.center
    ax, ay = area.center
    from_right, from_below = cx < ax, cy < ay
    x2 = target.right if from_right else target.left
    y2 = target.bottom if from_below else target.top
    if target.width > length * 2:  # wide things: point at their middle, from above or below
        x2 = cx
    x1 = min(max(x2 + (length if from_right else -length), area.left), area.right)
    y1 = min(max(y2 + (length if from_below else -length), area.top), area.bottom)
    return x1, y1, x2, y2
