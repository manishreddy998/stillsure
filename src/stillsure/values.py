"""Text and value matching.

Memory notes and answers are free text. To check if a value is in a note we normalize both sides the same way.
Lower case, number words to digits, ordinals to digits, money and thousands separators removed. Then we look for
the value as a run of whole tokens, so `20` does not match inside `220`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
}
_ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
    "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12,
}
_EXTRA = {"once": "1 times", "twice": "2 times", "thrice": "3 times", "single": "1"}
# Answers often turn "my" into "your". Fold second person into first person so both match.
_PERSON = {"you": "i", "your": "my", "yours": "mine", "yourself": "myself"}

_TOKEN = re.compile(r"[a-z0-9]+(?:[:.\-/][a-z0-9]+)*")

STOPWORDS = frozenset(
    """a an the and or but if of to in on at for with from by about as is am are was were be been being do does did
    have has had having i me my mine we our us you your he she it its they them their this that these those what
    which who whom how many much when where why there here so than then too very can could would should will shall
    may might must just now currently current most recently recent ever also still so far since not no yes any some
    all each every other more less previous previously before after up down out into over again""".split()
)


def _clean(text: str) -> str:
    text = text.lower()
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = text.replace("$", " ")
    text = re.sub(r"\b(\d+)(st|nd|rd|th)\b", r"\1", text)
    text = re.sub(r"'s\b", "", text)
    return text


def tokens(text: str) -> list[str]:
    """Normalized tokens of a text. Number words become digits."""
    out: list[str] = []
    for tok in _TOKEN.findall(_clean(text)):
        tok = tok.strip(".")
        if not tok:
            continue
        if tok in _UNITS:
            out.append(str(_UNITS[tok]))
        elif tok in _ORDINALS:
            out.append(str(_ORDINALS[tok]))
        elif tok in _EXTRA:
            out.extend(_EXTRA[tok].split())
        elif tok in _PERSON:
            out.append(_PERSON[tok])
        else:
            out.append(tok)
    return out


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def content_words(text: str) -> set[str]:
    """Tokens that carry meaning, used to decide if a note is about a fact. Plurals are folded."""
    return {_stem(t) for t in tokens(text) if t not in STOPWORDS and len(t) > 2 and not t.isdigit()}


def _contains(hay: list[str], needle: list[str]) -> bool:
    n = len(needle)
    if n == 0:
        return False
    first = needle[0]
    for i, tok in enumerate(hay):
        if tok == first and hay[i : i + n] == needle:
            return True
    return False


def mentions(text: str, aliases: Iterable[str]) -> bool:
    """True if any alias appears in text as whole tokens. Plurals are folded on both sides."""
    hay = [_stem(t) for t in tokens(text)]
    return any(_contains(hay, [_stem(t) for t in tokens(a)]) for a in aliases)


def about(text: str, topic: set[str], min_shared: int = 1) -> bool:
    """True if a note shares enough content words with a fact's topic words."""
    need = min(min_shared, len(topic))
    return need > 0 and len(content_words(text) & topic) >= need
