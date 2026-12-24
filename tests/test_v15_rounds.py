"""0.15: steps that follow by themselves: a day in a calendar, and one row of a list after the other."""

from __future__ import annotations

import unittest
from datetime import date
from typing import Any

import tests.test_offline as base
from skyagent import rounds, tasker
from skyagent.screen import Element, Observation
from skyagent.winapi import Rect
from tests import test_v15
from tests.test_v15 import YES, MadeUpAI, step


def shown(*things: tuple[str, str, int, int]) -> tuple[tasker.View, Observation]:
    page = base.observation("chrome.exe", [Element(i, kind, name, Rect(x, y, x + 60, y + 30)) for i, (kind, name, x, y) in enumerate(things, 1)])
    return tasker.view(page, []), page


class ACalendar(unittest.TestCase):
    def days(self, *heads: tuple[str, int]) -> list[tuple[str, str, int, int]]:
        return [*(("text", head, x, 200) for head, x in heads), *(("button", str(n), x - 90 + 30 * (n % 7), 300 + 40 * (n // 7)) for _, x in heads for n in range(1, 31))]

    def picked(self, day: date, *things: tuple[str, str, int, int]) -> str:
        now, page = shown(*things)
        found = rounds.day_step(now, page, day)
        return "" if found is None else f"{now.numbered[found['number']].name} at {now.numbered[found['number']].center[0] // 500}"

    def test_the_day_under_its_month(self) -> None:
        self.assertEqual(self.picked(date(2026, 12, 28), *self.days(("December 2026", 300))), "28 at 0")

    def test_two_months_side_by_side(self) -> None:
        two = self.days(("December 2026", 300), ("January 2027", 900))
        self.assertEqual(self.picked(date(2026, 12, 28), *two), "28 at 0")
        self.assertEqual(self.picked(date(2027, 1, 28), *two), "28 at 1")

    def test_first_to_the_right_month(self) -> None:
        arrows = [("button", "Previous month", 100, 200), ("button", "Next month", 500, 200)]
        self.assertEqual(self.picked(date(2027, 2, 3), *self.days(("December 2026", 300)), *arrows).split(" at")[0], "Next month")
        self.assertEqual(self.picked(date(2026, 11, 3), *self.days(("December 2026", 300)), *arrows).split(" at")[0], "Previous month")
        self.assertEqual(self.picked(date(2027, 2, 3), *self.days(("December 2026", 300))), "", "no arrow: the AI has to look")

    def test_days_with_their_whole_name(self) -> None:
        self.assertEqual(self.picked(date(2026, 12, 8), ("button", "Tuesday, 8 December 2026", 100, 300), ("button", "Friday, 18 December 2026", 200, 300)).split(" at")[0], "Tuesday, 8 December 2026")

    def test_no_calendar(self) -> None:
        self.assertEqual(self.picked(date(2026, 12, 28), ("button", "28", 100, 300)), "")


class OneRowAfterTheOther(test_v15.LongerTasks):
    """A list of buses with "View seats" in each row."""

    BUSES = ("Maple Bus 21:30 ₹899", "Birch Bus 20:15 ₹520", "Cedar Bus 22:45 ₹1150")
    SEATS = ("Seat A1, window, over the wheel", "Seat A2, window, middle", "Seat A3, aisle, middle", "Seat A4, aisle, last row")

    def setUp(self) -> None:
        super().setUp()
        self.seen: list[str] = []
        self.open = ""
        self.button = "View seats"
        self.on_click = self.go
        self.show()

    def go(self, name: str) -> None:
        if name == self.button:
            self.open = self.row
            self.seen.append(self.open)
        elif name.startswith("Back"):
            self.open = ""
        self.show()

    def click(self, x: int, y: int, *_: Any, **__: Any) -> None:
        hit = next(e for e in self.page().elements[1:] if e.rect.contains(x, y))
        self.row = self.BUSES[(y - 100) // 60] if not self.open else ""
        self.clicked.append(hit.name)
        self.on_click(hit.name)

    def show(self) -> None:
        price = self.open.rpartition(" ")[2]
        self.rows = ([("button", "Back to the buses"), ("text", self.open), *(("button", f"{s}, {price}") for s in self.SEATS)] if self.open else
                     [row for b in self.BUSES for row in (("text", b), ("button", self.button))])

    def page(self) -> Observation:
        page = super().page()
        if not self.open:  # the name and its button stand in one row
            for i, e in enumerate(page.elements[1:]):
                e.rect = Rect(100 + 600 * (i % 2), 100 + 60 * (i // 2), 500 + 600 * (i % 2), 140 + 60 * (i // 2))
        return page

    def run_it(self, task: str, *answers: Any) -> tuple[Any, MadeUpAI]:
        return self.run_task(task, *answers), self.ai

    def test_all_are_opened_after_one_answer(self) -> None:
        result, mind = self.run_it("list all the buses and suggest me the best seats", step("click", 2), {"best_1": "Seat A2", "next_1": "Seat A3", "place": "B", "why": "cheapest at ₹520"})
        self.assertEqual(self.seen, list(self.BUSES))
        self.assertEqual(len(mind.steps), 1)
        for bus in self.BUSES:
            self.assertIn(bus, result.summary)
        self.assertIn("I would take number 2: Seat A2, window, middle, ₹520. Cheapest at ₹520.", result.summary)
        self.assertNotIn("₹", mind.checks[0].partition("LIST 1")[2].partition("PLACES")[0], "the same seats at another price are weighed once")

    def test_a_number_that_stood_nowhere_is_not_told(self) -> None:
        result, _ = self.run_it("list all the buses and suggest me the best seats", step("click", 2), {"best_1": "Seat A2", "next_1": "none", "place": "B", "why": "only ₹310 at 09:00"})
        self.assertNotIn("310", result.summary)

    def test_one_bus_is_only_one(self) -> None:
        _, mind = self.run_it("find the seats of Maple Bus on this page and tell me which are free", step("click", 2), step("finished", text="Four seats are free."), YES)
        self.assertEqual(self.seen, [self.BUSES[0]])

    def test_buttons_that_do_not_open_anything_are_left_alone(self) -> None:
        self.button = "Add to basket"
        self.show()
        now = tasker.view(self.page(), [])
        self.assertIsNone(rounds.begins(now, 2, True))
        self.button = "View seats"
        self.show()
        now = tasker.view(self.page(), [])
        self.assertIsNotNone(rounds.begins(now, 2, True))
        self.assertIsNone(rounds.begins(now, 2, False), "there is more of the list: these are not all")


for name in [n for n in dir(test_v15.LongerTasks) if n.startswith("test_")]:
    setattr(OneRowAfterTheOther, name, None)  # those run in their own file


if __name__ == "__main__":
    unittest.main()
