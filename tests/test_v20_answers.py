"""What goes to an API, what comes back, and what is made of it: the habits of each service, played by a server of our own."""

import json
import unittest
from typing import Any

from skyagent import answers, tasker, taskbrain
from skyagent.groq import GroqError
from tests.test_v15_production import FORM, Service, WithService

STEP = {"seen": "The list is there.", "action": "click", "number": 4}


def said(text: str, finish: str = "stop") -> tuple[int, dict[str, Any]]:
    return 200, {"choices": [{"finish_reason": finish, "message": {"content": text}}]}


class Reading(unittest.TestCase):
    def read(self, text: str) -> dict[str, Any] | None:
        return answers.read(text, tasker.FORM)

    def test_the_habits_of_the_models(self) -> None:
        words = json.dumps(STEP)
        for text in (
            words, f"```json\n{words}\n```", f"I look at {{the list}} first.\n{words}\nThen I go on.", words.replace("}", ",}"), str(STEP), f"[{words}]",
            json.dumps({"answer": STEP}), json.dumps({"action": STEP}), json.dumps({"response": words}),
            json.dumps({"name": "click", "arguments": {"seen": "The list is there.", "number": 4}}),
            json.dumps({"tool": "click", "input": json.dumps({"seen": "The list is there.", "number": "4"})}),
            json.dumps([{"type": "function", "function": {"name": "click", "arguments": json.dumps({"seen": "The list is there.", "number": 4})}}]),
            "<tool_call>\n<function=click>\n<parameter=seen>\nThe list is there.\n</parameter>\n<parameter=number>\n4\n</parameter>\n</function>\n</tool_call>",
            '<invoke name="click"><parameter name="seen">The list is there.</parameter><parameter name="number">4</parameter></invoke>',
            "<tool_call>click\n<arg_key>seen</arg_key>\n<arg_value>The list is there.</arg_value>\n<arg_key>number</arg_key>\n<arg_value>4</arg_value>\n</tool_call>",
            json.dumps({**STEP, "action": "Click.", "number": "[4]"}),
        ):  # fmt: skip
            with self.subTest(text[:60]):
                self.assertEqual(self.read(text), STEP)

    def test_lists_as_text(self) -> None:
        ahead = [{"action": "type", "name": "Town", "text": "Mysore"}]
        self.assertEqual((self.read(json.dumps({**STEP, "then": json.dumps(ahead)})) or {})["then"], ahead)
        self.assertEqual((self.read(json.dumps({**STEP, "then": ahead[0]})) or {})["then"], ahead)
        self.assertEqual((self.read(json.dumps({**STEP, "then": ""})) or {})["then"], [])

    def test_code_keeps_its_lines_and_brackets(self) -> None:
        code = "def f(x):\n    return {'a': [x]}  # it's \"fine\""
        self.assertEqual((self.read(json.dumps({"action": "type", "number": 3, "text": code})) or {})["text"], code)
        self.assertEqual((self.read('{"action": "type", "number": 3, "text": "a = {1}\n    b"}') or {})["text"], "a = {1}\n    b")

    def test_what_is_not_clear_is_not_guessed(self) -> None:
        for text, why in (
            ("I would click the button.", "not a JSON object"), ("{the list}", "no JSON object with the wanted parts"), ('{"seen": "x", "number": 4}', '"action" is missing'),
            ('{"action": "tap", "number": 4}', '"action" is "tap", but it has to be one of: click, type'), ('{"action": "click", "number": 4', "no JSON object"), ("", "not a JSON object"),
        ):  # fmt: skip
            with self.subTest(text):
                self.assertIsNone(self.read(text))
                self.assertIn(why, answers.faults(text, tasker.FORM))

    def test_the_first_that_fits_counts(self) -> None:
        self.assertEqual(self.read('{"action": "tap"} {"action": "wait"} {"action": "click"}'), {"action": "wait"})

    def test_the_form_for_the_service(self) -> None:
        form = answers.schema({**tasker.FORM, "_told": {}})
        self.assertEqual((form["required"], form["additionalProperties"]), (list(tasker.FORM["properties"]), False))
        inner = form["properties"]["then"]["items"]
        self.assertEqual((inner["required"], inner["additionalProperties"]), (["action", "name", "text"], False))
        self.assertNotRegex(json.dumps(form), "maxLength|maximum|minimum|maxItems|example|_told")
        self.assertIn("maxLength", json.dumps(tasker.FORM), "the form itself stays as it was")


class Asking(WithService):
    def test_each_service_holds_its_model_to_the_form(self) -> None:
        for service in ("claude", "openai", "grok", "nvidia"):
            Service.got.clear()
            self.ask(service)
            body = Service.got[0][2]
            held = body["output_config"]["format"]["schema"] if service == "claude" else body["response_format"]["json_schema"]["schema"]
            self.assertEqual(held, {**FORM, "additionalProperties": False}, service)
            system = body["system"][0]["text"] if service == "claude" else body["messages"][0]["content"]
            self.assertIn("Answer only with one JSON object", system, "and it is said in words too")

    def test_a_service_without_forms_is_asked_so_only_once(self) -> None:
        for service in ("claude", "nvidia"):
            Service.plan, Service.got = [(400, {"error": "unknown parameter"})], []
            for _ in range(2):
                self.assertEqual(self.ask(service), {"answer": "Seat L5"})
            self.assertEqual(["format" in b.get("output_config", {}) or "response_format" in b for *_, b in Service.got], [True, False, False])

    def test_a_form_that_leaves_nothing(self) -> None:
        for service, empty in (("claude", (200, {"stop_reason": "schema_enforcement_failed", "content": []})), ("openai", said(""))):
            Service.plan, Service.got = [empty], []
            self.assertEqual(self.ask(service), {"answer": "Seat L5"})
            self.assertEqual(len(Service.got), 2)

    def test_it_is_told_what_was_wrong(self) -> None:
        Service.plan = [said('{"answer": "Seat 5"}'), said("Seat L5, I think")]
        self.assertEqual(self.ask("openai"), {"answer": "Seat L5"})
        second, third = (b["messages"] for *_, b in Service.got[1:])
        self.assertEqual([m["role"] for m in second], ["system", "user", "assistant", "user"])
        self.assertIn('"answer" is "Seat 5", but it has to be one of: Seat L5, Seat U2, none', second[-1]["content"])
        self.assertEqual((len(third), "not a JSON object" in third[-1]["content"]), (4, True), "only the last fault, not a growing talk")

    def test_after_three_it_gives_up_and_says_why(self) -> None:
        Service.plan = [said("Seat L5")] * 9
        with self.assertRaisesRegex(GroqError, "no usable answer: it is not a JSON object"):
            self.ask("grok")
        self.assertEqual(len(Service.got), 3)

    def test_half_an_answer_is_dropped(self) -> None:
        Service.plan = [said('{"answer": "Seat', "length")]
        self.assertEqual(self.ask("openai", most=100), {"answer": "Seat L5"})
        first, second = (b for *_, b in Service.got)
        self.assertIn("was cut off", second["messages"][-1]["content"])
        self.assertEqual([m["role"] for m in second["messages"]], ["system", "user", "user"])
        self.assertGreater(second["max_completion_tokens"], first["max_completion_tokens"])

    def test_pictures_in_the_words_of_each_service(self) -> None:
        asked = [{"role": "system", "content": "Choose."}, {"role": "user", "content": "Which seat?", "picture": "QUJD"}]
        for service in ("claude", "nvidia"):
            Service.got.clear()
            self.mind(service).decide(asked, FORM, lambda: False)
            told = Service.got[0][2]["messages"][-1]["content"]
            self.assertEqual([p["type"] for p in told], ["text", "image" if service == "claude" else "image_url"], "the words first")
            self.assertIn("QUJD", json.dumps(told))
        self.assertEqual(taskbrain._for_ollama(asked[1]), {"role": "user", "content": "Which seat?", "images": ["QUJD"]})


if __name__ == "__main__":
    unittest.main()
