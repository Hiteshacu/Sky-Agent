"""One quick look for every program: what the AI writes is read line by line, done at once, and checked on the next screen.
The answers of the AI are written down here: no AI is asked."""

from __future__ import annotations

import time
import unittest
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any
from unittest import mock

import tests  # noqa: F401
from skyagent import agent as am
from skyagent import live, modes, relay, safety, screen, taskbrain, tasker, ui
from skyagent.config import Settings
from skyagent.groq import GroqError
from skyagent.inputs import Control
from skyagent.winapi import Rect, WindowInfo
from tests.test_offline import FakeHost


def thing(i: int, kind: str, name: str, value: str | None = None, selected: bool | None = None, at: tuple[int, int] | None = None) -> screen.Element:
    x, y = at or (100, 100 + 40 * i)
    return screen.Element(i, kind, name, Rect(x, y, x + 90, y + 30), value=value, selected=selected, editable=kind == "edit")


def window(*things: screen.Element, title: str = "Inbox - Maple Mail", process: str = "maplemail.exe") -> screen.Observation:
    return screen.Observation(WindowInfo(5, title, "Maple", process, 1), Rect(0, 0, 900, 900), Rect(0, 0, 900, 900), list(things), "", None, [])


MAIL = window(thing(1, "button", "Archive"), thing(2, "listitem", "Birch Roofing, offer"), thing(3, "listitem", "Goat School, news"), thing(4, "edit", "Search mail"))


class Mind:
    """Answers what is written down, one after the other."""

    service, prefers, only, hedge = "nvidia", (), (), 0.0

    def __init__(self, *answers: str | Callable[[], str]) -> None:
        self.answers, self.asked = list(answers), list[str]()

    def answer(self, messages: Any, stop: Any, most: int = 400) -> str:
        self.asked.append(messages[-1]["content"])
        if not self.answers:
            raise GroqError("no answer")
        a = self.answers.pop(0)
        return a if isinstance(a, str) else a()


class Before:
    def begin_ahead(self, text: str) -> None: ...


class Work(live.Live, Before):
    """The hands and the eyes: every action changes the screen a little, and is written down."""

    def __init__(self, mind: Mind, now: screen.Observation = MAIL) -> None:
        self.mind_, self.now, self.did, self.jobs = mind, now, list[str](), list[str]()
        self.host, self.settings, self.also_heard, self._request = FakeHost(True), Settings(), (), ""
        self.mode, self._beside, self.unmoved = modes.DRIVE, False, False
        self.app_index = SimpleNamespace(find=lambda name: name if name == "Notepad" else None)

    def _live_mind(self) -> Any:
        return self.mind_

    def _settled_screen(self, control: Any, before: Any) -> screen.Observation:
        return self.now

    def _observe(self) -> screen.Observation:
        return self.now

    def _words(self, now: Any) -> list[Any]:
        return []

    def _focus_expected(self) -> None: ...

    def _still_there(self, element: screen.Element, now: screen.Observation) -> screen.Element:
        return next((e for e in now.elements if e is element or (e.kind, e.name, e.rect) == (element.kind, element.name, element.rect)), None) or self._gone()

    def _gone(self) -> Any:
        raise LookupError("the screen has changed")

    def _did(self, what: str) -> str:
        self.did.append(what)
        if not self.unmoved:
            self.now = screen.Observation(WindowInfo(5, f"{self.now.window.title}.", "Maple", self.now.window.process, 1), Rect(0, 0, 900, 900), Rect(0, 0, 900, 900), self.now.elements, "", None, [])
        return what

    def _one_step(self, action: str, text: str, enter: bool, element: Any, said: str, context: Any, control: Any, goal: str = "") -> str:
        self.said = said
        return self._did(f"{action} {element.name}" + (f": {text}" if text else ""))

    def _execute(self, name: str, args: dict[str, Any], context: Any, control: Any) -> str:
        return self._did(f"{name} {' '.join(str(v) for v in args.values())}")

    def _open_named(self, name: str, said: str, control: Any) -> str:
        return self._did(f"open {name}")

    def _run_job(self, task: str, control: Any, steps: list[str]) -> Any:
        self.jobs.append(task)
        return am.RunResult("a long task", True, steps)

    def own_way(self, task: str) -> None: ...


class Lines(unittest.TestCase):
    def test_what_the_ai_writes(self) -> None:
        self.assertEqual([(d.kind, d.number, d.name, d.text) for d in live.read('click Rent, 3 May [4]\ndouble [7]\ntype Find [11]: garden\nadd [2]: more\nkey ctrl + s\nscroll down\nopen Notepad\nlook')],
                         [("click", 4, "Rent, 3 May", ""), ("double", 7, "", ""), ("type", 11, "Find", "garden"), ("add", 2, "", "more"), ("key", 0, "", "ctrl+s"), ("scroll", 0, "", "down"), ("open", 0, "", "Notepad"), ("look", 0, "", "")])
        self.assertEqual([(d.kind, d.number, d.name, d.text) for d in live.read("type Write a message: back in five\ntype : garden")], [("type", 0, "Write a message", "back in five"), ("type", 0, "", "garden")])

    def test_with_its_kind_or_without_a_number(self) -> None:
        self.assertEqual([(d.name, d.number) for d in live.read('click button "Star" [9]\nclick OK')], [("Star", 9), ("OK", 0)])

    def test_a_text_of_several_lines_ends_where_the_next_action_begins(self) -> None:
        deeds = live.read('type Message [3]: Dear Maple,\nsee you soon.\nclick "OK"')
        self.assertEqual([(d.kind, d.text, d.name) for d in deeds], [("type", "Dear Maple,\nsee you soon.", "Message"), ("click", "", "OK")])

    def test_the_same_in_other_forms(self) -> None:
        for written, meant in (
            ('click [2] text "Goat Song"', ("click", 2, "Goat Song", "")),
            ('type "5 minutes" into list "Sleep after" [7]', ("type", 7, "Sleep after", "5 minutes")),
            ('open "Power and battery" [9]', ("click", 9, "Power and battery", "")),
            ('click "Turn camera off" [3] done click camera off', ("click", 3, "Turn camera off", "")),
            ("open Notepad", ("open", 0, "", "Notepad")),
            ("type Find [11]: open the gate [4]", ("type", 11, "Find", "open the gate [4]")),
        ):
            self.assertEqual([(d.kind, d.number, d.name, d.text) for d in live.read(written)], [meant])

    def test_words_in_the_place_of_the_label(self) -> None:
        work = Work(Mind("type Travel [4]", "done"))
        work._live("Look for travel.", Control(), [])
        self.assertEqual(work.did, ["type Search mail: Travel"])

    def test_a_button_that_changed_its_name_is_no_work_left(self) -> None:
        off, on = (window(thing(1, "button", f"Turn camera {way}"), thing(2, "button", "Chat"), title=f"Meet {way}") for way in ("off", "on"))
        work = Work(Mind("click Turn camera off [1]", "click Turn camera on [1]"), off)
        did = work._did

        def pressed(what: str) -> str:
            did(what)
            work.now = on if "camera" in what else work.now
            return what

        work._did = pressed  # type: ignore[method-assign]
        said = work._live("Hide my video.", Control(), [])
        self.assertEqual((work.did, said.success, len(work.mind_.asked), work.jobs), (["click Turn camera off"], True, 2, []))

    def test_talk_is_no_action(self) -> None:
        self.assertEqual(live.read("I think the user wants the archive."), [])
        self.assertEqual([d.kind for d in live.read("click Star [1]\nThis is because of the star\nclick Bin [2]")], ["click"])


class Shown(unittest.TestCase):
    def test_the_name_counts_more_than_the_number(self) -> None:
        seen = tasker.view(window(thing(1, "button", "Play"), thing(2, "button", "Play next"), thing(3, "button", "Stop")), [], roomy=True)
        named = lambda text: live._meant(live.read(text)[0], seen).name  # type: ignore[union-attr]  # noqa: E731
        self.assertEqual([named(t) for t in ("click Play next [1]", "click Play [1]", "click [3]", "click Stop")], ["Play next", "Play", "Stop", "Stop"])

    def test_a_cell_is_told_with_its_column_and_row(self) -> None:
        cells = [thing(10 * r + c, "dataitem", f"{'ABC'[c]}{r + 1} {words[c]}", at=(100 * c, 100 + 30 * r)) for r, words in enumerate((("Item", "Price", "Amount"), ("Lamp", "380", "12"), ("Chair", "900", "8"))) for c in range(3)]
        now = window(*cells)
        told = live.shown(now, tasker.view(now, [], roomy=True))
        self.assertIn('cell "B2 380" (Price of Lamp)', told)
        self.assertIn('cell "C3 8" (Amount of Chair)', told)


class Doing(unittest.TestCase):
    def run_it(self, said: str, *answers: str | Callable[[], str], now: screen.Observation = MAIL, control: Control | None = None, unmoved: bool = False) -> tuple[Work, Any]:
        work = Work(Mind(*answers), now)
        work.unmoved = unmoved
        with mock.patch("time.sleep"):
            return work, work._live(said, control or Control(), [])

    def test_done_at_once_and_looked_at_afterwards(self) -> None:
        work, result = self.run_it("put a flag on the roof thing", "click Birch Roofing, offer [2]\nclick Archive [1]", "done it is gone from the list")
        self.assertEqual(work.did, ["click Birch Roofing, offer", "click Archive"])
        self.assertTrue(result.success)
        self.assertEqual(len(work.mind_.asked), 2)
        self.assertIn("1. click Birch Roofing, offer", work.mind_.asked[1])

    def test_the_same_is_not_done_twice(self) -> None:
        work, result = self.run_it("archive the news", "click Goat School, news [3]\nclick Archive [1]", "click Goat School, news [3]\nclick Archive [1]")
        self.assertEqual((work.did, result.success), (["click Goat School, news", "click Archive"], True))

    def test_nothing_changed_is_said(self) -> None:
        work, result = self.run_it("archive it", "click Archive [1]", "click Archive [1]", "click Archive [1]", unmoved=True)
        self.assertFalse(result.success)
        self.assertIn("no change", result.summary)
        self.assertIn("nothing on the screen changed", work.mind_.asked[1])

    def test_an_answer_and_talk_with_others(self) -> None:
        self.assertEqual(self.run_it("what is in the news", "say Ten knots for beginners.")[1].summary, "Ten knots for beginners.")
        work, result = self.run_it("Ben, your shoes are wet", "nothing")
        self.assertEqual((work.did, result.summary, result.success), ([], "", True))

    def test_long_work_goes_to_the_task_loop(self) -> None:
        self.assertEqual(self.run_it("compare all of them and write a list", "task")[0].jobs, ["compare all of them and write a list"])

    def test_no_answer_is_said_and_nothing_is_guessed(self) -> None:
        work, result = self.run_it("put a flag on it")
        self.assertEqual((work.did, result.success), ([], False))
        self.assertIn("did not answer in time", result.summary)

    def test_an_answer_that_is_none_means_the_rest_of_the_program_does_it(self) -> None:
        work, result = self.run_it("put a flag on it", "I would think about it")
        self.assertIsNone(result)
        self.assertEqual(work._not_live, "put a flag on it")  # and it is not asked here again, without end

    def test_a_name_that_is_no_program_is_not_searched_on_the_web(self) -> None:
        work, _ = self.run_it("go to the costs", "open Costs", "done")
        self.assertEqual(work.did, [])
        self.assertIn("no program or website is called “Costs”", work.mind_.asked[1])

    def test_it_never_writes_into_what_is_no_box(self) -> None:
        work, _ = self.run_it("write hello there", "type Archive [1]: hello", "done")
        self.assertEqual(work.did, [])

    def test_words_about_the_person_are_only_theirs(self) -> None:
        form = window(thing(1, "edit", "Phone number"), thing(2, "edit", "Remark"))
        work, _ = self.run_it("fill in the form", "type Phone number [1]: 555 0100", "done", now=form)
        self.assertNotIn("555 0100", work.said)  # tasker._one_step asks before it writes what the user did not say
        work, _ = self.run_it("write something nice in there", "type Remark [2]: Thank you!", "done", now=form)
        self.assertIn("Thank you!", work.said)


class OnlyWhatTheyAsked(unittest.TestCase):
    """The AI may write "click Send" out of good intentions. The program does not do it."""

    def pressed(self, said: str, button: str, *before: str) -> bool:
        now = window(thing(1, "button", button), thing(2, "edit", "Message", value="I come at seven"))
        work = Work(Mind("\n".join([*before, f"click {button} [1]"]), "done"), now)
        with mock.patch("time.sleep"):
            work._live(said, Control(), [])
        return any(button in d for d in work.did)

    def test_nothing_was_pressed_and_so_it_is_not_called_done(self) -> None:
        for answers, words in ((("click Leave [1]", "done"), "did not ask for “Leave”"), (("look", "done"), "like that already")):
            work = Work(Mind(*answers), window(thing(1, "button", "Leave")))
            with mock.patch("time.sleep"):
                result = work._live("I am away for five minutes", Control(), [])
            self.assertIn("I did nothing", result.summary)
            self.assertIn(words, result.summary)
            self.assertEqual(work.did, [])

    def test_sending_leaving_deleting_and_saving(self) -> None:
        for said, button, yes in (
            ("draft an answer to Birch that I come at seven so I can check it first", "Send", False), ("write that I come at seven", "Send", False), ("tell them I come at seven and send it", "Send", True),
            ("mind if I shut the door, the neighbours can hear us", "Leave", False), ("I have to go now, get me out of this call", "Leave", True),
            ("open the lunch with Birch", "Delete", False), ("get rid of this one", "Delete", True), ("open the lunch with Birch", "Save", False), ("okay save that", "Save", True),
        ):
            self.assertEqual(self.pressed(said, button), yes, (said, button))
        self.assertTrue(self.pressed("put a lunch with Birch on Friday", "Save", "type Message [2]: Lunch with Birch"))  # it belongs to what was written


class NameAndNumber(unittest.TestCase):
    def test_what_is_gone_is_not_replaced_by_what_has_its_number_now(self) -> None:
        now = window(thing(1, "button", "Archive"), thing(2, "listitem", "Cedar Bank, statement"))
        work = Work(Mind("click Goat School, news [2]\nclick Archive [1]", "done"), now)
        with mock.patch("time.sleep"):
            work._live("put the news of Goat School in the archive", Control(), [])
        self.assertEqual(work.did, [])
        self.assertIn("there is no “Goat School, news” in the WINDOW now", work.mind_.asked[1])


class LineAboveATable(unittest.TestCase):
    def test_it_is_known_by_its_name_or_by_what_it_shows(self) -> None:
        cell, search = thing(1, "dataitem", "B3 380", selected=True), thing(4, "edit", "Search", value="380")
        by_name, by_value, other = thing(2, "edit", "Formula bar"), thing(3, "edit", "", value="380"), thing(5, "edit", "Name of the file", value="Shop")
        for box, yes in ((by_name, True), (by_value, True), (search, False), (other, False)):
            self.assertEqual(live._for_a_cell(box, window(cell, box)), yes, box.name)
        self.assertFalse(live._for_a_cell(by_name, window(by_name)))


class NeverTwice(unittest.TestCase):
    """A weak model thinks that nothing came of it and wants to send once more."""

    def sent(self, *answers: str) -> int:
        now = window(thing(1, "button", "Send"), thing(2, "edit", "Message"), thing(3, "listitem", "Birch"), thing(4, "listitem", "Ash"))
        work = Work(Mind(*answers, "done"), now)
        with mock.patch("time.sleep"):
            work._live("send that I come at seven to Birch and to Ash", Control(), [])
        return sum("Send" in d for d in work.did)

    def test_the_same_message_goes_out_once(self) -> None:
        once = "type Message [2]: I come at seven\nclick Send [1]"
        self.assertEqual(self.sent(once, once), 1)
        self.assertEqual(self.sent(once, f"click Message [2]\nkey ctrl+a\n{once}"), 1)
        self.assertEqual(self.sent(f"click Birch [3]\n{once}", f"click Ash [4]\n{once}"), 2)  # to somebody else


class BehindMore(unittest.TestCase):
    def test_nothing_is_guessed_before_it_was_seen_what_more_opens(self) -> None:
        work = Work(Mind("click More [1]\nclick Turn camera off [2]", "click More [1]\ndone"), window(thing(1, "button", "More"), thing(2, "button", "Turn camera off")))
        with mock.patch("time.sleep"):
            work._live("blur what is behind me", Control(), [])
        self.assertFalse([d for d in work.did if "camera" in d])


class InTheBrowser(unittest.TestCase):
    """The everyday orders for pages come first; the look at the window helps where they only guess or find nothing."""

    def order(self, *orders: str, result: Any = None, wrong: bool = False) -> tuple[list[str], Any]:
        work = Work(Mind("click Archive [1]", "done"))
        said = "put this one in the archive"
        work._means = (said, orders)
        work._on_page = mock.Mock(return_value=result, side_effect=LookupError("nothing") if wrong else None)
        with mock.patch("time.sleep"):
            return work.did, work._page_or_look(said, Control(), [])

    def test_a_guess_at_one_button_is_looked_at_anew(self) -> None:
        self.assertEqual(self.order("press Flag")[0], ["click Archive"])
        self.assertEqual(self.order("Archive")[0], ["click Archive"])  # the AI wrote only the name of a button

    def test_nothing_of_the_kind_on_the_page(self) -> None:
        self.assertEqual(self.order("sort by size", result=am.RunResult("I do not see one", False))[0], ["click Archive"])
        self.assertEqual(self.order("sort by size", wrong=True)[0], ["click Archive"])

    def test_an_order_that_worked_stays(self) -> None:
        good = am.RunResult("Paused.", True)
        self.assertEqual(self.order("pause", result=good), ([], good))


class Undone(unittest.TestCase):
    def test_a_button_that_changed_its_name_is_not_pressed_again(self) -> None:
        for a, b, yes in (("Show Sketch", "Hide Sketch", True), ("Lower hand", "Raise hand", True), ("Finish", "Next", False), ("Mark as unread", "Mark as read", True), ("Show Sketch", "Hide Paper", False)):
            self.assertEqual(live.opposite(a, b), yes, (a, b))

    def test_reading_out_the_window_is_no_plan(self) -> None:
        clicks = [live.Deed("click", number=n) for n in (4, 5, 6, 7)]
        self.assertTrue(live._only_lists(clicks))
        self.assertFalse(live._only_lists(clicks[:3]))
        self.assertFalse(live._only_lists([clicks[0], clicks[2], clicks[3], clicks[1]]))

    def test_a_key_with_few_questions_is_not_asked_ahead(self) -> None:
        relay.clear()
        self.addCleanup(relay.clear)
        self.assertFalse(relay.tight())
        relay.refused("somewhere model")
        self.assertTrue(relay.tight())
        work = Work(Mind("click Archive [1]"))
        with mock.patch.object(live.Live, "for_the_quick_look", return_value=True):
            work.begin_ahead("put it in the archive")
        self.assertIsNone(work._live_ahead)

    def test_a_full_key_is_told_as_such(self) -> None:
        self.assertIn("limit of your key", live._no_answer(mock.Mock(service="nvidia", crowded=True)))
        self.assertIn("in time", live._no_answer(mock.Mock(service="nvidia", crowded=False)))

    def test_done_is_not_believed_if_the_switch_says_otherwise(self) -> None:
        now = window(thing(1, "button", "Bluetooth", selected=True))
        self.assertIn("(on)", live.not_so("Bluetooth switch is now off", now))
        self.assertEqual(live.not_so("Bluetooth is on", now), "")
        self.assertEqual(live.not_so("the page is open", now), "")


class Meanwhile(unittest.TestCase):
    """What is said while it works."""

    def talk(self, first: str, then: str, *answers: str) -> tuple[Work, Any]:
        control = Control()

        def speaks() -> str:
            control.tell(then)
            return "click Goat School, news [3]\nclick Archive [1]"

        work = Work(Mind(speaks, *answers))
        with mock.patch("time.sleep"):
            return work, work._live(first, control, [])

    def test_a_change_of_mind(self) -> None:
        work, result = self.talk("archive the news", "no, the roof one", "wish archive the mail of Birch Roofing", "click Birch Roofing, offer [2]\nclick Archive [1]", "done")
        self.assertEqual(work.did, ["click Birch Roofing, offer", "click Archive"])  # nothing of the first thought
        self.assertIn("SAID: archive the mail of Birch Roofing", work.mind_.asked[2])
        self.assertIn("“no, the roof one”", work.mind_.asked[2])  # their own words too: the summing up may be wrong
        self.assertTrue(result.success)

    def test_a_change_of_mind_after_the_work_and_then_no_answer_is_no_success(self) -> None:
        control = Control()

        def checks() -> str:
            control.tell("no, the roof one")
            return "done"

        work = Work(Mind("click Goat School, news [3]\nclick Archive [1]", checks, "wish archive the mail of Birch Roofing"))
        with mock.patch("time.sleep"):
            result = work._live("archive the news", control, [])
        self.assertFalse(result.success)

    def test_a_question_is_answered_and_the_work_goes_on(self) -> None:
        work, _ = self.talk("archive the news", "how much is the roof", "answer 900", "click Goat School, news [3]\nclick Archive [1]", "done")
        self.assertEqual((work.host.messages, work.did), (["900"], ["click Goat School, news", "click Archive"]))
        self.assertIn("SAID: archive the news", work.mind_.asked[2])
        self.assertNotIn("how much", work.mind_.asked[2])

    def test_words_to_somebody_else(self) -> None:
        work, _ = self.talk("archive the news", "Ben, close the door", "other", "click Goat School, news [3]\nclick Archive [1]", "done")
        self.assertEqual((work.host.messages, work.did), ([], ["click Goat School, news", "click Archive"]))

    def test_words_that_nobody_said_are_no_wish(self) -> None:
        self.talk("archive the news", "no, the roof one", 'wish write "back at seven" on the board', "click Archive [1]", "done")
        self.assertTrue(live._made_up('write "back at seven" on the board', "archive the news no, the roof one"))
        self.assertFalse(live._made_up("put the roof one in the archive", "archive the news no, the roof one"))

    def test_the_small_model_sorts_only_if_the_good_ones_are_full(self) -> None:
        asked: list[tuple[str, ...]] = []

        class Full(Mind):
            only = ("good", "also good", "small")

            def answer(self, messages: Any, stop: Any, most: int = 400) -> str:
                asked.append(self.only)
                if len(self.only) == 2:
                    raise GroqError("full")
                return "stop"

        mind, work = Full(), Work(Mind())
        self.assertEqual(work._meanwhile(mind, live.Wish("archive the news"), "leave it", "", Control()), "stop")
        self.assertEqual(asked, [("good", "also good"), ("good", "also good", "small")])
        self.assertEqual(mind.only, ("good", "also good", "small"))

    def test_taken_back(self) -> None:
        work, result = self.talk("archive the news", "oh leave it as it is", "stop")
        self.assertEqual((work.did, result.success), ([], True))

    def test_the_ai_is_asked_while_the_user_still_speaks(self) -> None:
        work = Work(Mind("click Archive [1]", "done"))
        with mock.patch.object(live.Live, "for_the_quick_look", return_value=True):
            work._look_once = lambda: work.now
            work.begin_ahead("put it in the archive")
            ends = time.monotonic() + 3
            while not work._live_ahead.answer.done() and time.monotonic() < ends:
                time.sleep(0.01)
        self.assertEqual((work.did, len(work.mind_.asked)), ([], 1))  # thought, but nothing done
        work._live("Put it in the archive.", Control(), [])
        self.assertEqual((work.did, len(work.mind_.asked)), (["click Archive"], 2))


class AfterABreath(unittest.TestCase):
    """People stop to think. What they say then belongs to what they said before, also if that is done already."""

    def test_a_reason_does_not_undo_it(self) -> None:
        work = Work(Mind("click Archive [1]", "done it is in the archive", "click Archive [1]", "done"))
        work.hears_now()
        work._live("Archive the offer.", Control(), [])
        work.hears_now()
        said = work._live("I do not need it.", Control(), [])
        self.assertEqual(work.did, ["click Archive"])
        self.assertEqual((said.summary, said.success), ("", True))  # no "Done" twice
        self.assertIn("Archive the offer … I do not need it.", work.mind_.asked[2])
        self.assertIn("1. click Archive", work.mind_.asked[2])

    def test_a_correction_and_one_more_wish_are_done(self) -> None:
        work = Work(Mind("click Birch Roofing, offer [2]", "done it is open", "click Goat School, news [3]", "done"))
        work.hears_now()
        work._live("Open the offer.", Control(), [])
        work.hears_now()
        work._live("No, the one of the school.", Control(), [])
        self.assertEqual(work.did, ["click Birch Roofing, offer", "click Goat School, news"])

    def test_once_more_is_done_once_more(self) -> None:
        work = Work(Mind("click Archive [1]", "done", "click Archive [1]", "done"))
        work.hears_now()
        work._live("Put it in the archive.", Control(), [])
        work.hears_now()
        work._live("And that one again.", Control(), [])
        self.assertEqual(work.did, ["click Archive"] * 2)

    def test_later_words_are_a_wish_of_their_own(self) -> None:
        work = Work(Mind("click Archive [1]", "done", "click Goat School, news [3]", "done"))
        work.hears_now()
        work._live("Put it in the archive.", Control(), [])
        work._live_last = (work._live_last[0] - live.BREATH - 1, work._live_last[1])
        work.hears_now()
        work._live("Open the news.", Control(), [])
        self.assertIn("SAID: Open the news.", work.mind_.asked[2])
        self.assertNotIn("…", work.mind_.asked[2].partition("SAID")[2])

    def test_another_part_of_the_program_did_the_first_half(self) -> None:
        work = Work(Mind("done"))
        work._was_done("Hide the list.", "Clicked “Hide list”.")
        work.hears_now()
        work._live("I do not need it now.", Control(), [])
        self.assertIn("1. Clicked “Hide list”.", work.mind_.asked[0])

    def test_all_that_was_heard_of_both_halves_is_told(self) -> None:
        work = Work(Mind("click Archive [1]", "done", "done"))
        work.also_heard = ("blow the background", "blur the background")
        work.hears_now()
        work._live("blow the background", Control(), [])
        work.also_heard = ("it is a mess", "it is a miss")
        work.hears_now()
        work._live("it is a miss", Control(), [])
        self.assertIn("blur the background / it is a mess", work.mind_.asked[2])

    def test_what_was_heard_before_is_not_taken_for_this_sentence(self) -> None:
        work = Work(Mind("click Archive [1]", "done"))
        work.also_heard = ("Open the weather for tomorrow.",)
        work._live("Put it in the archive.", Control(), [])
        self.assertNotIn("weather", work.mind_.asked[0])


class InTheMiddle(unittest.TestCase):
    def test_a_reason_in_the_middle_changes_nothing(self) -> None:
        for sorted_as in ("same", "I am not sure what that is"):
            work, control = Work(Mind()), Control()

            work.mind_.answers = [lambda: "click Archive [1]", *(lambda: sorted_as for _ in range(1 if sorted_as == "same" else 2)), "click Archive [1]", "done"]
            did = work._did

            def once(what: str, did: Any = did, control: Control = control) -> str:
                if not work.did:
                    control.tell("I do not need it.")
                return str(did(what))

            work._did = once  # type: ignore[method-assign]
            work._live("Archive the offer.", control, [])
            self.assertEqual(work.did, ["click Archive"], sorted_as)


class OnlyASound(unittest.TestCase):
    def test_every_recogniser_makes_something_else_of_it(self) -> None:
        for heard, sound in ((["Long.", "Oh"], True), (["Archive."], False), (["Archive.", "archive"], False), (["Open it", "Open"], False)):
            self.assertEqual(ui._only_a_sound(heard), sound, heard)


class Who(unittest.TestCase):
    """Which sentences go this way."""

    def agent(self, now: screen.Observation) -> Any:
        a: Any = am.Agent(Settings(), FakeHost(True))
        a._look_once = lambda: now
        a._windows = lambda: []
        a.app_index = SimpleNamespace(find=lambda name: name if name.lower() == "notepad" else None)
        a.mode = modes.DRIVE
        return a

    def test_clear_orders_need_no_ai(self) -> None:
        a = self.agent(MAIL)
        with mock.patch.object(taskbrain, "talker", return_value=object()):
            for text in ("scroll down", "open Notepad", "click Archive", "volume up", "type hello there", "search the web for lamps"):
                self.assertFalse(a.live_wish(text), text)
            for text in ("open the mail from Birch", "search for lamps", "click the roof thing", "it is too dark for me", "play the next one after this"):
                self.assertTrue(a.live_wish(text), text)

    def test_without_an_ai_everything_is_as_before(self) -> None:
        with mock.patch.object(taskbrain, "talker", return_value=None):
            self.assertFalse(self.agent(MAIL).live_wish("open the mail from Birch"))


class Safe(unittest.TestCase):
    def test_reply_only_opens_an_answer(self) -> None:
        reply = thing(9, "button", "Reply")
        self.assertTrue(safety.only_opens(reply, window(reply, thing(4, "edit", "Search mail"))))
        self.assertFalse(safety.only_opens(reply, window(reply, thing(5, "edit", "Message", value="I come at seven"))))

    def test_enter_in_a_table_and_in_a_name_is_harmless_but_not_in_a_chat(self) -> None:
        name, send = thing(1, "edit", "New name"), thing(2, "button", "Send")
        self.assertEqual(safety.for_enter(name, window(name)).level, safety.Level.NONE)
        self.assertNotEqual(safety.for_enter(name, window(name, send)).level, safety.Level.NONE)
        self.assertNotEqual(safety.for_enter(name, window(name, process="chrome.exe")).level, safety.Level.NONE)
        self.assertNotEqual(safety.for_enter(thing(3, "edit", "Type a message"), window(name)).level, safety.Level.NONE)


if __name__ == "__main__":
    unittest.main()
