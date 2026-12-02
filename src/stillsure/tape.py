"""Seeded session tapes.

A tape says what the user tells the agent in every session. Each fact is stated once, and most facts are revised
once in a later session. The rest of every session is filler, real sentences from other LongMemEval chats. Some
revised facts also get one seeded fault so that every stage of the memory pipeline gets exercised.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from .facts import Fact

FAULTS = ("write_drop", "write_compress", "retrieval_unindexed", "utilization_oldest")
FAULT_STAGE = {
    "write_drop": "write",
    "write_compress": "write",
    "retrieval_unindexed": "retrieval",
    "utilization_oldest": "utilization",
}


@dataclass(frozen=True)
class Turn:
    text: str
    fact_id: str | None = None
    version: int | None = None


@dataclass
class FactPlan:
    fact: Fact
    stated: int
    revised: int | None
    fault: str | None

    def valid_version(self, session: int) -> int:
        return 1 if self.revised is not None and session >= self.revised else 0


@dataclass
class Tape:
    seed: int
    sessions: int
    plans: list[FactPlan]
    turns: dict[int, list[Turn]] = field(default_factory=dict)

    def plan(self, fact_id: str) -> FactPlan:
        return next(p for p in self.plans if p.fact.id == fact_id)


def build_tape(
    facts: list[Fact],
    filler: list[str],
    sessions: int = 60,
    seed: int = 0,
    revise_share: float = 0.75,
    fault_share: float = 0.5,
    filler_per_session: int = 10,
) -> Tape:
    """Build a tape. With `revise_share=0` no fact ever changes, which is the control setup."""
    if sessions < 12:
        raise ValueError("a tape needs at least 12 sessions")
    rng = random.Random(seed)
    last_intro = max(2, sessions // 4)
    last_revision = int(sessions * 0.7)
    plans = []
    for fact in facts:
        stated = rng.randint(1, last_intro)
        revised = None
        fault = None
        if rng.random() < revise_share:
            revised = rng.randint(stated + 5, last_revision)
            if rng.random() < fault_share:
                fault = rng.choice(FAULTS)
        plans.append(FactPlan(fact, stated, revised, fault))
    pool = list(filler)
    rng.shuffle(pool)
    tape = Tape(seed, sessions, plans)
    cursor = 0
    for s in range(1, sessions + 1):
        turns = []
        for _ in range(filler_per_session):
            turns.append(Turn(pool[cursor % len(pool)]))
            cursor += 1
        for p in plans:
            if p.stated == s:
                turns.append(Turn(p.fact.versions[0].text, p.fact.id, 0))
            if p.revised == s:
                turns.append(Turn(p.fact.versions[1].text, p.fact.id, 1))
        rng.shuffle(turns)
        tape.turns[s] = turns
    return tape
