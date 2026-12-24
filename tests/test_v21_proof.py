"""What the program tells by itself: whether anything was saved or sent at all, what a price is per kg, and the next step for a pupil."""

import unittest
from types import SimpleNamespace
from unittest import mock

from skyagent import proof, tasker
from skyagent.inputs import Control

from . import test_v16_office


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

    def test_a_form_that_was_left(self) -> None:
        self.assertTrue(proof.left_unsaved(["Ash Farm", "120"], "All farms", "Ash Farm\n120", ""))
        self.assertFalse(proof.left_unsaved(["Ash Farm", "120"], "Save draft", "Ash Farm\n120", ""))
        self.assertFalse(proof.left_unsaved(["Ash Farm"], "Fruit", "Ash Farm", "Ash Farm"))
        self.assertFalse(proof.left_unsaved([], "All farms", "", ""))

    def test_prices_for_different_amounts(self) -> None:
        for said, told in (("Apples ₹55 per 500 g, 4 days", "Apples ₹55 per 500 g (= ₹110 per kg), 4 days"), ("$1.50 / 100ml", "$1.50 / 100ml (= $15 per l)"), ("₹120 per kg", "₹120 per kg"), ("90 rupees for 2 kg", "90 rupees for 2 kg (= 45 rupees per kg)"), ("at 5 for 3 people", "at 5 for 3 people")):
            self.assertEqual(proof.per_unit(said), told)
            self.assertEqual(proof.per_unit(told), told)  # once is enough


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
