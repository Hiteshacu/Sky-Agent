"""Sums are computed by the program. A small AI on a laptop is good at reading a formula and putting the numbers in, and forgets a step
when it computes in its head: it writes the sum down, and the result is looked for among the choices here."""

import ast
import math
import operator
import re
from collections.abc import Callable, Sequence

_TWO: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}  # fmt: skip
_NAMED: dict[str, Callable[[float], float]] = {"sqrt": math.sqrt, "abs": abs, "factorial": lambda x: float(math.factorial(int(x))) if 0 <= x <= 20 and x == int(x) else math.nan}
_SIGNS = str.maketrans({"×": "*", "·": "*", "⋅": "*", "∙": "*", "÷": "/", "∕": "/", "−": "-", "–": "-", "[": "(", "]": ")", "{": "(", "}": ")", "²": "^2", "³": "^3", "√": "sqrt"})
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
