"""What was mended after somebody else's sentences had been tried on Sky (practice/other_words.py), and forms that were not finished."""

import unittest
from unittest import mock

from skyagent import meant, onpage, onsite, proof, screen, talk, tasker, winapi
from skyagent.winapi import Rect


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

    def test_back_to_a_place_and_back_by_a_while(self) -> None:
        for said, do, args in (("jump back to two minutes and thirty seconds", "goto", {"at": 150.0}), ("go back two minutes", "seek", {"by": -120.0}), ("go back 10 seconds", "seek", {"by": -10.0})):
            order = onpage.read(said)
            self.assertEqual((do, args), (order and order.do, order and order.args), said)
        for said in ("like Goat School's latest post", "like that post from Goat School", "follow Goat School's account", "like Goat School's post"):
            self.assertEqual("Goat School", (o := onsite.read(said)) and o.args["name"], said)

    def test_only_the_quantity_is_set_and_nothing_is_bought(self) -> None:
        said = "I need to buy three of these lamps, so make sure the quantity is three"
        self.assertFalse(meant.a_longer_task(said, ["set the quantity to 3"]))
        self.assertTrue(meant.a_longer_task(said, ["add it to the cart"]))
        self.assertTrue(meant.a_longer_task("set the quantity to three and pay", ["set the quantity to 3"]))

    def test_what_nobody_said_is_not_done(self) -> None:
        said = meant.Meant._was_said
        for line, text, right in (("sort by rating", "sort these by how popular they are", False), ("sort by rating", "put the best rated on top", True), ("show only 4 stars and up", "top-rated lamps first", False),
                                  ("show only 4 stars and up", "at least four stars please", True), ("show only Tiny night lamp", "just the Maple Leaf lamps", False), ("scroll down", "I am at the very end and want the older ones", False),
                                  ("press Profile", "I need the writer's name for the byline", False), ("press Profile", "the page with my details", True), ("close the pop-up", "no tracking cookies, get rid of that prompt", False)):
            self.assertEqual(right, said(line, text), (line, text))

    def test_work_is_never_made_into_one_press(self) -> None:
        for said, orders in (("fill in the form with my details", ["press Account"]), ("run the code of each question and go to the next one", ["press Run", "next page"]), ("fill in this form with my name", ["press Name"])):
            self.assertTrue(meant.a_longer_task(said, orders), said)
        self.assertTrue(meant._HANDS_ON.search("please post that"))
        self.assertFalse(meant.Meant._was_said("press Create", "please post that"))
        self.assertFalse(meant.a_longer_task("show me the whole post", ["see more"]))

    def test_a_question_about_likes_is_no_like(self) -> None:
        said = meant.Meant._was_said
        for text in ("Did anyone like my last post? Could you pull up the notifications tab for me?", "How many people liked it?", "who followed me today", "I'd like to see the notifications", "show me stuff from like a week ago"):
            self.assertFalse(said("press Like", text) and "lik" in text, text)
        self.assertFalse(said("press Follow", "who followed me today"))
        for text in ("Tell me the post with the highest like total right away", "which post has the biggest like count", "can you tell me who I follow here", "show me who they follow", "I want to see the like total"):
            self.assertFalse(said("press Follow" if "follow" in text else "press Like", text), text)
        for text in ("tell me what it says and then like it", "is this good? please like it", "What a photo! Give it a like", "do me a favour and like this post", "I want to like this one", "can you like it for me"):
            self.assertTrue(said("press Like", text), text)
        self.assertFalse(said("full screen", "The picture's all fuzzy, can you crank it up to proper 1080p"))
        self.assertTrue(said("full screen", "make it fill the monitor"))
        for line, text in (("press Like", "give this one a like"), ("press Like", "I'd like to like this post"), ("like this", "tap the heart"), ("press Like", "did you like it? I do, so press like"), ("press Subscribe", "I want to subscribe to this channel, can you do it for me?")):
            self.assertTrue(said(line, text), text)

    def test_the_same_wish_said_twice_is_one(self) -> None:
        self.assertFalse(meant.a_longer_task("Can you show me the lamps section? I need to find some lamps.", ["search for lamps"]))
        self.assertTrue(meant.a_longer_task("Show me the lamps. Then find a bottle.", ["search for lamps"]))
        self.assertTrue(meant.a_longer_task("Search for a bottle here. Tell me the price of each bottle.", ["search for bottle"]))

    def test_their_words_decide_what_the_ai_is_careless_with(self) -> None:
        o = mock.Mock(elements=[], texts=[], page_address="")
        with mock.patch.object(onpage, "player", return_value=False):
            for line, text, right in (("sort by price low to high", "could you put the dearest at the top", "sort by price high to low"), ("sort by price high to low", "cheapest first", "sort by price low to high"),
                                      ("add it to the cart", "actually we need three", "set the quantity to 3"), ("add it to the cart", "put three of them in the cart", "add 3 of these to the cart"),
                                      ("add it to the cart", "I'll have it", "add it to the cart"), ("open the cheapest one", "put the cheapest at the top", "sort by price low to high")):
                self.assertEqual(right, meant.Meant._in_their_words(line, text, o), text)
            o.elements = [mock.Mock(kind="link"), mock.Mock(kind="link")]
            for e, name in zip(o.elements, ("Profile", "Notifications"), strict=True):
                e.name = name
            for line, text, right in (("go to Profile", "Show me the notifications on my account, please.", "press Notifications"), ("go to Profile", "show me my profile", "go to Profile"),
                                      ("go back to the results", "I need to go back to page 2", "page 2"), ("go back to the results", "Take me back to the main page, where we first landed", "go to the home page"),
                                      ("go back to the results", "back to the list please", "go back to the results")):
                self.assertEqual(right, meant.Meant._in_their_words(line, text, o), text)
        self.assertFalse(meant.a_longer_task("Can you show me some lamps? I need to find a new one for my desk.", ["search for lamps"]))
        self.assertFalse(meant.Meant._was_said("save this video", "good stuff, I want all their videos"))
        self.assertTrue(meant.Meant._was_said("save this video", "keep it for tonight"))

    def test_a_fact_is_read_and_not_looked_for_by_pressing(self) -> None:
        for text, right in (("What day did this news piece come out?", True), ("What's the price tag on those bridge repairs?", True), ("who wrote this", True), ("is there anything new", False), ("what's new in my inbox", False)):
            self.assertEqual(right, bool(meant._A_FACT.search(text)), text)
        self.assertTrue(meant._MINE.search("how many people messaged me"))
        self.assertFalse(meant._MINE.search("tell me when it was published"))
        said = meant.Meant._was_said
        self.assertFalse(said("search for River stone lamp", "take me to the page of the lamp with the lowest price"))
        self.assertTrue(said("search for lamp", "I'm after some lamps"))
        self.assertFalse(said("start again from the beginning", "I need to go back ten seconds and watch that part again."))
        self.assertTrue(said("start again from the beginning", "play it again"))
        self.assertFalse(said("go to 0:00", "I want to go to the very first page where all the videos are listed"))

    def test_how_many(self) -> None:
        for text, n in (("actually we need three", "3"), ("make that five please", "5"), ("I'll take two of these", "2"), ("we need three lamps and a table", None), ("I need three days", None), ("we need to talk", None)):
            m = meant._SO_MANY.fullmatch(onpage.in_figures(text))
            self.assertEqual(n, m["n"] if m else None, text)

    def test_posts_from_somebody(self) -> None:
        for text in ("follow updates from Birch Slowman", "subscribe to posts from Birch Slowman", "follow Birch Slowman"):
            order = onsite.read(text)
            self.assertEqual(("follow", "Birch Slowman"), (order.args["what"], order.args["name"]) if order else None, text)

    def test_the_first_one_is_no_filter(self) -> None:
        for name, right in (("4 stars & up", True), ("Under ₹500", True), ("Clay lamp", False), ("Tiny night lamp", False), ("Salt and pepper", False)):
            self.assertEqual(right, bool(onsite.A_FILTER.fullmatch(name)), name)
        for said, do in (("open the first result", None), ("first page", "turn"), ("next results", "turn"), ("show me the rest of the post", "unfold"), ("is that all, or are there more", "turn"), ("turn the page", "turn")):
            self.assertEqual(do, (o := onsite.read(said)) and o.do, said)

    def test_a_number_the_page_does_not_know_is_typed_in(self) -> None:
        def page(words: str, value: str = "") -> screen.Observation:
            box = screen.Element(1, "edit", "Tracking number", Rect(300, 300, 600, 330), value=value, editable=True)
            whole = Rect(0, 0, 1000, 800)
            return screen.Observation(winapi.WindowInfo(7, "Parcels", "Chrome_WidgetWin_1", "msedge.exe", 1), whole, whole, [box], "", texts=[(Rect(300, 400, 700, 420), words)])

        said = "where is my parcel, the number is SP 4471902"
        self.assertTrue(meant.to_be_typed(said, page("Follow your parcel")))
        self.assertFalse(meant.to_be_typed(said, page("SP4471902 arrives on Monday")))
        self.assertFalse(meant.to_be_typed("when does my parcel come", page("Follow your parcel")))
        self.assertFalse(meant.to_be_typed(said, page("Follow your parcel", "SP 4471902")))

    def test_the_search_of_the_site_comes_before_the_web(self) -> None:
        typed = ["clicked “What”", 'typed "remote python jobs" into edit \'What\'; clicked “Search jobs”']
        self.assertTrue(tasker.searched_here("remote python jobs", typed, "search for remote python jobs and save two"))
        self.assertFalse(tasker.searched_here("remote python jobs", typed, "search Google for remote python jobs"))
        self.assertFalse(tasker.searched_here("weather in Mysore", typed, "save two jobs and tell me the weather"))
        self.assertFalse(tasker.searched_here("remote python jobs", ["clicked “What”"], "find remote python jobs"))

    def test_how_many_go_into_the_cart(self) -> None:
        self.assertIsNone(onpage.read("order three of these lamps"))
        for said, many, name in (("add three pieces of this lamp to my cart", 3, ""), ("add 3 lamps to my cart", 3, ""), ("add 7 Up to the cart", None, "7 Up"), ("add the Maple Leaf lamp to the cart", None, "Maple Leaf lamp")):
            order = onsite.read(said)
            assert order is not None
            self.assertEqual((many, name), (order.args.get("many"), order.args["name"]), said)

    def test_a_report_without_a_deed_is_not_passed_on(self) -> None:
        self.assertEqual("", talk.tidy("Sorted the results by view count.", "could you sort these by views?"))
        self.assertEqual("Added in 1998, it was new.", talk.tidy("Added in 1998, it was new.", "tell me about it"))

    def test_numbers_stay_as_they_were_said(self) -> None:
        said = meant.Meant._was_said
        self.assertFalse(said("go forward 5 seconds", "jump to the video that comes right after this one"))
        self.assertFalse(said("set the quality to 720p", "I need it in sharp 1080p"))
        self.assertTrue(said("go to 2:30", "take me to two minutes and thirty seconds"))
        self.assertTrue(said("go back 15 seconds", "I missed that bit"))
        self.assertFalse(meant.a_longer_task("remove that offer, I don't want to sign up for the list", ["close the pop-up"]))
        self.assertTrue(meant.a_longer_task("sign up for the list", ["press Join"]))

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


    def test_a_sentence_never_starts_itself_again(self) -> None:
        """The page had a control for sorting, but not the choice that was wanted: the same sentence was begun again without end."""
        doer = mock.Mock(_means=("put the shiny ones first", ("sort by shine",)), _not_for_page="")
        self.assertTrue(meant.Meant.is_for_page(doer, "put the shiny ones first"))
        doer._not_for_page = "put the shiny ones first"
        self.assertFalse(meant.Meant.is_for_page(doer, "put the shiny ones first"))
        doer._parts.return_value, doer._made_of_a_wish.return_value = ["sort by shine"], True
        doer._page_way.return_value = mock.Mock(side_effect=onpage.NotHere)
        result = onpage.OnPage._on_page(doer, "put the shiny ones first", mock.Mock(), [])
        self.assertFalse(result.success)
        self.assertIn("I do not see one on this page", result.summary)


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
