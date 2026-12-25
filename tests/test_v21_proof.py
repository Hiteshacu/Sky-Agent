"""What the program tells by itself: whether anything was saved or sent at all, what a price is per kg, and the next step for a pupil."""

import unittest
from types import SimpleNamespace
from unittest import mock

from skyagent import proof, taskbrain, tasker
from skyagent.inputs import Control

from . import REAL_ONLINE, test_v15, test_v16_office


class Proof(unittest.TestCase):
    def test_nothing_pressed_nothing_saved(self) -> None:
        steps = ["clicked “New order” -> new on the screen: Farm | Save draft | Submit order", 'typed "Save the Bay Farm" into edit \'Farm\'', "clicked “All farms” -> new on the screen: Ash Farm", "opened “Open” in all 4 rows of the list and read what is there"]
        self.assertTrue(proof.never_done("save it as a draft", steps, "[1] button Save draft\nIt is not saved yet"))
        self.assertTrue(proof.never_done("and then send it to Maple", steps, "Send"))
        for done, shown in (([*steps, "clicked “Save draft”"], ""), (steps, "The draft is saved."), ([*steps, "pressed ctrl+s"], ""), (["clicked “सहेजें”"], ""), (["saved as notes.txt"], "")):
            self.assertEqual(proof.never_done("save it as a draft", done, shown), "", done)
        for part in ("find the save button", "compare the prices", "keep the music low"):
            self.assertEqual(proof.never_done(part, steps, ""), "", part)
        self.assertTrue(proof.never_done("delete the last message", ["NOT done: delete was refused", "I thought it was finished, but this is missing: deleted"], ""))

    def test_searched_without_a_single_step(self) -> None:
        self.assertTrue(proof.never_done("Search for a bottle here", [], "Steel bottle 349"))
        self.assertTrue(proof.never_done("search for a bottle", ["NOT done: that number is not on the screen"], ""))
        self.assertEqual(proof.never_done("Search for a bottle here", ['typed "bottle" into edit \'Search\''], ""), "")

    def test_a_form_that_was_left(self) -> None:
        self.assertTrue(proof.left_unsaved(["Ash Farm", "120"], "All farms", "Ash Farm\n120", ""))
        self.assertFalse(proof.left_unsaved(["Ash Farm", "120"], "Save draft", "Ash Farm\n120", ""))
        self.assertFalse(proof.left_unsaved(["Ash Farm"], "Fruit", "Ash Farm", "Ash Farm"))
        self.assertFalse(proof.left_unsaved([], "All farms", "", ""))

    def test_there_is_nothing_after_the_last_one(self) -> None:
        self.assertEqual(proof.the_last("Quiz\nQuestion 3 of 3\nRun"), "Question 3 of 3")
        for shown in ("Question 2 of 3", "Page 3 of 3 | Question 1 of 5", "3 of 3 stars", ""):
            self.assertEqual(proof.the_last(shown), "", shown)
        self.assertTrue(proof.nothing_next("go to the next question until all are done", "Question 3 of 3"))
        self.assertFalse(proof.nothing_next("go to the next question until all are done", "Question 2 of 3"))
        self.assertFalse(proof.nothing_next("answer the next question", "Question 3 of 3"))

    def test_a_rule_that_nobody_can_have_broken(self) -> None:
        steps = ['typed "bottle" into edit \'Search\' and pressed Enter', "clicked “Find”"]
        self.assertTrue(proof.surely_kept("do not add anything to the basket", steps))
        self.assertTrue(proof.surely_kept("don't send it", ["clicked “Drafts”"]))
        self.assertFalse(proof.surely_kept("do not add anything to the basket", [*steps, "clicked “Add to basket” (beside Steel bottle)"]))
        self.assertFalse(proof.surely_kept("do not submit it", ["clicked “Finish”"]))
        self.assertFalse(proof.surely_kept("do not send it", steps))  # Enter sends in many programs
        self.assertFalse(proof.surely_kept("do not choose a seat at the back", steps))  # what that means is for the AI

    def test_prices_for_different_amounts(self) -> None:
        for said, told in (("Apples ₹55 per 500 g, 4 days", "Apples ₹55 per 500 g (= ₹110 per kg), 4 days"), ("$1.50 / 100ml", "$1.50 / 100ml (= $15 per l)"), ("₹120 per kg", "₹120 per kg"), ("90 rupees for 2 kg", "90 rupees for 2 kg (= 45 rupees per kg)"), ("at 5 for 3 people", "at 5 for 3 people")):
            self.assertEqual(proof.per_unit(said), told)
            self.assertEqual(proof.per_unit(told), told)  # once is enough


class LastOne(unittest.TestCase):
    patches, setUp = test_v15.base.AgentLoopTests.setUp, test_v15.LongerTasks.setUp
    page, click, write, run_task = test_v15.LongerTasks.page, test_v15.LongerTasks.click, test_v15.LongerTasks.write, test_v15.LongerTasks.run_task

    def test_the_last_question_needs_no_next_one(self) -> None:
        self.rows.append(("text", "Page 3 of 3"))
        answers = {"proof_1": "it was clicked", "done_1": "yes", "proof_2": "there is no such button", "done_2": "no", "result": "All three are answered."}
        r = self.run_task("choose the 6 pm show and go to the next page until all are done", test_v15.step("click", 1), test_v15.step("finished", text="All three are answered."), answers)
        self.assertTrue(r.success, r)


class Slow(unittest.TestCase):
    def ask(self, *answers: tuple[int, object, float]) -> tuple[str, list[bool]]:
        ai = taskbrain.TaskBrain.__new__(taskbrain.TaskBrain)
        ai.__dict__.update(model="maple-1", exact=True, _service="own", _base="https://ai.example.com/v1", _key="", _at="maple", _nearby=False, _cut=False)
        left, deep = list(answers), []
        with mock.patch.object(taskbrain.TaskBrain, "_body", lambda *a: deep.append(a[4]) or {}), mock.patch.object(taskbrain.TaskBrain, "_post", lambda *_: left.pop(0)):
            return REAL_ONLINE(ai, [{"role": "user", "content": "x"}], lambda: False, 100, True), deep

    def test_one_late_answer_does_not_end_a_long_task(self) -> None:
        good = (200, {"choices": [{"message": {"content": "yes"}}]}, 0.0)
        late = (0, "TimeoutError", 0.0)
        self.assertEqual(self.ask(late, good), ("yes", [True, False]))  # once more, with less thinking
        with self.assertRaisesRegex(taskbrain.GroqError, "does not answer now"):
            self.ask(*[late] * 9)


class Pupil(test_v16_office.Folder):
    def test_the_button_that_was_just_clicked_is_not_the_next_step(self) -> None:
        a = self.agent()
        answers = iter([{"done": False, "number": 1, "say": "Click Language."}, {"done": False, "number": 1, "say": "Click Language."}, {"done": False, "number": 2, "say": "Choose Hindi."}, {"done": True, "number": 0, "say": "It is Hindi now."}])
        mind = SimpleNamespace(online=False, title="an AI", decide=lambda *_: next(answers))
        page = SimpleNamespace(window=SimpleNamespace(hwnd=1, title="Account"), elements=[], texts=[])
        there = tasker.View()
        there.numbered = {1: SimpleNamespace(name="Language", kind="button"), 2: SimpleNamespace(name="Show pages in", kind="combobox")}  # type: ignore[dict-item]
        with mock.patch.multiple(a, _task_brain=lambda: mind, _words=lambda _: [], _settled_screen=lambda *_: page, _until_done=lambda *_: "", _mark=lambda *_: True), mock.patch.object(tasker, "view", lambda *_: there), mock.patch("skyagent.screen.change_signature", lambda _: "x"):
            r = a.run("teach me how to change the language to Hindi", Control())
        self.assertTrue(r.success, r)
        self.assertEqual(a.host.messages, ["1. Click Language.", "2. Choose Hindi."])  # type: ignore[attr-defined]
