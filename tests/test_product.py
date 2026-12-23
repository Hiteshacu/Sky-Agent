"""Offline tests for the customer's version: it only ever talks to the product's own server."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from typing import Any
from unittest import mock

from skyagent import config, product, providers
from skyagent.config import Settings
from skyagent.groq import AuthError, Groq, GroqError, check_services


def setUpModule() -> None:
    """These tests also cover the online services, which are switched off in the product for now."""
    switch = mock.patch.object(product, "ONLINE_AI", True)
    switch.start()
    unittest.addModuleCleanup(switch.stop)

SKY = providers.Provider("Test", "https://api.example.test/v1", (), "", (), (), "")


class CustomerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sent: list[Any] = []
        self.answers: list[Any] = []

        def answer(request: Any, timeout: float) -> Any:
            self.sent.append(request)
            if self.answers:
                raise self.answers.pop(0)
            response = mock.MagicMock()
            response.__enter__.return_value = response
            response.headers.items.return_value = []
            hearing = "audio" in request.full_url
            response.read.return_value = json.dumps({"text": "open Chrome"} if hearing else {"choices": [{"message": {"content": "ok"}}]}).encode()
            return response

        for patch in (
            mock.patch.object(product, "SERVER", "https://api.example.test"),
            mock.patch.dict(providers.PROVIDERS, {"sky": SKY}),
            mock.patch("skyagent.groq._OPENER.open", side_effect=answer),
            mock.patch.dict("os.environ", {"GROQ_API_KEY": "own-groq", "NVIDIA_API_KEY": "own-nvidia"}),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        self.settings = Settings(activation_key="sky_abc", device_id="d" * 32)
        self.client = Groq(self.settings.api_key, others=self.settings.other_keys(), device=self.settings.device_id)

    def error(self, code: int, message: str) -> urllib.error.HTTPError:
        return urllib.error.HTTPError("x", code, "", {}, io.BytesIO(json.dumps({"error": {"message": message}}).encode()))  # type: ignore[arg-type]

    def test_everything_goes_to_our_server(self) -> None:
        words = [{"role": "user", "content": "x"}]
        self.client.chat(["openai/gpt-oss-120b"], words, quick=True)
        self.client.chat(["nvidia:a"], words)
        self.client.chat(["qwen/qwen3.8-27b"], [{"role": "user", "content": [{"type": "text", "text": "x"}]}], quick=True)
        self.client.chat(["openai/gpt-oss-20b"], words, extra={"tools": [{"type": "browser_search"}]})
        self.assertEqual(self.client.transcribe(b"wav", vocabulary="Asha"), "open Chrome")
        self.assertEqual({(r.host, r.get_header("Authorization"), r.get_header("X-sky-device")) for r in self.sent}, {("api.example.test", "Bearer sky_abc", "d" * 32)})
        self.assertEqual([json.loads(r.data)["model"] for r in self.sent[:4]], ["act", "think", "see", "search"])

    def test_the_customer_reads_plain_reasons(self) -> None:
        words = [{"role": "user", "content": "x"}]
        self.answers = [self.error(429, "You have used your daily allowance. It starts again at midnight UTC.")]
        with self.assertRaisesRegex(GroqError, "^You have used your daily allowance"):
            self.client.chat([], words)
        self.answers = [self.error(401, "This activation key is not valid.")]
        with self.assertRaises(AuthError):
            self.client.chat([], words)
        self.answers = [self.error(402, "Your subscription has ended.")]
        self.assertEqual(check_services(self.settings), [f"✗ {product.NAME}: Your subscription has ended."])

    def test_no_key_means_no_request(self) -> None:
        self.assertNotIn("sky", Settings().other_keys())

    def test_where_an_installed_copy_keeps_its_data(self) -> None:
        with mock.patch.object(product, "INSTALLED", True), mock.patch.dict("os.environ", {"LOCALAPPDATA": r"C:\\Users\\a\\AppData\\Local"}):
            self.assertEqual(product.data_dir().name, "Sky Agent")
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(config, "DATA_DIR", Path(folder)), \
             mock.patch.object(config, "SETTINGS_FILE", Path(folder) / "settings.json"):
            self.settings.save()
            self.assertEqual(Settings.load().activation_key, "sky_abc")


if __name__ == "__main__":
    unittest.main()
