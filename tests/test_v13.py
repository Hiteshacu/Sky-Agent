"""Regression cases from the 20:18 recording, with simulated apps only."""
import unittest
from unittest import mock

from skyagent import instant, letters, offline, safety, screen, sense, ui
from skyagent.inputs import Control
from skyagent.winapi import Rect
from tests.test_offline import observation
from tests.test_v9 import Played, element
from tests.test_v10 import MailBase


class Speech(unittest.TestCase):
    def test_recipient_variants(self):
        for line in ("the two section", "the 2 section", "the tool section", "the To field"):
            for request in ("I want you to write uh to", "write it to", "please write"):
                text = f"Okay in {line}, {request} Cedar ACU."
                parsed = instant.parse(sense.read([text], sense.World()).text)
                self.assertEqual(parsed, [instant.Command("type_in", {"field": "To", "text": "Cedar ACU"})])

    def test_spoken_addresses(self):
        for speech in ("Cedar ACU at example dot com", "C, e, d, a, r, a, c, u, and example.com",
                       "cedar acu at example.com c-e-d-a-r-a-c-u at example.com",
                       "cedar acu c e d a r a c u at example. com"):
            self.assertEqual(letters.dictated_address(speech), "cedaracu@example.com")
        self.assertEqual(letters.dictated_address("cedar at example.com other at example.com"), "")
        self.assertEqual(letters.dictated_address("cedar@"), "")

    def test_exact_address_keeps_significant_punctuation(self):
        for email in ("a-b-c@example.com", "j.r.s@example.org", "j+test@in.example.org"):
            self.assertEqual(letters.dictated_address(email), email)

    def test_recorded_dictation_disagreement(self):
        heard = ["Could just type this is this is an agent for a autonomous work",
                 "Just type this is an agent for autonomous work."]
        read = sense.read(heard, sense.World(focus="text"))
        self.assertEqual(instant.parse(read.text)[0].args["text"], "this is an agent for autonomous work")

    def test_combined_tab_followup(self):
        for phrase in ("Open older tabs in the same browser. Call as mcq.", "Open older tabs in the same browser called as MCQ"):
            args = instant.parse(phrase)[0].args
            self.assertEqual(args["name"].lower(), "mcq")
            self.assertTrue(args["current_only"])

    def test_named_input_pauses(self):
        app = mock.Mock(busy=False, pending=None, open_jobs=0)
        app.settings.wake_word = app.ears.judges = False
        app.agent.heard.side_effect = lambda readings: sense.Reading(readings[0], 1)
        app._special.return_value = ""
        for words in ("In the terminal, I want you to write.", "Open older tabs in the same browser",
                      "in the two section write Cedar"):
            app.ears.readings.return_value = [words]
            self.assertGreater(ui.App._early(app, mock.Mock(), 0.6), 1.0)
        app._take_in.assert_not_called()

    def test_stutter_requires_agreement(self):
        heard = ["Type this is this is a test", "Type this is a test"]
        self.assertEqual(sense.read(heard, sense.World(focus="text")).text.lower(), "type this is a test")
        self.assertIn("this is this is", sense.read(heard[:1], sense.World(focus="text")).text.lower())

    def test_unexpected_table_does_not_hide_the_next_field(self):
        r = Rect(10, 10, 100, 50)
        props = dict.fromkeys(screen._PROPERTIES, False)
        props.update({screen._TYPE: 50004, screen._NAME: "Subject"})
        rows, _, _ = screen._build([(r, {screen._TYPE: 50036}), (r, props)], r)
        self.assertEqual([(e.id, e.name) for e in rows], [(1, "Subject")])

    def test_quiz_requests_keep_the_whole_instruction(self):
        for words in ("Read the question and give me a tick the correct answer.",
                      "You can see the question in the browser right. I want you to read the question and click on the correct answer."):
            plan = offline.understand(words, spoken=True)
            self.assertEqual(plan.kind, "tasks")
            self.assertEqual([s.instruction for s in plan.steps], [words])
        self.assertEqual(offline.understand("And just go next and go on doing that.").kind, "reply")
        self.assertFalse(offline.direct_reply("click Next"))
        self.assertFalse(offline.direct_reply("type read the question and click on the correct answer"))


class Compose(MailBase):
    def test_contact_lookup_then_spelling(self):
        result = self.do("Okay in the two section I want you to write uh to Test ACU",
                         "t e s t a c u at example dot com")
        self.assertTrue(result.success, result)
        self.assertEqual(len(self.asked), 1)  # for the address; the address itself is not asked about again
        self.assertEqual(self.mail.people[-1], "testacu@example.com")
        self.assertNotIn("enter", self.mail.events)
        self.assertFalse(self.mail.closed)

    def test_repeated_address_becomes_one_recipient(self):
        self.assertTrue(self.do("In the tool section write it to Cedar ACU at example.com c-e-d-a-r-a-c-u at example.com").success)
        self.assertEqual(self.mail.people[1:], ["cedaracu@example.com"])
        self.assertEqual(self.asked, [])

    def test_conflicting_address_is_not_added(self):
        result = self.do("In the To field write it to bob at example.com rob at example.com", "cancel")
        self.assertFalse(result.success)
        self.assertEqual(self.mail.events, [])

    def test_a_spoken_address_goes_in_without_a_question(self):
        result = self.do("In the two section write A B C at example.com")
        self.assertTrue(result.success, result)
        self.assertEqual(self.mail.people[-1], "abc@example.com")
        self.assertIn("abc@example.com", result.summary)  # it is told, and sending asks
        self.assertEqual(self.asked, [])
        self.assertNotIn("ctrl+enter", self.mail.events)

    def test_command_replaces_address_prompt(self):
        result = self.do("In the two section write Unknown Person", "go to the subject")
        self.assertTrue(result.success, result)
        self.assertEqual(self.mail.focus, "Subject")
        self.assertEqual(result.replacement, "go to the subject")
        self.assertEqual(len(self.mail.people), 1)

    def test_target_changed_after_query(self):
        with mock.patch.object(self.agent, "_who", side_effect=lambda *_: setattr(self.mail, "focus", "Subject")):
            result = self.do("In the To field write maple")
        self.assertFalse(result.success)
        self.assertNotIn("backspace", self.mail.events)


class Navigation(Played):
    def test_tab_named_after_a_pause(self):
        self.page.extra = [element(25, "tab", "MCQ Exam Test"), element(26, "tab", "Inbox", selected=True)]
        with mock.patch.object(self.agent, "_to_tab", return_value="changed") as goto:
            result = self.do("Now open older tabs in the same browser", "A call is M. C. Q.")
            self.assertTrue(result.success, result)
            self.assertEqual(goto.call_args.args[1].name, "MCQ Exam Test")
            self.assertEqual(len(self.asked), 1)

    def test_missing_current_tab_never_launches_an_app(self):
        self.page.extra = [element(25, "tab", "Mail")]
        with mock.patch.object(self.agent, "_do_open_app") as launch:
            self.assertFalse(self.do("Open older tabs in the same browser called as MCQ").success)
            launch.assert_not_called()

    def test_missing_tab_title_is_a_question(self):
        self.assertEqual(instant.parse("Open the old tab called MCQ")[0].args, {"name": "MCQ", "current_only": True})

    def test_conversation_does_not_launch_apps(self):
        for text, reply in [("Hey hi, can you hear me?", "Yes, I can hear you."),
                            ("So now, I want to give you a task.", "What would you like me to do?")]:
            self.assertEqual(self.do(self.agent.heard([text]).text).summary, reply)
        self.assertEqual(self.page.events, [])
        self.assertEqual(self.asked, [])

    def test_screen_check_is_not_a_window_switch(self):
        words = "In the second part down you can see python overlay alert.py right?"
        self.page.extra = [element(99, "text", "PS> python overlay_alert.py")]
        with mock.patch.object(self.agent.mind, "learned", return_value='switch to "overlay_alert.py"'):
            result = self.do(self.agent.heard([words]).text)
        self.assertTrue(result.summary.startswith("Yes"), result)
        self.assertEqual(self.page.events, [])
        self.assertEqual(self.asked, [])


class Terminal(Played):
    def setUp(self):
        super().setUp()
        self.menu = element(1, "menuitem", "Terminal")
        self.editor = element(2, "edit", "Editor", editable=True)
        self.box = element(3, "edit", "Terminal input", class_name="xterm-helper-textarea",
                           rect=Rect(560, 690, 640, 722), editable=True)
        self.obs = observation("code.exe", [self.menu, self.editor, self.box])
        self.editor.focused = True

        def click(x, y, *_):
            self.assertEqual((x, y), self.box.center)
            self.editor.focused = False
            self.box.focused = True

        def type_words(text, *_, **kw):
            self.assertFalse(kw["left"]())
            self.assertTrue(self.box.focused)
            self.obs.focused_text = text

        for key, callback in (("skyagent.screen.observe", lambda *_a, **_kw: self.obs),
                              ("skyagent.inputs.click", click), ("skyagent.inputs.type_text", type_words)):
            patch = mock.patch(key, side_effect=callback)
            patch.start()
            self.addCleanup(patch.stop)

    def test_menu_is_never_used_for_typing(self):
        for words in ("In the terminal, just type hi.", "In the terminal, I want you to write. hi."):
            self.obs.focused_text = ""
            with mock.patch.object(self.agent.mind, "learned", return_value='click "Terminal"'):
                result = self.do(self.agent.heard([words]).text)
            self.assertTrue(result.success, result)
            self.assertEqual(self.obs.focused_text, "hi")
            self.assertEqual(self.page.events, [])
            self.assertEqual(self.asked, [])

    def test_trailing_payload(self):
        self.assertTrue(self.do("In the terminal I want you to write", "hi").success)
        self.assertEqual(self.obs.focused_text, "hi")

    def test_editor_only_never_receives_terminal_text(self):
        self.obs.elements.remove(self.box)
        self.assertFalse(self.do("In the terminal type hi").success)
        self.assertIsNone(self.obs.focused_text)

    def test_terminal_enter_requires_allow(self):
        self.editor.focused, self.box.focused = False, True
        self.assertEqual(safety.for_enter(self.box, self.obs).level, safety.Level.ALLOW)
        self.assertEqual(safety.for_typing(self.box, "hi\n", self.obs).level, safety.Level.ALLOW)
        self.assertEqual(safety.for_typing(self.box, "format c:", self.obs).level, safety.Level.REFUSE)

    def test_unverified_terminal_result_is_never_retried(self):
        with mock.patch("skyagent.inputs.type_text") as writer:
            result = self.agent.run("in the terminal just type hi", Control())
            self.assertFalse(result.success)
            writer.assert_called_once()
        self.assertEqual(self.page.events, [])
