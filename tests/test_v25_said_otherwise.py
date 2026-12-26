"""What was mended after somebody else's sentences had been tried on Sky (practice/other_words.py), and forms that were not finished."""

import unittest

from skyagent import meant, onpage, onsite, proof


class ReadAsMeant(unittest.TestCase):
    def test_the_same_wish_in_other_words(self) -> None:
        for said, do, args in (
            ("half as fast", "speed", {"to": 0.5}),
            ("play it twice as fast", "speed", {"to": 2.0}),
            ("fill the whole monitor with it", "full", {"on": True}),
            ("filter for Maple Leaf only", "sort", {"by": "Maple Leaf", "how": "filter"}),
            ("sort lamps by rating", "sort", {"by": "rating", "how": "sort"}),
            ("sort these results by most viewed", "sort", {"by": "most viewed", "how": "sort"}),
        ):
            order = onpage.read(said)
            self.assertIsNotNone(order, said)
            assert order is not None
            self.assertEqual((do, args), (order.do, {k: order.args[k] for k in args}), said)
        self.assertEqual("lamps", (o := onpage.read("search the shop for lamps")) and o.args["q"])
        self.assertEqual("chess", (o := onpage.read("search for videos about chess")) and o.args["q"])
        self.assertIsNone(onpage.read("search the web for lamps"))
        self.assertEqual("views", (o := onsite.read("which post has the most views")) and o.args["what"])

    def test_nothing_is_added_that_nobody_said(self) -> None:
        said = meant.Meant._was_said
        self.assertFalse(said("like the second post", "the goat one, tap the heart"))
        self.assertTrue(said("like the second post", "the second one, tap the heart"))
        self.assertFalse(said("add it to the cart", "no checkout now, just save this lamp for later on the wishlist"))
        self.assertTrue(said("add it to the cart", "I'll take this one"))
        self.assertFalse(said("show the comments", "who built the new span, is that name in this piece?"))
        self.assertTrue(said("show the comments", "what are people saying?"))
        self.assertFalse(said("go back 0 seconds", "from the top again"))

    def test_an_order_is_told_from_talk(self) -> None:
        self.assertTrue(meant.meant_well("I want to see that again, please go back a bit"))
        self.assertFalse(meant.meant_well("sort by price low to high"))


    def test_a_longer_task_is_never_cut_down_to_one_press(self) -> None:
        """The AI once turned "change the language, switch off the newsletter and save" into four presses, one of them "Delete account"."""
        for said, orders in (
            ("change the language to Hindi, switch off the newsletter and save the changes", ["press Language", "press Save changes"]),
            ("cancel my membership here, it costs too much", ["press Cancel membership"]),
            ("put 2 litres of milk and one brown bread in the basket and tell me the total", ["answer: x"]),
            ("read all my mails here and give me one short line about each", ["answer: x"]),
            ("where is my parcel, the tracking number is SP 4471902", ["press Track"]),
            ("from Bangalore to Mysore on 25 December", ["press Search coaches"]),
            ("order two of these and pay", ["add the first one to the cart"]),
            ("find the recipe that takes the least time and tell me what I need for it", ["answer: x"]),
        ):
            self.assertTrue(meant.a_longer_task(said, orders), said)
        for said, orders in (
            ("I keep losing the thread, so go back ten seconds and play it once more", ["go back 10 seconds", "resume"]),
            ("Scroll down past the article and read me what people wrote", ["read the comments"]),
            ("Which of these is the cheapest one? Take me to that page.", ["open the cheapest one"]),
            ("What was the total bill for the new span?", ["answer: x"]),
        ):
            self.assertFalse(meant.a_longer_task(said, orders), said)
        pressed = meant.Meant._was_said
        self.assertFalse(pressed("press Delete account", "switch off the newsletter"))
        self.assertFalse(pressed("press Submit", "I like history books"))
        self.assertTrue(pressed("press Notifications", "let me see the bell thing"))
        self.assertFalse(pressed("accept all", "buy this lamp for me"))
        self.assertFalse(pressed("share this page", "please post that"))


class Forms(unittest.TestCase):
    def test_lists_that_are_not_set(self) -> None:
        self.assertEqual(["Reason"], proof.not_chosen([("Reason", "Choose"), ("Size", "M"), ("", "Select…"), ("Country", "")]))
        self.assertEqual(["Reason", "Way"], proof.not_chosen([("Reason", "Please select a reason"), ("Way", "- Select -")]))
        self.assertTrue(proof.hands_in("Confirm return"))
        self.assertFalse(proof.hands_in("Blue shirt, size M"))

    def test_a_number_that_is_not_true_is_put_right(self) -> None:
        steps = ["clicked “Search”", "clicked “Save Junior tester at Maple Soft”", "clicked “Save Tester at Aspen Web”", "clicked “Save Tester at Aspen Web”"]
        told = proof.truly_counted("The search returned 5 rows. Four were saved: Maple Soft, Aspen Web, Oak and Cedar Labs. No application was sent.", steps)
        self.assertEqual("The search returned 5 rows. Saved: 2 (Junior tester at Maple Soft; Tester at Aspen Web). No application was sent.", told)
        for true in ("Two jobs were saved.", "I saved 2 jobs, of 5 that were shown.", "5 rows are there. Done.", "The remote jobs for people with less than 3 years of experience were saved.", "Tester (0-3 years) and one more were saved."):
            self.assertEqual(true, proof.truly_counted(true, steps))
        self.assertEqual("12 mails were deleted.", proof.truly_counted("12 mails were deleted.", ["clicked “Delete”"]))  # one button for all that is ticked
        self.assertEqual("Saved: 1 (Oak lamp ₹900). ", proof.truly_counted("3 lamps were saved. ", ["clicked “Save” (beside Oak lamp ₹900)"]))


if __name__ == "__main__":
    unittest.main()
