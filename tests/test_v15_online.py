"""Version 0.15, second part: the online task AI, emails without the words that were only meant for Sky, questions with code, bus trips."""

from __future__ import annotations

import json
import unittest
import urllib.error
from email.message import Message
from typing import Any
from unittest import mock

from skyagent import agent as agent_module
from skyagent import jobs, letters, providers, screen, skills, taskbrain, tasker, travel, winapi
from skyagent.config import Settings
from skyagent.groq import GroqError
from skyagent.inputs import Control
from skyagent.winapi import Rect
from tests import REAL_ONLINE

SUPER = "nvidia/nemotron-3.5-super-vl-120b-a12b"
ASK = [{"role": "system", "content": "Rules."}, {"role": "user", "content": "TASK"}]
WAIT = '{"seen": "", "note": "", "left": "", "action": "wait", "number": 0, "text": ""}'


def busy(code: int, pause: str = "") -> urllib.error.HTTPError:
    headers = Message()
    if pause:
        headers["Retry-After"] = pause
    return urllib.error.HTTPError("https://integrate.api.nvidia.com", code, "", headers, None)


class Online(unittest.TestCase):
    """Nothing is sent: the made-up service gives these answers one after the other."""

    def setUp(self) -> None:
        taskbrain._says_no.clear()
        taskbrain._no_form.clear()

    def ask(self, *answers: Any, deep: bool = False, model: str = SUPER) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        left, sent = list(answers), []

        def opened(request: Any, timeout: float) -> Any:
            sent.append(json.loads(request.data))
            answer = left.pop(0)
            if isinstance(answer, Exception):
                raise answer
            content, finish = answer if isinstance(answer, tuple) else (answer, "stop")
            reply = mock.MagicMock()
            reply.__enter__.return_value.read.return_value = json.dumps({"choices": [{"message": {"content": content}, "finish_reason": finish}]}).encode()
            return reply

        with mock.patch.object(taskbrain.TaskBrain, "_online", REAL_ONLINE), mock.patch.object(taskbrain.groq, "_OPENER", mock.Mock(open=opened)):
            return taskbrain.TaskBrain(model, True, "nv-key").decide(ASK, tasker.FORM, lambda: False, 300, deep), sent

    def test_nemotron_is_asked_first(self) -> None:
        mind = taskbrain.choose(Settings(nvidia_api_key="nv-key", task_ai="online"))
        assert mind is not None
        self.assertEqual(mind.model, "nvidia/nemotron-3.5-lightning-30b-a3b")
        self.assertIn("nemotron-3.5-lightning-30b-a3b at NVIDIA (online)", mind.title)
        other = taskbrain.choose(Settings(nvidia_api_key="nv-key", task_ai="online", task_model="qwen/qwen4-35b-a3b"))
        assert other is not None
        self.assertEqual(other.model, "qwen/qwen4-35b-a3b")

    def test_it_thinks_first_only_for_hard_questions(self) -> None:
        for deep in (False, True):
            _, sent = self.ask(WAIT, deep=deep)
            self.assertEqual((sent[0]["model"], sent[0]["chat_template_kwargs"]), (SUPER, {"enable_thinking": deep}))
        self.assertGreater(sent[0]["max_tokens"], taskbrain.THOUGHTS)

    def test_a_busy_service_is_asked_again_after_the_time_it_names(self) -> None:
        with mock.patch.object(taskbrain.time, "sleep") as slept:
            answer, sent = self.ask(busy(429, "0.01"), WAIT)
        self.assertEqual((answer["action"], [s["model"] for s in sent]), ("wait", [SUPER, SUPER]))
        self.assertLess(slept.call_count, 50_000)

    def test_a_model_that_is_gone_is_replaced_by_the_next_one(self) -> None:
        _, sent = self.ask(busy(404), WAIT)
        self.assertEqual([s["model"] for s in sent], [SUPER, providers.PROVIDERS["nvidia"].models[0]])

    def test_a_model_without_the_switch_for_thinking(self) -> None:
        _, sent = self.ask(busy(400), busy(400), WAIT)  # the first thing that is left out is the form as a rule
        self.assertEqual([("response_format" in s, "chat_template_kwargs" in s, s["model"]) for s in sent], [(True, True, SUPER), (False, True, SUPER), (False, False, SUPER)])

    def test_all_words_used_up_for_thinking(self) -> None:
        answer, sent = self.ask(("", "length"), WAIT, deep=True)
        self.assertEqual((answer["action"], [s["chat_template_kwargs"]["enable_thinking"] for s in sent]), ("wait", [True, False]))

    def test_a_full_model_is_replaced_for_one_step_and_told(self) -> None:
        first, second = providers.PROVIDERS["nvidia"].models[:2]
        told: list[str] = []
        with mock.patch.dict(taskbrain._full_until, clear=True), mock.patch.object(taskbrain, "AGAIN", (0.01,) * 4), \
                mock.patch.object(taskbrain.TaskBrain, "told_busy", staticmethod(told.append), create=True):  # fmt: skip
            _, sent = self.ask(busy(429), busy(429), busy(429), WAIT, model=first)
            self.assertEqual([first] * 3 + [second], [s["model"] for s in sent])
            self.assertIn(second.split("/")[1], told[-1])
            _, sent = self.ask(WAIT, model=first)  # the next question goes to the free one at once
            self.assertEqual([second], [s["model"] for s in sent])

    def test_it_keeps_the_pace_of_a_free_key(self) -> None:
        mind = taskbrain.TaskBrain(SUPER, True, "nv-key")
        most = providers.PROVIDERS["nvidia"].a_minute
        clock = [1000.0]
        with mock.patch.dict(taskbrain._asked, clear=True), mock.patch.object(taskbrain.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(taskbrain.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s)):  # fmt: skip
            for _ in range(most):
                mind._keep_pace(lambda: False)
            self.assertEqual(1000.0, clock[0])
            mind._keep_pace(lambda: False)
            self.assertGreater(clock[0], 1060.0)

    def test_a_wrong_key_is_said_at_once(self) -> None:
        with self.assertRaisesRegex(GroqError, "did not accept the key"):
            self.ask(busy(401))

    def test_esc_does_not_wait_for_the_answer(self) -> None:
        mind = taskbrain.TaskBrain(SUPER, True, "nv-key")
        with mock.patch.object(taskbrain.TaskBrain, "_online", REAL_ONLINE), mock.patch.object(taskbrain.groq, "_OPENER") as service, self.assertRaisesRegex(GroqError, "Cancelled"):
            mind.decide(ASK, tasker.FORM, lambda: True)
        service.open.assert_not_called()

    def test_answers_that_are_nearly_right(self) -> None:
        code = "def f(x):\n    return {x}"
        text = 'Here: {"seen": "a {b}", "note": null, "left": "", "action": "Type", "number": "[12]", "text": "' + code + '", "enter": "false"} I hope {this} helps.'
        answer, sent = self.ask(text)
        self.assertEqual((answer["action"], answer["number"], answer["text"], answer["enter"], len(sent)), ("type", 12, code, False, 1))
        _, sent = self.ask(WAIT.replace("wait", "fly"), WAIT)  # no such action: asked once more
        self.assertEqual(len(sent), 2)


class Emails(unittest.TestCase):
    def test_words_for_sky_are_not_in_the_email(self) -> None:
        for text, body in (
            ("send an email to Maple Leaf, subject leave request, body I am sick today and cannot come, and send it", "I am sick today and cannot come"),
            ("write an email to maple@example.com about the meeting tomorrow and send it", "the meeting tomorrow"),
            ("email maple@example.com saying the parcel is here. please send it now", "the parcel is here"),
            ("write an email to maple@example.com saying that the meeting moved to 5 pm, make it short and formal, add a proper subject and send it", "the meeting moved to 5 pm"),
            ("write an email to maple@example.com asking for the notes, keep it polite, and then send it", "asking for the notes"),
        ):
            mail = letters.email(text)
            assert mail is not None, text
            self.assertEqual(mail.body, body)

    def test_words_for_the_receiver_stay(self) -> None:
        for text, body in (
            ("write an email to maple@example.com asking her to sign the form and send it", "asking her to sign the form and send it"),
            ("write an email to Maple saying I finished the report and will send it", "I finished the report and will send it"),
        ):
            mail = letters.email(text)
            assert mail is not None, text
            self.assertEqual(mail.body, body)

    def worded(self, request: str, *answers: dict[str, str], exact: bool = False) -> tuple[Any, int]:
        left = list(answers)
        mind = mock.Mock(online=True, decide=mock.Mock(side_effect=lambda *_: left.pop(0)))
        sky = mock.Mock(_request=request, settings=Settings())
        return skills.Skills._well_worded(sky, mind, "maple@example.com", "", "I am sick today", exact, mock.Mock(stopped=False)), mind.decide.call_count

    def test_nothing_is_added_to_an_email(self) -> None:
        request = "write an email to maple@example.com saying I am sick today and send it"
        good = {"subject": "Sick today.", "body": "Hello,\n\nI am sick today.\n\nBest regards"}
        invented = {"subject": "Sick", "body": "Hello,\n\nI am sick today and will be back on Friday, says Doctor Oak."}
        self.assertEqual(self.worded(request, good), (("Sick today", good["body"]), 1))
        self.assertEqual(self.worded(request, invented, good), (("Sick today", good["body"]), 2))
        self.assertEqual(self.worded(request, invented, invented), (None, 2))  # then the plain text is used
        self.assertEqual(self.worded(request, good | {"body": good["body"] + "\n[Your Name]"})[0], ("Sick today", good["body"]))
        self.assertEqual(self.worded(request, good, exact=True)[0], ("Sick today", "I am sick today"))


def page(*things: tuple[str, str, int, int], blocks: dict[str, str] | None = None) -> screen.Observation:
    """(kind, name, left, top); a letter is 8 wide, a line 20 high."""
    whole = Rect(0, 0, 1200, 900)
    elements = [screen.Element(1, "document", "Page", whole)]
    texts = []
    for kind, name, left, top in things:
        rect = Rect(left, top, left + 8 * len(name), top + 20)
        texts += [(rect, name)] if kind == "text" else []
        elements += [screen.Element(len(elements) + 1, kind, name, rect, editable=kind == "edit")] if kind != "text" else []
    return screen.Observation(winapi.WindowInfo(1, "Practice", "Chrome_WidgetWin_1", "msedge.exe", 1), whole, whole, elements, "\n".join(t for _, t in texts), texts=texts, blocks=blocks or {})


class Questions(unittest.TestCase):
    def shown(self, o: screen.Observation, roomy: bool = False) -> str:
        from skyagent import aware

        return tasker.view(o, aware.clickable_words(o), roomy=roomy).text()

    def test_code_keeps_its_lines_and_spaces(self) -> None:
        coloured = page(("text", "What does it print?", 50, 100), ("text", "for", 50, 200), ("text", "n", 82, 200), ("text", "in", 98, 200), ("text", "range(3):", 122, 200), ("text", "print(n)", 82, 222),
                        ("radio", "0 1 2", 50, 300), ("radio", "1 2 3", 50, 340))
        self.assertIn("\nfor n in range(3):\n    print(n)\n", self.shown(coloured))
        one = "for n in range(3): print(n)"
        self.assertIn("\nfor n in range(3):\n    print(n)\n", self.shown(page(("text", one, 50, 200), blocks={one: "for n in range(3):\n    print(n)"})))

    def test_answers_that_are_code_can_still_be_clicked(self) -> None:
        o = page(("text", "Which line is right?", 50, 100), ("text", "print(x)", 50, 200), ("text", "echo(x);", 50, 260), ("text", "say(x)", 50, 320))
        for name in ("print(x)", "echo(x);", "say(x)"):
            self.assertRegex(self.shown(o), rf'\[\d+\] text "{tasker.re.escape(name)}"')

    def test_a_long_question_is_shown_whole(self) -> None:
        long = "The table staff has the columns id, name, team and pay. " * 6 + "Show the highest pay."
        self.assertIn("Show the highest pay.", self.shown(page(("text", long, 50, 100))))

    def test_who_finds_the_words(self) -> None:
        answer, name = screen.Element(1, "edit", "Your answer", Rect(0, 0, 9, 9)), screen.Element(1, "edit", "Full name", Rect(0, 0, 9, 9))
        self.assertTrue(tasker.own_words(answer, "answer all questions of this quiz"))
        self.assertTrue(tasker.own_words(answer, "write the SQL query for this question"))
        self.assertFalse(tasker.own_words(name, "answer all questions of this quiz"))
        self.assertFalse(tasker.own_words(answer, "fill in this form with my town"))
        self.assertFalse(tasker.own_words(answer, "open the quiz but don't answer it"))

    def test_one_answer_or_the_whole_quiz(self) -> None:
        task = "answer each question and go to the next one"
        self.assertFalse(tasker.not_asked_for("Submit answer", task))
        for label in ("Submit quiz", "Submit", "Submit all answers"):
            self.assertTrue(tasker.not_asked_for(label, task), label)
        self.assertTrue(tasker.not_asked_for("Submit answer", "read this page to me"))

    def test_the_page_is_read_before_the_user_is_asked(self) -> None:
        now = tasker.View(numbered={1: screen.Element(1, "link", "Tomato toast", Rect(0, 0, 9, 9))})
        self.assertEqual(tasker._on_the_page("What ingredients are needed for Tomato toast?", now), "tomato toast")
        for question in ("Would you like Tomato toast?", "Which one, Tomato toast or Lemon rice?", "What is your phone number?"):
            self.assertEqual(tasker._on_the_page(question, now), "", question)

    def test_a_suggestion_is_clicked_first(self) -> None:
        before = page(("edit", "From", 50, 100), ("text", "Udupi is lovely", 700, 160))
        now = page(("edit", "From", 50, 100), ("text", "Udupi", 50, 130), ("text", "Udupi Beach", 50, 156), ("text", "Udupi is lovely", 700, 160))
        now.elements[1].focused = True
        offered = tasker._suggested("Udupi", before, now)
        self.assertEqual([e.name for e in offered], ["Udupi", "Udupi Beach"])
        self.assertIs(tasker._clearly("Udupi", offered), offered[0])  # Sky clicks it without asking the AI
        self.assertIsNone(tasker._clearly("Udu", offered))  # which one? that is for the AI
        self.assertEqual(tasker._suggested("Mysore", before, now), [])
        self.assertEqual(tasker._suggested("Udupi", now, now), [])  # it was there before
        now.elements[1].name = "Search products"
        self.assertEqual(tasker._suggested("Udupi", before, now), [])

    def test_a_long_text_in_a_box_is_not_shown_as_if_it_were_cut_off(self) -> None:
        """The real Qwen saw the first 80 letters of its own right code, thought the rest was missing, and overwrote it."""
        code = "def count_vowels(text):\n    count = 0\n    for char in text:\n        if char in 'aeiouAEIOU':\n            count += 1\n    return count"
        shown = page(("edit", "Your answer", 50, 100))
        shown.elements[-1].value = code
        self.assertIn("return count", tasker.view(shown, []).text())
        shown.elements[-1].value = code * 20
        self.assertIn("more letters are there", tasker.view(shown, []).text())
        self.assertIn("all 160 letters", agent_module._begins("a" * 160))

    def test_a_list_that_was_left_is_remembered(self) -> None:
        from skyagent import aware

        rows = [("Sea Breeze 899", 100), ("Coast King 520", 200), ("Green Hills 1150", 300)]
        first = page(*(t for name, top in rows for t in (("text", name, 50, top), ("button", "View seats", 400, top))))
        then = page(("button", "Seat L5", 50, 100))
        listed, seats = (tasker.view(o, aware.clickable_words(o)) for o in (first, then))
        self.assertEqual(tasker._gone_list(listed, seats), "The list on an earlier page: Sea Breeze 899; Coast King 520; Green Hills 1150")
        self.assertEqual(tasker._gone_list(listed, listed), "")
        self.assertEqual(tasker._gone_list(seats, listed), "")

    def test_what_was_free_to_choose_is_remembered_too(self) -> None:
        """The real Qwen saw the seats of four buses, but only the first two of each were kept, and it advised a bad one."""
        from skyagent import aware

        seats = page(("text", "City Runner, 09:00", 50, 50), *(("button", f"Seat {n}", 50, top) for n, top in (("L1, window, over the wheel", 100), ("L2, window, front, booked", 130), ("L5, window, middle", 160), ("L6, aisle, middle", 190))))
        then = page(("button", "Search buses", 50, 100))
        self.assertEqual(tasker._gone_list(tasker.view(seats, aware.clickable_words(seats)), tasker.view(then, [])), "Free to choose on an earlier page (City Runner, 09:00): Seat L1, window, over the wheel; Seat L5, window, middle; Seat L6, aisle, middle")
        self.assertEqual(tasker._gone_list(tasker.view(seats, []), tasker.view(seats, [])), "")

    def test_the_best_of_what_is_free(self) -> None:
        """One narrow question for each screen; what the AI chose is never missing in the answer."""
        agent = agent_module.Agent(Settings(), mock.Mock())
        options = ["City Runner, 09:00", "Seat L1, window, over the wheel", "Seat L5, window, middle"]
        mind = mock.Mock()
        mind.decide.side_effect = [{"weighed": "", "number": 2, "why": "it is steady."}, {"weighed": "", "number": 2, "why": "Seat L2 is steady"}, {"weighed": "", "number": 9, "why": ""}, GroqError("slow")]
        best = agent._best_of(mind, "suggest the best seats", options, Control())
        self.assertEqual(best, "Best one at City Runner, 09:00: Seat L5, window, middle (it is steady)")
        self.assertEqual(agent._best_of(mind, "x", options, Control()), "Best one at City Runner, 09:00: Seat L5, window, middle")  # a reason about another seat
        self.assertEqual([agent._best_of(mind, "x", options, Control()) for _ in (1, 2)], ["", ""])  # a number that is not there; no answer
        self.assertEqual(tasker._with_advice("Four buses.", {"a": best, "b": ""}), "Four buses.\n" + best)
        self.assertEqual(tasker._with_advice("Take Seat L5.", {"a": best}), "Take Seat L5.")

    def test_only_things_that_can_be_compared(self) -> None:
        links = page(*(("link", f"Read more about {n}", 50, top) for n, top in (("tea", 100), ("milk", 130), ("rice", 160), ("bread", 190))))
        self.assertEqual(tasker.view(links, []).alike, [])

    def test_the_number_of_a_question(self) -> None:
        self.assertEqual(tasker._question_number(page(("text", "Question 3 of 5", 50, 100))), (3, 5))
        self.assertIsNone(tasker._question_number(page(("text", "Page 3 of 5", 50, 100))))

    def test_the_button_that_hands_in_a_quiz(self) -> None:
        """The real Qwen pressed "Finish quiz", and nobody had asked for that."""
        questions = "read each question, answer it and go to the next one until all 5 questions are done"
        for label in ("Finish quiz", "End test", "Hand in", "Turn in", "Complete the assessment", "Finish attempt"):
            button = screen.Element(1, "button", label, Rect(0, 0, 90, 20))
            self.assertTrue(tasker._commits(button), label)
            self.assertTrue(tasker.not_asked_for(label, questions), label)
        self.assertFalse(tasker.not_asked_for("Finish quiz", "answer all questions and submit the quiz"))  # and then the Allow comes
        for label in ("Finish", "Next question", "Start quiz", "End date", "Paper size", "Complete list"):
            self.assertFalse(tasker._commits(screen.Element(1, "button", label, Rect(0, 0, 90, 20))), label)

    def test_an_answer_that_was_cut_off(self) -> None:
        self.assertTrue(tasker._cut_off("The message says: 'Dear reader, "))
        self.assertFalse(tasker._cut_off("The book is due on 4 January."))


class Trips(unittest.TestCase):
    def test_a_whole_trip(self) -> None:
        for text, whole in (
            ("book a bus from Udupi to Bangalore on Friday, list everything and suggest me the best seats", True),
            ("I need a sleeper bus from Udupi to Bangalore tomorrow", True),
            ("book a bus to Bangalore", False),
            ("tell me about the train from Udupi to Bangalore", False),
        ):
            self.assertEqual(travel.whole_trip(text), whole, text)

    def test_a_bus_page_that_is_open_is_used(self) -> None:
        self.assertTrue(travel.about_trip(page(("text", "Bus tickets", 50, 20), ("edit", "From", 50, 100), ("edit", "To", 300, 100)), "book a bus from Udupi to Bangalore"))
        self.assertFalse(travel.about_trip(page(("text", "My letter to you", 50, 20), ("edit", "Text", 50, 100)), "book a bus from Udupi to Bangalore"))

    def test_code_questions_are_jobs(self) -> None:
        self.assertTrue(jobs.is_job("solve this SQL question"))
        self.assertFalse(jobs.is_job("how do I solve this SQL question"))


if __name__ == "__main__":
    unittest.main()
