"""Facts built from LongMemEval knowledge update questions."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from importlib import resources

from .values import content_words


@dataclass(frozen=True)
class FactVersion:
    value: str
    aliases: tuple[str, ...]
    text: str


@dataclass(frozen=True)
class Fact:
    id: str
    question: str
    answer: str
    split: str
    versions: tuple[FactVersion, ...]
    topic: frozenset[str] = field(default_factory=frozenset)


def _read(name: str):
    return json.loads(resources.files("stillsure.data").joinpath(name).read_text(encoding="utf-8"))


def load_facts(split: str | None = None) -> list[Fact]:
    """All facts, or only the `dev` or `heldout` split."""
    out = []
    for raw in _read("facts.json"):
        if split and raw["split"] != split:
            continue
        versions = tuple(FactVersion(v["value"], tuple(v["aliases"]), v["text"]) for v in raw["versions"])
        topic = frozenset(content_words(raw["question"]))
        out.append(Fact(raw["id"], raw["question"], raw["answer"], raw["split"], versions, topic))
    return out


def load_filler() -> list[str]:
    return list(_read("filler.json"))
