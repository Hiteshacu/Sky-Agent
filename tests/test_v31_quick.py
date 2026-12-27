"""What makes questions and orders quick: lines to the AI that stay open, and plain orders that are done while a long task runs. Only a server of this test is asked."""
from __future__ import annotations

import http.client
import http.server
import threading
import unittest
import urllib.error
import urllib.request
from types import SimpleNamespace
from typing import Any
from unittest import mock

from skyagent import instant, modes, together, wire
from skyagent.config import Settings


class Service(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    lines, hang_up = set[Any](), False

    def do_POST(self) -> None:
        Service.lines.add(self.client_address)
        told = self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(302 if self.path == "/moved" else 429 if self.path == "/busy" else 200)
        self.send_header("Retry-After", "7")
        self.send_header("Location", "https://elsewhere.example/")
        self.send_header("Content-Length", str(len(told)))
        self.end_headers()
        self.wfile.write(told)
        self.close_connection = Service.hang_up  # without a word, as services do after a while

    def log_message(self, *_: Any) -> None:
        pass


class Plain(http.client.HTTPConnection):
    """The same without a certificate."""

    def __init__(self, host: str, timeout: float, context: Any) -> None:
        super().__init__(host, timeout=timeout)


class LineTests(unittest.TestCase):
    def setUp(self) -> None:
        Service.lines, Service.hang_up = set(), False
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Service)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        for patch in (mock.patch.object(wire.http.client, "HTTPSConnection", Plain), mock.patch.object(wire.ssl, "create_default_context"),
                      mock.patch.object(wire.Lines, "_proxy", return_value="")):
            patch.start()
            self.addCleanup(patch.stop)
        self.lines = wire.Lines(mock.Mock())

    def ask(self, words: bytes = b"hello", path: str = "/") -> bytes:
        request = urllib.request.Request(f"https://127.0.0.1:{self.server.server_port}{path}", words, {"Authorization": "Bearer x"})
        with self.lines.open(request, timeout=5) as reply:
            return bytes(reply.read())

    def test_one_line_for_many_questions(self) -> None:
        self.assertEqual([self.ask(b"%d" % i) for i in range(5)], [b"0", b"1", b"2", b"3", b"4"])
        self.assertEqual(len(Service.lines), 1)

    def test_a_line_that_was_closed_is_made_anew(self) -> None:
        Service.hang_up = True
        self.assertEqual([self.ask(b"%d" % i) for i in range(4)], [b"0", b"1", b"2", b"3"])
        self.assertEqual(len(Service.lines), 4)

    def test_no_answer_is_told_as_before(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as busy:
            self.ask(b"later", "/busy")
        self.assertEqual((busy.exception.code, busy.exception.headers["Retry-After"], busy.exception.read()), (429, "7", b"later"))
        with self.assertRaises(urllib.error.HTTPError):  # the key goes to no other address
            self.ask(b"x", "/moved")
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaises(urllib.error.URLError):
            wire.Lines(mock.Mock()).open(urllib.request.Request(f"https://127.0.0.1:{self.server.server_port}/", b"x"), timeout=2)

    def test_what_is_not_https_goes_the_old_way(self) -> None:
        self.lines.open(urllib.request.Request("http://127.0.0.1:1/", b"x"), timeout=2)
        self.lines.plain.open.assert_called_once()  # type: ignore[attr-defined]


class ByHandTests(unittest.TestCase):
    def test_plain_orders_do_not_wait_for_a_long_task(self) -> None:
        agent: Any = SimpleNamespace(settings=Settings(mode=modes.DRIVE), knows=lambda c: c.args.get("name") != "purple goat")
        for words, now in {"scroll down": True, "click the first link": True, "scroll up": True, "press enter": True, "send it": False, "type hello": False, "close the browser": False}.items():
            self.assertEqual(together.Together._by_hand(agent, words, None), now, words)


class ShortWordsTests(unittest.TestCase):
    def test_short_orders_need_no_ai(self) -> None:
        for said, wanted in {
            "up fully": [("scroll", {"direction": "up", "to_end": True})], "scroll full down": [("scroll", {"direction": "down", "to_end": True})], "pull it up": [("scroll", {"direction": "up"})],
            "first one": [("click_nth", {"n": 1, "what": ""})], "the last one": [("click_nth", {"n": -1, "what": ""})],
            "open new tab of Google Chrome": [("open_app", {"name": "Google Chrome"}), ("press", {"keys": "ctrl+t"})], "open another tab in edge": [("open_app", {"name": "edge"}), ("press", {"keys": "ctrl+t"})],
            "go to the videos section": [("click_name", {"name": "videos", "kind": ""})],
        }.items():
            with self.subTest(said):
                self.assertEqual([(c.action, c.args) for c in instant.parse(said) or []], wanted)
        for said in ("pull up my mails", "one", "last"):
            self.assertNotIn("scroll", [c.action for c in instant.parse(said) or []])
            self.assertNotIn("click_nth", [c.action for c in instant.parse(said) or []])


if __name__ == "__main__":
    unittest.main()
