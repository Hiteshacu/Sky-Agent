"""0.7.0: messages and emails without the AI, stepping aside for the user, the new look, the account."""

from __future__ import annotations

import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from typing import Any
from unittest import mock

from skyagent import (
    account,
    config,
    inputs,
    instant,
    letters,
    look,
    names,
    product,
    screen,
    skills,
)
from skyagent.config import Settings
from skyagent.groq import LimitReached
from skyagent.inputs import Control, Interrupted, Stopped
from skyagent.winapi import Rect, WindowInfo


def setUpModule() -> None:
    """These tests also cover the online services, which are switched off in the product for now."""
    switch = mock.patch.object(product, "ONLINE_AI", True)
    switch.start()
    unittest.addModuleCleanup(switch.stop)

def element(id: int, kind: str, name: str, rect: Rect, **extra: Any) -> screen.Element:
    return screen.Element(id, kind, name, rect, **extra)


class LetterTests(unittest.TestCase):
    def test_messages(self) -> None:
        for said, person, text, app in (
            ("open WhatsApp, later find Hitesh U in the WhatsApp and type hello how are you", "Hitesh U", "hello how are you", "whatsapp"),
            ("go to my whatsapp, later find Hitesh you and send him I will call you later", "Hitesh U", "I will call you later", "whatsapp"),
            ("In WhatsApp, send Hitesh the message: see you at 5", "Hitesh", "see you at 5", "whatsapp"),
            ("send a WhatsApp message to Ravi saying hi", "Ravi", "hi", "whatsapp"),
            ("tell Kiran in telegram that the project is done", "Kiran", "the project is done", "telegram"),
            ("open Hitesh's chat and type hi", "Hitesh", "hi", "whatsapp"),
        ):
            with self.subTest(said):
                note = letters.message(said)
                assert note is not None
                self.assertEqual((note.person, note.text, note.app, note.ask_text), (person, text, app, False))

    def test_a_message_without_words_asks_for_them(self) -> None:
        note = letters.message("find Hitesh you in the WhatsApp and type some message")
        assert note is not None
        self.assertEqual((note.person, note.text, note.ask_text), ("Hitesh U", "", True))

    def test_other_requests_are_not_messages(self) -> None:
        for said in (
            "click search then send", "open Calculator and type 5", "open notepad and write hello", "find the search box and type hello",
            "search for laptops and write a summary", "find the cheapest flight to Delhi", "send the file to Ravi", "tell me that story",
        ):  # fmt: skip
            with self.subTest(said):
                self.assertIsNone(letters.message(said))

    def test_emails(self) -> None:
        mail = letters.email("send an email to rahul dot k at gmail dot com saying I will come tomorrow")
        self.assertEqual(mail, letters.Email("rahul.k@gmail.com", "", "I will come tomorrow", True, "", True))
        mail = letters.email("compose a mail in outlook to Anil with subject Fees and body I paid the fees today")
        self.assertEqual(mail, letters.Email("Anil", "Fees", "I paid the fees today", True, "outlook"))
        self.assertEqual(letters.email("open gmail and write an email"), letters.Email(app="gmail"))
        for said in ("open email", "email me the file", "open gmail and search for invoices", "write a mail to Asha saying hello and then open youtube"):
            self.assertIsNone(letters.email(said), said)

    def test_instant_knows_them(self) -> None:
        self.assertEqual([c.action for c in instant.parse("send it") or []], ["send"])
        self.assertEqual([c.action for c in instant.parse("click search then send") or []], ["click_name", "send"])
        self.assertEqual(instant.certain("message Ravi that I am late", lambda _: True), "")  # never before the sentence is over


class ChatTests(unittest.TestCase):
    """Reading a chat app's window."""

    def window(self, header: str = "Hitesh U", box: str = "Type a message", names_: tuple[str, ...] = ("Hitesh U", "Hitesh Acharya", "Amma")) -> screen.Observation:
        area = Rect(0, 0, 1000, 800)
        elements = [
            element(1, "document", "WhatsApp", rect=area), element(2, "edit", "Search or start a new chat", rect=Rect(20, 60, 300, 90), editable=True),
            element(3, "edit", box, rect=Rect(420, 740, 900, 780), editable=True),
        ]  # fmt: skip
        elements += [element(4 + i, "listitem", f"{n} 1:20 PM see you", rect=Rect(10, 120 + 70 * i, 380, 185 + 70 * i)) for i, n in enumerate(names_)]
        info = WindowInfo(1, "WhatsApp", "Chrome", "chrome.exe", 1)
        return screen.Observation(info, area, area, elements, "", texts=[(Rect(450, 10, 600, 40), header)])

    def test_the_right_chat(self) -> None:
        rows = skills.chats(self.window())
        self.assertEqual([title for _, title in rows], ["Hitesh U", "Hitesh Acharya", "Amma"])
        self.assertEqual(skills.choose("Hitesh you", rows)[1], "Hitesh U")  # type: ignore[index]
        self.assertEqual(skills.choose("hittish u", rows)[1], "Hitesh U")  # type: ignore[index]
        self.assertIsNone(skills.choose("Raj", rows))

    def test_two_that_fit_are_asked_about(self) -> None:
        rows = skills.chats(self.window(names_=("Ravi Kumar", "Ravi Shetty")))
        self.assertCountEqual([title for _, title in skills.choose("Ravi", rows) or ()], ["Ravi Kumar", "Ravi Shetty"])  # type: ignore[misc]

    def test_the_open_chat_is_recognised(self) -> None:
        self.assertTrue(skills.open_chat(self.window(), "Hitesh U"))
        self.assertFalse(skills.open_chat(self.window(header="Amma"), "Hitesh U"))
        self.assertTrue(skills.open_chat(self.window(header="", box="Type a message to Hitesh U"), "Hitesh U"))

    def test_boxes(self) -> None:
        now = self.window()
        self.assertEqual(skills.composer(now).id, 3)  # type: ignore[union-attr]
        self.assertEqual(skills.search_box(now).id, 2)  # type: ignore[union-attr]

    def test_initials_are_heard_as_words(self) -> None:
        self.assertEqual(names.initials("Hitesh you"), "Hitesh U")
        self.assertEqual(names.initials("Ravi"), "Ravi")
        self.assertGreater(names.person_likeness("Hitesh you", "Hitesh U 1:20 PM hi"), 0.95)
        self.assertLess(names.person_likeness("Hitesh you", "Hitesh Acharya"), 0.5)


class TakeOverTests(unittest.TestCase):
    def test_waits_for_the_user_and_goes_on(self) -> None:
        control, back = Control(), []
        control.on_resume = lambda: back.append(True)
        control.pause(by_user=True)
        self.assertTrue(control.paused and control.by_user)
        threading.Timer(0.15, control.resume).start()
        began = time.monotonic()
        control.checkpoint()
        self.assertGreater(time.monotonic() - began, 0.1)
        self.assertEqual((back, control.takeovers, control.by_user), ([True], 1, False))

    def test_a_click_is_never_cut_in_two(self) -> None:
        control = Control()
        with self.assertRaises(Interrupted), control.whole():
            control.pause(by_user=True)
            threading.Timer(0.05, control.resume).start()
            control.checkpoint()
        control.checkpoint()  # outside it simply goes on

    def test_stop_wins_over_pause(self) -> None:
        control = Control()
        control.pause(by_user=True)
        control.stop()
        with self.assertRaises(Stopped):
            control.checkpoint()

    def test_own_input_is_marked(self) -> None:
        self.assertEqual(inputs._mouse(1).mi.dwExtraInfo, inputs.SKY_SIGNATURE)
        self.assertEqual(inputs._key(65, 0, 0).ki.dwExtraInfo, inputs.SKY_SIGNATURE)


class LookTests(unittest.TestCase):
    def test_pictures_have_the_size_that_was_asked_for(self) -> None:
        for size in (16, 32, 256):
            self.assertEqual(look.symbol(size).size, (size, size))
        self.assertEqual(look.symbol(64).mode, "RGBA")
        self.assertEqual(look.symbol(64).getpixel((0, 0))[3], 0)  # type: ignore[index]
        self.assertNotEqual(look.symbol(64).tobytes(), look.symbol(64, grey=True).tobytes())

    def test_limit_is_explained(self) -> None:
        self.assertIn("in about 20 min", str(LimitReached(1200)))
        self.assertIn("in 40 seconds", str(LimitReached(40)))


class AccountTests(unittest.TestCase):
    def test_code_for_this_pc(self) -> None:
        code = account.this_pc()
        self.assertEqual(code, account.this_pc())
        self.assertRegex(code, r"^[0-9a-f]{32}$")

    def test_describe(self) -> None:
        self.assertEqual(account.describe({"plan": "trial", "days_left": 1, "renews": False, "left_today": 0.5}), "Trial: 1 day left. AI allowance left today: 50%.")
        self.assertIn("then it renews", account.describe({"plan": "pro", "days_left": 30, "renews": True, "left_today": 1}))
        self.assertIn("ended", account.describe({"plan": "pro", "days_left": 0, "renews": False, "left_today": 0}))

    def ask(self, answer: Any) -> Any:
        opened = mock.patch("urllib.request.urlopen", **({"side_effect": answer} if isinstance(answer, Exception) else {"return_value": mock.MagicMock()}))
        found = opened.start()
        self.addCleanup(opened.stop)
        if not isinstance(answer, Exception):
            found.return_value.__enter__.return_value.read.return_value = json.dumps(answer).encode()
        return found

    def test_only_a_secure_payment_page_is_opened(self) -> None:
        self.ask({"url": "http://example.com/pay"})
        with mock.patch.object(product, "SERVER", "https://example.com"), self.assertRaises(account.AccountError):
            account.payment_page(Settings(device_id="d" * 32), "pro")

    def test_the_servers_reason_is_shown(self) -> None:
        body = io.BytesIO(b'{"error": {"message": "The free trial was already used on this PC."}}')
        self.ask(urllib.error.HTTPError("https://example.com", 403, "", None, body))  # type: ignore[arg-type]
        with mock.patch.object(product, "SERVER", "https://example.com"), self.assertRaisesRegex(account.AccountError, "already used"):
            account.start_trial(Settings(device_id="d" * 32))


class MigrationTests(unittest.TestCase):
    def load(self, data: dict[str, object]) -> Settings:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with mock.patch.object(config, "SETTINGS_FILE", path):
                return Settings.load()

    def test_the_old_yellow_goes(self) -> None:
        self.assertEqual(self.load({"mark_color": "yellow"}).mark_color, "violet")
        self.assertEqual(self.load({"mark_color": "yellow", "resume_seconds": 1}).mark_color, "yellow")  # chosen since
        self.assertEqual(self.load({"mark_color": "red"}).mark_color, "red")


if __name__ == "__main__":
    unittest.main()
