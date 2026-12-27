"""Short orders for the page that is open: read from the words alone, and numbers compared by the program."""

from __future__ import annotations

import unittest
from typing import Any
from unittest import mock

from skyagent.inputs import Control
from skyagent import meant, onpage, onsite, screen, talk, taskbrain, tasker, winapi
from skyagent.winapi import Rect


def order(text: str) -> tuple[str, dict[str, Any]] | None:
    o = onpage.read(text) or onsite.read(text)
    return (o.do, o.args) if o else None


def page(texts: tuple[tuple[str, int, int], ...] = (), links: tuple[tuple[str, int, int], ...] = (), url: str = "https://www.barnmarket.example/x") -> screen.Observation:
    whole = Rect(0, 0, 1200, 900)
    elements = [screen.Element(1, "edit", "Address and search bar", Rect(100, 5, 900, 35), value=url, editable=True), screen.Element(2, "document", "Shop", Rect(0, 60, 1200, 900))]
    elements += [screen.Element(i, "link", name, Rect(left, top, left + 200, top + 20), value=f"{url}/{i}") for i, (name, left, top) in enumerate(links, 3)]
    return screen.Observation(winapi.WindowInfo(7, "Shop", "Chrome_WidgetWin_1", "msedge.exe", 1), whole, whole, elements, "", texts=[(Rect(left, top, left + 100, top + 15), t) for t, left, top in texts])


class Words(unittest.TestCase):
    def test_orders_for_a_player(self) -> None:
        for text, do in (("please skip", "ad"), ("skip this ad", "ad"), ("go back twenty seconds", "seek"), ("jump to 3:45", "goto"), ("take me to the 2 minute mark", "goto"), ("play it at double speed", "speed"),
                         ("turn on captions", "captions"), ("maximize the video", "full"), ("exit full screen", "full"), ("next video", "next"), ("like the video", "mark"), ("show me the comments", "show")):
            found = order(text)
            self.assertEqual(found and found[0], do, text)
        self.assertEqual([(order(t) or ("", {}))[1].get("by") for t in ("skip ahead thirty seconds", "rewind ten seconds")], [30, -10])

    def test_orders_for_shops_and_lists(self) -> None:
        for text, do, some in (
            ("next page", "turn", {"which": "next"}), ("go to page 3", "turn", {"n": 3}), ("load more posts", "turn", {"more": "load more posts"}),
            ("reject the cookies", "cookies", {"yes": False}), ("accept all cookies", "cookies", {"yes": True}), ("close this pop up", "popup", {}),
            ("open the cheapest one", "best", {"what": "price", "more": False, "open": True}), ("which of these videos has the most views", "best", {"what": "views", "more": True, "open": False}),
            ("add the second one to the cart", "cart", {"nth": 2}), ("remove the red lamp from my cart", "uncart", {"name": "red lamp"}), ("make the quantity 3", "many", {"to": 3}), ("one more", "many", {"step": 1}),
            ("choose size medium", "pick", {"of": "size", "value": "medium"}), ("like the second post", "mark", {"what": "like", "nth": 2}), ("follow Birch Slowman", "mark", {"what": "follow", "name": "Birch Slowman"}),
            ("read the reviews", "aloud", {"part": "reviews"}), ("copy the link of this page", "link", {}), ("open the second result in a new tab", "apart", {"nth": 2}),
            ("who wrote this article", "ask", {}), ("how much does this cost", "ask", {}),
        ):
            found = order(text)
            self.assertIsNotNone(found, text)
            assert found is not None
            self.assertEqual(found[0], do, text)
            self.assertEqual({k: found[1].get(k) for k in some}, some, text)

    def test_other_things_are_left_alone(self) -> None:
        for text in ("open notepad", "open YouTube", "maximize the window", "close this tab", "write an email to maple@example.com about the meeting", "what is the capital of France", "how are you", "search my files for the invoice",
                     "search the web for lemon rice", "sort the files in downloads by date", "remind me to skip lunch", "type like this video", "delete the last word", "save the document", "volume up", "page down", "I want to buy a phone",
                     "is my battery low", "make it shorter", "follow the instructions in this document", "search for hotels in Goa and book the cheapest"):
            self.assertIsNone(order(text), text)


class Numbers(unittest.TestCase):
    def test_read_as_written(self) -> None:
        for text, what, n in (("₹1,00,000", "price", 100000), ("$12.99", "price", 12.99), ("1.299,50 €", "price", 1299.5), ("1.2M views", "views", 1.2e6), ("3 lakh views", "views", 3e5), ("402 likes", "views", 402),
                              ("4.5 out of 5 stars", "rating", 4.5), ("2 days ago", "age", 172800), ("30% off", "discount", 30), ("12:05", "length", 725), ("1 hour, 2 minutes", "length", 3720)):
            self.assertEqual(onsite.value(text, what), n, text)
        for text, what in (("Maple Leaf", "price"), ("4 stars & up", "price"), ("7 left", "views")):
            self.assertIsNone(onsite.value(text, what), text)

    def test_the_number_that_stands_with_it(self) -> None:
        o = page((("₹1,798", 50, 330), ("₹899", 160, 330), ("₹4,998", 350, 330), ("₹2,499", 460, 330)), (("Clay lamp", 50, 300), ("Tall oak lamp", 350, 300)))
        found = [e for e in o.elements if e.kind == "link"]
        self.assertEqual({k: v[0] for k, v in onsite.numbers(o, found, "price").items()}, {"Clay lamp": 899, "Tall oak lamp": 2499})  # not the crossed-out one


class ByName(unittest.TestCase):
    def test_the_title_that_was_said(self) -> None:
        o = page(links=(("Lemon rice in ten minutes", 50, 300), ("Lemon cake for beginners", 50, 400), ("Paper moon lamp", 50, 500)))
        links = [e for e in o.elements if e.kind == "link"]
        self.assertEqual([e.name for e in onpage.fitting("lemon rice in 10 minutes", links, True)], ["Lemon rice in ten minutes"])
        self.assertEqual(onpage.fitting("history of trains", links, True), [])


class InPassing(unittest.TestCase):
    """What the AI makes of a sentence is read by the rules, and only what fits is done."""

    def agent(self, orders: list[str], about: bool = True, everything: bool = True) -> Any:
        a = meant.Meant.__new__(meant.Meant)
        a.settings, a.host, a.mode = mock.Mock(), mock.Mock(), "drive"
        a._answers, a.knows, a._thinks = [], lambda _: False, lambda: True
        a.unfinished = mock.Mock(work=None)
        links = (("Clay lamp", 50, 300), ("Tall oak lamp", 350, 300), ("My orders", 700, 80))
        a._observe = a._look_once = lambda: page((("Our bakery opens at six", 50, 330),), links)
        mind = mock.Mock(service="nvidia")
        mind.decide.return_value = {"about_this_page": about, "orders": orders, "that_is_all": everything}
        patch = mock.patch.object(taskbrain, "talker", lambda _: mind)
        patch.start()
        self.addCleanup(patch.stop)
        return a

    def orders(self, said: str, *orders: str, **how: bool) -> tuple[str, ...]:
        found: tuple[str, ...] = self.agent(list(orders), **how)._orders_for(said, Control())
        return found

    def test_orders_are_read_loosely(self) -> None:
        self.assertEqual(self.orders("what have I bought here", "press My orders"), ("press: My orders",))
        self.assertEqual(self.orders("the clay one please", "open Clay lamp"), ("open Clay lamp",))
        self.assertEqual(self.orders("who wrote that", "answer"), ("answer: who wrote that",))
        self.assertEqual(self.orders("lower please", "scroll down"), ("scroll down",))

    def test_nothing_is_guessed(self) -> None:
        self.assertEqual(self.orders("the goat one", "open the second result"), ())  # nobody said "second"
        self.assertEqual(self.orders("the second is nice", "open the second result"), ("open the second result",))
        self.assertEqual(self.orders("I am tired", "answer"), ())  # that is no question
        self.assertEqual(self.orders("format the disk please", "format drive C", "delete all files"), ())  # no order for a page

    def test_other_things_and_longer_tasks_go_on_as_before(self) -> None:
        self.assertEqual(self.orders("it will rain tomorrow", about=False), ())
        self.assertEqual(self.orders("fill this in and book it", "press My orders", everything=False), ())

    def test_when_the_ai_is_asked(self) -> None:
        a = self.agent([])
        for said, asked in (("bigger please", True), ("the clay one looks nice", True), ("send me back to the list", True), ("how are you", False), ("write an email to maple@example.com", False),
                            ("remind me to buy a lamp", False), ("scroll down", False), ("open notepad", False), ("stop", False)):
            self.assertIs(a._said_in_passing(said), asked, said)

    def test_small_talk_does_not_say_that_it_did_something(self) -> None:
        for claim in ("I've liked the bakery post for you.", "Skipped the discount offer.", "Okay, blocked the banner.", "The prompt has been dismissed."):
            self.assertEqual(talk.tidy(claim, "I like the bakery post"), "", claim)
        self.assertEqual(talk.tidy("It has been translated into 50 languages.", "is that book known abroad"), "It has been translated into 50 languages.")

    def test_a_click_that_others_see_must_be_wished_for(self) -> None:
        def button(name: str) -> screen.Element:
            return screen.Element(1, "button", name, Rect(0, 0, 10, 10))

        self.assertTrue(tasker.nobody_wished(button("Follow"), "find the price of the lamp"))
        self.assertTrue(tasker.nobody_wished(button("Like"), "open the post about bread"))
        self.assertFalse(tasker.nobody_wished(button("Follow"), "follow Maple Leaf"))
        self.assertFalse(tasker.nobody_wished(button("Like"), "give it a thumbs up"))
        self.assertFalse(tasker.nobody_wished(button("Following feed"), "open the feed"))


if __name__ == "__main__":
    unittest.main()
