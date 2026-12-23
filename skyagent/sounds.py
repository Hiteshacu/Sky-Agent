"""How alike two names sound. Speech recognition writes names it does not know as other words ("What's up"
for WhatsApp, "fire blocks" for Firefox), so they are compared sound by sound: sounds that are easily
confused (t/d, m/n, any two vowels) cost little, others a lot.
"""

from __future__ import annotations

import functools
import re

_DIGITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
# A single letter in a name is spoken as its own name: "Hitesh U" is heard as "Hitesh you".
_LETTERS = dict(zip(
    "abcdefghijklmnopqrstuvwxyz",
    ["ei", "bi", "si", "di", "i", "ef", "ji", "eich", "ai", "jei", "kei", "el", "em", "en", "o", "pi", "kyu", "ar", "es", "ti", "yu", "vi", "dabalyu", "eks", "wai", "zed"], strict=True,
))  # fmt: skip
_SPOKEN = (  # letters to sounds, tried in this order at every place
    ("tion", "Sn"), ("sion", "Sn"), ("tch", "C"), ("sch", "sk"), ("dge", "j"), ("chr", "kr"), ("eau", "o"), ("igh", "i"), ("ough", "o"), ("augh", "o"), ("ch", "C"), ("sh", "S"), ("th", "T"),
    ("ph", "f"), ("gh", "g"), ("ck", "k"), ("qu", "kw"), ("wh", "w"), ("ng", "n"), ("mb", "m"), ("ce", "s"), ("ci", "si"), ("cy", "si"), ("ge", "j"), ("gi", "ji"), ("gy", "ji"), ("cc", "k"),
    ("ee", "i"), ("ea", "i"), ("oo", "u"), ("ou", "u"), ("ow", "o"), ("au", "o"), ("aw", "o"), ("ai", "e"), ("ay", "e"), ("ei", "e"), ("ey", "e"), ("ie", "i"), ("oa", "o"), ("oe", "o"), ("ue", "u"), ("ew", "u"),
    ("c", "k"), ("x", "ks"), ("q", "k"), ("y", "i"),
)  # fmt: skip
_VOWELS = frozenset("aeiou")
_NEAR: dict[frozenset[str], float] = {
    frozenset(pair): cost
    for cost, pairs in (
        (0.12, "sz vw"), (0.25, "td pb kg fv SC Cj Sj Tt Td Tf"), (0.32, "mn sS Ts zj Tz lr bv kC"),
        (0.45, "pt pk tk bd dg bg dj tC zS dC pf wl wr ln tT rn sC sj hk wb"),
    )
    for pair in pairs.split()
}  # fmt: skip


@functools.lru_cache(maxsize=20_000)
def sounds(text: str) -> str:
    result = ""
    for word in re.findall(r"[a-z]+|\d+", re.sub(r"['’]", "", text.lower())):
        if word.isdigit():
            word = _DIGITS[int(word)] if int(word) <= 10 else word
        if len(word) == 1 and word in _LETTERS:
            word = _LETTERS[word]
        word = re.sub(r"^kn", "n", re.sub(r"^wr", "r", re.sub(r"^ps", "s", word)))
        if len(word) > 3:
            word = re.sub(r"(?<=[^aeiou])e$", "", re.sub(r"(?<=[^aeious])es$", "s", word))  # a silent e
        at = 0
        while at < len(word):
            for letters, sound in _SPOKEN:
                if word.startswith(letters, at):
                    result += sound
                    at += len(letters)
                    break
            else:
                result += word[at]
                at += 1
    return re.sub(r"(.)\1+", r"\1", result)


def _weight(s: str) -> float:
    return 0.45 if s in _VOWELS else 0.4 if s in "hw" else 1.0


def _swap(a: str, b: str) -> float:
    if a == b:
        return 0.0
    if a in _VOWELS and b in _VOWELS:
        return 0.15
    if a in _VOWELS or b in _VOWELS:
        return 0.9
    return _NEAR.get(frozenset((a, b)), 1.0)


@functools.lru_cache(maxsize=60_000)
def alike(said: str, name: str) -> float:
    """0..1: how much the two sound alike."""
    a, b = sounds(said), sounds(name)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    whole = max(sum(map(_weight, a)), sum(map(_weight, b)))
    if min(len(a), len(b)) * 2.6 < max(len(a), len(b)):
        return 0.0
    row = [0.0]
    for s in b:
        row.append(row[-1] + _weight(s))
    for i, x in enumerate(a):
        last = i == len(a) - 1
        new = [row[0] + _weight(x)]
        for j, y in enumerate(b):
            end = 0.7 if last or j == len(b) - 1 else 1.0  # the end of a word is heard worst
            new.append(min(row[j] + _swap(x, y) * end, row[j + 1] + _weight(x) * end, new[j] + _weight(y) * end))
        row = new
    # The first consonant counts more: people and recognisers get it right most of the time.
    first = 0.0 if _swap(a[0], b[0]) < 0.5 or a[0] in _VOWELS or b[0] in _VOWELS else 0.06
    # Little sound proves little: "tab" and "ten" are not the same word because they share a t.
    short = max(0.0, (3.0 - min(sum(map(_weight, a)), sum(map(_weight, b)))) * 0.05)
    return max(0.0, 1.0 - row[-1] / whole - first - short)
