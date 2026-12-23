"""Offline tests for the server. The AI services are played by a function here."""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import time
import unittest
import wave
from typing import Any
from unittest import mock

import httpx
from starlette.testclient import TestClient

from server.app import build, load_config
from server.store import Store

DEVICE = "d" * 32


def sound(seconds: float = 1) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(16000)
        f.writeframes(bytes(int(seconds * 32000)))
    return out.getvalue()


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.paid_calls: list[tuple[str, dict[str, Any]]] = []
        self.asked: list[httpx.Request] = []
        self.answers: list[httpx.Response] = []
        self.store, self.config = Store(":memory:"), load_config()
        for name in ("basic", "pro"):
            self.config["plans"][name]["razorpay_plan"] = f"plan_{name}"
        self.config["plans"]["basic"]["devices"] = 2

        def play(request: httpx.Request) -> httpx.Response:
            self.asked.append(request)
            if self.answers:
                return self.answers.pop(0)
            if request.url.host == "api.razorpay.com":
                self.paid_calls.append((request.url.path, json.loads(request.content)))
                return httpx.Response(200, json={"id": f"sub_{len(self.paid_calls)}", "short_url": "https://rzp.io/i/x"})
            if "audio" in request.url.path:
                return httpx.Response(200, json={"text": "open Chrome", "segments": []})
            return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 100}, "id": "x"})

        self.http = TestClient(build(self.store, self.config, httpx.AsyncClient(transport=httpx.MockTransport(play))))
        patch = mock.patch.dict("os.environ", {"GROQ_API_KEY": "secret-groq", "GEMINI_API_KEY": "secret-gemini", "RAZORPAY_KEY_ID": "id", "RAZORPAY_KEY_SECRET": "secret-pay", "RAZORPAY_WEBHOOK_SECRET": "hook"})
        patch.start()
        self.addCleanup(patch.stop)
        self.key = self.store.new_key("basic", 31, "Asha")

    def chat(self, key: str = "", device: str = DEVICE, **body: Any) -> httpx.Response:
        body = {"model": "act", "messages": [{"role": "user", "content": "x"}], **body}
        return self.http.post("/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {key or self.key}", "X-Sky-Device": device})

    def test_a_request_goes_through_and_is_counted(self) -> None:
        reply = self.chat(max_tokens=99999, user="spy", stream=True)
        self.assertEqual(reply.json()["choices"][0]["message"]["content"], "hi")
        sent = json.loads(self.asked[0].content)
        self.assertEqual((self.asked[0].headers["authorization"], sent["model"], sent["max_completion_tokens"]), ("Bearer secret-groq", "openai/gpt-oss-120b", 4000))
        self.assertFalse({"user", "stream"} & set(sent))
        self.assertAlmostEqual(self.store.spent(1), (1000 * 0.33 + 100 * 0.71) / 1e6)
        self.assertNotIn("secret", reply.text)

    def test_who_is_let_in(self) -> None:
        self.assertEqual(self.chat(key="sky_wrong").status_code, 401)
        self.assertEqual(self.http.post("/v1/chat/completions", json={}).status_code, 401)
        self.assertEqual(self.chat(device="short").status_code, 403)
        ended = self.store.new_key("basic", -1)
        self.assertEqual(self.chat(key=ended).status_code, 402)
        self.store.change(1, active=False)
        self.assertEqual(self.chat().status_code, 401)
        self.assertEqual(self.asked, [])

    def test_device_limit(self) -> None:
        self.assertEqual([self.chat(device=c * 32).status_code for c in "abca"], [200, 200, 403, 200])
        self.store.forget_devices(1)
        self.assertEqual(self.chat(device="c" * 32).status_code, 200)

    def test_limits(self) -> None:
        self.config["plans"]["basic"]["requests_per_minute"] = 2
        self.assertEqual([self.chat().status_code for _ in range(3)], [200, 200, 429])
        other = self.store.new_key("pro", 31)
        self.store.spend(2, 0.61)
        self.assertIn("allowance", self.chat(key=other).json()["error"]["message"])
        third = self.store.new_key("pro", 31)
        self.store.spend(1, 5)
        self.assertEqual(self.chat(key=third).status_code, 503)

    def test_the_next_service_takes_over(self) -> None:
        self.answers = [httpx.Response(429, json={"error": {"message": "org_123 is out of money"}})]
        self.assertEqual(self.chat().status_code, 200)
        self.assertEqual([r.url.host for r in self.asked], ["api.groq.com", "generativelanguage.googleapis.com"])
        self.chat()  # the busy one rests for a while
        self.assertEqual(self.asked[-1].url.host, "generativelanguage.googleapis.com")
        self.answers = [httpx.Response(500)] * 9
        reply = self.chat()
        self.assertEqual((reply.status_code, "org_123" in reply.text), (503, False))

    def test_bad_requests(self) -> None:
        for body in ({"model": "gpt-9"}, {"model": "hear"}, {"messages": []}, {"messages": "x"}, {"max_tokens": "many"}):
            self.assertEqual(self.chat(**body).status_code, 400, body)
        self.assertEqual(self.chat(messages=[{"role": "user", "content": "x" * 6_100_000}]).status_code, 413)

    def test_speech(self) -> None:
        headers = {"Authorization": f"Bearer {self.key}", "X-Sky-Device": DEVICE}

        def send(data: bytes) -> httpx.Response:
            return self.http.post("/v1/audio/transcriptions", data={"model": "hear", "prompt": "Asha"}, files={"file": ("a.wav", data)}, headers=headers)

        self.assertEqual(send(sound()).json()["text"], "open Chrome")
        self.assertAlmostEqual(self.store.spent(1), 10 / 3600 * 0.04)
        self.assertEqual((send(b"nonsense").status_code, send(sound(100)).status_code), (400, 413))

    # ------------------------------------------------------------- trial and payment

    def ask(self, path: str, key: str = "", device: str = DEVICE, **body: Any) -> httpx.Response:
        headers = {"Authorization": f"Bearer {key or self.key}", "X-Sky-Device": device}
        return self.http.get(path, headers=headers) if path == "/v1/me" else self.http.post(path, json=body, headers=headers)

    def report(self, event: str, id_: str, end: float = 0, secret: str = "hook") -> int:
        body = json.dumps({"event": f"subscription.{event}", "payload": {"subscription": {"entity": {"id": id_, "current_end": end or None}}}}).encode()
        signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return self.http.post("/v1/razorpay", content=body, headers={"X-Razorpay-Signature": signature}).status_code

    def test_one_trial_for_each_pc(self) -> None:
        first = self.ask("/v1/trial", device="t" * 32)
        self.assertEqual(self.chat(key=first.json()["key"], device="t" * 32).status_code, 200)
        self.assertEqual(self.ask("/v1/trial", device="t" * 32).status_code, 403)
        self.assertEqual(self.ask("/v1/trial", device="u" * 32).status_code, 200)
        self.assertEqual(self.ask("/v1/trial", device="v" * 32).status_code, 429)  # the same internet address again

    def test_customers_behind_the_hosts_proxy_are_told_apart(self) -> None:
        def trial(n: int, passed_on: str) -> int:
            return self.http.post("/v1/trial", json={}, headers={"X-Sky-Device": f"{n:032}", "X-Forwarded-For": passed_on}).status_code

        self.assertEqual([trial(n, f"203.0.113.{n}") for n in range(5)], [200] * 5)
        self.assertEqual([trial(n, f"198.51.100.{n}, 203.0.113.9") for n in range(10, 14)], [200, 200, 200, 429])  # an invented first entry

    def test_only_so_many_trials_a_day(self) -> None:
        self.config["trials_per_day"] = 1
        self.assertEqual([self.ask("/v1/trial", device=c * 32).status_code for c in "tu"], [200, 503])

    def test_paying(self) -> None:
        now = time.time()
        ended = self.store.new_key("trial", -1)
        self.assertEqual(self.chat(key=ended).status_code, 402)
        self.assertEqual([o["plan"] for o in self.ask("/v1/me", ended).json()["offers"]], ["basic", "pro"])
        self.assertEqual(self.ask("/v1/subscribe", ended, plan="basic").json()["url"], "https://rzp.io/i/x")
        self.assertEqual(self.chat(key=ended).status_code, 402)  # a payment page is not a payment
        self.assertEqual(self.report("charged", "sub_1", now + 30 * 86400, secret="guess"), 400)
        self.assertEqual(self.chat(key=ended).status_code, 402)
        self.assertEqual(self.report("charged", "sub_1", now + 30 * 86400), 200)
        self.assertEqual(self.chat(key=ended).status_code, 200)
        info = self.ask("/v1/me", ended).json()
        self.assertEqual((info["plan"], info["renews"], info["days_left"]), ("Basic", True, 30))
        self.report("charged", "sub_1", now + 30 * 86400)  # the same report again
        self.report("charged", "sub_1", now + 9 * 86400)  # an old one, late
        self.assertEqual(self.ask("/v1/me", ended).json()["days_left"], 30)
        self.assertEqual(self.ask("/v1/subscribe", ended, plan="basic").status_code, 409)

    def test_changing_the_plan_stops_the_old_payments(self) -> None:
        now = time.time()
        self.ask("/v1/subscribe", plan="basic")
        self.report("charged", "sub_1", now + 30 * 86400)
        self.ask("/v1/subscribe", plan="pro")
        self.answers = [httpx.Response(500, json={})]
        self.assertEqual(self.report("charged", "sub_2", now + 30 * 86400), 502)  # so that the report comes again
        self.assertEqual(self.report("charged", "sub_2", now + 30 * 86400), 200)
        self.assertEqual(self.paid_calls[-1], ("/v1/subscriptions/sub_1/cancel", {"cancel_at_cycle_end": False}))
        self.assertEqual(self.report("cancelled", "sub_1"), 200)
        self.report("charged", "sub_1", now + 30 * 86400)
        self.assertEqual((self.ask("/v1/me").json()["plan"], len(self.paid_calls)), ("Pro", 3))

    def test_cancelling(self) -> None:
        self.assertEqual(self.ask("/v1/cancel").status_code, 404)
        end = time.time() + 30 * 86400
        self.ask("/v1/subscribe", plan="basic")
        self.report("charged", "sub_1", end)
        self.assertEqual(self.ask("/v1/cancel").status_code, 200)
        self.assertEqual(self.paid_calls[-1][1], {"cancel_at_cycle_end": True})
        self.assertEqual((self.ask("/v1/me").json()["renews"], self.chat().status_code), (False, 200))
        self.ask("/v1/subscribe", plan="basic")  # changed their mind: pay again only when the paid time is over
        self.assertEqual(self.paid_calls[-1][1]["start_at"], int(end))

    def test_strange_reports(self) -> None:
        self.assertEqual(self.report("charged", "sub_unknown", 9e9), 200)
        self.assertEqual(self.http.post("/v1/razorpay", content=b"x").status_code, 400)
        with mock.patch.dict("os.environ", {"RAZORPAY_WEBHOOK_SECRET": ""}):
            self.assertEqual(self.report("charged", "sub_1", 9e9, secret=""), 400)
            self.assertEqual(self.ask("/v1/subscribe", plan="basic").status_code, 400)
        self.assertEqual(self.ask("/v1/subscribe", plan="trial").status_code, 400)

    def test_no_words_or_keys_are_kept(self) -> None:
        self.chat(messages=[{"role": "user", "content": "my private words"}])
        kept = "\n".join(self.store._db.iterdump())
        self.assertNotIn("private words", kept)
        self.assertNotIn(self.key, kept)
        self.assertEqual(self.http.get("/v1/me", headers={"Authorization": f"Bearer {self.key}", "X-Sky-Device": DEVICE}).json()["plan"], "Basic")


if __name__ == "__main__":
    unittest.main()
