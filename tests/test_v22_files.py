"""Choosing files by words, posting only when told, and the nearest one. Nothing is clicked, sent or opened."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from skyagent import filepick, instant, jobs, proof, safety, screen, tasker
from skyagent.winapi import Rect, WindowInfo


def element(name: str, kind: str = "button", **more: object) -> screen.Element:
    return screen.Element(1, kind, name, Rect(0, 0, 50, 20), **more)  # type: ignore[arg-type]


def window(*elements: screen.Element, class_name: str = "Chrome_WidgetWin_1") -> screen.Observation:
    return screen.Observation(WindowInfo(1, "Leafgram", class_name, "msedge.exe", 1), Rect(0, 0, 800, 600), Rect(0, 0, 800, 600), list(elements), "", None, [])


class WhichFile(unittest.TestCase):
    def test_the_words(self) -> None:
        for said, kind, nth, count, where in (
            ("the third latest screenshot", "screenshot", 3, 1, ""), ("my 2nd last photo in downloads", "photo", 2, 1, "downloads"), ("latest three pictures", "pictures", 1, 3, ""),
            ("the last screenshot I took", "screenshot", 1, 1, ""), ("the last but one screenshot", "screenshot", 2, 1, ""), ("the newest pdf from the invoices folder", "pdf", 1, 1, "invoices"),
            ("third latest screenshot in the file explorer", "screenshot", 3, 1, ""),
        ):  # fmt: skip
            w = filepick.which(said)
            assert w is not None, said
            self.assertEqual((kind, nth, count, where), (w.kind, w.nth, w.count, w.where), said)
        named = filepick.which("the photo called beach day")
        self.assertTrue(named and named.name == "beach day")
        for said in ("the third question", "the latest news", "the cheapest bus", "my last message", "a screenshot"):
            self.assertIsNone(filepick.which(said), said)

    def test_the_instructions(self) -> None:
        def do(text: str) -> list[str]:
            return [a.do for a in filepick.acts(text)]
        self.assertEqual(["go", "mark", "press"], do("Go to screenshots in the file explorer, later select the third latest screenshot, and upload it"))
        self.assertEqual(["mark", "keep", "press"], do("select the third latest screenshot, select the image and later upload it"))
        self.assertEqual("downloads", filepick.acts("go to downloads and select the latest photo")[1].which.where)  # type: ignore[union-attr]
        self.assertEqual("screenshot", filepick.acts("go to screenshots and select the third latest one")[1].which.kind)  # type: ignore[union-attr]
        for text in ("open instagram, upload the latest screenshot and post it", "open the shop and add the bottle to the basket", "select all", "go to the next question", "open chrome", "delete the latest screenshot"):
            self.assertEqual([], do(text), text)

    def test_all_that_a_task_names(self) -> None:
        found = filepick.all_named("open Instagram, go to screenshots, upload the third latest photo, write Hello and then attach the pdf called rules")
        self.assertEqual([(3, "screenshots", ""), (1, "", "rules")], [(w.nth, w.where, w.name) for w in found])
        self.assertEqual("", filepick.all_named("write a post with the latest screenshot in Instagram")[0].where)
        self.assertEqual([], filepick.all_named("write a post in Instagram and tell them about the last question"))

    def test_the_right_one_by_its_time(self) -> None:
        with tempfile.TemporaryDirectory() as t:
            shots = Path(t) / "Screenshots"
            shots.mkdir()
            for i, n in enumerate((4, 9, 2, 7, 5)):
                (shots / f"Screenshot ({n}).png").write_bytes(b"x")
                os.utime(shots / f"Screenshot ({n}).png", (1_790_000_000 + i * 60,) * 2)
            (shots / "notes.txt").write_text("newest, and no picture")
            with mock.patch.object(filepick, "screenshots", lambda: shots):
                def names(text: str) -> list[str]:
                    return [p.stem[12:-1] for p in filepick.find(filepick.which(text))]  # type: ignore[arg-type]
                self.assertEqual(["2"], names("the third latest screenshot"))
                self.assertEqual(["5", "7"], names("the latest two screenshots"))
                self.assertEqual(["4"], names("the oldest screenshot"))
                with self.assertRaisesRegex(ValueError, "only 5 screenshots"):
                    names("the ninth latest screenshot")

    def test_only_the_window_that_opens_a_file(self) -> None:
        box = element("File name:", "edit", editable=True, automation_id="1148")
        self.assertIs(box, filepick.open_dialog(window(box, class_name="#32770")))
        self.assertIsNone(filepick.open_dialog(window(box)))  # a page that looks like it
        self.assertIsNone(filepick.open_dialog(window(element("File name:", "edit", editable=True, automation_id="1001"), class_name="#32770")))  # saving

    def test_an_old_file_never_goes_out_by_itself(self) -> None:
        for said, meant in (("upload it here", True), ("add the picture to the page", True), ("write a post in Instagram", False), ("fill in the form", False)):
            self.assertEqual(meant, bool(filepick._THAT_FILE.search(said)), said)


class Posting(unittest.TestCase):
    def test_what_is_a_longer_task(self) -> None:
        for text in ("write a post in Instagram", "create a new post on Instagram with my third latest screenshot", "upload my latest photo to Facebook", "please make a post on LinkedIn about our new shop"):
            self.assertTrue(jobs.is_job(text), text)
        for text in ("write a post about rain", "send the photo to Maple on WhatsApp", "write an email to maple@example.com", "write a story in Word"):
            self.assertFalse(jobs.for_a_site(text), text)

    def test_the_word_to_post_it(self) -> None:
        for text in ("please post that", "post it", "share it now", "publish the post"):
            self.assertEqual([("send", {"how": "post"})], [(c.action, c.args) for c in instant.parse(text) or []], text)
        self.assertEqual([("send", {})], [(c.action, c.args) for c in instant.parse("send it") or []])

    def test_a_post_that_is_written_is_not_yet_wanted_out(self) -> None:
        for task in ("write a post in Instagram", "create a new post here with the latest screenshot"):
            self.assertTrue(tasker.not_asked_for("Share", task), task)
        for task in ("write a post in Instagram and post it", "make a post and share it", "publish my post"):
            self.assertFalse(tasker.not_asked_for("Share", task), task)

    def test_the_words_of_a_post_are_for_the_user(self) -> None:
        box, seen = element("Write a caption...", "edit", editable=True), 'text "Birch" text "A walk in the hills"'
        for asked, text, open_ in (("write a post on this page", "A walk in the hills", True), ("write a post in Instagram or something", "Enjoying the sun!", True), ("write a post about our garden day", "A lovely garden day with friends", False),
                                   ("write a post about nature", "A walk in the hills", True), ("write a post here with the text Happy new year", "Happy new year", False), ("fill in the form", "A walk in the hills", False)):  # fmt: skip
            self.assertEqual(open_, tasker.words_are_open(text, box, asked, asked, seen), asked)

    def test_post_in_a_menu_only_opens(self) -> None:
        menu = window(element("Post"), element("Story"), element("Search", "edit", editable=True))
        written = window(element("Post"), element("Write a caption...", "edit", editable=True))
        self.assertTrue(safety.only_opens(menu.elements[0], menu))
        self.assertFalse(safety.only_opens(written.elements[0], written))
        for name in ("Share", "Send", "Publish", "Pay now", "Submit"):
            self.assertFalse(safety.only_opens(element(name), menu), name)


class TheWordsOfAPost(unittest.TestCase):
    def test_the_exact_words(self) -> None:
        for text in ("write the caption Happy new year everyone", "add the caption: Happy new year everyone", "the caption should be Happy new year everyone.", "write a caption that says Happy new year everyone", "please write the caption as Happy new year everyone"):
            self.assertEqual(("caption", "Happy new year everyone"), instant.labelled(text), text)
        for text in ("write a caption about the new year", "write the caption for this photo", "write the caption", "the title is wrong", "make the title bold", "add the caption Hello and post it", "write a comment", "write the description of my shop"):
            self.assertIsNone(instant.labelled(text), text)


class Nearest(unittest.TestCase):
    LINES = ['[4] text "Plaza Grand"   text "12.4 km away"   [5] "5:10 PM"', '[6] text "Lido Hall"   text "2.3 km away"', "Corner Talkies 900 m away Sold out", "Orchid Screens", "4.8 km", "2h 41m, action", "limit 60 km/h"]

    def test_the_order(self) -> None:
        self.assertEqual([0.9, 2.3, 4.8, 12.4], [far for far, _ in proof.by_distance(self.LINES)])
        self.assertIn("Orchid Screens", proof.by_distance(self.LINES)[2][1])
        self.assertEqual("", proof.nearest(["Lido Hall 2.3 km away", "no distance here"]))

    def test_a_farther_one_was_taken(self) -> None:
        note = proof.nearest(self.LINES)
        self.assertIn("Lido Hall", proof.nearer_left("book the nearest cinema", note, "clicked Plaza Grand 5:10 PM"))
        self.assertEqual("", proof.nearer_left("book the nearest cinema", note, "clicked 6:40 PM (beside Lido Hall)"))
        self.assertEqual("", proof.nearer_left("book a cinema", note, "clicked Plaza Grand 5:10 PM"))


if __name__ == "__main__":
    unittest.main()
