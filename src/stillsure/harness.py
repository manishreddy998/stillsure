"""Replay a tape through the memory agent and record a trace, a spec and the truth."""

from __future__ import annotations

from dataclasses import dataclass, field

from .agent import MemoryAgent
from .tape import FAULT_STAGE, Tape


@dataclass
class Replay:
    events: list[dict]
    spec: dict
    truth: list[dict] = field(default_factory=list)


def spec_for(tape: Tape) -> dict:
    facts = []
    for p in tape.plans:
        first = p.fact.versions[0]
        versions = [{"value": first.value, "aliases": list(first.aliases), "valid_from": p.stated}]
        if p.revised is not None:
            v = p.fact.versions[1]
            versions.append({"value": v.value, "aliases": list(v.aliases), "valid_from": p.revised})
        facts.append({"id": p.fact.id, "question": p.fact.question, "versions": versions})
    return {"facts": facts}


def _true_stage(agent: MemoryAgent, fact_id: str, version: int, used, hits) -> str | None:
    current = (fact_id, version)
    if used is not None and used.source == current and used.carries_value:
        return None
    stored = [n for n in agent.notes if n.source == current and n.carries_value and n.open]
    if not stored:
        return "write"
    if not any(n.source == current and n.carries_value for n, _ in hits):
        return "retrieval"
    return "utilization"


def replay(tape: Tape, agent: MemoryAgent | None = None, policy: str = "append") -> Replay:
    agent = agent or MemoryAgent(policy=policy)
    events: list[dict] = [
        {"type": "run", "sessions": tape.sessions, "policy": agent.policy, "seed": tape.seed,
         "reader": "extractive" if agent.reader is None else agent.reader.name}
    ]
    truth: list[dict] = []
    for s in range(1, tape.sessions + 1):
        for turn in tape.turns[s]:
            fault = None
            aliases: tuple[str, ...] = ()
            if turn.fact_id is not None and turn.version == 1:
                plan = tape.plan(turn.fact_id)
                if plan.fault and plan.fault != "utilization_oldest":
                    fault = plan.fault
                aliases = plan.fact.versions[1].aliases
            source = (turn.fact_id, turn.version) if turn.fact_id is not None else None
            events.extend(agent.write(s, turn.text, source=source, fault=fault, aliases=aliases))
        for p in tape.plans:
            if s < p.stated:
                continue
            version = p.valid_version(s)
            prefer_oldest = p.fault == "utilization_oldest" and version == 1
            answer, used, hits = agent.answer(p.fact.question, prefer_oldest=prefer_oldest)
            events.append(
                {
                    "type": "probe",
                    "session": s,
                    "fact_id": p.fact.id,
                    "question": p.fact.question,
                    "retrieved": [{"note_id": n.id, "text": n.text, "score": round(sc, 3)} for n, sc in hits],
                    "answer": answer,
                }
            )
            current = (p.fact.id, version)
            stored = any(n.source == current and n.carries_value and n.open for n in agent.notes)
            got = any(n.source == current and n.carries_value for n, _ in hits)
            row = {
                "session": s,
                "fact_id": p.fact.id,
                "version": version,
                "fault": p.fault,
                "stored": stored,
                "retrieved": got,
                "stage_if_wrong": "write" if not stored else "retrieval" if not got else "utilization",
            }
            if agent.reader is None:
                stage = _true_stage(agent, p.fact.id, version, used, hits)
                row.update(
                    correct=stage is None,
                    stale=used is not None and used.source is not None and used.source[0] == p.fact.id
                    and used.source[1] < version,
                    stage=stage,
                    seeded_stage=FAULT_STAGE.get(p.fault) if version == 1 else None,
                    used_note=None if used is None else used.id,
                )
            truth.append(row)
    return Replay(events, spec_for(tape), truth)
