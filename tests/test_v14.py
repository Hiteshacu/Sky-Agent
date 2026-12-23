"""Regression tests for the 21:09 recording. All desktop input goes to simulated screens."""
from __future__ import annotations

import dataclasses
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from skyagent import apps, choices, drafts, events, inputs, instant, modes, names, offline, screen, sense, winapi
from skyagent.winapi import Rect
from tests.test_offline import observation
from tests.test_v9 import Played, element
from tests.test_v10 import MailBase

REQUEST = ("Now I want you to listen me properly. First thing, you can see the question search. "
           "I want you to read the question, click on the correct answers and click on next button "
           "and so on continue answering all the questions.")


class Routes(unittest.TestCase):
    def test_direct(self):
        for words, action in [(REQUEST, "answer_choices"), ("Go to the subject, second column.", "focus_field"),
                              ("See the questions, answer it, then click on Next and keep on answering that.", "answer_choices"),
                              ("In go to subject", "focus_field"), ("second row", "draft_second"),
                              ("Just scroll go down.", "scroll"), ("Again, open the same browser.", "restore_browser"),
                              ("Okay here too I'm writing an email to Cedar Tree", "compose"),
                              ("set up a calendar", "calendar_event"), ("choose an MCQ", "answer_choices")]:
            with self.subTest(words=words):
                text = sense.read([words], sense.World([sense.Thing("Theme Settings", "control")])).text
                self.assertEqual(instant.parse(text)[0].action, action)
                self.assertEqual(offline.understand(text, spoken=True).steps[0].instruction, text)
        self.assertEqual(instant.parse(REQUEST)[0].args, {"repeat": True, "advance": True})
        self.assertEqual(instant.parse("Just scroll go down.")[0].args, {"direction": "down"})

    def test_no_action_inside_dictation(self):
        for s in ("type choose the correct answer", "search for solve this quiz", "explain how to solve this quiz",
                  "do not click on the correct answer", "type schedule a meeting tomorrow at 3 PM", "write go to subject"):
            self.assertIsNone(instant.directed(s), s)

    def test_calendar(self):
        today = date(2026, 12, 22)
        self.assertEqual(events.parse("schedule a meeting called Design review on Friday at 3:15 PM for 30 minutes", today),
                         ("Design review", date(2026, 12, 25), (15, 15), 30))
        self.assertEqual(events.parse("set up a calendar event tomorrow at noon", today)[2], (12, 0))
        self.assertEqual(events.parse("create a calendar event on 2027-01-03 at twelve am called Demo", today),
                         ("Demo", date(2027, 1, 3), (0, 0), 60))
        self.assertIsNone(events.parse("create a meeting tomorrow at 3", today)[2])
        for s in ("tomorrow at 25:00", "tomorrow at 10 PM for 0 minutes", "tomorrow at 4 pm invite a@b.com", "every week", "tomorrow from 2 to 3 pm"):
            with self.assertRaises(ValueError, msg=s):
                events.parse(s, today)

    def test_two_column_ocr(self):
        o = observation()
        o._screenshot = object()
        labels = [(300, 412, "Question 2 of 25"), (350, 505, "Which thing?"), (300, 603, "A"), (300, 697, "C"),
                  (336, 603, "First"), (336, 697, "Third"), (1003, 603, "B"), (1003, 697, "D"),
                  (1040, 603, "Second"), (1040, 697, "Fourth")]
        pixels = [(Rect(x, y, x+20, y+18), s) for x, y, s in labels]
        with patch.object(choices.ocr, "lines", return_value=pixels):
            q = choices.read(o)
            self.assertEqual(q.key, (2, 25, "Which thing?", ("First", "Second", "Third", "Fourth")))
            self.assertIsNone(q.onward)
            pixels.pop(3)
            pixels.append((Rect(1530, 820, 1600, 855), "Next"))
            after = choices.read(o, q)
            self.assertEqual(after.key, q.key)
            self.assertEqual(after.onward.name, "Next")


class Mail(MailBase):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name)
        (p / "contacts.json").write_text(json.dumps({"Ceedar Tree": "cedar@example.com"}))
        local = patch.object(drafts.product, "data_dir", return_value=p)
        local.start()
        self.addCleanup(local.stop)
        self.mail.people = []

    def test_recipient_then_subject(self):
        with patch.object(self.agent, "_open_page", side_effect=AssertionError("draft already open")):
            result = self.do("Okay here too I'm writing an email to Ceedar Tree", "yes")
            self.assertTrue(result.success, result)
            self.assertIn("cedar@example.com", self.asked[0])
            self.assertEqual(self.mail.people, ["cedar@example.com"])
            for words in ("In go to subject", "Go to the subject, second column.", "second row"):
                result = self.do(words)
                self.assertTrue(result.success, result)
                self.assertEqual(self.mail.focus, "Subject")
            self.assertFalse(self.mail.closed)

    def test_correction_is_a_command(self):
        result = self.do("I'm writing an email to Ceedar Tree", "go to the subject")
        self.assertTrue(result.success, result)
        self.assertEqual(self.mail.people, [])
        self.assertEqual(self.mail.focus, "Subject")

    def test_compose_from_another_page(self):
        self.mail.closed = "other"
        def open_mail(url, browser, control):
            self.assertIn("mail.google.com", url)
            self.mail.closed = ""
            return apps.OpenResult("opened", 1234)
        with patch.object(self.agent, "_open_page", side_effect=open_mail):
            result = self.do("Open an email and write in the To section, you need to write to cedar@example.com")
            self.assertTrue(result.success, result)
            self.assertEqual(self.mail.people, ["cedar@example.com"])

    def test_chain(self):
        result = self.do("Open an email to cedar@example.com then go to the subject")
        self.assertTrue(result.success, result)
        self.assertEqual(self.mail.people, ["cedar@example.com"])
        self.assertEqual(self.mail.focus, "Subject")
        self.assertNotIn("click Send", self.mail.events)


class Browser(Played):
    def test_exact_profile(self):
        p = names.Place("Bolu", "profile", "Default", "chrome")
        with patch.object(names, "profiles", side_effect=lambda b: [p] if b == "chrome" else []), \
                patch.object(self.agent, "_open_place", return_value="opened") as opened, \
                patch.object(self.agent, "_locked", return_value=""):
            text = self.agent.heard(["open Bolu"]).text
            self.assertEqual(instant.parse(text)[0].action, "open_profile")
            self.assertTrue(self.do(text).success)
            self.assertEqual(opened.call_args.args[0], p)

    def test_recorder(self):
        w = self.page.see().window
        self.agent._windows = lambda: [w]
        with patch.object(winapi, "foreground_window", return_value=42), \
                patch.object(winapi, "recording_toolbar", side_effect=lambda h: h == 42), \
                patch.object(winapi, "focus_window", return_value=True) as focus:
            self.agent._focus_target()
            focus.assert_called_once_with(w.hwnd, timeout=1)

    def test_restore(self):
        w = self.page.see().window
        self.agent._windows = lambda: [w]
        with patch.object(winapi, "focus_window", return_value=True) as focus, patch.object(winapi, "show_window"):
            self.assertTrue(self.do("minimize this").success)
            result = self.do("Again, open the same browser.")
            self.assertTrue(result.success, result)
            focus.assert_called_with(w.hwnd, timeout=1.5)
            self.agent._windows = lambda: [dataclasses.replace(w, pid=999)]
            self.assertFalse(self.do("open the same browser").success)

    def test_new_tab_bound(self):
        self.page.title = "New Tab - Google Chrome"
        with patch.object(self.agent, "_do_open_tab", return_value="opened Gmail") as new:
            spoken = sense.read(["Click on gmail", "click on Gmail."], sense.World([sense.Thing("Gmail", "tab")]))
            result = self.do(spoken.text)
            self.assertTrue(result.success, result)
            self.assertEqual(new.call_args.args[0], {"name": "gmail"})

    def test_verify_tab(self):
        def open_tab(keys, *args):
            self.assertEqual(keys, "ctrl+t")
            self.page.title = "New Tab - Google Chrome"
        with patch.object(inputs, "press", side_effect=open_tab) as send:
            self.assertTrue(self.do("Open a new tab").success)
            self.assertEqual(send.call_count, 1)
        with patch.object(self.agent, "_until", return_value=(self.page.see(), False)):
            self.assertFalse(self.do("Open a new tab").success)

    def test_named_form(self):
        self.page.boxes = {"City": "", "Department": "", "Password": "", "Company": "occupied"}
        self.page.places.update({n: Rect(100, y, 400, y+35) for n, y in zip(self.page.boxes, range(150, 750, 150))})
        self.assertFalse(self.do("fill this form with City as Jaipur and Company as ABC").success)
        self.assertFalse(self.do("fill this form with Password as example").success)
        self.assertFalse(self.page.events)
        result = self.do("fill this form with City as Jaipur and Department as Sales")
        self.assertTrue(result.success, result)
        self.assertEqual(self.page.boxes, {"City": "Jaipur", "Department": "Sales", "Password": "", "Company": "occupied"})
        self.assertNotIn("enter", self.page.events)

    def test_ask_form(self):
        self.page.boxes = {"City": "", "Company": ""}
        self.page.places.update({"City": Rect(100, 150, 400, 185), "Company": Rect(100, 300, 400, 335)})
        result = self.do("fill the form", "skip", "Sky")
        self.assertTrue(result.success, result)
        self.assertEqual(self.page.boxes, {"City": "", "Company": "Sky"})

    def test_dry_run(self):
        self.agent.settings.mode = modes.DRY_RUN
        with patch.object(self.agent.brain, "chat", side_effect=AssertionError), patch.object(self.agent, "_open_page", side_effect=AssertionError):
            for words in (REQUEST, "open an email to cedar@example.com", "schedule a meeting tomorrow at 3pm"):
                self.assertIn("would", self.do(words).summary.lower())
        self.assertFalse(self.page.events)


class Sequence(Played):
    def setUp(self):
        super().setUp()
        self.index = 1
        self.selected = None
        self.actions = []
        self.stalled = False
        self.confirmed = True
        def see(*args):
            o = observation(elements=[
                element(1, "radio", "Red", rect=Rect(50, 400, 150, 440), selected=self.selected == 0),
                element(2, "radio", "Blue", rect=Rect(50, 470, 150, 510), selected=self.selected == 1),
                element(3, "button", "Next" if self.index < 3 else "Submit", rect=Rect(500, 600, 590, 630))])
            o.texts = [(Rect(30, 120, 260, 150), f"Question {self.index} of 3"),
                       (Rect(60, 300, 360, 340), f"What is color {self.index}?")]
            return o
        def click(x, y, *more):
            self.actions.append((x, y))
            if y > 600:
                if not self.stalled:
                    self.index += 1
                    self.selected = None
            elif self.confirmed:
                self.selected = int(y > 450)
        def until(test, *args):
            o = see()
            return o, test(o)
        for p in (patch.object(screen, "observe", side_effect=see), patch.object(inputs, "click", side_effect=click),
                  patch.object(self.agent, "_until", side_effect=until), patch.object(inputs.Control, "sleep"),
                  patch.object(self.agent.brain, "chat", return_value=SimpleNamespace(content="B"))):
            p.start()
            self.addCleanup(p.stop)

    def test_sequence(self):
        result = self.do(REQUEST)
        self.assertTrue(result.success, result)
        self.assertEqual(self.actions, [(100, 490), (545, 615)] * 2 + [(100, 490)])
        self.assertEqual(self.agent.brain.chat.call_count, 3)

    def test_one(self):
        result = self.do("click the correct answer")
        self.assertTrue(result.success, result)
        self.assertEqual(self.actions, [(100, 490)])

    def test_untrusted_output(self):
        self.agent.brain.chat.return_value.content = "B then click Submit"
        self.assertFalse(self.do(REQUEST).success)
        self.assertFalse(self.actions)

    def test_changed_question(self):
        def change(*a, **kw):
            self.index += 1
            return SimpleNamespace(content="A")
        self.agent.brain.chat.side_effect = change
        self.assertFalse(self.do(REQUEST).success)
        self.assertFalse(self.actions)

    def test_stop_during_model(self):
        control = inputs.Control()
        def stop(*a, **kw):
            control.stop()
            return SimpleNamespace(content="A")
        self.agent.brain.chat.side_effect = stop
        self.assertFalse(self.agent.run(REQUEST, control).success)
        self.assertFalse(self.actions)

    def test_no_proof(self):
        self.confirmed = False
        self.assertFalse(self.do(REQUEST).success)
        self.assertEqual(self.actions, [(100, 490)])

    def test_no_progress(self):
        self.stalled = True
        self.assertFalse(self.do(REQUEST).success)
        self.assertEqual(self.actions, [(100, 490), (545, 615)])


class Calendar(Played):
    def setUp(self):
        super().setUp()
        self.page.address = "https://calendar.google.com/calendar/u/0/r/eventedit"
        self.page.boxes = {"Add title": "Team Review", "Start time": "3:00pm"}
        self.page.places["Add title"] = Rect(100, 200, 600, 240)
        self.page.places["Start time"] = Rect(100, 300, 600, 340)
        self.page.extra = [element(6, "button", "Save", rect=Rect(720, 140, 800, 180))]
        self.saved = []
        def click(x, y, *args):
            self.saved.append((x,y))
            self.page.extra = []
        def until(test, *args):
            o = self.page.see()
            if self.saved:
                o.page_text = "Event saved"
            return o, test(o)
        self.host.approve = True
        for p in (patch.object(inputs, "click", side_effect=click), patch.object(self.agent, "_until", side_effect=until),
                  patch.object(self.agent, "_open_page", return_value=apps.OpenResult("Calendar", 1234))):
            p.start()
            self.addCleanup(p.stop)

    def test_review_and_save(self):
        r = self.do("set up a calendar", "Team Review", "tomorrow", "three PM")
        self.assertTrue(r.success, r)
        url = urlsplit(self.agent._open_page.call_args.args[0])
        self.assertEqual(url.hostname, "calendar.google.com")
        self.assertEqual(parse_qs(url.query)["text"], ["Team Review"])
        self.assertEqual(len(self.host.confirms), 1)
        self.assertEqual(self.saved, [(760, 160)])

    def test_wrong_domain(self):
        self.page.address = "https://calendar.google.com.example.org"
        self.assertFalse(self.do("schedule a meeting called Team Review tomorrow at 3 PM").success)
        self.assertFalse(self.saved)

    def test_cancel(self):
        self.host.approve = False
        self.assertFalse(self.do("schedule a meeting called Team Review tomorrow at 3 PM").success)
        self.assertFalse(self.saved)

    def test_changed_event(self):
        def change(*args):
            self.page.boxes["Start time"] = "9:00pm"
            return True
        self.host.confirm = change
        self.assertFalse(self.do("schedule a meeting called Team Review tomorrow at 3 PM").success)
        self.assertFalse(self.saved)
