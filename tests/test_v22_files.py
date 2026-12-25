"""Choosing files by words, posting only when told, and the nearest one. Nothing is clicked, sent or opened."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from skyagent import filepick, hours, instant, jobs, pickout, proof, rounds, safety, screen, tasker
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

    def test_a_farther_one_is_held_before_the_click(self) -> None:
        self.assertIn("Lido Hall", proof.farther("book the nearest cinema", self.LINES, 5))
        self.assertEqual("", proof.farther("book the nearest cinema", self.LINES, 6))
        self.assertEqual("", proof.farther("book a cinema", self.LINES, 5))
        self.assertEqual("", proof.farther("book the nearest cinema", self.LINES, 77))

    def test_booked_is_only_said_when_the_screen_says_so(self) -> None:
        steps = ["clicked “Book tickets” -> new on the screen: Select language", "clicked “6:40 PM” -> new on the screen: Terms", "NOT done: confirm was tried"]
        self.assertTrue(proof.never_done("book a ticket for King here", steps, '[1] text "Terms and conditions" [2] button "Accept"'))
        self.assertFalse(proof.never_done("book a ticket for King here", steps, '[1] text "Seat C4" [2] button "Pay ₹236"'))
        self.assertFalse(proof.never_done("book a table", steps, 'text "Your table is booked"'))

    def test_nothing_is_called_booked_before_the_payment(self) -> None:
        page = '[5] text "Seats C4" [57] button "Pay ₹236"'
        for said in ("1 ticket booked for King at Lido Hall", "The ticket has been booked.", "Your seat is successfully reserved"):
            told = proof.not_paid_yet(said, page)
            self.assertIn("Nothing is booked or paid yet: the page waits at “Pay ₹236”", told)
            self.assertNotRegex(told.split("Nothing is")[0], r"(?<!not )\b(?:booked|reserved)")
        self.assertEqual("1 ticket booked", proof.not_paid_yet("1 ticket booked", 'text "Booking id 77"'))
        self.assertEqual("Seat C4 is chosen", proof.not_paid_yet("Seat C4 is chosen", page))

    def test_a_button_meant_by_press(self) -> None:
        button, other = element("Accept"), element("Cancel")
        now = tasker.View([], {4: other, 5: button})
        self.assertEqual((5, 5, 0), (tasker._named("Accept", None, now), tasker._named("accept", button, now), tasker._named("down", None, now)))

    def test_what_the_user_forbade_is_never_clicked(self) -> None:
        for rule, label, no in (("do not apply", "Apply at Birch Data", True), ("do not order yet", "Place order", True), ("don't submit it", "Submit", True), ("do not apply", "Save Birch Data", False),
                                ("do not add anything to the basket", "Add steel bottle", True), ("do not open the settings", "Open the menu", False), ("never delete a file", "Back", False)):  # fmt: skip
            self.assertEqual(no, bool(proof.forbidden([rule], label)), (rule, label))

    def test_what_is_beyond_the_limit_is_held_back(self) -> None:
        texts = [((100, 20), "₹8 lakh a year · experience 0 to 2 years"), ((100, 100), "₹12 lakh a year · experience 5 to 8 years"), ((100, 180), "experience 2 to 4 years")]
        for asked, y, held in (("save the ones for people with less than 3 years of experience", 90, True), ("save the ones for people with less than 3 years of experience", 10, False),
                               ("less than 3 years", 170, False), ("at least 4 years of experience", 10, True), ("no more than 5 years", 90, False), ("save them", 90, False)):  # fmt: skip
            self.assertEqual(held, bool(proof.beyond_limit(asked, (400, y), texts)), (asked, y))
        self.assertTrue(proof.beyond_limit("add one under ₹2,000", (400, 50), [((100, 50), "₹2,499"), ((100, 150), "₹1,799")]))
        self.assertFalse(proof.beyond_limit("add one under ₹2,000", (400, 100), [((100, 50), "₹2,499"), ((100, 150), "₹1,799")]))  # which one is it?

    def test_the_amount_between_minus_and_plus_is_seen(self) -> None:
        def button(n: int, name: str, x: int) -> screen.Element:
            return screen.Element(n, "button", name, Rect(x, 100, x + 60, 120))

        seen = screen.Observation(WindowInfo(1, "Shop", "", "msedge.exe", 1), Rect(0, 0, 900, 600), Rect(0, 0, 900, 600), [button(1, "Less of Milk", 100), button(2, "More of Milk", 300), button(3, "5", 600)], "", None,
                                  [(Rect(200, 100, 210, 120), "2"), (Rect(610, 102, 620, 118), "5")])  # fmt: skip
        shown = tasker.view(seen, []).text()
        self.assertRegex(shown, r'"Less of Milk"\s+2\s+\[2\]')
        self.assertEqual(1, shown.count("5"))

    def test_each_row_is_judged_once(self) -> None:
        def button(n: int, name: str, y: int) -> screen.Element:
            return screen.Element(n, "button", name, Rect(400, y, 460, y + 20))

        task = "search for remote python jobs and save the ones for people with less than 3 years of experience, do not apply"
        there = {i: button(i, name, y) for i, name, y in ((1, "Search jobs", 0), (2, "Save tester at Maple Works", 100), (3, "Apply at Maple Works", 100), (4, "Save analyst at Birch Data", 200),
                                                          (5, "Apply at Birch Data", 200), (6, "Save coder at Cedar Labs", 300), (7, "Apply at Cedar Labs", 300))}  # fmt: skip
        texts = [(Rect(20, y, 200, y + 20), t) for y, t in ((110, "Pune, 1 to 2 years"), (210, "Remote, 0 to 1 year"), (310, "Remote, 5 to 8 years"))]
        rows = pickout.rows(there, texts, task)
        self.assertEqual([(2, "Pune, 1 to 2 years"), (4, "Remote, 0 to 1 year"), (6, "Remote, 5 to 8 years")], [(r.number, r.text) for r in rows])
        told, form = pickout.question(task, rows)
        self.assertEqual(7, len(form["required"]))
        picked = pickout.Picked()
        self.assertIn("Save analyst at Birch Data", pickout.judged(picked, rows, {"fits_1": "no", "fits_2": "yes", "fits_3": "no"}).partition("do not fit")[0])
        step = picked.ahead(there, texts, task)
        self.assertEqual(4, step["number"] if step else 0)
        self.assertIsNone(picked.ahead(there, texts, task))
        self.assertEqual([2, 6], [r.number for r in pickout.rows({n: e for n, e in there.items() if n != 4}, texts, task, 1)])  # never the "Apply" buttons
        self.assertFalse(pickout.wanted("open the settings and save it"))

    def test_amounts_are_added_up(self) -> None:
        part = "put 2 litres of milk, one brown bread and a dozen eggs in the basket"
        self.assertIn("1.5 l of milk", proof.never_done(part, ["clicked “Add Milk 1 l”"], '[8] text "1 × Milk 1 l" [9] text "1 × Milk 500 ml"'))
        self.assertEqual("", proof.amount_off(part, '[8] text "2 × Milk 1 l"'))
        self.assertEqual("", proof.amount_off(part, 'text "Milk 1 l"'))
        self.assertEqual({"Milk 1 l": (2, "2 litres of milk"), "Eggs, 12 pieces": (1, "a dozen eggs")}, proof.packs(part, ["Milk 1 l", "Milk 500 ml", "Brown bread", "Eggs, 6 pieces", "Eggs, 12 pieces"]))
        self.assertIn("1.5 l of milk", proof.amount_off(part, '[8] text "Milk 1 l"   [10] button "Less of Milk 1 l"   1   [11] button "More"\n[12] text "Milk 500 ml"   [14] button "Less of it"   1   [15] button "More"'))
        self.assertTrue(proof.same_thing("2 litres of milk", '[12] text "Milk 500 ml"') and not proof.same_thing("2 litres of milk", '[12] text "Brown bread"'))
        self.assertTrue(proof.found_there("milk", ["Add Milk 1 l"]))
        self.assertFalse(proof.found_there("eggs dozen 12 pieces", ["Basket (4)"]))
        self.assertEqual("eggs", proof.shorter_search("eggs dozen 12 pieces", part))
        self.assertEqual("", proof.shorter_search("eggs", part))

    def test_switched_off_needs_a_switch(self) -> None:
        self.assertTrue(proof.never_done("switch off the newsletter", ["clicked “Language” -> new on the screen: Show pages in"], 'button "Language"'))
        self.assertFalse(proof.never_done("switch off the newsletter", ["clicked “Monthly newsletter” -> “Monthly newsletter” is off now"], ""))
        self.assertFalse(proof.never_done("switch off the newsletter", [], '[7] checkbox "Monthly newsletter" (off)'))

    def test_a_search_on_the_open_page(self) -> None:
        self.assertTrue(jobs.search_then_act("search for remote python jobs and save the ones for people with less than 3 years of experience"))
        for text in ("search google for python jobs and open the first one", "search for the weather in Mysore", "search for python jobs and tell me about the company"):
            self.assertFalse(jobs.search_then_act(text), text)

    def test_sentences_about_an_account_are_tasks(self) -> None:
        for text in ("cancel my membership here, it costs too much", "please renew my library book", "send back the blue shirt from my orders because it is too small", "how much is my latest electricity bill and when is it due, and download the bill for November"):
            self.assertTrue(jobs.is_job(text), text)
        for text in ("cancel", "cancel that", "stop the music", "what is my name", "how much is 12 times 7"):
            self.assertFalse(jobs.is_job(text), text)
        page = "Swift Parcel | Track a parcel | Tracking number"
        self.assertTrue(jobs.on_the_page("where is my parcel, the tracking number is SP 11", page))
        self.assertFalse(jobs.on_the_page("what is my name", "Your name | Email") or jobs.on_the_page("where is my parcel", "Weather in Mysore"))

    def test_goods_go_back_too(self) -> None:
        booked = ["clicked “Confirm return” -> new on the screen: Your return is booked"]
        for part in ("send back the blue shirt because it is too small", "send the lamp back"):
            self.assertEqual("", proof.never_done(part, booked, "Your return is booked"), part)
            self.assertTrue(proof.never_done(part, ["clicked “Orders” -> new on the screen: Blue shirt"], "Blue shirt"), part)
        self.assertEqual("", proof.never_done("send an answer back to Maple", ["clicked “Reply” -> new on the screen: Your reply is on its way"], ""))
        self.assertTrue(proof.never_done("send it to Maple", booked, ""))  # a return is no letter

    def test_a_condition_keeps_what_follows_from_it(self) -> None:
        for text, parts in (("put lunch into my calendar on Monday at 1 pm, and if I am not free then take the next free hour", 1),
                            ("if the blue one is sold out then take the red one and add it to the cart", 2), ("if it rains tomorrow, remind me to take an umbrella and then open the news", 2),
                            ("book the 7 pm show and if it is full then book the 9 pm one, then tell me the price", 2), ("search for shoes, then open the first one and then add it to the cart", 3),
                            ("how much is my latest bill and when is it due, and download the bill for November", 2)):  # fmt: skip
            self.assertEqual(parts, len(jobs.parts(text)), jobs.parts(text))
            self.assertFalse([p for p in jobs.parts(text) if p in ("take the next free hour", "take the red one", "book the 9 pm one")])

    def test_free_and_taken_hours(self) -> None:
        today = date(2026, 12, 25)
        page = ["Your week", "Monday 28 December", "11:00 AM: free", "12:00 PM: Dentist", "1:00 PM: Call with Birch Data", "2:00 PM: free", "3:00 PM: free",
                "Tuesday 29 December", "11:00 AM: free", "1:00 PM: Gym", "2:00 PM: Bank"]  # fmt: skip
        there = hours.Hours("put lunch into my calendar on Monday at 1 pm, and if I am not free then take the next free hour", today)
        there.read(page)
        self.assertIn("free: 11:00 AM, 2:00 PM, 3:00 PM; taken: 12:00 PM (Dentist), 1:00 PM (Call with Birch Data). So the right hour is 2:00 PM.", there.told())
        self.assertIn("is taken (“Call with Birch Data”); the right hour is 2:00 PM", there.wrong("1 pm"))
        self.assertIn("right hour is 2:00 PM", there.wrong("11:00 AM"))
        for right in ("2:00 PM", "14:00", "Lunch with Maple Leaf", "2"):
            self.assertEqual("", there.wrong(right), right)
        week_before = hours.Hours("lunch on Monday at 1 pm, or the next free hour", date(2026, 12, 20))  # the page shows only one Monday
        week_before.read(page)
        self.assertIn("(Monday 28 December)", week_before.told())
        there.read([*page[:5], "2:00 PM: Lunch with Maple Leaf"])  # its own event does not make the hour taken
        self.assertEqual("", there.wrong("2:00 PM"))
        for asked, lines in (("put lunch into my calendar on Monday at 1 pm", page),  # the user did not ask to look: that is their choice
                             ("put lunch into my calendar on Friday at 1 pm if I am not busy, else the next free hour", page),  # another day
                             ("answer Birch at 1 pm when I am free", ["10:42 AM Hi, are you free?", "10:44 AM Yes"])):  # fmt: skip
            other = hours.Hours(asked, today)
            other.read(lines)
            self.assertEqual(("", ""), (other.told(), other.wrong("1:00 PM")), asked)
        for text, minute in (("1 pm", 780), ("12:30 a.m.", 30), ("13.15", 795), ("1:00 PM – 2:00 PM", 780), ("4", None), ("Room 13:15 b", None)):
            self.assertEqual(minute, hours.minutes(text), text)

    def test_an_option_of_a_list(self) -> None:
        box = screen.Element(8, "combobox", "Starts at", Rect(0, 0, 90, 20), value="11:00 AM")
        for text, yes in (("2:00 PM", True), ("", False), ("Starts at", False), ("11:00 AM", False), ("open the list", False)):
            self.assertEqual(yes, tasker._names_an_option(text, box), text)
        now = tasker.View(numbered={8: box, 10: screen.Element(10, "button", "Store it", Rect(0, 40, 90, 60))})
        step = {"action": "click", "name": "Store it", "text": ""}
        self.assertIsNone(tasker._planned([dict(step)], now, ["clicked “Starts at” -> new on the screen: 11:00 AM | 2:00 PM"], False, False, set()))
        self.assertEqual(10, (tasker._planned([dict(step)], now, ["chose “2:00 PM” in “Starts at” -> the screen changed"], False, False, set()) or {})["number"])

    def test_the_number_of_people_on_the_page(self) -> None:
        table = "reserve a table for 4 people on 26 December at 7:30 pm in the name Maple Leaf"
        for asked, said, wrong in ((table, ["2 people, 26 December 2026, 7:30 PM"], True), (table, ["People 2"], True), (table, ["Party of 2"], True),
                                   (table, ["4 people, 26 December 2026"], False), (table, ["Seen by 12 people today", "up to 6 people"], False),
                                   ("book two tickets for King", ["Tickets: 1"], True), ("book two tickets for King", ["1 seat", "2 seats"], False),
                                   ("a room for 3 nights for two adults", ["1 night", "2 adults"], True), ("book a ticket", ["14 seats left"], False)):  # fmt: skip
            self.assertEqual(wrong, bool(proof.wrong_number(asked, said)), (asked, said))

    def test_all_means_every_row(self) -> None:
        for text, yes in (("read all my mails here and tell me what they say", True), ("give me one short line about each", True), ("open every message", True),
                          ("read the mail from the library", False), ("save all the changes", False)):  # fmt: skip
            self.assertEqual(yes, rounds.reads_all(text), text)
        now, places = tasker.View(), [("City Library", "Your book is due"), ("Maple Leaf", "Lunch?"), ("Shop News", "Big sale")]
        for i, (who, about) in enumerate(places):
            top = 100 + i * 40
            now.numbered[2 * i + 1] = screen.Element(2 * i + 1, "text", who, Rect(20, top, 120, top + 20))
            now.numbered[2 * i + 2] = screen.Element(2 * i + 2, "text", about, Rect(300, top, 420, top + 20))
        now.numbered[7] = screen.Element(7, "button", "Delete all messages", Rect(20, 40, 150, 60))
        rows = rounds.alike_rows(now, 3)
        self.assertEqual(["Maple Leaf | Lunch?", "City Library | Your book is due", "Shop News | Big sale"], rows)
        self.assertEqual(["Shop News | Big sale"], rounds.unopened(rows, ["Maple Leaf | Lunch?", "City Library | Your book is due | read"]))
        self.assertEqual([], rounds.alike_rows(now, 7))
        self.assertEqual([(1, "City Library | Your book is due"), (3, "Maple Leaf | Lunch?"), (5, "Shop News | Big sale")], rounds.the_list(now))
        tour = rounds.begins_with_rows(now, 1, "read all my mails here")
        assert tour is not None
        self.assertEqual("City Library | Your book is due", tour.here)
        self.assertIsNone(rounds.begins_with_rows(now, 1, "read the mail of the library and of Maple and tell me what each says"))
        opened = tasker.View(numbered={1: screen.Element(1, "button", "Back to the list", Rect(0, 0, 90, 20))})
        self.assertEqual(1, (rounds.follow(tour, opened, "It is due on 4 January.") or {})["number"])  # back
        self.assertEqual(3, (rounds.follow(tour, now, "") or {})["number"])  # the next mail
        self.assertEqual(["It is due on 4 January."], tour.found["City Library | Your book is due"])
        self.assertEqual(5, (rounds.follow(tour, now, "Lunch on Friday?") or {})["number"])  # shown beside the list: not opened once more
        self.assertTrue(rounds.named("open the mail from the library and the one from Maple, and tell me what each says", rows[:1]))
        self.assertFalse(rounds.named("read all my mails here and give me one short line about each", rows))

    def test_the_wrong_box_and_the_range(self) -> None:
        self.assertTrue(proof.wrong_box("date", "7:30 pm"))
        self.assertFalse(proof.wrong_box("date", "26 December 2026") or proof.wrong_box("date", "26") or proof.wrong_box("date and time", "7:30 pm"))
        self.assertEqual("18 to 60", proof.in_range("25", ["Under 18", "18 to 60", "Over 60"]))
        self.assertEqual("60+", proof.in_range("71", ["0-17", "18-59", "60+"]))
        self.assertEqual("", proof.in_range("Mysore", ["18 to 60"]))

    def test_the_best_seats_of_a_hall(self) -> None:
        plan = [(f"{row}{n}", 100 + 40 * n, 100 + 40 * i) for i, row in enumerate("FEDCBA") for n in range(1, 9) if f"{row}{n}" not in ("D4", "D5", "E5")]
        below = [("Classic ₹236", 180), ("Screen this way", 400)]
        self.assertIn(proof.best_seats("book a ticket for King", plan, below, 1)[0], ("C4", "C5"))
        self.assertEqual(["C4", "C5"], proof.best_seats("book 2 tickets", plan, below, 2))
        self.assertIn(proof.best_seats("book a ticket", plan, [("STAGE", 20)], 1)[0], ("C4", "C5"))
        self.assertEqual([], proof.best_seats("book seat F2", plan, below, 1) + proof.best_seats("book the cheapest seat", plan, below, 1) + proof.best_seats("book a ticket", plan, [], 1) + proof.best_seats("book a ticket", plan[:8], below, 1))

    def test_how_many(self) -> None:
        for asked, count in (("book a ticket for King", 1), ("book two movie tickets", 2), ("3 seats please", 3), ("book tickets for King", 0), ("find a bus and the seats", 0)):
            self.assertEqual(count, proof.how_many(asked), asked)
        self.assertTrue(proof.other_count("book a ticket", "2 seats"))
        self.assertFalse(proof.other_count("book a ticket", "1 seat") or proof.other_count("book tickets", "2 seats") or proof.other_count("book a ticket", "Select seats"))

    def test_a_farther_one_was_taken(self) -> None:
        note = proof.nearest(self.LINES)
        self.assertIn("Lido Hall", proof.nearer_left("book the nearest cinema", note, "clicked Plaza Grand 5:10 PM"))
        self.assertEqual("", proof.nearer_left("book the nearest cinema", note, "clicked 6:40 PM (beside Lido Hall)"))
        self.assertEqual("", proof.nearer_left("book a cinema", note, "clicked Plaza Grand 5:10 PM"))


if __name__ == "__main__":
    unittest.main()
