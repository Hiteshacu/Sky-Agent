"""Long tasks with an online AI: a written plan, its stages, and a look at the picture of a window. Nothing is sent."""

from __future__ import annotations

import base64
import io
import re
import unittest
from typing import Any
from unittest import mock

from PIL import Image, ImageDraw

from skyagent import eyes, planning, tasker
from skyagent.groq import GroqError
from skyagent.screen import Element, Observation
from skyagent.winapi import Rect
from tests import test_offline as base
from tests import test_v15
from tests.test_v15 import step

THREE = {"stages": [{"result": "all prices are known", "done_when": "each price is in the notes", "hand_on": "the price in each shop", "where": "Practice"},
                    {"result": "the cheapest is chosen", "done_when": "", "hand_on": "none", "where": ""}, {"result": "the draft is saved", "done_when": "it says Saved", "hand_on": "", "where": ""}]}  # fmt: skip
OTHER = {"stages": [{"result": "the price list is open", "done_when": "", "hand_on": "", "where": "Prices"}]}


class Plans(unittest.TestCase):
    def test_only_long_tasks_get_one(self) -> None:
        self.assertFalse(planning.worth("open the shop and search for a bottle", ["open the shop", "search for a bottle"]))
        self.assertTrue(planning.worth("open each shop and compare the prices", ["open each shop", "compare the prices"]))
        self.assertTrue(planning.worth("a, b and c", ["a", "b", "c"]))

    def test_one_stage_in_full_the_others_in_a_line(self) -> None:
        plan = planning.made(THREE)
        assert plan is not None
        told = plan.told()
        self.assertIn("1. NOW: all prices are known [in Practice]\n   reached when: each price is in the notes\n   write into note: the price in each shop", told)
        self.assertIn("3. later: the draft is saved", told)
        self.assertNotIn("it says Saved", told)
        self.assertEqual(plan.stages[1].hand_on, "", '"none" is nothing')

    def test_facts_are_noted_before_it_goes_on(self) -> None:
        plan = planning.made(THREE)
        assert plan is not None
        self.assertIn("the price in each shop", plan.moved(2, "", []))
        self.assertEqual((plan.at, plan.moved(2, "", []), plan.at), (1, "", 2), "asked for once, then it may go on")
        plan = planning.made(THREE)
        assert plan is not None
        self.assertEqual((plan.moved(2, "two prices", ["Ash 120, Birch 110"]), plan.at), ("", 2))
        self.assertIn("1. reached: all prices are known (two prices)", plan.told())

    def test_a_new_plan_is_another_one(self) -> None:
        plan = planning.made(THREE)
        self.assertIsNone(planning.made(THREE, plan))
        self.assertIsNone(planning.made({"stages": []}, plan))
        new = planning.made(OTHER, plan)
        assert new is not None
        self.assertEqual(new.ways, 1)


class OnlineAI(test_v15.MadeUpAI):
    online, title, model, service, exact, where = True, "a made-up AI (online)", "claude-made-up", "claude", False, "a made-up service"


class InTheLoop(unittest.TestCase):
    """The same made-up page as for the laptop, worked on by an online AI."""

    TASK = "compare the prices, choose the cheapest one and fill in the form"

    patches, ready = base.AgentLoopTests.setUp, test_v15.LongerTasks.setUp
    page, click, write, run_task = test_v15.LongerTasks.page, test_v15.LongerTasks.click, test_v15.LongerTasks.write, test_v15.LongerTasks.run_task

    def setUp(self) -> None:
        self.ready()  # type: ignore[call-arg]
        for p in (mock.patch.object(test_v15, "MadeUpAI", OnlineAI), mock.patch.object(base.agent_module.screen, "out_of_view", return_value=[]), mock.patch("skyagent.config.Settings.save")):
            p.start()
            self.addCleanup(p.stop)
        eyes._blind.clear()

    def test_the_plan_is_shown_and_followed(self) -> None:
        result = self.run_task(self.TASK, THREE, step("click", 1, stage=1, note=""), step("click", 2, stage=2), step("click", 2, stage=2, note="Ash 120, Birch 110"), step("finished", text="Saved."), test_v15.WHOLE)
        self.assertTrue(result.success, result)
        self.assertEqual(self.clicked, ["6:00 PM", "2 seats"], "the step that forgot the prices was not done")
        self.assertIn("1. NOW: all prices are known", self.ai.steps[0])
        self.assertIn("a later stage needs “the price in each shop”", self.ai.steps[2])
        self.assertIn("2. NOW: the cheapest is chosen", self.ai.steps[3])
        self.assertIn("stage", self.ai.forms[0]["properties"])

    def test_saved_is_only_said_if_something_saved_it(self) -> None:
        task = "find the 6 pm show, select two seats and save it as a draft"
        lies = [step("click", 1), step("click", 2)] + [step("finished", text="Saved as a draft."), test_v15.WHOLE] * 2 + [step("finished", text="Saved as a draft.")]
        result = self.run_task(task, *lies)
        self.assertFalse(result.success, result)
        self.assertTrue(result.summary.startswith("Not done yet: save it as a draft."), result.summary)

    def test_a_short_task_has_none(self) -> None:
        self.run_task("find the 6 pm show and select two seats", step("click", 1), step("click", 2), step("finished", text="Two seats at 6 pm."), test_v15.WHOLE)
        self.assertNotIn("PLAN", self.ai.steps[0])
        self.assertNotIn("stage", self.ai.forms[0]["properties"])

    # ---------------------------------------------------------------- eyes

    def drawn(self) -> None:
        """A page that is only a drawing: its text says nothing."""
        self.rows[:], self.taken = [], ""
        self.colours = {"A1": "green", "B2": "red"}

        def page() -> Observation:
            seen = base.observation("chrome.exe", [Element(99, "document", "Practice", Rect(0, 0, 1000, 500))])
            seen.window_rect = Rect(0, 0, 1000, 500)
            image = Image.new("RGB", (1000, 500), "white")
            draw = ImageDraw.Draw(image)
            draw.rectangle((100, 100, 200, 200), fill=self.colours["A1"])
            draw.rectangle((600, 300, 700, 400), fill=self.colours["B2"])
            seen._screenshot = image
            return seen

        self.page = page  # type: ignore[method-assign]
        base.agent_module.screen.observe.side_effect = lambda *_, **__: self.page()  # type: ignore[attr-defined]
        self.places: list[tuple[int, int]] = []

        def click(x: int, y: int, *_: Any, **__: Any) -> None:
            self.places.append((x, y))
            self.colours["A1"] = "blue"

        base.agent_module.inputs.click.side_effect = click  # type: ignore[attr-defined]

    FOUND = {"shows": "A1 is free (green), B2 is taken", "things": [{"name": "A1", "kind": "item", "bbox_2d": [100, 200, 200, 400]}, {"name": "B2", "kind": "item", "bbox_2d": [600, 600, 700, 800]}]}

    @staticmethod
    def on(name: str) -> Any:
        return lambda shown: step("click", int(re.search(rf'\[(\d+)\] \w+ "{name}"', shown)[1]))  # type: ignore[index]

    def test_it_looks_asks_once_and_clicks_the_right_place(self) -> None:
        self.drawn()
        result = self.run_task("choose the free seat", self.FOUND, self.on("A1"), {"shows": "A1 is yours", "things": []}, step("finished", text="Seat A1."), test_v15.WHOLE, approve=True)
        self.assertEqual(self.places, [(150, 150)], result)
        self.assertEqual(len([c for c in self.host.confirms if "picture" in str(c)]), 1)

    def test_no_picture_can_be_looked_at(self) -> None:
        self.drawn()
        with mock.patch.object(eyes, "look", side_effect=GroqError("The service does not answer now (error 503).")):
            result = self.run_task("choose the free seat", step("look", text="Which seat is free?"), approve=True)
        self.assertFalse(result.success)
        self.assertIn("does not take pictures at the moment: The service does not answer now (error 503).", result.summary)
        self.assertEqual(self.places, [])

    def test_a_click_beside_it_is_aimed_again(self) -> None:
        self.drawn()
        wrong = {"shows": "A1 is free", "things": [{"name": "A1", "kind": "item", "bbox_2d": [300, 200, 400, 400]}]}
        put, hit = base.agent_module.inputs.click.side_effect, []  # type: ignore[attr-defined]
        base.agent_module.inputs.click.side_effect = lambda x, y, *a, **k: put(x, y) if x < 200 else hit.append((x, y))  # type: ignore[attr-defined]
        result = self.run_task("choose the free seat", wrong, self.on("A1"), self.on("A1"), {"there": "yes", "bbox_2d": [0, 300, 200, 700]}, {"shows": "A1 is yours", "things": []}, step("finished", text="Seat A1."), test_v15.WHOLE, approve=True)
        self.assertEqual((hit, len(self.places)), ([(350, 150)], 1), result)
        self.assertTrue(result.success, result)

    def test_no_means_no_picture(self) -> None:
        self.drawn()
        shown: list[str] = []
        self.run_task("choose the free seat", lambda t: shown.append(t) or step("impossible", text="I cannot see it."), approve=False)
        self.assertEqual(self.places, [])
        self.assertIn("the user does not want a picture to be sent", shown[0])


class Pictures(unittest.TestCase):
    def window(self, *elements: Element, colour: str = "white") -> Observation:
        seen = base.observation("chrome.exe", list(elements))
        seen.window_rect = Rect(100, 50, 2100, 1050)
        image = Image.new("RGB", (2000, 1000), colour)
        ImageDraw.Draw(image).rectangle((900, 450, 1100, 550), fill="green")
        seen._screenshot = image
        return seen

    def test_places_from_0_to_1000(self) -> None:
        seen = self.window()
        found = eyes.things({"things": [{"name": "Green", "kind": "button", "bbox_2d": [450, 450, 550, 550]}, {"name": "Beyond", "kind": "button", "bbox_2d": [1196, 1, 1204, 9]}, {"name": "", "x": 5, "y": 5}]}, seen)
        self.assertEqual([(s.element.name, s.element.rect) for s in found], [("Green", Rect(1000, 500, 1200, 600))])
        self.assertTrue(eyes.still(found[0], self.window(colour="yellow")), "only its own place counts")
        self.assertFalse(eyes.still(found[0], self._without()))

    def test_a_closer_look_finds_the_exact_place(self) -> None:
        seen = self.window()
        wrong = eyes.things({"things": [{"name": "Green", "kind": "button", "bbox_2d": [450, 330, 550, 430]}]}, seen)[0]  # one row too high
        sent: list[Any] = []

        def decide(messages: Any, form: Any, *_: Any) -> dict[str, Any]:
            sent.append(messages[-1])
            image = Image.open(io.BytesIO(base64.b64decode(messages[-1]["picture"]))).convert("RGB")
            spots = [(x, y) for x in range(0, image.width, 4) for y in range(0, image.height, 4) if (p := image.getpixel((x, y)))[1] > 90 and p[0] < 60]  # type: ignore[index,operator]
            (x, y) = (sum(s[i] for s in spots) / len(spots) for i in (0, 1))
            return {"there": "yes", "bbox_2d": [x * 1000 // image.width - 100, y * 1000 // image.height - 100, x * 1000 // image.width + 100, y * 1000 // image.height + 100]}

        found = eyes.aim(mock.Mock(decide=decide), seen, wrong, lambda: False)
        assert found is not None
        self.assertLess(max(abs(found.element.center[0] - 1100), abs(found.element.center[1] - 550)), 8)
        self.assertEqual((found.element.id, found.element.name), (wrong.element.id, "Green"))
        self.assertTrue(eyes.still(found, seen))
        self.assertIsNone(eyes.aim(mock.Mock(decide=lambda *_: {"there": "no", "bbox_2d": [3, 3, 7, 7]}), seen, wrong, lambda: False))
        big, small = wrong.element, eyes.things({"things": [{"name": "Dot", "bbox_2d": [96, 96, 104, 104]}]}, seen)[0].element
        paid = mock.Mock(online=True, _nearby=False)
        self.assertEqual([eyes.unsure(paid, big, seen, set()), eyes.unsure(paid, big, seen, {"Green"}), eyes.unsure(paid, small, seen, set()), eyes.unsure(mock.Mock(online=True, _nearby=True), big, seen, set())], [False, True, True, True])

    def _without(self) -> Observation:
        seen = self.window()
        image = Image.new("RGB", (2000, 1000), "white")
        seen._screenshot = image
        return seen

    def test_passwords_are_painted_over(self) -> None:
        box = Element(1, "edit", "Password", Rect(1000, 500, 1200, 600), editable=True, password=True)
        sent = Image.open(io.BytesIO(base64.b64decode(eyes.picture(self.window(box)))))
        self.assertEqual(max(sent.size), eyes.LONGEST)
        self.assertLess(max(sent.getpixel((sent.width // 2, sent.height // 2))), 40)

    def test_after_a_step_the_question_is_whether_it_worked(self) -> None:
        self.assertNotIn("LAST STEP", eyes.what_now("choose a seat", []))
        first = "looked at the picture: A1 is green (2 things in it have a [number] now)"
        self.assertNotIn("LAST STEP", eyes.what_now("choose a seat", [first]))
        asked = eyes.what_now("choose a seat", [first, "clicked “A1” -> the picture of the window changed"])
        self.assertIn("LAST STEP was: clicked “A1”. BEFORE it the window showed: A1 is green", asked)
        self.assertNotIn("LAST STEP", eyes.what_now("choose a seat", [first, "clicked “A1”", "NOT done: that is not free"]))
        longest = eyes.what_now("t" * 700, ["looked at the picture: " + "p" * 900, "clicked “" + "c" * 300])
        self.assertLessEqual(len(longest), 1800)  # the task stands at the end and is not cut off

    def test_who_can_see(self) -> None:
        eyes._blind.clear()
        for model, sees in (("claude-opus-5-6", True), ("nvidia/nemotron-3.5-super-vl-120b-a12b", True), ("gpt-6.2-sol", True), ("nvidia/nemotron-3-super-120b-a12b", False), ("deepseek-r2", False), ("nvidia/nemotron-3.5-lightning-30b-a3b", True)):  # the last one: a picture goes to Super VL
            self.assertEqual(eyes.can_see(mock.Mock(model=model, exact=False, service="nvidia")), sees, model)


class SameForTheLaptop(unittest.TestCase):
    """The small AI on the laptop was measured with these words. What the online ones get besides must not reach it."""

    def test_words_and_form(self) -> None:
        self.assertTrue(tasker._instructions().startswith(tasker.PROMPT))
        self.assertGreater(len(tasker._instructions(True, True)), len(tasker._instructions(True)))
        self.assertIs(tasker._form_without(set()), tasker.FORM)
        for word in ("look:", "PLAN", "shortcut"):
            self.assertNotIn(word, tasker._instructions())

    def test_a_busy_service_is_not_blind(self) -> None:
        eyes._blind.clear()
        doer = mock.Mock(settings=mock.Mock(task_eyes="on"), _in_picture=[], _unseen=0)
        mind = mock.Mock(model="claude-made-up", online=True, patience=0.0)
        for error, blind in (("The service does not answer now (error 503).", False), ("It does not take this (error 400).", True)):
            with mock.patch.object(eyes, "look", side_effect=GroqError(error)):
                self.assertIn("NOT looked at", tasker.Tasker._look_at_picture(doer, mind, "?", mock.Mock(), mock.MagicMock(has_messages=False)))
            self.assertEqual("claude-made-up" in eyes._blind, blind)
        self.assertEqual(doer._unseen, 2)



if __name__ == "__main__":
    unittest.main()
