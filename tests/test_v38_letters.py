"""An email said piece by piece, a browser that opens without a question, and "click" after a search. Nothing is clicked or sent."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from skyagent import config, forms, instant, safety, sense
from skyagent.aware import rows_with
from skyagent.config import Settings
from skyagent.sense import Thing, World
from skyagent.sight import Spotted
from skyagent.winapi import Rect
from tests.test_v13 import MailBase
from tests.test_v9 import Played, element, observation

DRAFT = World([*(Thing(n, "control") for n in ("Compose", "Save & close", "Send (Ctrl-Enter)")), *(Thing(n, "field") for n in ("To recipients", "Subject", "Message Body", "Search mail"))], "text", True)


def meant(*heard: str, world: World = DRAFT) -> str:
    found = sense.in_a_draft(heard, world) or next((r for h in heard if (r := sense.into_a_field(h, world) or sense.over_a_field(h, world))), None) or sense.read(list(heard), world)
    return found.text


class Said(unittest.TestCase):
    def test_who_gets_it(self) -> None:
        for text in ("in the two just type maple at example dot com", "In the tool, just type maple at example.com.", "in the tube just type maple@example.com", "If need to just type maple at example.com"):
            self.assertEqual(meant(text), 'type "maple@example.com" in the "To" field', text)
        for text in ("add maple in the to", "Add maple in the two.", "also add maple to the to field"):
            self.assertEqual(meant(text).lower(), 'type "maple" in the "to" field', text)

    def test_the_other_boxes(self) -> None:
        for text, box, words in (("now in the subject type lunch on Friday.", "Subject", "lunch on Friday"), ("in the message just write I will be late", "Message Body", "I will be late"),
                                 ("And the message just right eye will be late", "Message Body", "I will be late"), ("click over the message box and type how are you", "Message Body", "how are you"),
                                 ("in the search bar type library", "Search mail", "library")):  # fmt: skip
            self.assertEqual(meant(text), f'type "{words}" in the "{box}" field', text)
        self.assertEqual(meant("change the subject to picnic"), 'write "picnic" over the "Subject" field')

    def test_no_other_box_is_taken_for_one_that_is_not_there(self) -> None:
        closed = World([Thing("Recipients", "control"), Thing("Subject", "field"), Thing("Message Body", "field")], "", True)
        self.assertIn('"To"', meant("in the recipients type maple@example.com", world=closed).replace("the recipients", 'the "To"'))
        self.assertNotIn("Subject", meant("in the recipients type maple@example.com", world=closed))
        self.assertIsNone(sense.in_a_draft(["add milk to the two"], World([Thing("Search", "field")], "", True)))

    def test_what_is_dictated_stays_whole(self) -> None:
        for text in ("write a note to the team", "add milk to the list", "type we meet at the lake"):
            self.assertIsNone(sense.in_a_draft([text], DRAFT), text)

    def test_two_boxes_in_one_breath(self) -> None:
        for text in ("write maple@example.com in the to and lunch in the subject", "in the to type maple@example.com and in the subject type lunch"):
            self.assertEqual([(c.action, c.args["field"], c.args["text"]) for c in instant.parse(text) or []], [("type_in", "To", "maple@example.com"), ("type_in", "Subject", "lunch")], text)

    def test_go_click_over(self) -> None:
        for text in ("go click over compose", "now go and click on compose", "click upon compose"):
            self.assertEqual(sense.read([text], DRAFT).text, 'click "Compose"', text)

    def test_a_button_with_and_in_its_name(self) -> None:
        self.assertEqual(sense.read(["save and close it"], DRAFT).text, 'click "Save & close"')
        self.assertNotIn("Save &", sense.read(["save and close it"], World()).text)

    def test_real_words_are_searched_as_they_were_said(self) -> None:
        with_photos = World([Thing("Google Photos", "site")], "", True)
        self.assertEqual(sense.mend("photos", with_photos, search=True), "photos")

    def test_an_email_by_its_sender(self) -> None:
        self.assertEqual(instant.parse("open the email from Oak Tree"), [instant.Command("open_row", {"what": "email", "who": "Oak Tree"})])
        rows = [element(1, "link", "Maple Leaf Lunch?", rect=Rect(200, 100, 700, 140)), element(2, "link", "Oak Tree Photos", rect=Rect(200, 140, 700, 180)),
                element(3, "link", "Oak Tree Older", rect=Rect(200, 180, 700, 220)), element(4, "button", "Oak Tree", rect=Rect(200, 220, 700, 260))]  # fmt: skip
        self.assertEqual([e.id for e in rows_with("oaktree", observation("chrome.exe", rows))], [2, 3])
        self.assertEqual(rows_with("Birch", observation("chrome.exe", rows)), [])


class Forms(unittest.TestCase):
    kinds = (("Plan", "combobox"), ("Balcony", "radio"), ("Send me the weekly newsletter", "checkbox"), ("Next", "button"), ("Yearly report", "link"))
    world = World([*(Thing(n, "field") for n in ("Full name", "City", "Phone number")), *(Thing(n, "control") for n, _ in kinds)], "text", True, "", frozenset("your side river oak tree".split()), (), (),
                  tuple(Spotted(n, k, Rect(10, 40 * i, 200, 40 * i + 30)) for i, (n, k) in enumerate(kinds)), Rect(0, 0, 900, 900), False, frozenset({"Phone number"}))  # fmt: skip

    def said(self, *texts: str, last: tuple[str, str] = ("", "")) -> str:
        if not any(forms.may_be(t, last[0]) for t in texts):
            return ""
        found = forms.read(texts, self.world, last, self.world.common)
        self.assertTrue(found is None or instant.parse(found.text), found)
        return found.text if found else ""

    def test_lists(self) -> None:
        for text in ("choose monthly in the plan", "set the plan to monthly", "in the plan select monthly", "the plan should be monthly", "make my plan monthly"):
            self.assertEqual(self.said(text), 'choose "monthly" in the "Plan" list', text)
        self.assertEqual(self.said("no make it family", last=("list", "Plan")), 'choose "family" in the "Plan" list')
        self.assertEqual(self.said("no make it family"), "")
        self.assertEqual(self.said("select balcony", last=("list", "Plan")), "", "that is something else on this page")

    def test_the_entry_that_is_meant(self) -> None:
        entries = ["Choose a plan", "Monthly", "Yearly", "Family (4 people)"]
        self.assertEqual([forms.option(t, entries) for t in ("yearly", "Monthly.", "weekly")], [2, 1, -1])
        self.assertEqual(forms.option("Oak", ["Oak", "Oak"]), -1)

    def test_ticks(self) -> None:
        newsletter = '"Send me the weekly newsletter"'
        self.assertEqual(self.said("tick the newsletter"), f"turn on {newsletter}")
        self.assertEqual(self.said("take the newsletter"), f"turn on {newsletter}")  # as it is heard in a noisy room
        self.assertEqual(self.said("untick the newsletter"), f"turn off {newsletter}")
        self.assertEqual(self.said("untick it", last=("tick", "Send me the weekly newsletter")), f"turn off {newsletter}")
        self.assertEqual(self.said("untick it"), "")

    def test_boxes(self) -> None:
        self.assertEqual(self.said("phone number is 555 0100"), 'type "555 0100" in the "Phone number" field')
        for text in ("the phone number is wrong", "the city is Riverside", "phone number is missing"):  # no value, or the box is full
            self.assertEqual(self.said(text), "", text)
        self.assertEqual(self.said("my city is Riverside"), 'write "Riverside" over the "City" field')
        self.assertEqual(self.said("my dog is Riverside"), "")
        self.assertEqual(self.said("write Oak Tree in the name instead"), 'write "Oak Tree" over the "Full name" field')
        self.assertEqual(self.said("clear the city"), 'clear the "City" field')

    def test_nothing_of_this_name(self) -> None:
        for text in ("set the volume to 50", "choose the red one in the gallery", "turn the music off", "take a screenshot", "clear the history", "set the plan to monthly and submit it"):
            self.assertEqual(self.said(text), "", text)

    def test_a_button_with_these_words_comes_first(self) -> None:
        with_button = World([*self.world.things, Thing("Clear city", "control")], "text", True, spots=self.world.spots)
        self.assertIsNone(forms.read(["clear the city"], with_button))

    def test_the_words_both_recognisers_agree_on(self) -> None:
        def best(*words: str) -> str:
            found = sense.best_words([sense.Reading(f'type "{w}" in the "City" field', 0.97) for w in words], self.world.common)
            return found.text.split('"')[1] if found else ""

        self.assertEqual(best("river side", "Riverside"), "Riverside")
        self.assertEqual(best("lexon tree", "Oak Tree"), "Oak Tree")
        self.assertEqual(best("oak tree", "your tree"), "oak tree")

    def test_someones_address_is_no_search(self) -> None:
        for name, search in (("Email address", False), ("Street address", False), ("Address line 1", False), ("Address and search bar", True), ("Search for an address", True), ("Find your address", True)):
            self.assertEqual(safety.is_search_field(element(1, "edit", name, editable=True)), search, name)


class Draft(MailBase):
    def test_a_person_who_is_not_there_is_not_taken_out(self) -> None:
        before = list(self.mail.people)
        self.assertFalse(self.do("remove Birch Wood from the to").success)
        self.assertEqual(self.mail.people, before)


class Clicks(Played):
    def test_click_after_a_search_is_enter(self) -> None:
        box = element(1, "edit", "Search", rect=Rect(100, 100, 400, 130), editable=True, focused=True, value="library")
        link = element(2, "link", "Other", rect=Rect(100, 300, 400, 330))
        seen = observation("SearchHost.exe", [box, link])
        self.assertTrue(self.agent._typed_a_search(seen, 900, 900))  # the mouse is anywhere
        self.assertTrue(self.agent._typed_a_search(seen, 200, 110))
        self.assertFalse(self.agent._typed_a_search(seen, 200, 310), "the mouse was put on something")
        empty = observation("SearchHost.exe", [element(1, "edit", "Search", rect=box.rect, editable=True, focused=True), link])
        self.assertFalse(self.agent._typed_a_search(empty, 900, 900))

    def test_reply_asks_only_when_something_is_written(self) -> None:
        reply = element(1, "button", "Reply")
        self.assertTrue(self.agent._opens_an_answer(reply, observation("chrome.exe", [reply])))
        for box in (element(2, "edit", "Message Body", editable=True, value="I come"), element(2, "group", "Message", editable=True)):
            self.assertFalse(self.agent._opens_an_answer(reply, observation("chrome.exe", [reply, box])))
        send = element(3, "button", "Send")
        self.assertFalse(self.agent._opens_an_answer(send, observation("chrome.exe", [send])))
        self.assertNotEqual(safety.for_click(send).level, safety.Level.NONE)


class Profile(unittest.TestCase):
    def test_the_old_default_is_not_a_choice(self) -> None:
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(config, "SETTINGS_FILE", Path(folder) / "settings.json"):
            for stored, wanted in (({"browser_profile": "ask"}, "last"), ({"browser_profile": "Cedar"}, "Cedar"), ({"browser_profile": "ask", "since": 2}, "ask"), ({}, "last")):
                config.SETTINGS_FILE.write_text(json.dumps(stored), encoding="utf-8")
                self.assertEqual(Settings.load().browser_profile, wanted, stored)


if __name__ == "__main__":
    unittest.main()
