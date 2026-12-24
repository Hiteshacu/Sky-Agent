"""What an AI answered, made into something the program can act on.

Every service and model has habits of its own: the object stands in a code fence or behind a sentence, a list comes as a
text, the parts are written as tags, the step is wrapped into a "tool call". What was meant is clear in all of these, so it
is read instead of asked for again. What is not clear is never guessed: then ``faults`` says exactly what is wrong, and the
AI gets that sentence and answers once more (taskbrain.py).
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterator, Mapping
from typing import Any

MAY_BE_MISSING = re.compile(r"seen|at|stage|note|enter|then|proof|result|why|again|cause|check|found|(?:bad|next)_[\d_]+")  # it can go on without these
_WRAPS = ("arguments", "args", "parameters", "input", "answer", "response", "output", "result", "step", "action_input", "function", "json")
_TAGS = (
    re.compile(r"<parameter(?:=| name=)[\"']?(?P<name>[\w-]+)[\"']?\s*>(?P<value>.*?)</parameter>", re.DOTALL),
    re.compile(r"<arg_key>\s*(?P<name>[\w-]+)\s*</arg_key>\s*<arg_value>(?P<value>.*?)</arg_value>", re.DOTALL),
)
_CALLED = re.compile(r"<(?:function|invoke)(?:=| name=)[\"']?([\w-]+)|<tool_call>\s*([\w-]+)\s*<arg_key>")
_NOT_IN_SCHEMAS = ("example", "maxLength", "minLength", "minimum", "maximum", "maxItems", "minItems", "pattern")  # not every service knows these


def read(text: str, form: Mapping[str, Any]) -> dict[str, Any] | None:
    """The first thing in the text that fits the form; None if nothing does."""
    return next((good for found in _found(text, form) if (good := fitted(found, form)) is not None), None)


def faults(text: str, form: Mapping[str, Any]) -> str:
    """Why nothing in the text can be used, for the AI that wrote it: the part and what is wrong with it."""
    known = form["properties"]
    objects = [o for o in _found(text, form) if any(k in known for k in o)]
    if not objects:
        return "it holds no JSON object with the wanted parts" if "{" in text else "it is not a JSON object"
    best = max(objects, key=lambda o: sum(k in known for k in o))
    said = []
    for name, part in known.items():
        value = best.get(name)
        if value is None or value == "" and "enum" in part:
            if name in form["required"] and not MAY_BE_MISSING.fullmatch(name):
                said.append(f'"{name}" is missing')
        elif "enum" in part and _of(part["enum"], value) is None:
            said.append(f'"{name}" is {json.dumps(value, ensure_ascii=False)[:60]}, but it has to be one of: {", ".join(map(str, part["enum"]))}')
    return "; ".join(said[:6]) or "its parts do not fit the form"


def fitted(answer: Mapping[str, Any], form: Mapping[str, Any]) -> dict[str, Any] | None:
    """The answer with every part in the wanted kind: "[12]" is 12. None if something that is needed cannot be used.
    Ollama holds the AI to the form, an online service does not always."""
    result: dict[str, Any] = {}
    for name, part in form["properties"].items():
        value = answer.get(name)
        if value is None:
            if name in form["required"] and not MAY_BE_MISSING.fullmatch(name):
                return None
            continue
        if part["type"] in ("array", "object") and isinstance(value, str) and value.strip()[:1] in ("[", "{"):  # a list that was written as a text
            value = _loaded(value.strip()) or value
        if part["type"] == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
            digits = re.search(r"\d+", str(value))
            value = int(digits[0]) if digits else 0
        elif part["type"] == "boolean" and not isinstance(value, bool):
            value = str(value).strip().lower() in ("true", "yes", "1")
        elif part["type"] == "array" and not isinstance(value, list):
            value = [] if value == "" else [value if isinstance(value, dict) else str(value)]
        elif part["type"] == "string" and not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
        if "enum" in part and (value := _of(part["enum"], value)) is None:
            return None
        result[name] = value
    return result


def schema(form: Mapping[str, Any]) -> dict[str, Any]:
    """The form for a service that can hold its model to one. They agree only on the plain parts: every part is named as needed,
    nothing else is allowed, and there are no limits of length or size."""
    def plain(part: Mapping[str, Any]) -> dict[str, Any]:
        kept = {k: v for k, v in part.items() if k not in _NOT_IN_SCHEMAS and not k.startswith("_")}
        if "properties" in kept:
            kept["properties"] = {n: plain(p) for n, p in kept["properties"].items()}
            kept["required"], kept["additionalProperties"] = list(kept["properties"]), False
        if "items" in kept:
            kept["items"] = plain(kept["items"])
        return kept

    return plain(form)


def _of(choices: list[Any], value: Any) -> Any:
    """"Click." is click, "scroll down" is scroll_down."""
    plain = str(value).strip(" .\"'").lower()
    return next((c for c in choices if c == value or str(c).lower() in (plain, re.sub(r"[\s-]+", "_", plain))), None)


def _found(text: str, form: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
    """Every object in the text that could be meant, also one that is wrapped, or written as tags."""
    for value in _objects(text):
        yield from _opened(value, form)
    for tags in _TAGS:
        if parts := {m["name"]: m["value"].strip("\n") for m in tags.finditer(text)}:
            yield from _opened({**_named(_CALLED.search(text), form), **parts}, form)
            break


def _named(called: re.Match[str] | None, form: Mapping[str, Any]) -> dict[str, Any]:
    """A call of "click" is the action click."""
    name = next((g for g in called.groups() if g), "") if called else ""
    return {"action": name} if name and _of(form["properties"].get("action", {}).get("enum", []), name) else {}


def _opened(value: Any, form: Mapping[str, Any], deep: int = 3) -> Iterator[dict[str, Any]]:
    if isinstance(value, list):  # only one step can be done now: the first one
        value = next((v for v in value if isinstance(v, dict)), None)
    if isinstance(value, str) and value.strip()[:1] in ("{", "["):
        value = _loaded(value.strip())
        if isinstance(value, list):
            yield from _opened(value, form, deep)
            return
    if not isinstance(value, dict):
        return
    known = form["properties"]
    name = value.get("name") or value.get("tool") or value.get("tool_name")
    if isinstance(name, str) and "name" not in known and (called := _of(known.get("action", {}).get("enum", []), name)):
        inside: Any = next((_loaded(v) if isinstance(v, str) else v for k, v in value.items() if k in _WRAPS), {})
        yield {**(inside if isinstance(inside, dict) else {}), "action": called}
    yield value
    if deep and not any(k in known for k in value if not isinstance(value[k], (dict, list))):
        for k in (*_WRAPS, *(k for k in value if k not in _WRAPS)):
            if k in value and (k not in known or known[k].get("type") not in ("array", "object")):
                yield from _opened(value[k], form, deep - 1)


def _objects(text: str) -> Iterator[Any]:
    """The JSON objects one after the other; line breaks inside their words are allowed, as in code."""
    decoder, at = json.JSONDecoder(strict=False), 0
    while (at := text.find("{", at)) >= 0:
        try:
            value, at = decoder.raw_decode(text, at)
            yield value
        except ValueError:
            if (end := _closing(text, at)) and (value := _loaded(text[at:end])) is not None:
                yield value
                at = end
            else:
                at += 1


def _closing(text: str, begin: int) -> int:
    """Where the bracket that opens here is closed; 0 if it never is."""
    open_, quote, skip = 0, "", False
    for i in range(begin, len(text)):
        c = text[i]
        if skip:
            skip = False
        elif quote:
            skip, quote = c == "\\", "" if c == quote else quote
        elif c == '"' or c == "'" and re.search(r"[{\[,:]\s*$", text[max(begin, i - 9):i]):
            quote = c
        elif c in "{[":
            open_ += 1
        elif c in "}]":
            open_ -= 1
            if not open_:
                return i + 1
    return 0


def _loaded(text: str) -> Any:
    """JSON, also with a comma too many or written as Python writes it; None if it is neither."""
    for tried in (text, re.sub(r",(\s*[}\]])", r"\1", text)):
        try:
            return json.loads(tried, strict=False)
        except ValueError:
            pass
    try:
        value = ast.literal_eval(text) if len(text) < 20_000 else None
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None
    return value if isinstance(value, (dict, list)) else None
