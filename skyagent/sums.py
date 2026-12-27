"""Sums are computed by the program. A small AI on a laptop is good at reading a formula and putting the numbers in, and forgets a step
when it computes in its head: it writes "6*7/2 = 42" and takes the 42. What it wrote is computed again here (``checked``)."""

import ast
import math
import operator
import re
from collections.abc import Callable, Sequence
from typing import NamedTuple

_TWO: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}  # fmt: skip
_NAMED: dict[str, Callable[[float], float]] = {"sqrt": math.sqrt, "abs": abs, "factorial": lambda x: float(math.factorial(int(x))) if 0 <= x <= 20 and x == int(x) else math.nan}
_SIGNS = str.maketrans({"×": "*", "·": "*", "⋅": "*", "∙": "*", "÷": "/", "∕": "/", "−": "-", "–": "-", "[": "(", "]": ")", "{": "(", "}": ")", "²": "^2", "³": "^3", "√": "sqrt"})
_MEMBER = r"(?:sqrt[ \t]*(?=\()|[-\d(])(?:[\d \t()+*/^-]|[.,](?=\d)|sqrt[ \t]*(?=\())*"
_CHAIN = re.compile(rf"{_MEMBER}(?:=[ \t]*{_MEMBER})+")
# What stands before or after belongs to the sum, and only a part of it could be computed: n * 6 + 1, 10 mod 3, half of 6 + 2, 10:30 + 2
_WORDS = r"(?:mod|of|times|plus|minus|over|by|sqrt|root|log|ln|sin|cos|tan|abs|max|min|x)"
_CUT_BEFORE = re.compile(rf"(?:[\w.)!%*/^+-]|[+*/^%-][ \t]+|\d:|\b{_WORDS}[ \t]+)$", re.IGNORECASE)
_CUT_AFTER = re.compile(rf"\w|:\d|[ \t]*[!%]|[ \t]*{_WORDS}\b", re.IGNORECASE)
_NUMBER = re.compile(r"[-−–]?\s*(?:\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?:\s*/\s*\d+)?")


def _of(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        return -_of(node.operand) if isinstance(node.op, ast.USub) else _of(node.operand)
    if isinstance(node, ast.BinOp):
        left, right = _of(node.left), _of(node.right)
        if isinstance(node.op, ast.Pow):
            if abs(right) > 64 or abs(left) > 1e6:
                raise ValueError("too large")
            return float(left**right)
        if type(node.op) in _TWO:
            return _TWO[type(node.op)](left, right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _NAMED and len(node.args) == 1 and not node.keywords:
        return _NAMED[node.func.id](_of(node.args[0]))
    if isinstance(node, ast.Name) and node.id == "pi":
        return math.pi
    raise ValueError("no sum")


def value(written: str) -> float | None:
    """What "6 × (6 + 1) / 2" is, also "x = 6*7/2" and "6*7/2 = 21". None if it is no sum with numbers alone."""
    for part in written.translate(_SIGNS).split("="):
        text = re.sub(r"sqrt\s*(\d+(?:\.\d+)?)", r"sqrt(\1)", part.strip()).replace("^", "**")
        text = re.sub(r"(\d+)\s*!", r"factorial(\1)", re.sub(r"(?<=[\d)])\s*[xX]\s*(?=[\d(])", "*", text))  # 6 x 7, 5!
        text = re.sub(r"(?<=[\d)])\s*(?=\()", "*", re.sub(r"(?<=\))\s*(?=\d)", "*", text))  # 6(6+1)
        if not re.search(r"\d", text) or len(text) > 300:
            continue
        try:
            result = _of(ast.parse(text, mode="eval").body)
        except (SyntaxError, ValueError, TypeError, ArithmeticError, RecursionError, MemoryError):
            continue
        if math.isfinite(result):
            return result
    return None


def number(choice: str) -> tuple[float, int] | None:
    """(its value, how many decimals it is written with). "21", "1,024", "-3.5 m/s", "3/4"; None if it is not one number."""
    text = choice.strip().rstrip(".")
    m = _NUMBER.match(text)
    if m is None or re.search(r"\d|[+*=^×÷]", text[m.end() :]):
        return None
    result = value(m[0].replace(",", ""))
    return None if result is None else (result, len(m[1]) - 1 if m[1] else 0)


def all_numbers(choices: Sequence[str]) -> bool:
    return len(choices) > 1 and all(number(c) for c in choices)


def which(written: str, choices: Sequence[str]) -> int | None:
    """The one choice that is the result of the sum. None if there is none, or more than one."""
    result = value(written)
    if result is None:
        return None
    fits = []
    for i, choice in enumerate(choices):
        if known := number(choice):
            near = 0.5 * 10.0 ** -known[1] if known[1] else 1e-6 * max(1.0, abs(result))
            if abs(known[0] - result) <= near * 1.000001:
                fits.append(i)
    return fits[0] if len(fits) == 1 else None


class Checked(NamedTuple):
    wrong: bool  # an equation that was written down is not true
    right: float | None = None  # what the last equation gives in truth, if it is the wrong one


def _same(member: str, known: float, truth: float) -> bool:
    if re.fullmatch(r"-?[ \t]*\d+", member):  # 13 for 13.33, and 14: rounded, or only whole ones count
        return known in (math.floor(truth), math.ceil(truth)) or math.isclose(known, truth, rel_tol=1e-9)
    if plain := re.fullmatch(r"-?[ \t]*\d*\.(\d+)", member):
        return abs(known - truth) <= 10.0 ** -len(plain[1]) * 1.000001
    return math.isclose(known, truth, rel_tol=0.01 if "." in member else 1e-9, abs_tol=1e-9)


def checked(work: str) -> Checked:
    """Are the equations in "Put in n = 6: 6*(6+1)/2 = 6*7/2 = 42" true? Only sums with numbers alone are looked at; whatever is not
    surely wrong counts as right: rounded, a running total (6+7 = 13*2 = 26), another unit behind the result (2*60 = 120 = 2 hours)."""
    text = re.sub(r"\\(?:times|cdot)\b", "*", work).replace("$", "").replace("\\", " ").translate(_SIGNS).replace("≈", "=")
    text = re.sub(r"(?<=[\d)])[ \t]*[xX][ \t]*(?=[\d(])", "*", re.sub(r"(?<=\d),(?=\d{3}\b)", "", text))
    result = Checked(False)
    for chain in _CHAIN.finditer(text):
        members, before = chain[0].split("="), text[: chain.start()]
        if _CUT_BEFORE.search(before) or chain[0].startswith("-") and re.search(r"\w[ \t]+$", before):
            members = members[1:]  # only the end of a sum with letters
        if members and _CUT_AFTER.match(text, chain.end()):
            members = members[:-1]
        truth, stated = None, list[bool]()
        for member in map(str.strip, members):
            known = value(member)
            if known is None:
                continue
            sum_ = bool(re.search(r"[\d)][ \t]*[-+*/^(]|sqrt", member))
            first = re.match(r"\d+(?:\.\d+)?", member)
            if truth is None:
                truth = known if sum_ else None
            elif sum_ and first and math.isclose(float(first[0]), truth, rel_tol=1e-9):
                truth, stated = known, []
            else:
                stated.append(_same(member, known, truth))
                if stated[-1] and not sum_:
                    break
        if truth is not None and stated:
            result = Checked(True, truth) if not stated[-1] else Checked(result.wrong)
    return result


def choice_of(result: float, choices: Sequence[str]) -> int | None:
    return which(f"{result:.12f}", choices)
