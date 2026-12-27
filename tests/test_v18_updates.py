"""New versions of the program itself, and the choice of a model by its name. Nothing is installed or started."""

import base64
import hashlib
import http.server
import json
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from skyagent import agent as agents
from skyagent import config, guard, product, taskbrain, updates
from skyagent.config import Settings
from skyagent.groq import GroqError
from skyagent.inputs import Control
from tests.test_offline import FakeHost
from tests.test_v15_production import Service, WithService

SECRET = Ed25519PrivateKey.generate()
OTHER = Ed25519PrivateKey.generate()
SETUP = b"MZ made up" * 5000


def public(secret: Ed25519PrivateKey) -> bytes:
    return secret.public_key().public_bytes_raw()


class Place(http.server.BaseHTTPRequestHandler):
    """Where new versions lie."""

    files: dict[str, bytes] = {}
    asked: list[str] = []

    def log_message(self, *_: Any) -> None:
        pass

    def do_GET(self) -> None:
        self.asked.append(self.path)
        raw = self.files.get(self.path)
        self.send_response(404 if raw is None else 200)
        self.send_header("Content-Length", str(len(raw or b"")))
        self.end_headers()
        self.wfile.write(raw or b"")


class Updates(unittest.TestCase):
    def setUp(self) -> None:
        Place.files, Place.asked = {}, []
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Place)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.at = f"http://127.0.0.1:{server.server_port}"
        home = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.started: list[list[str]] = []
        for what in (mock.patch.object(updates, "FEED", self.at + "/update.json"), mock.patch.object(updates, "keys", lambda: [public(SECRET)]), mock.patch.object(product, "data_dir", lambda: self.home),
                     mock.patch.object(product, "INSTALLED", True), mock.patch.object(product, "VERSION", "0.16.0"), mock.patch.object(updates.subprocess, "Popen", lambda command, **_: self.started.append(command)),
                     mock.patch.object(config, "SETTINGS_FILE", self.home / "settings.json")):
            what.start()
            self.addCleanup(what.stop)

    def publish(self, version: str = "0.17.0", secret: Ed25519PrivateKey = SECRET, setup: bytes = SETUP, **other: Any) -> None:
        told = {"app": product.NAME, "version": version, "url": self.at + "/setup.exe", "size": len(SETUP), "sha256": hashlib.sha256(SETUP).hexdigest(), "notes": "Quicker", **other}
        text = json.dumps(told)
        Place.files = {"/setup.exe": setup, "/update.json": json.dumps({"signed": text, "signature": base64.b64encode(secret.sign(text.encode())).decode()}).encode()}

    def loaded(self) -> updates.Update:
        found = updates.look()
        assert found is not None
        updates.get(found)
        return found

    def test_which_version_is_newer(self) -> None:
        for version, good in (("0.16.1", True), ("0.17", True), ("1.0.0", True), ("0.16.0", False), ("0.16", False), ("0.9.9", False), ("newest", False), ("0.17.0-x", False), ("", False)):
            self.assertEqual(updates.newer(version), good, version)

    def test_a_new_version_is_found_loaded_and_installed(self) -> None:
        self.publish()
        found = self.loaded()
        self.assertEqual((found.version, found.notes), ("0.17.0", "Quicker"))
        self.assertEqual(updates.waiting(), found)
        updates.install(found, again=True)
        [command] = self.started
        self.assertIn("/UPDATE=1", command)
        self.assertTrue(any(part.startswith("/AGAIN=") for part in command))
        self.assertEqual(Path(command[0]).read_bytes(), SETUP)
        with mock.patch.object(product, "VERSION", "0.17.0"):
            self.assertIn("I am version 0.17.0 now. New:\nQuicker", updates.news())
            self.assertEqual(updates.news(), "")
            self.assertIsNone(updates.waiting())
        self.assertEqual(list(updates.folder().iterdir()), [], "the installer is not kept")

    def test_nothing_new(self) -> None:
        self.assertIsNone(updates.look(), "nothing was published yet")
        for version in ("0.16.0", "0.15.0"):
            self.publish(version)
            self.assertIsNone(updates.look(), "never something older")

    def test_only_what_is_signed(self) -> None:
        self.publish(secret=OTHER)
        self.assertRaises(ValueError, updates.look)
        self.publish()
        note = json.loads(Place.files["/update.json"])
        for changed in ({**note, "signed": note["signed"].replace("0.17.0", "0.18.0")}, {**note, "signature": ""}, {**note, "signature": "?"}, {"signed": note["signed"]}, [], {}):
            Place.files["/update.json"] = json.dumps(changed).encode()
            self.assertRaises(ValueError, updates.look)
        for other in ({"app": "Maple"}, {"url": "http://maple.example.com/setup.exe"}, {"url": "file:///c:/x.exe"}, {"size": "9"}, {"size": 0}, {"sha256": "12"}):
            self.publish(**other)
            self.assertRaises(ValueError, updates.look)
        self.assertNotIn("/setup.exe", Place.asked)

    def test_another_installer_in_its_place(self) -> None:
        self.publish(setup=b"XX" + SETUP[2:])
        found = updates.look()
        assert found is not None
        self.assertRaises(ValueError, updates.get, found)
        self.assertIsNone(updates.waiting())

    def test_a_file_changed_on_the_disk_is_not_started(self) -> None:
        self.publish()
        found = self.loaded()
        updates._file(found).write_bytes(b"XX" + SETUP[2:])
        self.assertRaises(ValueError, updates.install, found, True)
        self.assertEqual(self.started, [])
        updates.get(found)
        self.assertEqual(updates._file(found).read_bytes(), SETUP, "loaded once more")
        state = updates.folder() / "state.json"
        state.write_text(state.read_text().replace("0.17.0", "0.18.0"))
        self.assertIsNone(updates.waiting(), "nor is a changed note believed")

    def test_without_a_key_it_only_tells(self) -> None:
        self.publish(secret=OTHER)
        with mock.patch.object(updates, "keys", lambda: []):
            found = updates.look()
            assert found is not None
            self.assertEqual((found.version, found.url), ("0.17.0", ""))
            self.assertIsNone(updates.waiting())

    def test_at_the_next_start_but_not_for_ever(self) -> None:
        self.assertFalse(updates.at_start())
        self.publish()
        found = self.loaded()
        Settings(updates="ask").save()
        self.assertFalse(updates.at_start(), "the user wants to be asked")
        Settings().save()
        self.assertTrue(updates.at_start())
        self.assertIn("did not work", updates.news())
        self.assertTrue(updates.at_start())
        self.assertFalse(updates.at_start(), "twice is enough")
        self.assertTrue(updates.tired(found))
        self.assertIn("by hand", updates.news())
        self.assertEqual(len(self.started), 2)
        with mock.patch.object(product, "INSTALLED", False):
            self.assertFalse(updates.possible())

    def test_the_outer_process_ends_when_the_installer_runs(self) -> None:
        self.publish()
        self.loaded()
        Settings().save()
        with mock.patch.object(guard, "_only_one", lambda: True), mock.patch.object(guard.subprocess, "Popen", lambda command, **_: self.started.append(command)):
            self.assertEqual(guard.watch(), 0)
        self.assertEqual(len(self.started), 1, "only the installer, not the program")

    def test_a_start_while_it_is_being_replaced(self) -> None:
        kernel = mock.Mock(OpenMutexW=mock.Mock(return_value=7))
        wanted = product.data_dir() / "updates" / "again"
        wanted.parent.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(guard.winapi, "kernel32", kernel), mock.patch.object(guard, "_only_one", mock.Mock(side_effect=AssertionError("it holds the mark"))):
            self.assertEqual(guard.watch(), 0)
            self.assertTrue(wanted.is_file(), "the installer starts it when it is ready")
            kernel.OpenMutexW.return_value = None
            self.assertFalse(guard._being_replaced())

    def test_update_yourself(self) -> None:
        host: Any = FakeHost(True)
        host.update = mock.Mock()
        agent = agents.Agent(Settings(), host)
        for said, meant in (("update yourself", True), ("check for updates for you", True), ("is there a new version of sky", True), ("please update sky agent", True), ("check for updates", False), ("update windows", False), ("update the table", False)):
            host.update.reset_mock()
            self.assertEqual(agent._update(said) is not None, meant, said)
            self.assertEqual(host.update.called, meant)
        self.assertTrue(agent.run("update yourself", Control()).success)


class Models(WithService):
    """After the key comes the model: one of the list, or any other by its name."""

    def exact(self, model: str, service: str = "openai") -> taskbrain.TaskBrain:
        return taskbrain.TaskBrain(model, True, "test-key", service, self.address, exact=True)

    def ask_exact(self, model: str) -> dict[str, Any]:
        from tests.test_v15_production import ASKED, FORM

        return self.exact(model).decide(ASKED, FORM, lambda: False)

    def test_the_name_as_it_was_typed_or_copied(self) -> None:
        for typed, name in ((" gpt-9-maple ", "gpt-9-maple"), ('model="claude-maple-5"', "claude-maple-5"), ('"model": "maple/leaf-3:free",', "maple/leaf-3:free"), ("model_id: ft:gpt-9:maple::a1", "ft:gpt-9:maple::a1"),
                            ("two words", ""), ("", ""), ("a", ""), ("x" * 300, ""), ("<b>x</b>", ""), ("model", "model")):
            self.assertEqual(taskbrain.model_name(typed), name, typed)

    def test_the_chosen_model_and_no_other(self) -> None:
        self.assertEqual(self.ask_exact("gpt-9-maple"), {"answer": "Seat L5"})
        self.assertEqual([b["model"] for _, _, b in Service.got], ["gpt-9-maple"])
        Service.got.clear()
        Service.plan = [(404, {"error": {"message": "The model does not exist"}})]
        with self.assertRaises(GroqError) as fault:
            self.ask_exact("gpt-9-mapel")
        self.assertIn("no model “gpt-9-mapel”", str(fault.exception))
        self.assertIn("does not exist", str(fault.exception))
        self.assertEqual(len(Service.got), 1, "no other, perhaps dearer, model is asked instead")

    def test_a_model_that_does_not_take_the_questions(self) -> None:
        Service.plan = [(400, {"error": {"message": "This key test-key is for pictures only"}})] * 4
        with self.assertRaises(GroqError) as fault:
            self.ask_exact("maple-pictures")
        self.assertIn("does not take my questions", str(fault.exception))
        self.assertNotIn("test-key", str(fault.exception), "the key is never shown")

    def test_automatic_goes_on_with_another_one(self) -> None:
        Service.plan = [(404, {})]
        self.assertEqual(self.ask("openai"), {"answer": "Seat L5"})
        self.assertEqual(len({b["model"] for _, _, b in Service.got}), 2)

    def test_the_list_of_a_key(self) -> None:
        Service.models = [{"id": "gpt-9-maple", "created": 9}, {"id": "gpt-8", "created": 8}, {"id": "gpt-8", "created": 8}]
        self.assertEqual(self.exact("").look(), (["gpt-9-maple", "gpt-8"], ""))
        Service.models = []
        self.assertEqual(self.exact("").look(), ([], "list"))
        for answer in ((401, "", 0.0), (400, '{"error": "Incorrect API key provided"}', 0.0)):
            with mock.patch.object(taskbrain.TaskBrain, "_post", lambda *_, told=answer: told):
                self.assertEqual(self.exact("").look(), ([], "key"))
        with mock.patch.object(taskbrain.TaskBrain, "_post", lambda *_: (0, "URLError", 0.0)):
            self.assertEqual(self.exact("").look(), ([], "line"))

    def test_own_names_are_kept_and_belong_to_one_service(self) -> None:
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(config, "SETTINGS_FILE", Path(folder) / "settings.json"), mock.patch.object(config, "DATA_DIR", Path(folder)):
            Settings(task_ai="online", task_service="claude", task_model="claude-maple-5", claude_api_key="a", openai_api_key="b", custom_models={"claude": ["claude-maple-5"]}).save()
            s = Settings.load()
        self.assertEqual(s.own_models("claude"), ["claude-maple-5"])
        mind = taskbrain.choose(s)
        assert mind is not None
        self.assertEqual((mind.model, mind.exact), ("claude-maple-5", True))
        s.task_service = "openai"  # the model of Claude is not asked for at ChatGPT
        mind = taskbrain.choose(s)
        assert mind is not None
        self.assertEqual((mind.model.startswith("gpt-"), mind.exact), (True, False))
        s.custom_models = {"claude": "broken"}  # type: ignore[dict-item]
        self.assertEqual(s.own_models("claude"), [])


if __name__ == "__main__":
    unittest.main()
