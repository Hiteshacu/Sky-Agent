"""Version 0.15: "open YouTube and play some funny song" plays something, and Sky says so only if it sees that."""

from __future__ import annotations

import unittest
from typing import Any
from unittest import mock

from skyagent import instant, media, offline, screen, winapi
from skyagent.winapi import Rect

HOME = "https://www.youtube.com/results?search_query=mango"


def page(*things: tuple[str, str, str, int], url: str = HOME, title: str = "mango - YouTube", texts: tuple[tuple[str, int], ...] = ()) -> screen.Observation:
    """(kind, name, address, top)"""
    whole = Rect(0, 0, 1200, 900)
    elements = [screen.Element(1, "edit", "Address and search bar", Rect(100, 5, 900, 35), value=url, editable=True), screen.Element(2, "document", title, Rect(0, 60, 1200, 900))]
    elements += [screen.Element(i, kind, name, Rect(50, top, 650, top + 30), value=link or None) for i, (kind, name, link, top) in enumerate(things, 3)]
    return screen.Observation(winapi.WindowInfo(7, title, "Chrome_WidgetWin_1", "msedge.exe", 1), whole, whole, elements, "", texts=[(Rect(50, top, 200, top + 15), text) for text, top in texts])


LIST = page(
    ("link", "Home", "https://www.youtube.com/", 70),
    ("link", "Buy a mango machine", "https://www.googleadservices.com/pagead/aclk?x=1", 150),
    ("link", "3:34", "https://www.youtube.com/watch?v=aa", 330),
    ("link", "The Mango Song by Laughing Leaf 1.2M views 2 years ago 3 minutes, 34 seconds", "https://www.youtube.com/watch?v=aa&pp=1", 330),
    ("link", "Laughing Leaf", "https://www.youtube.com/@leaf", 370),
    ("link", "Mix of everything", "https://www.youtube.com/watch?v=zz&list=RDzz", 420),
    ("link", "My Goat Song", "https://www.youtube.com/watch?v=bb", 520),
)


class Sentences(unittest.TestCase):
    def meant(self, text: str) -> Any:
        commands = instant.parse(text)
        return [(c.args.get("what"), c.args.get("site")) if c.action == "play" else c.action for c in commands] if commands else None

    def test_what_and_where(self) -> None:
        for text, what, site in (
            ("open YouTube and play some, a funny comedy song", "funny comedy song", "youtube"),
            ("open YouTube and play some funny comedy song, select one and play it", "funny comedy song", "youtube"),
            ("open youtube, search for comedy songs and play the first one", "comedy songs", "youtube"),
            ("open youtube, search for comedy songs, select any one and play", "comedy songs", "youtube"),
            ("open Spotify and play jazz", "jazz", "spotify"),
            ("play lofi on YouTube Music", "lofi", "youtube music"),
            ("play salt and pepper song", "salt and pepper song", "youtube"),
            ("can you please play some music on youtube", "popular music", "youtube"),
        ):
            self.assertEqual(self.meant(text), [(what, site)], text)
        self.assertEqual(self.meant("open spotify and play jazz and increase the volume"), [("jazz", "spotify"), "press"])

    def test_something_else_is_meant(self) -> None:
        for text in ("play it", "play again", "play chess with me", "play a game", "watch this", "play a comedy movie on Netflix", "open Netflix and play a comedy movie", "I play football on Sundays", "my son plays songs all day"):
            self.assertIsNone(self.meant(text), text)
        self.assertEqual([self.meant(t) for t in ("play the third one", "play music", "put on the lights", "play it in full screen")], [["click_nth"], ["media"], ["turn"], ["full_video"]])
        self.assertEqual([s.kind for s in offline.understand("play a funny song and tell me a joke").steps], ["desktop", "talk"])


class Results(unittest.TestCase):
    def test_no_advertisement_no_menu_and_each_once(self) -> None:
        self.assertEqual([media.title(e) for e in media.found(LIST)], ["The Mango Song", "My Goat Song"])
        marked = page(("link", "Fine mangoes today", "https://www.youtube.com/watch?v=ad", 200), ("link", "The Mango Song", "https://www.youtube.com/watch?v=aa", 500), texts=(("Sponsored", 180),))
        self.assertEqual([e.name for e in media.found(marked)], ["The Mango Song"])
        self.assertEqual(media.found(page(("link", "Sign in to go on", "https://accounts.google.com/x", 200))), [])

    def test_the_one_that_was_named(self) -> None:
        rows = media.found(LIST)
        self.assertEqual(media.choose(rows, "goat song"), rows[1])
        self.assertEqual(media.choose(rows, "funny comedy song"), rows[0])  # the site knows best what is funny


class Playing(unittest.TestCase):
    def run_it(self, *screens: screen.Observation, args: dict[str, Any] | None = None, clicked: list[str] | None = None) -> tuple[str, list[str], Any]:
        clicks: list[str] = []
        left = list(screens)

        class Sky(media.Media):
            host = mock.Mock()

            def _open_page(self, url: str, browser: Any, control: Any) -> Any:
                clicks.append(url)
                return mock.Mock(hwnd=7)

            def _click_element(self, element: screen.Element, context: Any, control: Any) -> None:
                clicks.append(element.name)

            def _until(self, test: Any, control: Any, seconds: float, status: str = "") -> Any:
                for _ in range(8):
                    now = left.pop(0) if len(left) > 1 else left[0]
                    if result := test(now):
                        return now, result
                return now, result

        sky = Sky()
        return sky._do_play(args or {"what": "mango song", "site": "youtube"}, None, mock.Mock()), clicks, sky

    def test_it_says_playing_only_when_it_plays(self) -> None:
        watch = "https://www.youtube.com/watch?v=aa"
        advert = page(("button", "Skip Ad", "", 300), url=watch)
        ready = page(("button", "Play (k)", "", 300), url=watch)
        plays = page(("button", "Pause (k)", "", 300), url=watch)
        told, clicks, _ = self.run_it(LIST, LIST, advert, ready, plays)
        self.assertEqual(told, "playing “The Mango Song” on YouTube")
        self.assertEqual([clicks[0], clicks[2:]], ["https://www.youtube.com/results?search_query=mango%20song", ["Skip Ad", "Play (k)"]])
        told, _, _ = self.run_it(LIST, LIST, page(("text", "A video", "", 300), url=watch))
        self.assertIn("I cannot see whether it plays", told)
        with self.assertRaisesRegex(media.safety.Unverified, "nothing opened"):
            self.run_it(LIST, LIST, LIST)

    def test_the_site_that_is_open_already(self) -> None:
        self.assertEqual(media._in_front(page(url="https://open.spotify.com/", title="Spotify - Web Player")), "spotify")
        self.assertEqual(media._in_front(page(url="https://www.youtube.com/", title="YouTube")), "youtube")
        self.assertEqual(media._in_front(page(url="https://maple.example/", title="Maple Leaf")), "youtube")

    def test_another_one(self) -> None:
        plays = page(("button", "Pause", "", 300), url="https://www.youtube.com/watch?v=aa")
        _, _, sky = self.run_it(LIST, LIST, plays)
        self.assertEqual(sky._played, ("mango song", "youtube", ["The Mango Song"]))
        with self.assertRaisesRegex(LookupError, "not played anything"):
            self.run_it(LIST, args={"another": True})

    def test_a_page_with_nothing_to_play(self) -> None:
        with self.assertRaisesRegex(LookupError, "nothing to play"):
            self.run_it(page(("button", "Accept all", "", 300)))
        with self.assertRaisesRegex(LookupError, "whole list"):  # then the task AI looks
            self.run_it(LIST, LIST, args={"what": "shortest video about yoga", "site": "youtube"})


if __name__ == "__main__":
    unittest.main()
