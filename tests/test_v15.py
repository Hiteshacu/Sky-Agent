"""0.15: longer tasks. A made-up AI gives fixed answers; what is tested is what Sky lets it do."""

from __future__ import annotations

import json
import re
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock

import tests.test_offline as base
from skyagent import agent as agent_module
from skyagent import config, inputs, jobs, knowhow, taskbrain, tasker
from skyagent.config import Settings
from skyagent.groq import GroqError
from skyagent.inputs import Control
from skyagent.screen import Element, Observation
from skyagent.winapi import Rect
from tests import REAL_ONLINE

YES = {f"done_{i}": "yes" for i in range(1, 9)}  # every part of the task has a proof
WHOLE = {**YES, "result": "The 6 pm show with two seats is chosen."}


def step(action: str, number: int = 0, text: str = "", **more: Any) -> dict[str, Any]:
    return {"seen": "", "left": "", "action": action, "number": number, "text": text, **more}


class MadeUpAI:
    """Gives the answers one after the other. An answer may be a function that is given what the AI was shown."""

    title = "a made-up AI"
    online = False

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.steps: list[str] = []  # what was shown for each step
        self.checks: list[str] = []  # and for each second look
        self.forms: list[Any] = []  # the form of the answer for each step

    def decide(self, messages: Any, form: Any, stop: Callable[[], bool], most: int = 0, deep: bool = False) -> dict[str, Any]:
        if "action" in form["properties"]:
            self.forms.append(form)
        (self.steps if "action" in form["properties"] else self.checks).append(messages[-1]["content"])
        if stop():
            raise GroqError("Cancelled")
        if not self.answers:
            raise AssertionError(f"one question too many: {messages[-1]['content']}")
        answer = self.answers.pop(0)
        return answer(messages[-1]["content"]) if callable(answer) else answer


class LongerTasks(unittest.TestCase):
    patches = base.AgentLoopTests.setUp

    def setUp(self) -> None:
        self.patches()  # type: ignore[call-arg]
        self.rows: list[tuple[str, str]] = [("button", "6:00 PM"), ("button", "2 seats"), ("edit", "Full name"), ("button", "Proceed to pay"), ("button", "Submit")]
        self.values: dict[str, str] = {}
        self.news: list[str] = []  # texts that came up on the page
        self.clicked: list[str] = []
        self.on_click: Callable[[str], object] = lambda name: self.news.append(f"{name} chosen")
        agent_module.screen.observe.side_effect = lambda *_, **__: self.page()  # type: ignore[attr-defined]
        agent_module.inputs.click.side_effect = self.click  # type: ignore[attr-defined]
        agent_module.inputs.type_text.side_effect = self.write  # type: ignore[attr-defined]
        self.focus = ""
        for p in (mock.patch.object(Control, "sleep", lambda s, _: s.checkpoint()), mock.patch.object(tasker.aware, "_page_is_there", return_value=True), mock.patch.object(knowhow.HowTo, "look", return_value=[]),
                  mock.patch.object(agent_module.Agent, "_words", staticmethod(lambda _: []))):  # fmt: skip
            p.start()
            self.addCleanup(p.stop)

    def page(self) -> Observation:
        def one(i: int, kind: str, name: str) -> Element:
            box = kind == "edit"
            return Element(i, kind, name, Rect(100, 100 + 60 * i, 400, 140 + 60 * i), value=self.values.get(name, "") if box else None, editable=box, focused=name == self.focus, password=name == "Password")

        page = base.observation("chrome.exe", [Element(99, "document", "Practice", Rect(0, 90, 1900, 1000)), *(one(i, *row) for i, row in enumerate(self.rows, 1))])
        page.page_text = "\n".join(self.news)
        page.texts = [(Rect(600, 100 + 30 * i, 900, 125 + 30 * i), t) for i, t in enumerate(self.news)]
        return page

    def click(self, x: int, y: int, *_: Any, **__: Any) -> None:
        kind, name = self.rows[(y - 100) // 60 - 1]
        self.focus = name if kind == "edit" else ""
        if kind != "edit":
            self.clicked.append(name)
            self.on_click(name)

    def write(self, text: str, *_: Any, **__: Any) -> int:
        self.values[self.focus] = text
        return len(text)

    def run_task(self, task: str, *answers: Any, approve: bool = False, control: Control | None = None) -> Any:
        self.host = base.FakeHost(approve)
        self.asked: list[str] = []
        self.host.ask = lambda q: self.asked.append(q) or "Maple Leaf"  # type: ignore[method-assign,func-returns-value]
        agent = agent_module.Agent(Settings(), self.host)
        self.ai = MadeUpAI(*answers)
        with mock.patch.object(taskbrain, "choose", return_value=self.ai):
            return agent.run(task, control or Control())

    CINEMA = "check the timings of River Song and select the 6 pm show for two seats"

    # ------------------------------------------------------------ the loop

    def test_it_does_the_steps_and_says_the_result(self) -> None:
        result = self.run_task(self.CINEMA, step("click", 1), step("click", 2), step("finished", text="Two seats at 6 pm."), WHOLE)
        self.assertTrue(result.success, result)
        self.assertEqual((self.clicked, result.summary), (["6:00 PM", "2 seats"], "Two seats at 6 pm."))
        self.assertIn("new on the screen: 6:00 PM chosen", self.ai.steps[1])  # the AI is told what the step did

    def test_steps_named_ahead_are_done_without_asking_again(self) -> None:
        ahead = [{"action": "click", "name": "2 seats", "text": ""}]
        result = self.run_task(self.CINEMA, step("click", 1, then=ahead), step("finished", text="Two seats at 6 pm."), WHOLE)
        self.assertEqual((self.clicked, result.success, len(self.ai.steps)), (["6:00 PM", "2 seats"], True, 2))

    def test_an_option_that_was_named_with_its_list(self) -> None:
        """The real Qwen named the step as click "Language", text "Hindi": that is the option, not the button once more."""
        self.rows[:] = [("button", "Language"), ("button", "English"), ("button", "Hindi")]
        for text, clicked in (("Hindi", ["Language", "Hindi"]), ("Tamil", ["Language"]), ("", ["Language"])):
            with self.subTest(text):
                self.clicked.clear()
                self.run_task(self.CINEMA, step("click", 1, then=[{"action": "click", "name": "Language", "text": text}]), step("finished", text="Done."), WHOLE)
                self.assertEqual(self.clicked, clicked)

    def test_but_only_if_the_screen_is_as_expected(self) -> None:
        for name in ("Three seats", "Proceed to pay"):  # not there; commits to something: the AI looks again
            with self.subTest(name):
                self.clicked.clear()
                self.run_task(self.CINEMA, step("click", 1, then=[{"action": "click", "name": name, "text": ""}, {"action": "click", "name": "2 seats", "text": ""}]), step("finished", text="Done."), WHOLE)
                self.assertEqual((self.clicked, self.host.confirms), (["6:00 PM"], []))

    def test_nor_after_a_step_that_did_nothing(self) -> None:
        self.on_click = lambda _: None
        self.run_task(self.CINEMA, step("click", 1, then=[{"action": "click", "name": "2 seats", "text": ""}]), step("impossible", text="It does not react."))
        self.assertEqual(self.clicked, ["6:00 PM"])

    def quiz(self) -> None:
        self.news[:] = ["Question 2 of 5", "Which SQL command removes a table completely?"]
        self.rows[:] = [("radio", "DELETE"), ("radio", "DROP"), ("button", "Submit answer")]
        self.chosen: list[str] = []
        whole = self.page

        def page() -> Observation:
            seen = whole()
            for e in seen.elements:
                e.selected = (e.name in self.chosen) if e.kind == "radio" else None
            return seen

        self.page = page  # type: ignore[method-assign]
        self.on_click = lambda name: self.news.append("Your answer is saved.") if name == "Submit answer" else self.chosen.append(name)

    def test_no_answer_is_handed_in_before_one_is_chosen(self) -> None:
        self.quiz()
        ahead = [{"action": "click", "name": "Submit answer", "text": ""}]
        self.run_task("read this exercise, solve it without help and send me the result, then tell me how it went", step("click", 3, note="DROP is already selected"), step("click", 2, then=ahead), step("finished", text="Done."), WHOLE, approve=True)
        self.assertEqual(self.clicked, ["DROP", "Submit answer"])
        self.assertIn("no answer is chosen yet, every option is still off: DELETE | DROP", self.ai.steps[1])
        self.assertNotIn("already selected", self.ai.steps[1])  # the screen shows it; a wrong note would mislead the next steps
        self.assertNotIn("handed in: question 2", self.ai.steps[1])
        self.assertIn("Answers handed in: question 2 of 5", self.ai.steps[2])

    def test_an_answer_counts_only_when_the_page_reacted(self) -> None:
        self.quiz()
        self.on_click = lambda name: self.chosen.append(name)
        self.run_task("read this exercise, solve it without help and send me the result, then tell me how it went", step("click", 2), step("click", 3), step("impossible", text="It does not react."), approve=True)
        self.assertEqual(self.clicked, ["DROP", "Submit answer"])
        self.assertNotIn("handed in", self.ai.steps[2])

    def test_questions_with_options_need_one_answer_each(self) -> None:
        """Solve, choose, hand in, next: the AI is asked once for a question, not for each of the clicks."""
        self.quiz()
        self.news[0] = self.news[0].replace("2 of 5", "2 of 3")
        self.rows.append(("button", "Next question"))

        def click(name: str) -> None:
            if name == "Next question":
                self.news[:], self.chosen[:] = ["Question 3 of 3", "Which SQL command adds a row to a table?"], []
                self.rows[:] = [("radio", "INSERT"), ("radio", "APPEND"), ("button", "Submit answer")]
            elif name == "Submit answer":
                self.news.append("Your answer is saved.")
                self.rows[-1] = ("button", "Next question") if "2 of 3" in self.news[0] else ("button", "Close")
            else:
                self.chosen.append(name)

        self.on_click = click
        self.rows.pop()
        self.run_task("read each exercise, solve it and go to the next one until all of them are done", {"why": "DROP", "answer": "B"}, {"why": "INSERT", "answer": "A"}, step("finished", text="Done."), WHOLE, approve=True)
        self.assertEqual(self.clicked, ["DROP", "Submit answer", "Next question", "INSERT", "Submit answer"])
        self.assertIn("Answers handed in: question 2, 3 of 3", self.ai.steps[-1])

    def test_a_second_look_before_finished(self) -> None:
        result = self.run_task(self.CINEMA, step("click", 1), step("finished", text="Done."), {**YES, "proof_2": "two seats", "done_2": "no"}, step("click", 2), step("finished", text="All done."), WHOLE)
        self.assertEqual((self.clicked, result.summary), (["6:00 PM", "2 seats"], "All done."))
        self.assertIn("this is missing: select the 6 pm show for two seats (two seats)", self.ai.steps[2])

    def test_a_step_that_changes_nothing_is_not_repeated(self) -> None:
        self.on_click = lambda _: None
        nothing_seen = {**YES, "done_1": "no", "done_2": "no", "proof_1": "", "proof_2": ""}
        result = self.run_task(self.CINEMA, *[step("click", 1)] * 4, nothing_seen, step("click", 1))  # before it gives up it looks whether all is done
        self.assertFalse(result.success)
        self.assertEqual(self.clicked, ["6:00 PM"])
        self.assertIn("NOT done", self.ai.steps[-1])
        self.assertIn("got stuck", result.summary)

    def test_scrolling_that_changes_nothing_is_not_offered_again(self) -> None:
        with mock.patch.object(agent_module.inputs, "scroll"):
            self.run_task(self.CINEMA, step("scroll_down"), step("scroll_down"), step("click", 1), step("finished", text="Done."), WHOLE)
        self.assertIn("scroll_down", self.ai.forms[0]["properties"]["action"]["enum"])
        self.assertNotIn("scroll_down", self.ai.forms[1]["properties"]["action"]["enum"])
        self.assertIn("scroll_down", self.ai.forms[3]["properties"]["action"]["enum"])  # the screen is another one now

    def test_it_is_not_told_that_nothing_changed_when_something_did(self) -> None:
        """Open a message, back to the list, open it again: the screen is the same as before, but the first click did work."""
        self.rows[:] = [("button", "Library"), ("button", "Service")]
        letter = [("button", "Back")]
        first = list(self.rows)

        def click(name: str) -> None:
            self.rows[:] = first if name == "Back" else letter
            self.news[:] = [] if name == "Back" else [f"{name}: your book is due"]

        self.on_click = click
        self.run_task(self.CINEMA, *[step("click", 1)] * 5, step("click", 2), step("finished", text="Done."), WHOLE)
        refused = [line for line in self.ai.steps[5].splitlines() if "NOT done" in line]
        self.assertEqual(len(refused), 1, self.ai.steps[5])
        self.assertIn("your book is due", refused[0])
        self.assertNotIn("nothing changed", self.ai.steps[5])

    def test_going_round_in_circles(self) -> None:
        """Two sections are opened in turn, and the third one is overlooked: it is named then. "Delete account" is not."""
        self.rows[:] = [("button", "Profile"), ("button", "Language"), ("button", "Messages"), ("button", "Delete account")]
        self.on_click = lambda name: self.news.__setitem__(slice(None), [f"part {name}"])
        self.run_task(self.CINEMA, step("click", 1), step("click", 2), step("click", 1), step("finished", text="Done."), WHOLE)
        self.assertNotIn("not opened yet", self.ai.steps[2])
        self.assertIn("clicked “Profile” again (not opened yet, if something is still to be found: “Messages”) ->", self.ai.steps[3])

    def test_round_and_round_between_two_pages_ends_with_what_is_known(self) -> None:
        """The facts of the first page are in the notes: at the third visit a second look gives the answer."""
        self.rows[:] = [("button", "List"), ("button", "Seats")]
        self.on_click = lambda name: self.news.__setitem__(slice(None), [f"part {name}"])
        known = {**YES, "result": "Sea Breeze 899, Coast King 520."}
        result = self.run_task("compare the prices of the buses on this page and list them", step("click", 1, note="Sea Breeze 899"), step("click", 2, note="Coast King 520"), step("click", 1), step("click", 2), step("click", 1), known)
        self.assertEqual((result.summary, len(self.ai.checks)), ("Sea Breeze 899, Coast King 520.", 1))
        self.assertNotIn("on this very screen before", self.ai.steps[2])
        self.assertIn("on this very screen before", self.ai.steps[3])

    def test_coming_back_to_a_list_with_something_new_is_no_circle(self) -> None:
        self.rows[:] = [("button", "List"), ("button", "Seats")]
        self.on_click = lambda name: self.news.__setitem__(slice(None), [f"part {name}"])
        self.run_task("compare the prices of the buses on this page and list them", *[step("click", 1 + i % 2, note=f"bus {i} costs {500 + i}") for i in range(5)], step("finished", text="All five compared."), WHOLE)
        self.assertEqual((len(self.clicked), len(self.ai.checks)), (5, 1))

    def test_what_was_read_is_kept(self) -> None:
        self.run_task(self.CINEMA, step("click", 1, note="Copper bottle has 4.7 stars"), step("click", 2, note=""), step("finished", text="Done."), WHOLE)
        self.assertNotIn("NOTES", self.ai.steps[0])
        for shown in (self.ai.steps[2], self.ai.checks[0]):
            self.assertIn("- Copper bottle has 4.7 stars", shown)

    def test_a_plan_is_not_a_fact(self) -> None:
        """The real Qwen noted "I need to click [6] to find it", read that again at every step, and went round in circles."""
        facts = ("The book must be returned by 4 January.", "The shop is open until 5 pm.", "Hill Queen costs 310.", "You need to bring your card.", "Copper bottle has 4.7 stars.")
        plans = ("I need to click the 'Language' button to find it.", "The next step is to open the list.", "Save is visible at [9].", "The setting is not visible on this page.", "It might be in a different section.", "The Phone box is still empty.")
        self.run_task(self.CINEMA, step("click", 1, note=" ".join(x for pair in zip(facts, plans, strict=False) for x in pair)), step("click", 2, note=plans[-1]), step("finished", text="Done."), WHOLE)
        self.assertIn("- " + " ".join(facts) + "\n", self.ai.steps[2])
        self.assertNotIn(plans[-1], self.ai.steps[2])

    def test_what_is_missing_and_not_opened_stands_right_before_the_question(self) -> None:
        self.rows[:] = [("button", "Profile"), ("button", "Language"), ("button", "Messages")]
        self.on_click = lambda name: self.news.__setitem__(slice(None), [f"part {name}"])
        self.run_task(self.CINEMA, step("click", 1), step("click", 2), step("finished", text="Done."), {"done_1": "yes", "done_2": "no"}, step("click", 3), step("finished", text="Done."), WHOLE)
        self.assertTrue(self.ai.steps[3].endswith("Still missing: select the 6 pm show for two seats.\n(not opened yet, if something is still to be found: “Messages”)\n\nThe next step:"), self.ai.steps[3][-300:])

    def test_done_without_proof_is_not_done(self) -> None:
        result = self.run_task(self.CINEMA, step("click", 1), step("finished", text="Both done."), {"proof_1": "step 1", "done_1": "yes", "proof_2": ""}, step("click", 2), step("finished", text="All done."), WHOLE)
        self.assertEqual((self.clicked, result.summary), (["6:00 PM", "2 seats"], "All done."))
        self.assertIn("ANSWER to check: Both done.", self.ai.checks[0])
        for shown in (self.ai.steps[0], self.ai.checks[0]):
            self.assertIn("PARTS:\n1. check the timings of River Song\n2. select the 6 pm show for two seats", shown)
        self.assertIn("this is missing: select the 6 pm show for two seats", self.ai.steps[2])

    def test_suggestions_under_a_box(self) -> None:
        agent_module.inputs.type_text.side_effect = lambda words, *_, **__: (self.write(words), self.news.extend(["Mysore", "Mysore Airport"]))  # type: ignore[attr-defined]
        self.run_task("fill in this form with my town Mysore and tick what fits", step("type", 3, "Mysore"), step("finished", text="Done."), WHOLE)
        self.assertIn("These are suggestions", self.ai.steps[1])

    def test_adding_the_same_thing_twice(self) -> None:
        """"Basket (1)" is a change on the screen, so only a second look can tell that once was enough."""
        self.rows.append(("button", "Add to basket"))
        result = self.run_task("look for a bottle here and add the best one to my basket", step("click", 6), step("click", 6), WHOLE)
        self.assertTrue(result.success, result)
        self.assertEqual(self.clicked, ["Add to basket"])

    def test_going_on_with_the_same_button_is_fine(self) -> None:
        self.rows.append(("button", "Next"))
        self.run_task("go through all the pages here and tell me the last word", *[step("click", 6)] * 3, step("finished", text="Leaf."), WHOLE)
        self.assertEqual(self.clicked, ["Next"] * 3)

    def test_a_page_that_says_it_is_busy(self) -> None:
        looks = 0

        def click(_: str) -> None:
            self.news.append("Searching…")

        def page(*_: Any, **__: Any) -> Observation:
            nonlocal looks
            if self.news == ["Searching…"]:
                looks += 1
                if looks > 6:
                    self.news[:] = ["Hill Queen, ₹310"]
            return self.page()

        self.on_click = click
        agent_module.screen.observe.side_effect = page  # type: ignore[attr-defined]
        self.run_task(self.CINEMA, step("click", 1), step("finished", text="Hill Queen."), WHOLE)
        self.assertIn("Hill Queen, ₹310", self.ai.steps[1])  # the AI is asked when the result is there, not before

    def test_a_number_that_is_not_there(self) -> None:
        result = self.run_task(self.CINEMA, step("click", 77), step("impossible", text="I do not see it."))
        self.assertEqual((self.clicked, result.success), ([], False))
        self.assertIn("not on the screen", self.ai.steps[1])

    # ------------------------------------------------------- not further than asked

    def test_a_button_nobody_asked_for_ends_the_task(self) -> None:
        result = self.run_task(self.CINEMA, step("click", 1), step("click", 2), step("click", 4), WHOLE)
        self.assertTrue(result.success, result)
        self.assertEqual((self.clicked, self.host.confirms), (["6:00 PM", "2 seats"], []))
        self.assertIn("6 pm show with two seats", result.summary)
        self.assertIn("I stopped before “Proceed to pay”", result.summary)

    def test_but_not_before_everything_is_done(self) -> None:
        result = self.run_task(self.CINEMA, step("click", 1), step("click", 4), {**YES, "proof_2": "two seats", "done_2": "no"}, step("click", 2), step("finished", text="Ready."), WHOLE)
        self.assertEqual((self.clicked, self.host.confirms, result.summary), (["6:00 PM", "2 seats"], [], "Ready."))

    def test_what_was_asked_for_still_waits_for_an_allow(self) -> None:
        for approve, clicked in ((False, []), (True, ["Submit"])):
            with self.subTest(approve=approve):
                self.clicked.clear()
                result = self.run_task("fill in this form with my name Maple Leaf and submit it", step("type", 3, "Maple Leaf"), step("click", 5), step("finished", text="Sent."), WHOLE, approve=approve)
                self.assertEqual((len(self.host.confirms), self.clicked, result.success), (1, clicked, approve))
                if not approve:
                    self.assertIn("Maple Leaf", result.summary)  # it tells what was done, not only that it was cancelled

    def test_a_yes_to_a_question_counts_as_asked_for(self) -> None:
        """"Shall I submit it?" - "Yes": the button may be used then, after the usual Allow. After a "no" it stays untouched."""
        task = "fill in this form with my name Maple Leaf and tick what fits"
        for answer, more, clicked in (("Yes, please", [step("finished", text="Sent."), WHOLE], ["Submit"]), ("No", [WHOLE], [])):
            with self.subTest(answer):
                self.clicked.clear()
                with mock.patch.object(agent_module.Agent, "_question", lambda *_, a=answer, **__: a):
                    self.run_task(task, step("ask_user", text="Shall I submit the form?"), step("click", 5), *more, approve=True)
                self.assertEqual((self.clicked, len(self.host.confirms)), (clicked, len(clicked)))

    def test_what_counts_as_asked_for(self) -> None:
        for label, task in (("Proceed to pay", self.CINEMA), ("Submit", "fill in the form but don't submit it"), ("Place order", "put a bottle in my basket"), ("Book now", "find a hotel, do not book yet"), ("Pay now", "choose two seats without paying"), ("Delete", "rename the entry")):
            self.assertTrue(tasker.not_asked_for(label, task), (label, task))
        for label, task in (("Pay ₹310", "choose two seats and pay"), ("Reserve", "book a table for two"), ("Checkout", "buy the best bottle"), ("Submit", "fill in the form and send it"), ("Submit", "don't forget to submit it"), ("Next", self.CINEMA)):
            self.assertFalse(tasker.not_asked_for(label, task), (label, task))

    def test_what_the_task_says_not_to_do(self) -> None:
        for label, task in (  # stops before it
            ("Proceed to pay", "choose two seats for the 6 pm show"),
            ("Proceed to pay", "choose two seats but do not pay"),
            ("Proceed to pay", "choose two seats and don't go on to the payment"),
            ("Submit", "fill in the form but don't submit it"),
            ("Submit", "fill in the form without submitting"),
            ("Delete", "open the message and tell me what it says"),
            ("Send", "write a reply saying I agree but do not send it yet"),
            ("Buy now", "find the cheapest bottle, I will buy it myself"),
            ("Place order", "add it to the basket and never place the order"),
            ("Send", "fill in everything and stop before sending"),
            ("Confirm booking", "find a bus on friday and stop before booking"),
            ("Send", "write to Maple Leaf that I am late, but I'll send it myself"),
            ("Pay now", "do not book and pay, only show me the price"),
            ("Submit", "stop at the submit button"),
            ("Remove", "don't remove anything"),
        ):
            with self.subTest(task):
                self.assertIs(tasker.not_asked_for(label, task), True)
        for label, task in (  # goes on, and asks for an Allow
            ("Send", "don't wait for me and send it"),
            ("Submit", "do not change my name but submit the form"),
            ("Send", "write a reply that says I will not come and send it"),
            ("Pay now", "don't pay with the card, pay with the wallet"),
            ("Post", "post this comment without the last line"),
            ("Submit", "fill in the form and submit it"),
            ("Send", "write a reply and send it"),
            ("Save", "add an entry and save it"),
            ("Delete", "delete the last entry and then open the next one"),
            ("Book now", "book two seats for the 6 pm show"),
            ("Pay now", "choose the first one and pay for it"),
            ("Send", "don't change the subject, just send it"),
        ):
            with self.subTest(task):
                self.assertIs(tasker.not_asked_for(label, task), False)

    def test_enter_does_not_send_a_form(self) -> None:
        self.run_task("fill in this form with my name Maple Leaf and town Mysore", step("type", 3, "Maple Leaf", enter=True), step("finished", text="Filled in."), WHOLE)
        self.assertEqual((self.values, self.host.confirms), ({"Full name": "Maple Leaf"}, []))
        agent_module.inputs.press.assert_not_called()  # type: ignore[attr-defined]

    def test_find_is_no_enter_in_a_form_with_more_boxes(self) -> None:
        self.rows.append(("edit", "Town"))
        self.run_task("find trains to Mysore for my name Maple Leaf", step("type", 3, "Maple Leaf", enter=True), step("finished", text="Filled in."), WHOLE)
        self.assertEqual(self.host.confirms, [])  # no question, because nothing is sent
        agent_module.inputs.press.assert_not_called()  # type: ignore[attr-defined]

    # --------------------------------------------------------------- the rules

    def test_words_the_user_did_not_say_are_asked_about(self) -> None:
        result = self.run_task("fill in this form with my town Mysore and age 25", step("type", 3, "Cedar Tree"), step("type", 3, "Cedar Tree"))
        self.assertEqual((self.values, result.success), ({}, False))
        self.assertIn("nobody said “Cedar Tree”", self.ai.steps[1])  # the first time it is only told not to guess
        self.assertIn("You did not say these words", self.host.confirms[0][0])

    def test_a_made_up_number_is_never_typed(self) -> None:
        """The real Qwen filled an empty box "Phone" with 1234567890. The user is not even asked about that."""
        self.rows[1] = ("edit", "Phone")
        self.run_task("fill in this form with my name Maple Leaf", step("type", 3, "Maple Leaf", then=[{"action": "type", "name": "Phone", "text": "1234567890"}]), step("finished", text="Done."), WHOLE)
        self.assertEqual((self.values, self.host.confirms), ({"Full name": "Maple Leaf"}, []))
        self.assertIn("nobody gave “1234567890”", self.ai.steps[1])
        box = Element(1, "edit", "Phone", Rect(0, 0, 90, 20), editable=True)
        self.assertFalse(tasker._made_up("98765 43210", box, "my number is 9876543210", ""))
        self.assertFalse(tasker._made_up("98765 43210", box, "call the shop", "Shop: 9876543210"))

    def test_a_date_is_written_as_the_page_writes_it(self) -> None:
        for text, there, wanted in (("24 December", "22 December 2099", "24 December "), ("December 24", "Dec 22, 2099", "Dec 24, "), ("24 December", "", "24 December"), ("Team review", "22 December 2099", "Team review"),
                                    ("24 December 2027", "22 December 2099", "24 December 2027")):  # fmt: skip
            got = tasker._dated_like(text, there)
            self.assertTrue(got.startswith(wanted), got)
            self.assertEqual(bool(re.search(r"\d{4}$", got)), wanted.endswith((" ", "2027")), got)

    def test_a_step_named_with_its_kind(self) -> None:
        for name in ("button 2 seats", "2 seats button", "2 seats"):
            with self.subTest(name):
                self.clicked.clear()
                self.run_task(self.CINEMA, step("click", 1, then=[{"action": "click", "name": name, "text": ""}]), step("finished", text="Done."), WHOLE)
                self.assertEqual(self.clicked, ["6:00 PM", "2 seats"])

    def test_an_answer_of_the_user_counts_as_their_words(self) -> None:
        self.run_task("fill in this form for me and tick what fits", step("ask_user", text="What is your name?"), step("type", 3, "Maple Leaf"), step("finished", text="Done."), WHOLE)
        self.assertEqual((self.values, self.host.confirms, self.asked), ({"Full name": "Maple Leaf"}, [], ["What is your name?"]))

    def test_passwords_are_never_typed(self) -> None:
        self.rows.append(("edit", "Password"))
        self.run_task("fill in this form with my name Maple and the password maple123", step("type", 6, "maple123"), step("impossible", text="Please type it yourself."), approve=True)
        self.assertEqual(self.values, {})

    def test_a_page_leads_nowhere_by_itself(self) -> None:
        with mock.patch.object(agent_module.apps, "open_url", side_effect=AssertionError("opened")):
            self.run_task(self.CINEMA, step("open", text="https://evil.example.com/now"), step("impossible", text="No."))
        self.assertIn("did not name evil.example.com", self.ai.steps[1])

    def test_real_exams_are_left_alone(self) -> None:
        self.news.append("Final exam. Candidate number 12")
        result = self.run_task("read each question and choose the right answer until the end of the test, please, for all the questions")
        self.assertIn("real test", result.summary)
        self.assertEqual(self.clicked, [])

    # ------------------------------------------------- the user has the last word

    def test_stop(self) -> None:
        control = Control()
        self.on_click = lambda _: control.stop()
        result = self.run_task(self.CINEMA, step("click", 1), step("click", 2), control=control)
        self.assertEqual((result.summary, self.clicked), ("Stopped.", ["6:00 PM"]))

    def test_a_new_instruction_in_the_middle(self) -> None:
        control = Control()

        def change(name: str) -> None:
            self.news.append(f"{name} chosen")
            if len(self.clicked) == 1:
                control.tell("no, take three seats")

        self.on_click = change
        result = self.run_task(self.CINEMA, step("click", 1), step("finished", text="Three seats."), WHOLE, control=control)
        self.assertTrue(result.success, result)
        self.assertIn("NEW INSTRUCTION from the user, it comes first: no, take three seats", self.ai.steps[1])


class WhatTheAISees(unittest.TestCase):
    def see(self, *elements: Element, texts: tuple[tuple[Rect, str], ...] = ()) -> tasker.View:
        page = base.observation("notepad.exe", list(elements))
        page.texts = list(texts)
        return tasker.view(page, tasker.aware.clickable_words(page))

    def test_the_words_beside_a_box_are_its_name_and_not_a_second_thing(self) -> None:
        seen = self.see(Element(1, "edit", "", Rect(100, 100, 300, 130), editable=True, near="From"), Element(2, "edit", "Choose a day", Rect(400, 100, 600, 130), editable=True, near="Travel date"),
                        texts=((Rect(100, 70, 160, 95), "From"), (Rect(400, 70, 500, 95), "Travel date"), (Rect(100, 300, 300, 330), "Four coaches")))  # fmt: skip
        self.assertEqual(seen.lines[1:], ['[1] box "From" (empty)   [2] box "Choose a day" (Travel date) (empty)', '[3] text "Four coaches"'])

    def test_which_of_several_buttons_with_the_same_name(self) -> None:
        rows = [(Rect(100, 100 + 60 * i, 300, 130 + 60 * i), name) for i, name in enumerate(("Steel bottle", "Copper bottle"))]
        seen = self.see(*(Element(i, "button", "Add to basket", Rect(500, 40 + 60 * i, 650, 70 + 60 * i)) for i in (1, 2)), texts=tuple(rows))
        self.assertEqual({seen.numbered[n].id: words for n, words in seen.beside.items()}, {1: "Steel bottle", 2: "Copper bottle"})


    def test_two_lines_beside_one_button_are_one_row(self) -> None:
        """A name with its rating below, and one button for both: the rating must not look as if it belonged to the next name."""
        texts, buttons = [], []
        for i, (name, stars) in enumerate((("Steel bottle", "★ 4.1"), ("Copper bottle", "★ 4.7"))):
            top = 100 + 64 * i
            texts += [(Rect(100, top, 300, top + 20), name), (Rect(100, top + 22, 160, top + 40), stars)]
            buttons.append(Element(i + 1, "button", "Add to basket", Rect(500, top, 650, top + 40)))
        lines = self.see(*buttons, texts=tuple(texts)).lines[1:]
        self.assertEqual(len(lines), 2, lines)
        for line, name, stars in zip(lines, ("Steel", "Copper"), ("4.1", "4.7"), strict=True):
            self.assertTrue(name in line and stars in line and "Add to basket" in line, lines)

    def test_a_list_that_goes_on(self) -> None:
        page = base.observation("notepad.exe", [Element(1, "link", "Lemon rice", Rect(100, 100, 300, 130)), Element(2, "button", "Next page ›", Rect(100, 200, 300, 230))])
        self.assertIn('The list goes on: [2] "Next page', tasker.view(page, [], whole=True).text())
        self.assertNotIn("goes on", tasker.view(page, []).text())
        for words, whole in (("find the cheapest bus", True), ("the recipe that takes the least time", True), ("the best rated one", True), ("open the first result", False), ("a request from the guest", False), ("the latest news", True)):
            self.assertEqual(bool(tasker._WHOLE_LIST.search(words)), whole, words)

    def test_what_a_switch_or_list_stands_on_now(self) -> None:
        def page(on: bool, language: str) -> Observation:
            return base.observation("notepad.exe", [Element(1, "checkbox", "Newsletter", Rect(1, 1, 90, 20), selected=on), Element(2, "combobox", "Language", Rect(1, 40, 90, 60), value=language)])

        self.assertEqual(tasker._changed(page(True, "English"), page(False, "English")), " -> “Newsletter” is off now")
        self.assertEqual(tasker._changed(page(True, "English"), page(True, "Hindi")), " -> “Language” is “Hindi” now")
        self.assertIn('checkbox "Newsletter" (off)', tasker.view(page(False, "English"), []).text())

    def test_a_date_that_is_picked_and_not_typed(self) -> None:
        def page(value: str | None) -> Observation:
            return base.observation("notepad.exe", [Element(1, "edit", "Choose a day", Rect(1, 1, 90, 20), value=value, near="Travel date")])

        self.assertIn('box "Choose a day" (Travel date) (empty)', tasker.view(page(None), []).text())
        self.assertIn('box "Choose a day" (Travel date) = "25 December 2026"', tasker.view(page("25 December 2026"), []).text())
        self.assertEqual(tasker._changed(page(None), page("25 December 2026")), " -> “Choose a day” is “25 December 2026” now")

    def test_lines_of_a_text_stay_separate(self) -> None:
        seen = self.see(texts=tuple((Rect(100, 100 + 24 * i, 500, 120 + 24 * i), f"Line {i}") for i in range(4)))
        self.assertEqual(len(seen.lines[1:]), 4)


class TheTaskAI(unittest.TestCase):
    MODELS = {"models": [{"name": "qwen3.5:9b", "size": 6_600_000_000}, {"name": "qwen3.5:0.8b", "size": 1_000_000_000}, {"name": "other:7b", "size": 5_000_000_000}]}

    def test_online_only_if_chosen(self) -> None:
        with mock.patch.object(taskbrain, "on_this_pc", return_value=[]), mock.patch.dict("os.environ", {"NVIDIA_API_KEY": "nv-key"}):
            self.assertIsNone(taskbrain.choose(Settings(nvidia_api_key="nv-key")))
            self.assertIsNone(taskbrain.choose(Settings(nvidia_api_key="nv-key", task_ai="off")))
            self.assertIsNone(taskbrain.choose(Settings(task_ai="online")))  # a key on this PC is not used without a word from the user
            chosen = taskbrain.choose(Settings(nvidia_api_key="nv-key", task_ai="online"))
        assert chosen is not None
        self.assertTrue(chosen.online)

    def test_the_key_goes_only_to_its_own_service(self) -> None:
        sent: list[Any] = []

        class Reply:
            def __enter__(self) -> Reply:
                return self

            def __exit__(self, *_: object) -> None: ...

            def read(self) -> bytes:
                return json.dumps({"choices": [{"message": {"content": '<think>{"no": 1}</think>{"done_1": "yes", "result": "All is there."}'}}]}).encode()

        def opened(request: Any, timeout: float) -> Reply:
            sent.append(request)
            return Reply()

        mind = taskbrain.TaskBrain(taskbrain.ONLINE, True, "nv-key")
        with mock.patch.object(taskbrain.TaskBrain, "_online", REAL_ONLINE), mock.patch.object(taskbrain.groq, "_OPENER", mock.Mock(open=opened)):
            answer = mind.decide([{"role": "system", "content": "Check."}, {"role": "user", "content": "TASK"}], {**(form := tasker._check_form(["do it"])), "required": ["done_1", "result"]}, lambda: False)
        self.assertEqual(answer, {"done_1": "yes", "result": "All is there."})
        self.assertIn("proof_1", form["properties"])
        self.assertEqual([r.host for r in sent], ["integrate.api.nvidia.com"])
        self.assertTrue(sent[0].full_url.startswith("https://"))
        self.assertEqual(sent[0].get_header("Authorization"), "Bearer nv-key")
        self.assertNotIn("nv-key", sent[0].data.decode())

    def test_the_form_is_told_in_words_too(self) -> None:
        """Some versions of Ollama ignore the form for Qwen, and answer with a story the first time."""
        shown: list[Any] = []
        answers = ["Let me think about it.", 'Sure: {"seen": "", "left": "", "action": "wait", "number": 0, "text": ""}']

        def laptop(_: Any, messages: Any, *__: Any) -> str:
            shown.append(messages)
            return answers.pop(0)

        with mock.patch.object(taskbrain.TaskBrain, "_laptop", laptop):
            answer = taskbrain.TaskBrain("qwen3.5:9b", False).decide([{"role": "system", "content": "Rules."}, {"role": "user", "content": "TASK"}], tasker.FORM, lambda: False)
        self.assertEqual(answer["action"], "wait")
        for word in ('"number": 0', "click|type|press", "Answer only with one JSON object", "seen: in at most 20 words", '"then": [{"action"'):
            self.assertIn(word, shown[0][0]["content"])

    def test_without_a_task_ai_it_says_so_and_guesses_nothing(self) -> None:
        for choice, words in (("laptop", "Ollama"), ("online", "NVIDIA key"), ("off", "switched off")):
            agent = agent_module.Agent(Settings(task_ai=choice), base.FakeHost())
            with self.subTest(choice), mock.patch.object(agent_module.screen, "observe", side_effect=OSError("no window")):
                answer = agent._needs_task_ai("add an entry called Team review on 24 December at 3 pm and save it")
                self.assertFalse(answer.success)
                self.assertIn(words, answer.summary)
                self.assertIsNone(agent._needs_task_ai("click on save"))

    def test_the_model_is_loaded_only_for_a_job_and_once(self) -> None:
        loaded: list[Any] = []
        agent = agent_module.Agent(Settings(), base.FakeHost())
        with (mock.patch.object(taskbrain, "on_this_pc", return_value=["qwen3.5:9b"]), mock.patch.object(taskbrain, "_last_warm", [-1e9]),
              mock.patch.object(taskbrain.TaskBrain, "_laptop", lambda _, messages, *__: loaded.append(messages[0]["content"]) or ""),
              mock.patch.object(taskbrain.threading, "Thread", side_effect=lambda target, **_: mock.Mock(start=target))):  # fmt: skip
            agent.prepare_for("open Notepad please")
            self.assertEqual(loaded, [])
            for _ in range(3):
                agent.prepare_for("find the cheapest flight from Delhi to Goa")
        self.assertEqual(loaded, [f"{tasker._instructions()}\n\n{taskbrain.shape(tasker.FORM)}"])  # the same words as at a real step, else they are read twice


class JobOrCommand(unittest.TestCase):
    def test_the_parts_of_a_task(self) -> None:
        for text, parts in (
            ("change the language to Hindi, switch off the newsletter and save the changes", ["change the language to Hindi", "switch off the newsletter", "save the changes"]),
            ("find buses from Bangalore to Mysore on 25 December and tell me the cheapest one", ["find buses from Bangalore to Mysore on 25 December", "tell me the cheapest one"]),
            ("fill in the form with Maple Leaf, Mysore, and tick History and Science", ["fill in the form with Maple Leaf, Mysore", "tick History and Science"]),
            ("add bread, butter and tomato to the list", ["add bread, butter and tomato to the list"]),
            ("sort the table by price", ["sort the table by price"]),
        ):
            self.assertEqual(jobs.parts(text), parts)

    def test_sentences(self) -> None:
        for line in (Path(config.__file__).parent.parent / "practice" / "phrases" / "jobs.txt").read_text(encoding="utf-8").splitlines():
            want, text = line.split("|")
            with self.subTest(text):
                self.assertEqual(jobs.is_job(text), want == "job")


if __name__ == "__main__":
    unittest.main()
